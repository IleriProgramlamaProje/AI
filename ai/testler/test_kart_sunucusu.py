from copy import deepcopy
from http.client import HTTPConnection
import json
from threading import Thread

import pytest

from ai.ortak.kart_bicimi import satirli_karta
from ai.sunucu.kart_sunucusu import KartSunucusu, karti_dogrula

ISTEK = {"yonetim": 50, "halk": 45, "para": 30, "ordu": 65, "konusan": "vezir", "konu": "vergi"}
KART = {
    "metin": "Köylüler vergi gününün hasattan önce geldiğini söylüyor. Ambarların kapısı erken açılırsa halk rahatlayacak ama kış için ayrılan erzak daha şimdiden azalacak.",
    "sol": {"karar": "Tahsili ötele", "sonuc": "Köylüler rahatladı, hazine boş kaldı.", "etki": {"para": -5, "halk": 5}},
    "sag": {"karar": "Vergiyi bugün al", "sonuc": "Hazine doldu, köylüler dert yandı.", "etki": {"para": 5, "halk": -5}},
}


def test_http_kart_sozlesmesi():
    gelen = []

    def uret(istek, _):
        gelen.append(istek)
        if istek["konu"] == "yavas":
            raise TimeoutError
        kart = deepcopy(KART)
        if istek["konu"] == "bozuk":
            kart["sol"]["etki"] = {"para": 5}
        return kart

    with KartSunucusu(("127.0.0.1", 0), uret) as sunucu:
        isci = Thread(target=sunucu.serve_forever)
        isci.start()

        def iste(veri):
            istemci = HTTPConnection("127.0.0.1", sunucu.server_port, timeout=3)
            try:
                istemci.request("POST", "/kart", json.dumps(veri), {"Content-Type": "application/json"})
                yanit = istemci.getresponse()
                return yanit.status, json.loads(yanit.read())
            finally:
                istemci.close()

        try:
            kod, kart = iste(ISTEK)
            assert kod == 200 and kart["kaynak"] == "model" and kart["konusan"] == "vezir"
            assert kart["konu"] == "vergi" and kart["sol"]["etki"] == {"halk": 5, "para": -5}
            assert iste(ISTEK)[1]["id"] == kart["id"]
            assert iste(dict(ISTEK, para=True))[0] == 400
            assert iste(dict(ISTEK, konu="bozuk"))[0] == 422
            assert iste(dict(ISTEK, konu="yavas"))[0] == 503
            assert gelen[0] == ISTEK and len(gelen) == 4
        finally:
            sunucu.shutdown()
            isci.join()


@pytest.mark.parametrize("degisiklik", [
    {"metin": "Çok kısa söz."},
    {"sol": {"karar": "Vergiyi ötele", "sonuc": "Halk rahatladı.", "etki": {"halk": 5}}},
    {"sol": {"karar": "Vergiyi ötele", "sonuc": "Halk rahatladı.", "etki": {"halk": -1}}},
    {"sol": {"karar": "Vergiyi ötele", "sonuc": "Halk rahatladı.", "etki": {"halk": -5, "ordu": 5, "yonetim": 5, "para": 5}}},
    {"metin": "Kemal şöyle dedi. " + KART["metin"]},
    {"metin": "Beyim, " + KART["metin"]},
    {"metin": "Telefon getirildi. " + KART["metin"]},
    {"sol": {"karar": "Vergiyi ötele", "sonuc": "", "etki": {"para": -5}}},
])
def test_gecersiz_kart_reddedilir(degisiklik):
    with pytest.raises(ValueError):
        karti_dogrula(KART | degisiklik, ISTEK)


def test_eksik_model_bicimi():
    with pytest.raises(ValueError, match="eksik satır"):
        satirli_karta("Metin: Kayıt yarıda kesilmiş.")
