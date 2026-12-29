# systemone-tr

Mevcut vLLM'den **tipli karar okuması** — Türkçe odaklı, sisteme dokunmadan.

Model cevabı yazmaz; biz yazmadan önce seçeneklerin logit'lerini okuruz. Jev /
SemIf'in "direct typed logits" deseni, DGX Spark'ta zaten servis edilen
Qwen4-35B üzerine. Veri makineden çıkmaz, karar başına ek ücret
yoktur, sunucuda tek bir ayar değişmez.

```python
from systemone import LiteLLMTransport, questions, score

t = LiteLLMTransport("http://SPARK_IP:4000/v1", api_key="sk-...")
d = score(t, "qwen4-35b", "Faturamda iki kez ücret alınmış.", questions.departman())
d.label          # 'faturalama'
d.confidence     # 0.993
d.probabilities  # {'faturalama': 0.9990, 'teknik': 0.0005, ...}
```

## Neden yerel

Sınıflandırıcının karar verebilmesi için **veriyi görmesi gerekir.** "Bu metin
gizli mi?", "Kişisel veri içeriyor mu?", "Bu talep hukuka mı gitmeli?" —
bunların hepsi metne bakmadan cevaplanamaz.

Sınıflandırıcı bir bulut API'siyse, cevap size dönmeden önce veri ağınızdan
çıkmıştır. **"Bu veri gizli mi?" diye sormak için bile veriyi dışarı vermiş
olursunuz.** Cevap "evet, gizli" gelse ne fark eder — iş işten geçmiştir. Yani
kararın en çok önem taşıdığı yerde, tam da orada, bulut sınıflandırıcı kendi
amacını baltalar.

Bunun için açık ağırlıklı bir Jev sürümü beklemeye gerek yok. **Mekanizma
modele özel değil.** Zaten servis ettiğiniz herhangi bir modele `max_tokens=1`
ve `logprobs` göndermek yeterli; sunucuda tek bir ayar değiştirmeden, veriyi
makineden çıkarmadan, karar başına ek ücret ödemeden çalışır. Bu depo bunu
DGX Spark'taki Qwen4-35B üzerinde gösteriyor.

**Ama "yerel" otomatik olarak "aynı derecede iyi" demek değil.** Jev tipli ve
kalibre kararlar için eğitilmiş; genel bir sohbet modeli değil. Kendi
ölçümümüzde (eski modellerle) fark modele göre ciddi biçimde değişti: Qwen3.8'in güveni doğruyu
yanlıştan iyi ayırıyordu, Gemma4'ünki neredeyse hiç ayırmıyordu (aşağıdaki tablo).
Kazandığınız şey gizlilik ve marjinal maliyetin sıfırlanması; ödediğiniz bedel,
kalibrasyonu kendi modelinizde **kendinizin ölçmek zorunda olması.** Bu depodaki
düzeneğin asıl işi de bu ölçümü yapmak.

Ücret konusunda dürüst olalım: karar başına marjinal maliyet yok, ama donanım ve
elektrik gerçek. Tablolarda "bedava" değil **"ölçülmüyor"** yazmasının sebebi bu.

## Kurulum

Bağımlılık yok — yalnız Python 3.10+. Anahtarı `.env`'e koy:

```bash
cp .env.example .env     # sonra SYSTEMONE_API_KEY satırını doldur
python run_demo.py
```

Sunucunun üstünden LiteLLM'i atlayarak (anahtar gerekmez):

```bash
python run_demo.py --docker
```

## Karşılaştırmalı arayüz

Aynı Türkçe benchmark sorusunu açık olan motorlara birden sorar ve dağılımları yan yana
gösterir:

| kol | nedir | nasıl okunur |
|---|---|---|
| `jev` | typesafe.ai System One | tipli cevabı API döndürür |
| `spark` | DGX Spark / Qwen4-35B (NVFP4) | cevap yazılmadan logit okunur |
| `muse` | DGX Spark / Muse Glimmer 1.5 | **devre dışı** — olasılığı güven olarak okunamıyor ([neden](#muse-kolu-neden-kapalı)) |
| `laya` | [Laya](https://github.com/NandhaKishorM/laya) multilingual (mmBERT, 322M) | bu makinede, tek ileri geçişte tipli cevap |
| `clef` | DGX Spark / [clef-flash](https://huggingface.co/Cloudflare/clef-flash) (Qwen 3.5-9B + şema başlığı) | tek ileri geçişte tipli cevap, Jev'le aynı gövde |

Laya bir LLM
değil, açık ağırlıklı (Apache 2.0) bir encoder karar modeli; vLLM'e değil bu
sürece yüklenir. İsteğe bağlı bağımlılıktır (`pip install laya`, torch getirir);
kurulu değilse kol devre dışı kalır, depo yine bağımlılıksız çalışır.

clef-flash Spark'ta **isteğe bağlı** bir konteynerde koşar (yüklüyken ~20 GiB tutar):
kullanmadan önce Spark'ta `~/clef-flash/baslat.sh` (bellek bekçisini de o başlatır; düz
`docker start` bekçisiz açar), bitince `docker stop clef-flash`.
Adresi `CLEF_URL`. Konteyner kapalıyken kol yine görünür, istekler "bağlanılamadı"
hatasıyla döner; sunucuyu yeniden başlatmaya gerek yok. Güven alanı seçilen şıkkın
olasılığıdır (`max p`), Qwen4 ve Laya kollarındaki entropi tabanlı güven değil.
Konteynerin kurulumu, yükleyicisi ve bellek bekçisi [`spark/clef-flash/`](spark/clef-flash/README.md)
klasöründe.

```bash
cp .env.example .env     # SYSTEMONE_API_KEY + TYPESAFE_API_KEY doldur
python web/sunucu.py     # http://127.0.0.1:8100
```

Anahtarı olmayan ya da servis edilmeyen kol devre dışı kalır, sayfa yine açılır.
`--motor spark` ile baştan alt küme de seçilebilir (Jev'e para harcamadan koşmak
için işe yarar).

İki görünüm var: **tek soru** (dağılımlar aynı satırlarda hizalı) ve **tüm set**
(setin tamamı; doğruluk, kalibrasyon, gecikme ve motorların ayrıştığı sorular).
Aynı raporu terminalden almak için `python -m karsilastir.kosu`.

### Soru seti

Depoda **`veri/demo_tr.json`** var: on soruluk, bu depo için sıfırdan yazılmış bir
demo seti. Düzeneğin ayakta olduğunu ve motorların yan yana okunabildiğini
gösterir — **doğruluk ölçmez.**

Kendi setinizi bağlamak için aynı şemada bir JSON yazıp gösterin (Jev'i de
koşturacaksanız [gizli set](#gizli-set) bölümüne bakın):

```bash
SYSTEMONE_VERISETI=/yol/benim_setim.json python web/sunucu.py
```

Birden çok set yol ayırıcısıyla (Windows'ta `;`, diğerlerinde `:`) birleştirilir;
değer `.env`'e de yazılabilir, göreli yollar proje köküne göredir:

```bash
SYSTEMONE_VERISETI=veri/demo_tr.json;veri/benchmark_tr.json
```

Sonraki bir sette aynı soru id'si tekrar ederse o soru `dosya_adı/id` olarak görünür.

Kendi benchmark'ınız başka biçimdeyse `araclar/veriseti_aktar.py` dönüştürme
betiğine örnektir. `veri/` altındaki her şey (demo dosyaları hariç), `*.jsonl` ve
`ciktilar/` bilinçli olarak gitignore'da: telifi belirsiz ya da özel veri, görsel
ve koşu çıktısı kazara commit edilmesin.

#### Gizli set

**Her set varsayılan olarak gizlidir:** Jev (bulut servisi) hiç kurulmaz, ne
terminalden ne web'den istek gider. Diğer kollar çalışır. Sorular buluta
gidebilirse veri dosyasının en üstüne açıkça yazın:

```json
{ "gizli": false, "sorular": [ ... ] }
```

Alan yoksa, yanlış yazıldıysa (`"Gizli"`) ya da değeri `false` değilse (`"false"`
metni dahil) set gizli sayılır. Birleştirilen setlerin **hepsi** `false` demiyorsa
tamamı gizlidir. Depodaki iki demo seti `"gizli": false`.

#### Görselli soru

Soruya `"gorseller": ["klasor/a.png"]` eklenir; yollar **veri dosyasına** göredir.
Görsel bir yere yüklenmez, istek gövdesinde data URI olarak gider (png, jpg, webp,
gif). Yalnız `spark` kolu görsel okur; diğerleri soruyu metniyle cevaplamak yerine
atlar. Web'de görselli sorular "Tüm set" koşusuna girer, tek soru formunda seçilemez.

```bash
SYSTEMONE_VERISETI=veri/demo_gorsel_tr.json python -m karsilastir.kosu --motor spark
```

429 dönerse sebep anahtardaki `tpm_limit` olabilir: LiteLLM base64 görseli metin
gibi sayar, büyük bir fotoğraf dakikalık sınırı tek başına aşabilir. Denenen anahtarda
2,2 MB'lık tek görsel (2400×1600) sorunsuz geçti ve 1,7 sn sürdü.

### Şık sırası ve uzmana gönderme

```bash
python -m karsilastir.kosu --motor spark --ters --jsonl ciktilar/kosu.jsonl
```

`--ters` her soruyu bir de ters şık sırasıyla sorar; kararı değişen soruları, güven
farkını ve iki sıranın **ortalama olasılığıyla** verilen kararın doğruluğunu yazar.
İstek sayısı ve süre iki katına çıkar.

Her koşu bir de **uzmana gönderme** tablosu basar: güven eşiğin (0,70 / 0,80 / 0,90 /
0,95) altındaysa karar insana gider; kaçının gittiği, yanlışların kaçının yakalandığı,
otomatik geçenlerde kaç yanlış kaldığı görünür.

Güvenin yanında **şık harflerinin toplam olasılığı** da raporlanır. Güven yalnız
şıklar arasında hesaplandığı için, model asıl olasılığı harf dışı bir şeye verdiyse
bunu göstermez; toplam 0,50'nin altındaysa çıktı uyarır.

### Ölçülenler — Qwen4 (29.12.2026, kol tr-q)

Qwen4-35B NVFP4, LiteLLM üzerinden LAN'dan, yalnız bu kol koşarken:

| | Qwen4 |
|---|---|
| Demo seti (depoda, doğru şıkların yeri dengeli) | 10/10, medyan ~135 ms |
| Demo + özel 18 soru | 26/28 (%92,9), medyan 136 ms |
| Güven farkı (doğrularda − yanlışlarda) | +0,699 (yalnız 2 yanlış var) |
| Şık harflerinin toplam olasılığı | en düşük 0,999 |
| Görselli demo (4 çizim) | 4/4, medyan 193 ms, güven ≥ 0,99 |
| Tekrarlanabilirlik | demo + duman testi, 15 soru × 5: ilk 20 olasılık altı ondalığa kadar aynı |

Özel set 19 sorudan 18'e indi: bir sorunun şıkkı kaynağında eksik olduğu için
çıkarıldı. Sunucuda MTP (spekülatif üretim) açık; `max_tokens=1` okumasını bozmadı.

Görselli dört soru görselsiz sorulduğunda 1/4'e düşüyor (doğru gelenin güveni 0,03);
yani cevap metinden değil görselden okunuyor.

**Şık sırası** (aynı 28 soru, düz ve ters):

| | düz | ters | iki sıranın ortalaması |
|---|---|---|---|
| Doğru | 26/28 | 27/28 | 28/28 |

Üç sorunun kararı değişti; üçü de hesap sorusu ve ikisinde güven her iki sırada da
0,40'ın altındaydı. Güven ortalama 0,05, en çok 0,30 oynadı. Ortalama almak bu sette
bütün yanlışları düzeltti, ama fark iki sorudan ibaret; kural diye okunmamalı.

**Uzmana gönderme** (düz sıra, 28 karar, 2 yanlış):

| Eşik | Uzmana giden | Yakalanan yanlış | Otomatikte kalan yanlış |
|---|---|---|---|
| 0,70 | 3/28 | 2/2 | 0/25 |
| 0,80 | 4/28 | 2/2 | 0/24 |
| 0,90 | 7/28 | 2/2 | 0/21 |
| 0,95 | 8/28 | 2/2 | 0/20 |

Eşikler aynı sette denendi ve yalnız iki yanlış var; tablo iyimserdir.

#### Muse kolu neden kapalı

`muse-glimmer-1.5` düşünmeyi kapatmaya izin vermiyor (en düşük seviye
`reasoning_effort: low`), dolayısıyla ilk token cevap değil düşünmedir ve
`max_tokens=1` ile okunamaz. Düşünme bittikten sonraki cevap harfinin olasılığı
29.12.2026'da denendi (demo 10 soru × 5, özel 19 soru × 3 = 107 istek):

* Harfin yeri her seferinde bulundu (107/107); demo setinde 50/50 doğru.
* **Olasılık bilgi taşımıyor:** 107 okumanın hepsinde ≥ 0,9999 — 5 yanlış cevapta da.
  Karar düşünme metninde veriliyor, son pozisyon onu yalnız kopyalıyor.
* Bir soruda ilk tekrar A, sonraki ikisi E dedi; ikisi de ~1,0 olasılıkla.
* Karar başına medyan 1,3–1,5 sn, en yavaşı 12,5 sn (Qwen4'te ~0,14 sn).

Bu depo güveni okumak için var; hep 1,0 diyen bir kol karşılaştırmayı yanıltırdı.

### Ölçülenler — eski modellerle (22.09.2026, kol tr-q)

> Bu bölümdeki Qwen3.8 ve Gemma4 artık Spark'ta servis edilmiyor; `gemma` kolu
> kaldırıldı. Sayılar kayıt olarak duruyor, bugünkü kolları anlatmaz.

Aşağıdaki sayılar **paylaşılmayan özel bir 19 soruluk Türkçe sette** ölçüldü; o
set telif durumu netleşmediği için depoya girmiyor. Yani bu tablo bu repodan
birebir tekrarlanamaz — deponun demo seti on sorudur ve başka sorulardan oluşur.
Sayılar yöntemin ne ürettiğini gösterir, bir kıyas ilanı değildir.

Jev `jev-1.13.0`, Qwen3.8-27B-FP8, Gemma4-26B:

| | Jev | Qwen | Gemma |
|---|---|---|---|
| Doğruluk | 16/19 (%84,2) | **17/19 (%89,5)** | 16/19 (%84,2) |
| Gecikme (medyan) | 720 ms | 313 ms | **203 ms** |
| Ücret | ~$0,0004 (token'dan) | ölçülmüyor | ölçülmüyor |
| Güven farkı (doğrularda − yanlışlarda) | +0,410 | **+0,701** | +0,270 |
| Güveni ≥ 0,90 olan yargı | 9/19 (%47) | 10/19 (%53) | 17/19 (%89) |

Üç motor da aynı yerde zorlanıyor: Finans ve `mantik_otobus`. Ayrıştıkları tek
soru `finans_gelismis` — orada yalnız Qwen doğru bildi.

Sayılar tek koşumdan. Art arda koşumlarda **doğruluk değişmedi** (16/17/16), ama
gecikme ve güven farkı oynadı (Jev +0,410 / +0,475; Gemma +0,270 / +0,313; Gemma
gecikme 203 / 143 ms). Tablodaki kesin haneleri değil, büyüklük sırasını okuyun.

**En önemli satır sonuncusu.** Gemma doğrulukta Jev ile başa baş ve en hızlısı,
ama güveni tepede yığılıyor: 19 yargının 17'si `≥ 0,90` kovasında. Yani "emin
olduğunda çalıştır, olmadığında insana sor" tasarımı Gemma ile neredeyse hiçbir
şeyi elemez — eşik koysanız da her şey geçer. Qwen'de aynı kova 10/19, ve doğru/
yanlış güven farkı iki buçuk katı. **Gemma'yı seçmek hızı alıp triyajı bırakmaktır.**

Üç uyarı:

* **Güven sayıları aynı şeyi ölçmez.** Jev'inki kendi tanımı, Spark kollarınınki
  `1 − H(p)/log k`. Aynı eksende çizilirler ama "Jev'in güveni daha yüksek" gibi
  bir cümle kurulamaz. Karşılaştırılabilir olan, her motorun KENDİ içinde doğruyu
  yanlıştan ayırma gücü.
* **Gemma'da pencere darlığı gerçek bir sınır.** Dağılımı o kadar tepeli ki rakip
  şıklar sık sık `top-20` penceresine hiç girmiyor (bu sette 19 yargının 1'inde
  hiçbiri girmedi). O satırlarda güven ölçüm değil, pencerenin ürünüdür; arayüz
  ve CLI bunu ayrıca işaretler. Sunucudaki `--max-logprobs` varsayılanı 20 olduğu
  için pencere büyütülemiyor.
* **19 soru bir ölçüm değildir.** Held-out bölünmüş değil, 12 soru açık uçludan
  çoktan seçmeliye dönüştürülmüş, ve iki kategori tek soruyla temsil ediliyor.

### Ölçülenler — Laya (28.09.2026, aynı 19 soru, ayrı koşum)

Laya 0.3.5, `convaiinnovations/laya/multilingual`, Windows'ta CPU'da:

| | Laya |
|---|---|
| Doğruluk | 3/19 (%15,8) |
| Gecikme (medyan) | 823 ms (CPU — Spark sayılarıyla aynı zeminde değil) |
| Güven farkı | +0,334 |
| Güveni ≥ 0,90 olan yargı | 2/19, ikisi de yanlış |

Bu set bilgi, mantık ve hesap soruyor (Keloğlan, il sayısı, faiz); şıkların
çoğu dört-beş olduğu için 3/19 rastgele tahmin düzeyinde. Bu Laya'nın kusuru
değil, kapsamı: tek ileri geçişli bir encoder bilgiyi üretmez, metinde olanı
sınıflandırır. Laya'nın kendi README'si de taban checkpoint'ler için "sıfır
atışlı karar motoru değil, ince ayar için hızlı bir taban" diyor. Demo setinde
destek triyajı soruları 4/4 geldi, Türkçe dil soruları 0/2. Yani Laya'yı bu
depoda okumanın doğru yolu triyaj tipli sorular; bilgi soruları değil.

## Yöntem

### Logit nedir, biz ne okuyoruz

Bir dil modeli her pozisyonda **kelime dağarcığındaki her token için bir sayı**
üretir. Bu ham sayılara *logit* denir; Qwen3 için pozisyon başına yüz binden
fazla logit demek. `softmax` bunları olasılığa çevirir:

```
p(token i) = exp(z_i) / Σ_j exp(z_j)
```

Normal üretimde bu dağılımdan bir token seçilir (örnekleme ya da en yükseği) ve
**geri kalan atılır.** Oysa asıl bilgi atılan kısımda: modelin o pozisyonda
neyi ne kadar olası gördüğü, yani kendi belirsizliği.

Tipli karar okuması bu bilgiyi kurtarır. Üç adım:

1. **Cevabı tek token'a indir.** Seçenekler `A/B/C...` harflerine eşlenir, modele
   "yalnızca tek bir harf yaz" denir. Böylece kararın tamamı tek bir pozisyona sığar.
2. **Tek pozisyon çalıştır.** `max_tokens=1`. Tek forward pass, sıfır üretilmiş
   cevap token'ı. Model cevabı yazmaz — biz yazmadan önce okuruz.
3. **O pozisyonun dağılımını oku ve daralt.** `logprobs` ile dönen listeden
   seçenek harfleri süzülür ve yalnız o küme üzerinde yeniden normalize edilir:

```
p(seçenek i) = exp(z_i) / Σ_{j ∈ seçenekler} exp(z_j)
```

Bu daraltma "cevap bu seçeneklerden biridir" koşuluna geçmek demektir; modelin
noktalama, boşluk ya da başka kelimelere ayırdığı olasılık kütlesi atılır.

**Neden bu sayı, modele "ne kadar eminsin" diye sormaktan iyi.** İkincisi
modelin belirsizlik hakkında *ürettiği metindir* — eğitim verisinde "%90
eminim" ifadesinin nasıl geçtiğini yansıtır, modelin gerçek iç durumunu değil.
Logit dağılımı ise doğrudan iç durumun kendisi. Ayrıca `temperature=0`'da
deterministiktir: aynı soruyu üç kez sorduk, altı ondalığa kadar aynı çıktı.
(Jev'inki değil — aynı soruda 0.76 ile 0.82 arasında oynadı.)

**Kurtarılan şey bir ihtimal, kesinlik değil.** Dağılımın tepeli olması modelin
haklı olduğunu göstermez, yalnız kararsız olmadığını gösterir. Bu ikisinin
birbirini ne kadar tuttuğu ölçülmesi gereken ayrı bir şeydir — kalibrasyon
tablosunun varlık sebebi bu. Demo setindeki `mantik_kalem` sorusu bunu
eski modellerle göstermişti: Gemma4 `1.00` güvenle yanlış cevap veriyordu.

### Sunucuda hiçbir ayar değişmiyor

vLLM'de `--logprobs-mode` varsayılanı `raw_logprobs`: değerler "temperature=1.0
gibi" döner, istekteki temperature'dan etkilenmez. Dolayısıyla dağılım bozulmaz
ve `temperature=0` göndermek okumayı değiştirmez.

`--max-logprobs` varsayılanı ise 20 — ve buradaki incelik önemli: dönen liste
**tüm kelime dağarcığının** top-20'sidir, sizin seçenek kümenizin değil. Prompt
genelde harfleri tepeye taşır, ama model çok tepeliyse rakip harfler pencereye
hiç girmeyebilir. Eski modellerden Gemma4'te tam olarak bu oluyordu. O durumda dağılım ölçülmüş
değil, pencere tarafından kırpılmıştır; kod bunu `missing` / `pencerede` ile
raporlar ve arayüz açıkça işaretler. Pencere büyütülemiyor: 20'den fazlası 400
döndürür.

Düşünme modu açıkken ilk token cevap olmaz; bu yüzden her istekte
`chat_template_kwargs={"enable_thinking": false}` gönderiliyor. Düşünmesi
kapatılamayan modeller bu yolla okunamaz ([Muse](#muse-kolu-neden-kapalı)).

Yalnız **tek harften oluşan** tokenlar şık sayılır (`A`, ` A`, `A)`, `**A`).
`Cevap` C'ye, `Bu` B'ye yazılmaz.

Güven skoru `1 - H(p)/log k` — Laya'nın `confidence_from_probs` fonksiyonuyla birebir
aynı formül, böylece iki yaklaşımın sayıları karşılaştırılabilir kalır.

`k` **her zaman seçenek sayısıdır**, top-20'de kaç harf bulunduğu değil. Pencereye
giremeyen seçeneğe pencerenin kesim değeri atanır (bir üst sınır: top-20'ye
giremediyse olasılığı en fazla 20'incininki kadardır) ve `Decision.missing`
alanında raporlanır. Bulunanlar üzerinden normalize etmek güveni sahte biçimde
yükseltirdi — iki seçenek kaybolduğunda entropi `log 2` ile bölünür, tek seçenek
kalırsa güven `1.0`'a fırlardı.

## Ölçülenler — `departman` duman testi, eski modelle (22.09.2026)

Qwen4 ile 29.12.2026'da: 5/5, ~135 ms/karar, güvenler 0,974 – 1,000. Eski ölçüm:

Qwen3.8-27B-FP8, LiteLLM üzerinden LAN'dan, 4 seçenekli `departman` sorusu.
Bu yalnız yöntemin ayakta olduğunu gösterir; asıl benchmark sayıları yukarıdaki
"Karşılaştırmalı arayüz" bölümünde:

| | |
|---|---|
| Duman testi | 5/5 |
| Gecikme | ~210 ms/karar (ağ + LiteLLM sıçraması dahil) |
| Güvenler | 0.980 – 0.993 |
| Diakritiksiz Türkçe | doğru bildi, güven anlamlı şekilde düştü (0.898) |

Referans: Laya'nın kendi tablosunda Jev 710 ms/vaka.

## Ölçülmeyenler

Bunlar bilinmiyor, tahmin edilmemeli:

* **Harf yanlılığının büyüklüğü.** Şık sırası kararı değiştirebiliyor (28 soruda 3,
  yukarıda), ama yalnız düz ve ters sıra denendi; diğer dizilişler ve hangi harfin
  kayrıldığı ölçülmedi. Eski modellerin tabloları tek sırayla alındı.
* **Gerçek doğruluk.** 19 soru bir ölçüm değildir: held-out bölünmüş değil, 12'si
  açık uçludan çoktan seçmeliye dönüştürülmüş, ve iki kategori tek soruyla temsil
  ediliyor. Bu set depoda yok (yukarıya bak).
* **ECE.** Kalibrasyon şu an kaba kovalarla bakılıyor (`≥0.90 / 0.70–0.90 / <0.70`).
  Tek sayıya indirmek (ECE) daha büyük bir set ister.
* **`score` / `noul` primitifleri.** Aynı okumanın üstüne kurulur ama ayrı doğrulama
  ister; ölçülmeden eklenmeyecek. Bu yüzden kaynak veri setindeki 2 noul seti
  aktarılmadı — karşılaştırılacak ikinci taraf yok.

Kalibrasyon tamamen bilinmeyen değil. Eski 19 soruluk koşumda Qwen3.8'in
`güven ≥ 0.90` kovasında hata çıkmamış, hataları `< 0.70`'te toplanmıştı. **Gemma4 için
bu doğru değildi:** 19 yargının 17'si o kovadaydı, dışarıda yalnız 2 yargı kaldığı için
3 yanlışından en az biri yüksek güvenle verilmişti. Qwen4'ün 28 soruluk koşumunda
`≥ 0.90` kovası 21/21. Hepsi küçük setlerin kanıtı.

## Sıradaki iş

**Seti büyüt.** Belirsiz ve sınırda vakalar, held-out bölünmüş. Sonra gerçek doğruluk,
ECE ve güvenilir bir uzman eşiği çıkar. Üretimi Spark'taki Qwen yapabilir; veri
makineden çıkmaz.

## Yapı

```
systemone/        tipli karar okuması (transport / scorer / questions / config)
karsilastir/      motorlar tek arayüzde: motor.py, rapor.py, veriseti.py, kosu.py
web/              sunucu.py + arayuz.html — yan yana karşılaştırma
veri/             demo_tr.json (on soru), demo_gorsel_tr.json (dört görselli soru) — özgün, MIT
araclar/          veriseti_aktar.py — kendi setini bu şemaya çeviren örnek betik
testler/          ağsız testler: python -m unittest discover -s testler
run_demo.py       departman duman testi
```

## Bağlam

* [TheoLeeCJ/SemIf](https://github.com/TheoLeeCJ/SemIf) — yöntemin kaynağı (MIT)
* [TypeSafe belgeleri](https://docs.typesafe.ai) — Jev'in istek/cevap sözleşmesi.
  `karsilastir/motor.py`'deki Jev gövdesi bu sözleşmeye göre yazıldı; tek fark
  resmî SDK yerine stdlib `urllib` kullanılması (bağımlılık eklememek için).
* [vLLM engine args](https://docs.vllm.ai/en/stable/configuration/engine_args/) — `logprobs-mode`, `max-logprobs`
* Laya — alternatif yaklaşım: eğitilmiş 322M encoder (bu depoda değil, özel).
  Türkçede 20 seçenekli MASSIVE'de 0.370 / ECE 0.417. Bu proje onun yerine
  geçmiyor; karşılaştırma için anılıyor.

## Lisans

MIT — `LICENSE`. `veri/` altındaki demo soruları ve görselleri dahil deponun tamamı aynı lisans altındadır.
