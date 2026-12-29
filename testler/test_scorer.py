"""_letter_of: yalnız tek harften oluşan token bir şık harfidir. Ağ gerekmez."""
import math
import unittest

from systemone.scorer import ScoringError, _letter_of, read_distribution


def yanit(*top):
    """[(token, olasılık), ...] -> tek pozisyonlu sahte vLLM yanıtı."""
    girdiler = [{"token": t, "logprob": math.log(p)} for t, p in top]
    return {"choices": [{"logprobs": {"content": [
        {"token": top[0][0], "top_logprobs": girdiler}]}}]}


class HarfTesti(unittest.TestCase):
    def test_tek_harfli_tokenlar_gecerli(self):
        for token in ("A", " A", "A)", "**A", "(A", "\tA"):
            self.assertEqual(_letter_of(token), "A", token)

    def test_kelimeler_ve_harfsizler_gecersiz(self):
        for token in ("Cevap", "Bu", " Düşünelim", "AA", "A1", "Ç", "**", "1", ""):
            self.assertIsNone(_letter_of(token), token)

    def test_kelime_sikkin_olasiligina_karismaz(self):
        # Eski kod "Cevap"ı C, "Bu"yu B sayıyordu; C kazanıyordu.
        olasilik, eksik, _ = read_distribution(
            yanit(("Cevap", 0.6), ("A", 0.3), ("Bu", 0.05), ("B", 0.04), ("C", 0.01)), 3)
        self.assertEqual(max(olasilik, key=olasilik.get), "A")
        self.assertAlmostEqual(olasilik["A"], 0.30 / 0.35)
        self.assertEqual(eksik, [])

    def test_yalniz_kelime_varsa_hata(self):
        with self.assertRaises(ScoringError):
            read_distribution(yanit(("Düşünelim", 0.9), ("Bu", 0.1)), 4)


if __name__ == "__main__":
    unittest.main()
