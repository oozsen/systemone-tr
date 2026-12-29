"""Türkçe benchmark'ı motorlarda koşturup terminale raporlar.

    python -m karsilastir.kosu                  # açık olan tüm kollar, kol tr-q
    python -m karsilastir.kosu --kol en-q       # talimatlar İngilizce
    python -m karsilastir.kosu --motor spark    # yalnız Qwen4
    python -m karsilastir.kosu --ters           # her soruyu ters şık sırasıyla da sor
    python -m karsilastir.kosu --jsonl ciktilar/kosu.jsonl

Web arayüzüyle (`web/sunucu.py`) aynı `rapor` fonksiyonlarını çağırır; iki yerde
görünen sayı aynı koddan gelir. Fark yalnız sunumda.

Bu bir ÜRETİM DOĞRULUK ÖLÇÜMÜ DEĞİLDİR: 19 soru, held-out bölünmüş değil, ve
soruların çoğu açık uçludan çoktan seçmeliye dönüştürülmüş.
"""
import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

from systemone import load_config

from . import rapor, veriseti
from .motor import MOTOR_ADLARI, GorselDesteklenmiyor, MotorHatasi, motorlari_kur, soru_sor

ETIKET = {"jev": "Jev (typesafe.ai)", "spark": "Spark / Qwen4", "muse": "Spark / Muse",
          "laya": "Laya (yerel)", "clef": "Spark / clef-flash"}
# Tablo başlıkları için kısa adlar.
KISA = {"jev": "Jev", "spark": "Qwen4", "muse": "Muse", "laya": "Laya", "clef": "Clef"}


def _sor(motor, soru, kol, ters):
    """(düz karar, ters karar ya da None, ters sıranın hatası ya da None).

    İki sıra art arda sorulur; aynı motora aynı anda iki istek gitmez.
    """
    duz = soru_sor(motor, soru, kol)
    if not ters:
        return duz, None, None
    try:
        return duz, soru_sor(motor, soru, kol, ters=True), None
    except MotorHatasi as e:
        return duz, None, e


def _hucre(h):
    if not h or not h["n"]:
        return "%14s" % "—"
    return "%7s %5.1f%%" % ("%d/%d" % (h["dogru"], h["n"]), h["oran"] * 100)


def _tablo(baslik, birinci_sutun, satirlar, motorlar, anahtar):
    print("\n%s" % baslik)
    print("  %-22s" % "" + "".join("%14s" % KISA.get(m, m) for m in motorlar))
    print("  " + "-" * (22 + 14 * len(motorlar)))
    for s in satirlar:
        print("  %-22s" % s[birinci_sutun][:22]
              + "".join(_hucre(s[anahtar].get(m)) for m in motorlar))


def _uzman_tablosu(baslik, satirlar, motorlar):
    print("\n%s" % baslik)
    for m in motorlar:
        h0 = satirlar[0]["hucreler"][m]
        print("  %s — %d karar, %d yanlış" % (ETIKET.get(m, m), h0["n"], h0["yanlis"]))
        print("    %-8s%14s%20s%26s" % ("eşik", "uzmana giden", "yakalanan yanlış",
                                        "otomatikte kalan yanlış"))
        for s in satirlar:
            h = s["hucreler"][m]
            print("    %-8.2f%14s%20s%26s" % (
                s["esik"], "%d/%d" % (h["uzmana"], h["n"]),
                "%d/%d" % (h["yakalanan"], h["yanlis"]),
                "%d/%d" % (h["kalan"], h["n"] - h["uzmana"])))


def _sira_raporu(ad, ciftler):
    k = rapor.sira_karsilastirma(ciftler)
    print("\n  %s — %d soru iki sırayla soruldu, %d kararı değişti"
          % (ETIKET.get(ad, ad), k["n"], k["degisen"]))
    print("    doğru: düz %d, ters %d, iki sıranın ortalaması %d   |  ortalama |güven farkı| %.3f"
          % (k["dogru"]["duz"], k["dogru"]["ters"], k["dogru"]["ortalama"],
             k["ortalama_mutlak_fark"]))
    # Kararı değişenlerin hepsi; değişmeyenlerden yalnız güveni belirgin oynayanlar.
    goster = [s for s in k["satirlar"] if s["degisti"] or abs(s["fark"]) >= 0.05]
    if goster:
        print("    %-24s %-28s %-28s %-7s %s" % ("soru", "düz", "ters", "fark", "ortalama"))
    for s in goster:
        def h(sira):
            return "%s %s %.2f" % ("ok " if s[sira] == s["beklenen"] else "YNL",
                                   s[sira][:18], s[sira + "_guven"])
        print("  %s %-24s %-28s %-28s %+.3f  %s" % (
            "*" if s["degisti"] else " ", s["soru_id"][:24], h("duz"), h("ters"),
            s["fark"], h("ortalama")))
    print("    * kararı değişti; diğer satırlarda yalnız güven 0,05'ten fazla oynadı")


def main():
    ap = argparse.ArgumentParser(description="Jev / Spark karşılaştırmalı koşum")
    ap.add_argument("--kol", default="tr-q", choices=["tr-q", "en-q"])
    ap.add_argument("--motor", action="append", choices=MOTOR_ADLARI)
    ap.add_argument("--ters", action="store_true",
                    help="her soruyu ters şık sırasıyla da sor (istek sayısı iki katına çıkar)")
    ap.add_argument("--jsonl", help="her yargıyı bu dosyaya da yaz")
    args = ap.parse_args()

    for akis in (sys.stdout, sys.stderr):
        if akis.encoding and akis.encoding.lower() != "utf-8":
            try:
                akis.reconfigure(encoding="utf-8")
            except Exception:
                pass

    vs = veriseti.yukle()
    motorlar, notlar = motorlari_kur(load_config(), args.motor or MOTOR_ADLARI, vs.gizli)
    for n in notlar:
        print("  ! %s" % n)
    if not motorlar:
        print("\nHiçbir motor kurulamadı.")
        return 2

    print("kol=%s  %d soru  motorlar=%s%s" % (
        args.kol, len(vs), list(motorlar), "  [GİZLİ SET]" if vs.gizli else ""))
    print("\n  %-22s %-26s %-26s" % ("soru", "beklenen", "bulunan"))
    print("  " + "-" * 100)

    motor_sonuclari = {m: [] for m in motorlar}
    ciftler = {m: [] for m in motorlar}     # [(düz, ters, ortalama)], yalnız --ters
    hata_sayisi = 0
    atlanan = {}

    with ThreadPoolExecutor(max_workers=len(motorlar)) as havuz:
        for soru in vs:
            isler = {m: havuz.submit(_sor, mo, soru, args.kol, args.ters)
                     for m, mo in motorlar.items()}
            parcalar = []
            for m, f in isler.items():
                try:
                    duz, ters, ters_hatasi = f.result()
                except GorselDesteklenmiyor:
                    atlanan[m] = atlanan.get(m, 0) + 1
                    parcalar.append("%s: atlandı (görsel)" % m)
                    continue
                except MotorHatasi as e:
                    hata_sayisi += 1
                    parcalar.append("%s: HATA %s" % (m, str(e)[:60]))
                    continue
                s = rapor.Sonuc(soru, duz, args.kol)
                motor_sonuclari[m].append(s)
                if ters is not None:
                    ciftler[m].append((s, rapor.Sonuc(soru, ters, args.kol),
                                       rapor.ortala(soru, duz, ters, args.kol)))
                elif ters_hatasi is not None:
                    hata_sayisi += 1
                    parcalar.append("%s ters: HATA %s" % (m, str(ters_hatasi)[:60]))
                parcalar.append("%s %s %.2f" % (
                    "ok " if s.dogru else "YNL", s.karar.etiket[:20], s.karar.guven))
            print("  %-22s %-26s %s" % (soru.id[:22], soru.dogru[:26], " | ".join(parcalar)))

    motor_sonuclari = {m: ss for m, ss in motor_sonuclari.items() if ss}
    if not motor_sonuclari:
        print("\nHiçbir soru cevaplanamadı.")
        return 1

    r = rapor.tam_rapor(motor_sonuclari)
    ms = list(motor_sonuclari)

    print("\n" + "=" * 74)
    print("Özet")
    print("=" * 74)
    for m in ms:
        o = r["ozet"][m]
        ucret = "ölçülmüyor" if o["maliyet"] is None else "%s$%.6f" % (
            "~" if o["maliyet_tahmini"] else "", o["maliyet"])
        print("  %-18s %d/%d (%.1f%%)  gecikme medyan %.0f ms, en yavaş %.0f ms  ücret %s"
              % (ETIKET.get(m, m), o["dogru"], o["n"], o["oran"] * 100,
                 o["gecikme_medyan"], o["gecikme_max"], ucret))
        if o["harf_kutlesi_min"] is not None:
            print("  %-18s şık harflerinin toplam olasılığı: medyan %.4f, en düşük %.4f"
                  % ("", o["harf_kutlesi_medyan"], o["harf_kutlesi_min"]))
        if o["harf_kutlesi_dusuk"]:
            print("  %-18s ! toplam 0,50'nin altında, güven okunamaz: %s"
                  % ("", ", ".join(o["harf_kutlesi_dusuk"])))
    for m, adet in atlanan.items():
        print("  %-18s %d görselli soru atlandı (motor görsel okumuyor)" % (ETIKET.get(m, m), adet))

    _tablo("Kategori bazında doğruluk", "kategori", r["kategori"], ms, "hucreler")
    _tablo("Soru kaynağına göre", "etiket", r["donusum"], ms, "hucreler")
    print("\n  Dönüştürülmüş sorularda ölçülen şey 'üretebiliyor mu' değil,")
    print("  'doğrusunu ayırt edebiliyor mu'. İki satırı ayrı oku.")

    _tablo("Kalibrasyon — güven kovasına göre doğruluk",
           "kova", r["kalibrasyon"]["kovalar"], ms, "hucreler")
    print()
    for m in ms:
        a = r["kalibrasyon"]["ayrisma"][m]
        if a["fark"] is None:
            print("  %-18s ortalama güven farkı ölçülemedi (%s)"
                  % (ETIKET.get(m, m), "hiç yanlış yok" if not a["yanlis_sayisi"] else "veri yok"))
        else:
            print("  %-18s ortalama güven — doğrularda %.2f, yanlışlarda %.2f  (fark %+.3f)"
                  % (ETIKET.get(m, m), a["dogruda"], a["yanlista"], a["fark"]))
        if a["guven_olculmeyen"]:
            print("  %-18s ! %d/%d yargıda rakip şıklar top-20 penceresine hiç girmedi."
                  % ("", a["guven_olculmeyen"], r["ozet"][m]["n"]))
            print("  %-18s   O satırlarda güven ÖLÇÜLMÜŞ DEĞİL; yukarıdaki kovalar"
                  % "")
            print("  %-18s   bu motor için okunamaz. Sıralama/doğruluk geçerli." % "")
    print("\n  Fark ne kadar büyükse güven eşiği o kadar işe yarar. Sıfıra yakınsa")
    print("  eşikleme çalışmaz ve her kararın insana sorulması gerekir.")
    print("  Motorların güven sayıları AYNI ŞEY DEĞİLDİR; her biri yalnız kendi")
    print("  içinde okunur (bkz. karsilastir/motor.py).")

    _uzman_tablosu("Uzmana gönderme — güven eşiğin altındaysa insana", r["uzman"], ms)
    ciftler = {m: c for m, c in ciftler.items() if c}
    if ciftler:
        _uzman_tablosu("Uzmana gönderme — iki sıranın ortalamasıyla",
                       rapor.uzman_tablosu({m: [o for _, _, o in c] for m, c in ciftler.items()}),
                       list(ciftler))
    print("\n  Eşikler bu setin kendisinde denendi; tablo iyimserdir, garanti değildir.")

    if ciftler:
        print("\n" + "=" * 74)
        print("Şık sırası — düz ve ters")
        print("=" * 74)
        for m, c in ciftler.items():
            _sira_raporu(m, c)

    if r["anlasmazlik"]:
        print("\n" + "=" * 74)
        print("Motorların ayrıştığı sorular (%d)" % len(r["anlasmazlik"]))
        print("=" * 74)
        for a in r["anlasmazlik"]:
            print("\n  %s  [%s]  anahtar: %s" % (a["soru_id"], a["kategori"], a["beklenen"]))
            for m in ms:
                h = a["hucreler"][m]
                print("    %-18s %s %-28s guven %.2f"
                      % (ETIKET.get(m, m), "ok " if h["dogru"] else "YNL",
                         h["etiket"][:28], h["guven"]))

    if args.jsonl:
        os.makedirs(os.path.dirname(os.path.abspath(args.jsonl)), exist_ok=True)
        with open(args.jsonl, "w", encoding="utf-8") as f:
            for sira, gruplar in (("duz", motor_sonuclari),
                                  ("ters", {m: [t for _, t, _ in c] for m, c in ciftler.items()})):
                for ss in gruplar.values():
                    for s in ss:
                        f.write(json.dumps(dict(s.as_dict(), sira=sira), ensure_ascii=False) + "\n")
        print("\n  yargılar yazıldı: %s" % args.jsonl)

    if hata_sayisi:
        print("\n  %d istek başarısız oldu; yukarıdaki sayılar eksik veriye dayanıyor." % hata_sayisi)

    print("\n  %d soru bir doğruluk ölçümü değildir: held-out bölünmüş değil ve" % len(vs))
    print("  kapsam dışı bırakılanlar var (%s)." % (", ".join(vs.kapsam_disi) or "—"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
