"""Şık sırası arayüz ile sunucu arasında korunur. Ağ gerekmez.

Tarayıcı, anahtarı sayı olan nesneleri küçükten büyüğe dizer ({"8":…, "4":…} ->
4, 8). Sıra A/B/C harflerini belirlediği için şıklar JSON'da nesne olarak değil,
[ad, açıklama] çiftlerinin listesi olarak gider.
"""
import json
import unittest
from unittest import mock

from karsilastir import veriseti
from karsilastir.motor import Karar
from web import sunucu

SIRA = ["8", "4", "16", "12"]       # sayısal sırada DEĞİL


class SahteMotor:
    ad = "sahte"

    def karar(self, durum, talimat, secenekler, gorseller=()):
        self.gorulen = list(secenekler)
        return Karar("sahte", self.gorulen[0], dict.fromkeys(secenekler, 0.25), 0.0, 1.0)


class SikSirasiTesti(unittest.TestCase):
    def setUp(self):
        self.motor = SahteMotor()
        veri = veriseti.yukle(veriseti.DEMO)
        for ad, deger in (("MOTORLAR", {"sahte": self.motor}), ("VERI", veri)):
            yama = mock.patch.object(sunucu, ad, deger)
            yama.start()
            self.addCleanup(yama.stop)

    def test_acilistan_motora_sira_korunur(self):
        acilis = json.loads(json.dumps(sunucu.acilis()))
        soru = next(s for s in acilis["sorular"] if s["id"] == "mantik_kalem")
        self.assertIsInstance(soru["secenekler"], list)
        self.assertEqual([ad for ad, _ in soru["secenekler"]], SIRA)

        kod, cevap = sunucu.sor({"durum": soru["durum"], "talimat": soru["talimat_tr"],
                                 "secenekler": soru["secenekler"]})
        self.assertEqual(kod, 200)
        self.assertEqual(self.motor.gorulen, SIRA)
        self.assertIsInstance(cevap["secenekler"], list)
        self.assertEqual([ad for ad, _ in cevap["secenekler"]], SIRA)

    def test_nesne_olarak_gelen_siklar_reddedilir(self):
        kod, cevap = sunucu.sor({"talimat": "?", "secenekler": {"8": "", "4": ""}})
        self.assertEqual(kod, 400)
        self.assertIn("liste", cevap["hata"])

    def test_bozuk_sik_listesi_400_doner(self):
        for ham in ([["a"]], [["a", "", ""], ["b", ""]], ["ab", "cd"], [["a", 1], ["b", ""]],
                    [[1, ""], [2, ""]], [None, None], "ab"):
            with self.subTest(ham=ham):
                kod, cevap = sunucu.sor({"talimat": "?", "secenekler": ham})
                self.assertEqual(kod, 400)
                self.assertIn("hata", cevap)


if __name__ == "__main__":
    unittest.main()
