"""Uzmana gönderme tablosu ve şık harflerinin toplam olasılığı. Ağ gerekmez."""
import unittest

from karsilastir import SparkMotoru, rapor
from ortak import karar, soru, vllm_yaniti


def sonuc(guven, dogru):
    return rapor.Sonuc(soru(dogru="x" if dogru else "y"),
                       karar({"x": 0.9, "y": 0.1}, guven=guven), "tr-q")


class UzmanTesti(unittest.TestCase):
    def test_esik_tablosu(self):
        ss = [sonuc(0.99, True), sonuc(0.90, True), sonuc(0.85, True),
              sonuc(0.97, False), sonuc(0.75, False), sonuc(0.30, False)]
        tablo = {s["esik"]: s["hucreler"]["m"] for s in rapor.uzman_tablosu({"m": ss})}
        sade = {e: (h["uzmana"], h["yakalanan"], h["kalan"]) for e, h in tablo.items()}
        # Eşiğe eşit güven (0.90) otomatik geçer.
        self.assertEqual(sade, {0.70: (1, 1, 2), 0.80: (2, 2, 1),
                                0.90: (3, 2, 1), 0.95: (4, 2, 1)})

    def test_harf_kutlesi_ve_uyari(self):
        motor = SparkMotoru("http://ornek.invalid/v1", "sk-sahte", "sahte")
        for top, kutle, uyari in (
                ([("A", 0.80), (" A", 0.10), ("B", 0.05), ("Bu", 0.05)], 0.95, False),
                ([("Cevap", 0.70), ("A", 0.20), ("B", 0.05)], 0.25, True)):
            with self.subTest(kutle=kutle):
                motor.transport = type("T", (), {"complete": lambda _, b, t=top: vllm_yaniti(*t)})()
                k = motor.karar("d", "s?", {"x": "", "y": ""})
                self.assertAlmostEqual(k.harf_kutlesi, kutle)
                self.assertEqual(any("toplam olasılığı" in n for n in k.notlar), uyari)
                o = rapor.ozet([rapor.Sonuc(soru(), k, "tr-q")])
                self.assertEqual(o["harf_kutlesi_dusuk"], ["s1"] if uyari else [])


if __name__ == "__main__":
    unittest.main()
