"""Dört karar motoru, tek arayüz: `karar(durum, talimat, secenekler) -> Karar`.

    Jev     TypeSafe'in barındırdığı System One modeli. Olasılık dağılımını
            doğrudan döndürür; biz logit okumayız, API zaten tipli cevap verir.
    Laya    Açık ağırlıklı encoder karar modeli, bu süreçte koşar. Jev'le aynı
            gövde biçimi; isteğe bağlı bağımlılık (laya + torch).
    Clef    Cloudflare clef-flash, Spark'ta isteğe bağlı konteyner. Jev'le aynı
            gövde biçimi, HTTP üzerinden.
    Spark   DGX Spark'taki vLLM. Model cevabı yazmaz; tek pozisyonun logit'leri
            okunur (systemone.score).

Hepsi aynı `state` ve aynı şık kümesini görür, aynı Karar tipini döndürür --
karşılaştırmanın anlamlı olması buna bağlı.

Neyin karşılaştırılabilir OLMADIĞI:

  * Güven. İki taraf da 0..1 arası bir sayı veriyor ama aynı şeyi ölçmüyorlar:
    Jev'in `confidence` alanı kendi tanımı, bizimki `1 - H(p)/log k`. Aynı ölçekte
    çizilebilirler, birebir eşitlenemezler. Karşılaştırılabilir olan, her birinin
    KENDİ içinde doğruyu yanlıştan ayırıp ayırmadığı (kalibrasyon tablosu).
  * Maliyet. Jev token başına faturalanır; Spark kendi donanımımızda koşuyor,
    marjinal ücreti yok. "$0.00" ucuz demek değil, ölçülmüyor demek.

Bağımlılık yok: Jev'e de stdlib `urllib` ile gidilir (jev-test `requests`
kullanıyor, bu proje kullanmıyor).
"""
import json
import threading
import time
import urllib.error
import urllib.request

from systemone.images import data_uri
from systemone.questions import Choice
from systemone.scorer import LETTERS, ScoringError, score
from systemone.transport import LiteLLMTransport, TransportError


class MotorHatasi(RuntimeError):
    """Motor cevap veremedi: ağ, auth, ya da beklenmeyen gövde."""


class GorselDesteklenmiyor(MotorHatasi):
    """Soru görselli, motor yalnız metin okuyor. Hata değil, atlama sebebidir."""


def _yalniz_metin(ad, gorseller):
    """Görselli soruyu yalnız metniyle cevaplamak yanıltıcı olur; hiç sorma."""
    if gorseller:
        raise GorselDesteklenmiyor("%s görsel okumuyor; soru atlandı." % ad)


class Karar:
    """Tek bir motorun tek bir soruya verdiği cevap."""

    def __init__(self, motor, etiket, olasiliklar, guven, gecikme_ms,
                 maliyet=None, maliyet_tahmini=False, model=None, notlar=(),
                 pencerede=None, harf_kutlesi=None):
        self.motor = motor
        self.etiket = etiket
        self.olasiliklar = olasiliklar      # {şık: olasılık}, toplamı 1
        self.guven = guven
        self.gecikme_ms = gecikme_ms
        self.maliyet = maliyet              # USD, ya da None (ölçülmüyor)
        self.maliyet_tahmini = maliyet_tahmini
        self.model = model
        self.notlar = list(notlar)          # okuma hakkında uyarılar
        # Kaç şık top-N penceresinde GERÇEKTEN görüldü. Logit okumasında bu
        # sayı 2'nin altına düşerse güven ölçülmüş değildir: rakipler pencereye
        # girmediği için entropi neredeyse sıfır çıkar ve güven 1.0'a yapışır.
        # Jev'de her zaman tüm şıklar döner, orada None (konu dışı).
        self.pencerede = pencerede
        # Şık harflerinin normalize edilmemiş toplam olasılığı. Yalnız logit
        # okuyan motorda var; diğerlerinde None (konu dışı).
        self.harf_kutlesi = harf_kutlesi

    def __repr__(self):
        return "Karar(%s, %r, guven=%.3f, %.0fms)" % (
            self.motor, self.etiket, self.guven, self.gecikme_ms)

    def as_dict(self):
        return {
            "motor": self.motor,
            "etiket": self.etiket,
            "olasiliklar": self.olasiliklar,
            "guven": self.guven,
            "gecikme_ms": round(self.gecikme_ms, 1),
            "maliyet": self.maliyet,
            "maliyet_tahmini": self.maliyet_tahmini,
            "model": self.model,
            "notlar": self.notlar,
            "pencerede": self.pencerede,
            "harf_kutlesi": self.harf_kutlesi,
        }

    @property
    def guven_olculdu(self):
        """Güven gerçekten ölçüldü mü, yoksa pencere darlığının ürünü mü?

        En az iki şık pencerede görülmediyse dağılım karşılaştırma içermez:
        güven yüksek çıkar ama bu 'model emin' değil, 'rakipleri göremedik'
        demektir.
        """
        return self.pencerede is None or self.pencerede >= 2


# --------------------------------------------------------------------------- Jev


class JevMotoru:
    """TypeSafe System One -- https://api.typesafe.ai/v1/systemone

    Anahtar `TYPESAFE_API_KEY`. Gövde jev-test/jev.py ile birebir aynı; tek fark
    `requests` yerine `urllib`. Cevap `answers.<id>.probabilities` içinde şık
    adlarıyla gelir, yani harf eşlemesi yok -- Spark tarafındaki A/B/C dolambacı
    burada hiç yaşanmıyor.
    """

    URL = "https://api.typesafe.ai/v1/systemone"
    # jev-1.13: milyon girdi token'ı başına $0.042, çıktı ücretsiz
    # (docs.typesafe.ai/models). Native API ücreti raporlamıyor, token'dan hesaplıyoruz.
    USD_GIRDI_TOKEN = 0.042 / 1_000_000

    ad = "jev"

    def __init__(self, api_key, model="jev-latest", timeout=60.0):
        if not api_key:
            raise MotorHatasi(
                "TYPESAFE_API_KEY yok. `.env` dosyasına ekle (.env.example'a bak). "
                "Anahtar: https://console.typesafe.ai/"
            )
        if model.startswith("~") or "/" in model:
            raise MotorHatasi(
                "Model %r bir OpenRouter slug'ı; native route'ta 'jev-latest' ya da "
                "'jev-1.13.0' gibi sabitlenmiş bir id kullan." % model
            )
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def __repr__(self):
        return "JevMotoru(%s)" % self.model

    def _istek(self, govde):
        req = urllib.request.Request(
            self.URL, data=json.dumps(govde).encode("utf-8"), method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Authorization", "Bearer " + self.api_key)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detay = e.read().decode("utf-8", "replace")[:400]
            ipucu = ""
            if e.code == 401:
                ipucu = "\nTYPESAFE_API_KEY geçersiz ya da süresi dolmuş."
            elif e.code == 422:
                ipucu = "\n422 gövde hatasıdır; tekrar denemek düzeltmez."
            raise MotorHatasi("Jev HTTP %d: %s%s" % (e.code, detay, ipucu))
        except urllib.error.URLError as e:
            raise MotorHatasi("Jev'e bağlanılamadı: %s" % (e.reason,))
        except TimeoutError:
            raise MotorHatasi("Jev yanıtı zaman aşımına uğradı (%.0fs)." % self.timeout)
        except json.JSONDecodeError:
            raise MotorHatasi("Jev'den JSON gelmedi.")

    def karar(self, durum, talimat, secenekler, gorseller=()):
        """secenekler: {şık: açıklama} -- açıklama boşsa None gönderilir."""
        _yalniz_metin(self.ad, gorseller)
        criteria = {ad: (ack or None) for ad, ack in secenekler.items()}
        govde = {
            "model": self.model,
            "state": durum,
            "questions": {"cevap": {
                "type": "choice", "instructions": talimat, "criteria": criteria,
            }},
        }

        t0 = time.perf_counter()
        cevap = self._istek(govde)
        gecikme = (time.perf_counter() - t0) * 1000.0

        try:
            a = cevap["answers"]["cevap"]
            olasiliklar = dict(a["probabilities"])
            etiket = a["choice"]
            guven = a["confidence"]
        except (KeyError, TypeError):
            raise MotorHatasi("Jev cevabı beklenen biçimde değil: %s"
                              % json.dumps(cevap)[:300])

        usage = cevap.get("usage") or {}
        faturali = usage.get("cost")
        if faturali is not None:
            maliyet, tahmini = faturali, False
        elif usage.get("input_tokens") is not None:
            maliyet, tahmini = usage["input_tokens"] * self.USD_GIRDI_TOKEN, True
        else:
            maliyet, tahmini = None, False

        return Karar(
            motor=self.ad, etiket=etiket, olasiliklar=olasiliklar, guven=guven,
            gecikme_ms=gecikme, maliyet=maliyet, maliyet_tahmini=tahmini,
            model=cevap.get("model", self.model),
        )


# -------------------------------------------------------------------------- Laya


class LayaMotoru:
    """Laya -- açık ağırlıklı (Apache 2.0) encoder karar modeli, bu süreçte koşar.

    https://github.com/NandhaKishorM/laya. LLM değil: mmBERT/ModernBERT üzerine
    eğitilmiş bir karar başlığı, tek ileri geçişte tüm şıkları puanlar. Gövde
    biçimi Jev'le aynı (`state` + `questions`, cevap `answers.<id>`), bu yüzden
    harf eşlemesi ve top-20 penceresi burada da yok.

    Varsayılan checkpoint `multilingual`: Türkçe'de İngilizce checkpoint'ten
    belirgin şekilde iyi. Router kullanılmıyor -- dil tespiti diakritiksiz
    Türkçeyi İngilizce sanabiliyor.

    Okurken bilinmesi gerekenler:

      * `laya` ve `torch` isteğe bağlı bağımlılık. Kurulu değilse bu kol devre
        dışı kalır, diğerleri etkilenmez. İlk kurulumda ağırlıklar HF'den iner.
      * `laya-multilingual` sıcaklık kalibrasyonuyla gelmiyor; güveni şişik
        olabilir. Güven formülü Spark kollarınınkiyle aynı (`1 - H(p)/log k`).
      * Taban checkpoint'ler sıfır atışta zayıf; Laya'nın kendi README'si "ince
        ayar için hızlı bir taban" diyor. Buradaki sayılar ince ayarsız modelin.
      * Gecikme bu makinenin donanımında ölçülür, Spark'la aynı zeminde değil.
    """

    ad = "laya"

    def __init__(self, model="convaiinnovations/laya/multilingual", device=None):
        try:
            import laya
        except ImportError:
            raise MotorHatasi("`laya` paketi kurulu değil (pip install laya).")

        # "sahip/repo/alt_klasör" -> repo + subfolder; iki parçalıysa kök checkpoint.
        parcalar = model.split("/")
        repo = "/".join(parcalar[:2])
        alt = "/".join(parcalar[2:]) or None
        try:
            self.ajan = laya.load(repo, device=device or None, subfolder=alt)
        except Exception as e:
            raise MotorHatasi("Laya yüklenemedi (%s): %s" % (model, e))
        self.model = model
        # Web arayüzü motorları paralel iş parçacıklarında çağırıyor; ajanın
        # GPU->CPU geri düşüşü kendi durumunu değiştirdiği için çağrıları sırala.
        self._kilit = threading.Lock()

    def __repr__(self):
        return "LayaMotoru(%s)" % self.model

    def karar(self, durum, talimat, secenekler, gorseller=()):
        _yalniz_metin(self.ad, gorseller)
        sorular = {"cevap": {
            "type": "choice", "instructions": talimat,
            "criteria": {ad: (ack or "") for ad, ack in secenekler.items()},
        }}

        with self._kilit:
            t0 = time.perf_counter()
            try:
                cevap = self.ajan.predict(durum, sorular)
            except Exception as e:
                raise MotorHatasi("laya: %s" % e)
            gecikme = (time.perf_counter() - t0) * 1000.0

        try:
            a = cevap["answers"]["cevap"]
            olasiliklar = {ad: a["probabilities"].get(ad, 0.0) for ad in secenekler}
            guven = a["confidence"]
        except (KeyError, TypeError, AttributeError):
            raise MotorHatasi("Laya cevabı beklenen biçimde değil: %s"
                              % json.dumps(cevap, ensure_ascii=False, default=str)[:300])
        # 0.3.2x'teki `min_confidence` açıksa `choice` boş gelebilir; karşılaştırma
        # için yine en olası şıkkı al.
        etiket = a.get("choice") or max(olasiliklar, key=olasiliklar.get)

        return Karar(
            motor=self.ad, etiket=etiket, olasiliklar=olasiliklar, guven=guven,
            gecikme_ms=gecikme, maliyet=None, model=self.model,
        )


# -------------------------------------------------------------------------- Clef


class ClefMotoru:
    """Cloudflare clef-flash -- DGX Spark'ta, isteğe bağlı açılan konteynerde.

    https://huggingface.co/Cloudflare/clef-flash. Qwen 3.5-9B gövdesi üstüne
    eğitilmiş bir "joint schema head": metin üretmez, her şıkka bir logit verir.
    Model kodu Jev'in `/v1/systemone` gövdesini birebir uyguluyor; Spark'taki
    `~/clef-flash` sarmalayıcısı onu aynı yolla HTTP'ye açıyor. Yani istek ve
    cevap Jev'inkiyle aynı, harf eşlemesi ve top-20 penceresi yok.

    Okurken bilinmesi gerekenler:

      * Konteyner SÜREKLİ AÇIK DEĞİL (`~/clef-flash/baslat.sh`; düz `docker start`
        bellek bekçisini atlar, bkz. spark/clef-flash/). Kapalıyken kol
        kurulur ama her istek anlaşılır bir hatayla döner; sunucuyu yeniden
        başlatmadan konteyner açılınca çalışmaya başlar.
      * Güven alanı modelin kendi seçtiği şıkkın olasılığı (`max p`), Spark ve
        Laya kollarındaki `1 - H(p)/log k` değil. Yalnız kendi içinde okunur.
      * GPU'yu Spark'taki diğer modellerle paylaşır; paralel koşumda gecikme çekişmelidir.
    """

    ad = "clef"

    def __init__(self, url, timeout=60.0):
        if not url:
            raise MotorHatasi(
                "CLEF_URL yok. `.env` dosyasına ekle (ör. http://sunucu.local:8101).")
        self.url = url.rstrip("/") + "/v1/systemone"
        self.model = "clef-flash"
        self.timeout = timeout

    def __repr__(self):
        return "ClefMotoru(%s)" % self.url

    def _istek(self, govde):
        req = urllib.request.Request(
            self.url, data=json.dumps(govde).encode("utf-8"), method="POST")
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detay = e.read().decode("utf-8", "replace")[:400]
            raise MotorHatasi("clef HTTP %d: %s" % (e.code, detay))
        except urllib.error.URLError as e:
            raise MotorHatasi(
                "clef'e bağlanılamadı (%s). Konteyner kapalı olabilir: "
                "Spark'ta `~/clef-flash/baslat.sh`." % (e.reason,))
        except TimeoutError:
            raise MotorHatasi("clef yanıtı zaman aşımına uğradı (%.0fs)." % self.timeout)
        except json.JSONDecodeError:
            raise MotorHatasi("clef'ten JSON gelmedi.")

    def karar(self, durum, talimat, secenekler, gorseller=()):
        _yalniz_metin(self.ad, gorseller)
        govde = {
            "model": self.model,
            "state": durum,
            "questions": {"cevap": {
                "type": "choice", "instructions": talimat,
                "criteria": {ad: (ack or ad) for ad, ack in secenekler.items()},
            }},
        }

        t0 = time.perf_counter()
        cevap = self._istek(govde)
        gecikme = (time.perf_counter() - t0) * 1000.0

        try:
            a = cevap["answers"]["cevap"]
            olasiliklar = {ad: a["probabilities"][ad] for ad in secenekler}
            etiket = a["choice"]
            guven = a["confidence"]
        except (KeyError, TypeError):
            raise MotorHatasi("clef cevabı beklenen biçimde değil: %s"
                              % json.dumps(cevap, ensure_ascii=False)[:300])

        return Karar(
            motor=self.ad, etiket=etiket, olasiliklar=olasiliklar, guven=guven,
            gecikme_ms=gecikme, maliyet=None, model=self.model,
        )


# ------------------------------------------------------------------------- Spark


# `muse` kolu (muse-glimmer-1.5) bilinçli olarak kapalı. 29.12.2026'da denendi:
# düşünme bittikten sonraki cevap harfi bulunabiliyor (29 soruda 107/107 okuma),
# ama harfin olasılığı her okumada >= 0.9999, yanlış cevaplarda da. Karar düşünme
# metninde verilmiş oluyor; son pozisyon onu yalnız kopyalıyor. Aynı soruda bir
# tekrarda A, diğerinde E ~1.0 ile geldi.
MUSE_DEVRE_DISI = (
    "muse-glimmer-1.5'in düşünmesi kapatılamıyor; cevap harfinin olasılığı düşünmeden "
    "sonra hep ~1.0 çıkıyor (yanlışlarda da), güven olarak okunamaz. Ayrıntı: README."
)


# Şık harfleri toplamda bundan az olasılık alıyorsa okuma uyarıyla işaretlenir.
HARF_KUTLESI_ALT_SINIR = 0.50


class SparkMotoru:
    """DGX Spark'taki vLLM, LiteLLM ağ geçidi üzerinden (systemone.score).

    Şıklar A/B/C... harflerine eşlenir ve tek pozisyonun logit'i okunur. Bu yüzden
    Jev'de olmayan iki şey burada var:

      * `missing` -- top-20 penceresine giremeyen şıklar. Dağılıma kesim değeriyle
        girerler, `notlar` alanında raporlanır.
      * harf yanlılığı -- şıkların SIRASI prompt'u değiştirir, dolayısıyla cevabı da
        değiştirebilir. Jev'de şıklar adlarıyla gider, sıra etkisi yoktur.
        `soru_sor(..., ters=True)` aynı soruyu ters sırayla sorar; iki okuma
        ayrışıyorsa okunan şey içerik değil konumdur.

    Aynı ağ geçidinde birden çok model servis edilebilir; `ad` bu yüzden
    parametre: her model kendi motoru olarak görünür ve sonuçlar ayrı sütunlarda
    toplanır. Düşünmesi kapatılamayan modeller bu yolla okunamaz (MUSE_DEVRE_DISI).
    """

    def __init__(self, base_url, api_key, model, ad="spark", timeout=60.0):
        self.ad = ad
        self.model = model
        try:
            self.transport = LiteLLMTransport(base_url, api_key, timeout=timeout)
        except TransportError as e:
            # Kurulum hatası da motor hatasıdır: çağıran taraf tek tip yakalar
            # ve o kolu devre dışı bırakıp diğerleriyle devam eder.
            raise MotorHatasi(str(e))

    def __repr__(self):
        return "SparkMotoru(%s, %s)" % (self.ad, self.model)

    def karar(self, durum, talimat, secenekler, gorseller=()):
        if len(secenekler) > len(LETTERS):
            raise MotorHatasi("Spark en fazla %d şık okuyabilir, %d verildi."
                              % (len(LETTERS), len(secenekler)))
        soru = Choice(talimat, [(ad, ack or "") for ad, ack in secenekler.items()])
        try:
            uriler = [data_uri(g) for g in gorseller]
        except (OSError, ValueError) as e:
            raise MotorHatasi("%s: görsel okunamadı: %s" % (self.ad, e))
        try:
            d = score(self.transport, self.model, durum, soru, images=uriler)
        except (TransportError, ScoringError) as e:
            raise MotorHatasi("%s: %s" % (self.ad, e))

        pencerede = len(secenekler) - len(d.missing)
        notlar = []
        if d.missing:
            notlar.append("top-20 penceresinde yoktu, kesim değeriyle dolduruldu: "
                          + ", ".join(d.missing))
        if pencerede < 2:
            # Tek şık görüldüyse karşılaştırma yapılmamıştır. Güven yine de
            # yüksek çıkar -- ama "model emin" değil, "rakipleri göremedik".
            notlar.append("pencerede yalnız 1 şık göründü; güven ÖLÇÜLMÜŞ DEĞİL, "
                          "pencere darlığının ürünü. Sıralama geçerli, güven değil.")

        if d.letter_mass < HARF_KUTLESI_ALT_SINIR:
            notlar.append("şık harflerinin toplam olasılığı %.2f; model büyük olasılıkla "
                          "harf dışında bir şey yazacaktı, güven okunamaz." % d.letter_mass)

        # Jev tüm şıkları döndürür; aynı anahtar kümesini garanti edelim ki
        # arayüzde dağılımlar aynı satırlarda hizalansın.
        olasiliklar = {ad: d.probabilities.get(ad, 0.0) for ad in secenekler}

        return Karar(
            motor=self.ad, etiket=d.label, olasiliklar=olasiliklar,
            guven=d.confidence, gecikme_ms=d.latency_ms,
            maliyet=None, model=self.model, notlar=notlar,
            pencerede=pencerede, harf_kutlesi=d.letter_mass,
        )


# ----------------------------------------------------------------- ortak giriş


MOTOR_ADLARI = ["jev", "spark", "muse", "laya", "clef"]
GIZLI_NOT = (
    "veri seti gizli sayılıyor; Jev bir bulut servisi olduğu için hiçbir istek gönderilmez. "
    "Sorular buluta gidebilirse veri dosyasının en üstüne `\"gizli\": false` yaz "
    "(birleştirilen setlerin her birine)."
)


def motorlari_kur(cfg, istenen, gizli=True):
    """İstenen motorları kurar -> ({ad: motor}, [not]). CLI ve web bunu kullanır.

    Kurulamayan motor nota düşer, diğerleri çalışır. Gizli sette Jev hiç
    kurulmaz: nesnesi olmayan motora hiçbir yoldan istek gidemez.
    """
    motorlar, notlar = {}, []
    for ad in istenen:
        try:
            if ad == "jev":
                if gizli:
                    raise MotorHatasi(GIZLI_NOT)
                motorlar[ad] = JevMotoru(cfg["typesafe_api_key"], cfg["jev_model"])
            elif ad == "laya":
                motorlar[ad] = LayaMotoru(cfg["laya_model"], cfg["laya_device"])
            elif ad == "clef":
                motorlar[ad] = ClefMotoru(cfg["clef_url"])
            elif ad == "muse":
                raise MotorHatasi(MUSE_DEVRE_DISI)
            else:
                if not cfg["api_key"]:
                    raise MotorHatasi("SYSTEMONE_API_KEY yok (.env: %s)" % cfg["env_path"])
                motorlar[ad] = SparkMotoru(cfg["base_url"], cfg["api_key"], cfg["model"], ad=ad)
        except MotorHatasi as e:
            notlar.append("%s devre dışı — %s" % (ad, e))
    return motorlar, notlar


def soru_sor(motor, soru, kol, ters=False):
    """Veri setindeki bir soruyu görselleriyle birlikte sorar.

    ters=True şıkları ters sırayla verir; olasılıklar yine şık adıyla döner.
    """
    siklar = list(soru.secenekler.items())
    if ters:
        siklar.reverse()
    return motor.karar(soru.durum, soru.talimat(kol), dict(siklar), gorseller=soru.gorseller)
