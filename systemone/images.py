"""Yerel görsel -> data URI. Dosya bir adrese yüklenmez, istek gövdesinde gider."""
import base64
import os

TURLER = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
          ".webp": "image/webp", ".gif": "image/gif"}


def data_uri(yol):
    """Desteklenmeyen uzantıda ValueError, okunamayan dosyada OSError."""
    tur = TURLER.get(os.path.splitext(yol)[1].lower())
    if tur is None:
        raise ValueError("desteklenmeyen görsel türü: %s (%s)"
                         % (os.path.basename(yol), ", ".join(sorted(TURLER))))
    with open(yol, "rb") as f:
        return "data:%s;base64,%s" % (tur, base64.b64encode(f.read()).decode("ascii"))
