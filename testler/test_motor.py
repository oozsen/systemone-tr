"""SparkMotoru: bozuk yanıt MotorHatasi olur, koşuyu durdurmaz. Ağ gerekmez."""
import io
import unittest
from unittest import mock

from karsilastir import ClefMotoru, JevMotoru, MotorHatasi, SparkMotoru

BOZUK_YANITLAR = {
    "logprobs yok": {"choices": [{"message": {"content": "A"}}]},
    "logprobs boş": {"choices": [{"logprobs": {"content": []}}]},
    "şık harfi yok": {"choices": [{"logprobs": {"content": [
        {"token": "Düşünelim", "top_logprobs": [{"token": "Düşünelim", "logprob": -0.1}]}]}}]},
}


class SahteTasiyici:
    def __init__(self, yanit):
        self.yanit = yanit

    def complete(self, body):
        return self.yanit


class BozukYanitTesti(unittest.TestCase):
    def setUp(self):
        self.motor = SparkMotoru("http://ornek.invalid/v1", "sk-sahte", "sahte-model")

    def sor(self):
        return self.motor.karar("durum", "soru?", {"x": "", "y": ""})

    def test_okunamayan_yanit_motor_hatasi_olur(self):
        for ad, yanit in BOZUK_YANITLAR.items():
            with self.subTest(ad):
                self.motor.transport = SahteTasiyici(yanit)
                with self.assertRaises(MotorHatasi):
                    self.sor()

    def test_json_olmayan_yanit_motor_hatasi_olur(self):
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(b"<html>502</html>")):
            with self.assertRaises(MotorHatasi):
                self.sor()

    def test_okuma_zaman_asimi_motor_hatasi_olur(self):
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")):
            with self.assertRaises(MotorHatasi):
                self.sor()

    def test_jev_ve_clef_zaman_asimi_motor_hatasi_olur(self):
        for motor in (JevMotoru("sahte"), ClefMotoru("http://ornek.invalid")):
            with self.subTest(motor.ad), mock.patch(
                    "urllib.request.urlopen", side_effect=TimeoutError("timed out")):
                with self.assertRaises(MotorHatasi):
                    motor.karar("durum", "soru?", {"x": "", "y": ""})


if __name__ == "__main__":
    unittest.main()
