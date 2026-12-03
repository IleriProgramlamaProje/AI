"""BUYRUK yerel kart servisi. Oyun yalnız biçimi ve içeriği doğrulanmış kart alır."""
import argparse
import hashlib
from http import HTTPStatus
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

from ai.filtre.duzenle import HITAP_YASAK
from ai.filtre.filtre import bozuk_kelimeler, kelimeler, modern_kelimeler
from ai.ortak.ayarlar import GOSTERGELER
from ai.ortak.kart_bicimi import ANAHTAR_UNVAN, SIRA, metinden_karta, oyun_json, satirli_karta

ALANLAR = {*SIRA, "konusan", "konu"}
BOYUT = 8192
URETIM_SURESI = 2.9
OYUN_ADLARI = frozenset(
    "Yakup Osman Turgut Ali Yunus Orhan Selim Murat Sinan Kemal İlyas Ömer "
    "Ayşe Elif Zeynep Selma Ayla İpek Suna Aslı Gül Dilek Esma Bahar "
    "Aras Selcen Togan Ahu Narin Kutalmış Batur Eren".split()
)


def benzersiz_alanlar(ciftler):
    sonuc = dict(ciftler)
    if len(sonuc) != len(ciftler):
        raise ValueError("Yinelenen JSON alanı.")
    return sonuc


def istegi_dogrula(veri):
    if not isinstance(veri, dict) or set(veri) != ALANLAR:
        raise ValueError("Dört gösterge, konuşan ve konu gerekli.")
    if any(type(veri[k]) is not int or not 0 <= veri[k] <= 100 for k in SIRA):
        raise ValueError("Göstergeler 0–100 arası tam sayı olmalı.")
    if not isinstance(veri["konusan"], str) or veri["konusan"] not in ANAHTAR_UNVAN:
        raise ValueError("Bilinmeyen konuşan.")
    if not isinstance(veri["konu"], str) or not re.fullmatch(r"[a-z0-9_]{1,64}", veri["konu"]):
        raise ValueError("Geçersiz konu.")
    return veri


def karti_dogrula(kart, istek):
    taraflar = [kart["sol"], kart["sag"]]
    if not 20 <= len(kart["metin"].split()) <= 50 or len(kart["metin"]) > 600:
        raise ValueError("Kart metni oyun sınırları dışında.")
    for taraf in taraflar:
        if not 2 <= len(taraf["karar"].split()) <= 5 or not 1 <= len(taraf["sonuc"]) <= 400:
            raise ValueError("Karar veya sonuç oyun sınırları dışında.")
        etki = taraf["etki"]
        if not 1 <= len(etki) <= 3 or not any(v < 0 for v in etki.values()):
            raise ValueError("Etki kuralı.")
    if taraflar[0]["karar"].strip().casefold() == taraflar[1]["karar"].strip().casefold():
        raise ValueError("İki seçenek farklı olmalı.")
    metin = " ".join([kart["metin"], *(t[k] for t in taraflar for k in ("karar", "sonuc"))])
    if any(c in metin for c in "<>[]") or re.search(r"\{(?!hitap\})|(?<!\{hitap)\}", metin):
        raise ValueError("Kart yalnız tanımlı hitap yer tutucusunu taşıyabilir.")
    if bozuk_kelimeler(metin) or modern_kelimeler(metin):
        raise ValueError("Kart Türkçe ve dönem diline uygun değil.")
    if HITAP_YASAK.intersection(kelimeler(metin)):
        raise ValueError("Hükümdar hitabını oyun yerleştirir.")
    if OYUN_ADLARI.intersection(re.findall(r"[^\W\d_]+", metin)) or re.search(
            r"\b[A-ZÇĞİÖŞÜ][a-zçğıöşü]+[’'][a-zçğıöşü]+\b", metin):
        raise ValueError("Kart kişisel ad yerine unvan kullanmalı.")
    malzeme = {"karakter": ANAHTAR_UNVAN[istek["konusan"]], "ekstra": {"konu": istek["konu"]}}
    sonuc = oyun_json(kart, malzeme, "model")
    ozet = hashlib.sha256(json.dumps(sonuc, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return {"id": f"model:{ozet}", **sonuc}


class YerelCheckpoint:
    def __init__(self, model, tokenizer, cihaz):
        import torch
        from tokenizers import Tokenizer
        from ai.ornekleme.ornek_uret import model_ac
        self._torch = torch
        self._cihaz = cihaz
        if cihaz == "cpu":
            torch.set_num_threads(2)
        self._tokenizer = Tokenizer.from_file(tokenizer)
        self._model = model_ac(model, cihaz)
        self._baslangic = self._tokenizer.token_to_id("<|son|>")
        self._bitis = self._tokenizer.token_to_id("</kart>")
        if self._baslangic is None or self._bitis is None or self._tokenizer.get_vocab_size() != self._model.ayar.sozluk:
            raise ValueError("Model ve tokenizer sözleşmesi uyuşmuyor.")

    def __call__(self, istek, son_tarih):
        durum = " ".join(f"<{g}:{round(istek[g] / 5) * 5}>" for g in GOSTERGELER.values())
        durum += f" <konu:{istek['konu']}> <konuşan:{istek['konusan']}>"
        ids = [self._baslangic, *self._tokenizer.encode(durum + "\n<kart>").ids]
        girdi = self._torch.tensor([ids], dtype=self._torch.long, device=self._cihaz)
        cikti = self._model.uret(girdi, 210, top_k=50, dur=self._bitis, son_tarih=son_tarih)[0].tolist()
        govde = self._tokenizer.decode(cikti[1:], skip_special_tokens=False)
        kart, _ = metinden_karta(govde)
        return kart


class YerelSohbetModeli:
    _satirlar = {"m": "Metin", "l": "Sol", "lr": "Sol sonuç", "le": "Sol etki",
                 "r": "Sağ", "rr": "Sağ sonuç", "re": "Sağ etki"}
    _etkiler = {eksi[0] + arti[0]: f"{eksi}-, {arti}+"
                for eksi in GOSTERGELER for arti in GOSTERGELER if eksi != arti}
    _alanlar = {
        "m": {"type": "string", "pattern": r"^([^ \"\\\t\r\n]+ ){19,32}[^ \"\\\t\r\n]+$"},
        "l": {"type": "string"}, "lr": {"type": "string"},
        "le": {"enum": list(_etkiler)},
        "r": {"type": "string"}, "rr": {"type": "string"},
        "re": {"enum": list(_etkiler)},
    }

    def __init__(self, adres, model):
        self._adres = urlsplit(adres)
        if (self._adres.scheme != "http" or self._adres.hostname not in ("127.0.0.1", "::1", "localhost")
                or self._adres.username or self._adres.password or self._adres.query or self._adres.fragment):
            raise ValueError("Model adresi yerel bir HTTP adresi olmalı.")
        self._model = model

    def __call__(self, istek, son_tarih):
        govde = json.dumps({
            "model": self._model, "max_tokens": 165, "temperature": .45,
            "chat_template_kwargs": {"enable_thinking": False}, "reasoning_budget_tokens": 0,
            "response_format": {"type": "json_schema", "json_schema": {"name": "kart", "strict": True, "schema": {
                "type": "object", "additionalProperties": False, "required": list(self._satirlar),
                "properties": self._alanlar,
            }}},
            "messages": [{"role": "user", "content": (
                f"Tarihî Türk beyliği oyunu. Konuşan {ANAHTAR_UNVAN[istek['konusan']]}. Konu {istek['konu']}. "
                + ", ".join(f"{g} {istek[k]}" for g, k in GOSTERGELER.items()) + ". "
                "JSON alanları: m = konuşanın ağzından 22–25 kelimelik somut olay; "
                "l ve r = 2–3 kelimelik iki emir; lr ve rr = emirlerin 3–5 kelimelik sonuçları; "
                "le ve re = iki harfli etki, ilk eksi ve ikinci artı. y=Yönetim, h=Halk, p=Para, o=Ordu. "
                "Kısa tarihî Türkçe kullan. "
                "Hitap, modern kelime ve Markdown kullanma. Konuya sadık kal.")}],
        }, ensure_ascii=False).encode()
        baglanti = HTTPConnection(self._adres.hostname, self._adres.port,
                                  timeout=max(.001, son_tarih - monotonic()))
        try:
            yol = self._adres.path.rstrip("/") + "/chat/completions"
            baglanti.request("POST", yol, body=govde, headers={"Content-Type": "application/json"})
            cevap = baglanti.getresponse()
            if cevap.status != HTTPStatus.OK:
                raise OSError("Yerel model yanıt vermedi.")
            yazi = json.loads(cevap.read(32768))["choices"][0]["message"]["content"]
            kart = json.loads(yazi, object_pairs_hook=benzersiz_alanlar)
            if not isinstance(kart, dict) or set(kart) != set(self._satirlar) or not all(
                    isinstance(deger, str) and "\n" not in deger for deger in kart.values()):
                raise ValueError("Yerel model kart alanları geçersiz.")
            for yon in ("le", "re"):
                if kart[yon] not in self._etkiler:
                    raise ValueError("Yerel model etkisi geçersiz.")
                kart[yon] = self._etkiler[kart[yon]]
            return satirli_karta("\n".join(f"{baslik}: {kart[k]}" for k, baslik in self._satirlar.items()))
        finally:
            baglanti.close()


class KartSunucusu(ThreadingHTTPServer):
    def __init__(self, adres, uret):
        self.uret = uret
        self.kilit = Lock()
        super().__init__(adres, KartIstegi)


class KartIstegi(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _yanit(self, durum, veri):
        govde = json.dumps(veri, ensure_ascii=False).encode()
        try:
            self.send_response(durum)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(govde)))
            self.send_header("Connection", "close")
            self.close_connection = True
            self.end_headers()
            self.wfile.write(govde)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        if self.path != "/kart":
            self._yanit(404, {"hata": "yol"})
            return
        self.connection.settimeout(1)
        try:
            boyut = int(self.headers.get("Content-Length", "0"))
            if not 0 < boyut <= BOYUT:
                raise ValueError("Geçersiz istek boyutu.")
            istek = istegi_dogrula(json.loads(self.rfile.read(boyut), object_pairs_hook=benzersiz_alanlar))
        except (ValueError, OSError):
            self._yanit(400, {"hata": "istek"})
            return
        if not self.server.kilit.acquire(blocking=False):
            self._yanit(503, {"hata": "mesgul"})
            return
        try:
            son_tarih = monotonic() + URETIM_SURESI
            kart = karti_dogrula(self.server.uret(istek, son_tarih), istek)
            if monotonic() >= son_tarih:
                raise TimeoutError
        except ValueError:
            self._yanit(422, {"hata": "gecersiz_kart"})
        except (OSError, KeyError, TypeError, IndexError, RuntimeError):
            self._yanit(503, {"hata": "model"})
        else:
            self._yanit(200, kart)
        finally:
            self.server.kilit.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    model_turu = parser.add_mutually_exclusive_group(required=True)
    model_turu.add_argument("--model", help="BUYRUK en_iyi.pt dosyası")
    model_turu.add_argument("--yerel-model-api", help="Yerel OpenAI uyumlu adres, örneğin http://127.0.0.1:8080/v1")
    parser.add_argument("--tokenizer")
    parser.add_argument("--model-adi", default="yerel")
    parser.add_argument("--cihaz", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if args.model and not args.tokenizer:
        parser.error("--model ile --tokenizer gerekli.")
    uret = (YerelCheckpoint(args.model, args.tokenizer, args.cihaz) if args.model
            else YerelSohbetModeli(args.yerel_model_api, args.model_adi))
    with KartSunucusu(("127.0.0.1", args.port), uret) as sunucu:
        print(f"BUYRUK kart servisi http://127.0.0.1:{sunucu.server_port}/kart", flush=True)
        sunucu.serve_forever()


if __name__ == "__main__":
    main()
