"""Gizli sette Jev'e hiçbir yoldan istek gitmez. Ağ yerine sahte urlopen dinlenir."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from karsilastir import kosu, veriseti
from ortak import ham_soru, set_yaz, vllm_yaniti
from web import sunucu

CFG = {"api_key": "sk-sahte", "base_url": "http://ornek.invalid/v1", "model": "sahte",
       "typesafe_api_key": "sahte", "jev_model": "jev-latest", "env_path": ".env"}
JEV_YANITI = {"answers": {"cevap": {"choice": "x", "confidence": 1.0,
                                    "probabilities": {"x": 1.0, "y": 0.0}}}}


class GizliTesti(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        acik = set_yaz(d.name, "acik.json", [ham_soru("a")])
        gizli = set_yaz(d.name, "gizli.json", [ham_soru("g")], gizli=True)
        self.acik, self.karisik = veriseti.yukle(acik), veriseti.yukle([acik, gizli])
        self.tek_gizli = veriseti.yukle(gizli)
        self.adresler = []

        def urlopen(req, timeout=None):
            self.adresler.append(req.full_url)
            jev = "typesafe" in req.full_url
            return io.BytesIO(json.dumps(
                JEV_YANITI if jev else vllm_yaniti(("A", 0.9), ("B", 0.1))).encode())

        for yama in (mock.patch("urllib.request.urlopen", urlopen),
                     mock.patch.object(kosu, "load_config", return_value=CFG),
                     mock.patch.object(sunucu, "load_config", return_value=CFG),
                     mock.patch.multiple(sunucu, MOTORLAR={}, VERI=None, ACILIS_NOTU=[]),
                     mock.patch.object(sunucu, "ThreadingHTTPServer")):
            yama.start()
            self.addCleanup(yama.stop)

    def jev_istegi(self):
        return [a for a in self.adresler if "typesafe" in a]

    def calistir(self, main, vs, *arg):
        with mock.patch.object(veriseti, "yukle", return_value=vs), \
                mock.patch.object(sys, "argv", ["x", "--motor", "jev", "--motor", "spark", *arg]), \
                contextlib.redirect_stdout(io.StringIO()) as cikti:
            main()
        return cikti.getvalue()

    def test_birlesik_sette_biri_gizliyse_hepsi_gizli(self):
        self.assertEqual((self.acik.gizli, self.tek_gizli.gizli, self.karisik.gizli),
                         (False, True, True))

    def test_terminal(self):
        self.calistir(kosu.main, self.acik)
        self.assertEqual(len(self.jev_istegi()), 1)      # düzenek Jev'i gerçekten görüyor
        self.adresler.clear()
        cikti = self.calistir(kosu.main, self.karisik, "--ters")
        self.assertEqual(self.jev_istegi(), [])
        self.assertEqual(len(self.adresler), 4)          # Spark yine çalıştı
        self.assertIn("jev devre dışı — veri seti gizli", cikti)

    def test_web(self):
        istek = {"talimat": "?", "secenekler": [["x", ""], ["y", ""]], "motorlar": ["jev"]}
        self.calistir(sunucu.main, self.acik)
        self.assertEqual(sunucu.sor(istek)[0], 200)
        self.assertEqual(len(self.jev_istegi()), 1)
        self.adresler.clear()

        self.calistir(sunucu.main, self.karisik)
        self.assertEqual(sunucu.sor(istek)[0], 400)      # Jev açıkça istense de
        self.assertEqual(sunucu.sor(dict(istek, motorlar=[]))[0], 200)
        self.assertEqual(sunucu.tum_seti_kos({})[0], 200)
        self.assertEqual(self.jev_istegi(), [])
        self.assertTrue(sunucu.acilis()["gizli"])


@unittest.skipUnless(shutil.which("git") and os.path.exists(os.path.join(veriseti.KOK, ".git")),
                     "git çalışma kopyası değil")
class GitignoreTesti(unittest.TestCase):
    def yoksayilan(self, *yollar):
        p = subprocess.run(["git", "check-ignore", "--no-index", *yollar],
                           cwd=veriseti.KOK, capture_output=True, text=True)
        return set(p.stdout.split())

    def test_ozel_veri_disarida_demo_iceride(self):
        ozel = {"veri/benim.json", "veri/gorseller/a.png", "veri/alt/set.json",
                "veri/demo_gorsel/ozel.png", "kosu.jsonl", "ciktilar/kosu.txt"}
        demo = {"veri/demo_tr.json", "veri/demo_gorsel_tr.json", "veri/demo_gorsel/fatura.png"}
        self.assertEqual(self.yoksayilan(*ozel, *demo), ozel)


if __name__ == "__main__":
    unittest.main()
