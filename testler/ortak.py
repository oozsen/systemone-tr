"""Testlerin ortak sahteleri: soru, karar, vLLM yanıtı, veri seti dosyası."""
import json
import math
import os

from karsilastir.motor import Karar
from karsilastir.veriseti import Soru


def ham_soru(id="s1", siklar=("x", "y"), dogru="x", **ek):
    return dict({"id": id, "kategori": "K", "durum": "durum", "talimat_tr": "soru?",
                 "talimat_en": "question?", "secenekler": {s: "" for s in siklar},
                 "dogru": dogru, "donusum": "aynen"}, **ek)


def soru(*a, **k):
    return Soru(ham_soru(*a, **k))


def karar(olasiliklar, guven=None, harf_kutlesi=1.0):
    etiket = max(olasiliklar, key=olasiliklar.get)
    return Karar("spark", etiket, olasiliklar, olasiliklar[etiket] if guven is None else guven,
                 1.0, pencerede=len(olasiliklar), harf_kutlesi=harf_kutlesi)


def vllm_yaniti(*top):
    """[(token, olasılık), ...] -> tek pozisyonlu sahte yanıt."""
    girdiler = [{"token": t, "logprob": math.log(p)} for t, p in top]
    return {"choices": [{"logprobs": {"content": [
        {"token": top[0][0], "top_logprobs": girdiler}]}}]}


def set_yaz(klasor, ad, sorular, **ek):
    yol = os.path.join(klasor, ad)
    with open(yol, "w", encoding="utf-8") as f:
        json.dump(dict({"sorular": sorular}, **ek), f, ensure_ascii=False)
    return yol
