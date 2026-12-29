"""Görselli soru: data URI olarak gider, görsel okumayan motor atlar. Ağ gerekmez."""
import base64
import os
import tempfile
import unittest
from unittest import mock

from karsilastir import ClefMotoru, JevMotoru, LayaMotoru, MotorHatasi, SparkMotoru, veriseti
from karsilastir.motor import GorselDesteklenmiyor, soru_sor
from ortak import ham_soru, set_yaz, vllm_yaniti
from web import sunucu

GORSELLI_DEMO = os.path.join(veriseti.KOK, "veri", "demo_gorsel_tr.json")


class Kaydeden:
    def complete(self, body):
        self.body = body
        return vllm_yaniti(("A", 0.9), ("B", 0.1))


class GorselTesti(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.klasor = d.name
        os.mkdir(os.path.join(d.name, "resim"))
        with open(os.path.join(d.name, "resim", "a.png"), "wb") as f:
            f.write(b"PNGDATA")
        self.spark = SparkMotoru("http://ornek.invalid/v1", "sk-sahte", "sahte")
        self.spark.transport = Kaydeden()

    def yukle(self, *gorseller):
        return veriseti.yukle(set_yaz(self.klasor, "s.json", [ham_soru(gorseller=list(gorseller))]))

    def test_gorsel_data_uri_olarak_gider(self):
        soru = self.yukle("resim/a.png").sorular[0]     # yol veri dosyasına göreli
        soru_sor(self.spark, soru, "tr-q")
        icerik = self.spark.transport.body["messages"][1]["content"]
        self.assertEqual([p["type"] for p in icerik], ["image_url", "text"])
        self.assertEqual(icerik[0]["image_url"]["url"],
                         "data:image/png;base64," + base64.b64encode(b"PNGDATA").decode())

    def test_gorselsiz_soru_duz_metin_kalir(self):
        soru_sor(self.spark, self.yukle().sorular[0], "tr-q")
        self.assertIsInstance(self.spark.transport.body["messages"][1]["content"], str)

    def test_gorsel_okumayan_motor_istek_atmadan_atlar(self):
        soru = self.yukle("resim/a.png").sorular[0]
        laya = LayaMotoru.__new__(LayaMotoru)       # paket kurulu olmasa da denensin
        with mock.patch("urllib.request.urlopen") as ag:
            for m in (JevMotoru("sahte"), ClefMotoru("http://ornek.invalid"), laya):
                with self.subTest(m.ad), self.assertRaises(GorselDesteklenmiyor):
                    soru_sor(m, soru, "tr-q")
            ag.assert_not_called()

    def test_web_tum_set_atlananlari_sayar(self):
        clef = ClefMotoru("http://ornek.invalid")
        with mock.patch.multiple(sunucu, VERI=self.yukle("resim/a.png"),
                                 MOTORLAR={"spark": self.spark, "clef": clef}):
            kod, r = sunucu.tum_seti_kos({})
            acilis = sunucu.acilis()
        self.assertEqual((kod, r["atlanan"], r["hatalar"]), (200, {"clef": 1}, []))
        self.assertEqual(list(r["ozet"]), ["spark"])
        # Tarayıcıya tam yol sızmaz.
        self.assertEqual(acilis["sorular"][0]["gorseller"], ["a.png"])

    def test_eksik_dosya_ve_bilinmeyen_tur(self):
        with self.assertRaises(SystemExit):
            self.yukle("resim/yok.png")
        set_yaz(self.klasor, "belge.pdf", [])
        with self.assertRaises(MotorHatasi):
            soru_sor(self.spark, self.yukle("belge.pdf").sorular[0], "tr-q")

    def test_demo_gorsel_seti_yuklenir(self):
        vs = veriseti.yukle([veriseti.DEMO, GORSELLI_DEMO])
        self.assertEqual(sum(bool(s.gorseller) for s in vs), 4)
        for s in vs:
            self.assertIn(s.dogru, s.secenekler)


if __name__ == "__main__":
    unittest.main()
