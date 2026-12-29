"""Şık sırası testi: ters sorma, ortalama karar, demo setinin dengesi. Ağ gerekmez."""
import collections
import contextlib
import io
import sys
import unittest
from unittest import mock

from karsilastir import kosu, rapor, veriseti
from karsilastir.motor import MotorHatasi, soru_sor
from ortak import karar, soru


class IlkSikki:
    """İçeriğe bakmadan hep ilk şıkkı seçen motor: saf konum yanlılığı."""

    def __init__(self, ters_bozuk=False):
        self.sorulan, self.ters_bozuk = [], ters_bozuk

    def karar(self, durum, talimat, secenekler, gorseller=()):
        self.sorulan.append(list(secenekler))
        if self.ters_bozuk and len(self.sorulan) % 2 == 0:
            raise MotorHatasi("bozuk")
        ilk = next(iter(secenekler))
        return karar({s: 0.7 if s == ilk else 0.3 / (len(secenekler) - 1) for s in secenekler})


class SiraTesti(unittest.TestCase):
    def test_ters_siklari_tersten_sorar(self):
        m = IlkSikki()
        s = soru(siklar=("8", "4", "12"), dogru="8")
        self.assertEqual(soru_sor(m, s, "tr-q").etiket, "8")
        self.assertEqual(soru_sor(m, s, "tr-q", ters=True).etiket, "12")
        self.assertEqual(m.sorulan, [["8", "4", "12"], ["12", "4", "8"]])

    def test_ortalama_ve_degisen_kararlar(self):
        s = soru()
        duz, ters = karar({"x": 0.9, "y": 0.1}), karar({"y": 0.6, "x": 0.4})
        ort = rapor.ortala(s, duz, ters, "tr-q")
        self.assertEqual(ort.karar.etiket, "x")
        self.assertAlmostEqual(ort.karar.olasiliklar["x"], 0.65)
        k = rapor.sira_karsilastirma(
            [(rapor.Sonuc(s, duz, "tr-q"), rapor.Sonuc(s, ters, "tr-q"), ort)])
        self.assertEqual((k["n"], k["degisen"]), (1, 1))
        self.assertEqual(k["dogru"], {"duz": 1, "ters": 0, "ortalama": 1})
        self.assertAlmostEqual(k["satirlar"][0]["fark"], -0.3)

    def kos(self, motor, *arg):
        cikti = io.StringIO()
        with mock.patch.object(kosu, "motorlari_kur", return_value=({"spark": motor}, [])), \
                mock.patch.object(veriseti, "yukle", return_value=veriseti.yukle(veriseti.DEMO)), \
                mock.patch.object(sys, "argv", ["kosu", *arg]), \
                contextlib.redirect_stdout(cikti):
            kod = kosu.main()
        return kod, cikti.getvalue()

    def test_kosu_ters_secenegi(self):
        m = IlkSikki()
        kod, cikti = self.kos(m, "--ters")
        self.assertEqual(kod, 0)
        self.assertEqual(len(m.sorulan), 20)
        self.assertIn("10 soru iki sırayla soruldu, 10 kararı değişti", cikti)
        m = IlkSikki()
        self.assertNotIn("iki sırayla", self.kos(m)[1])
        self.assertEqual(len(m.sorulan), 10)

    def test_ters_sira_bozulursa_kosu_surer(self):
        kod, cikti = self.kos(IlkSikki(ters_bozuk=True), "--ters")
        self.assertEqual(kod, 0)
        self.assertIn("10 istek başarısız oldu", cikti)

    def test_demo_seti_dengeli(self):
        yer = collections.Counter(
            list(s.secenekler).index(s.dogru) for s in veriseti.yukle(veriseti.DEMO))
        self.assertEqual(sorted(yer.values()), [2, 2, 3, 3])


if __name__ == "__main__":
    unittest.main()
