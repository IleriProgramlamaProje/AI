"""Temiz Gemma üretiminden klasik oyuna rol dengeli yedek deste çıkarır."""
import argparse
from collections import Counter, defaultdict, deque
import hashlib
import json
from pathlib import Path

from ai.disa_aktarma.hikaye_destesi import olustur
from ai.ortak.kart_bicimi import ANAHTAR_UNVAN


def sec(paket, adet):
    gruplar = defaultdict(list)
    metinler = set()
    kartlar = sorted(paket["kartlar"], key=lambda k: (
        not 20 <= len(k["metin"].split()) <= 35, hashlib.sha256(k["id"].encode()).digest()))
    for kart in kartlar:
        metin = " ".join(kart["metin"].casefold().split())
        if kart["kaynak"] != "ogretmen" or len(kart["metin"]) > 240 or metin in metinler:
            continue
        if kart["sol"]["etiket"].casefold() == kart["sag"]["etiket"].casefold():
            continue
        metinler.add(metin)
        gruplar[kart["konusan"]].append(kart)
    if set(gruplar) != set(ANAHTAR_UNVAN) or sum(map(len, gruplar.values())) < adet:
        raise ValueError("Gemma destesi için yeterli rol veya kart yok.")
    roller = sorted(gruplar, key=lambda r: hashlib.sha256(r.encode()).digest())
    kuyruklar = {rol: deque(gruplar[rol]) for rol in roller}
    sonuc = []
    while len(sonuc) < adet:
        uygun = [rol for rol in roller if kuyruklar[rol]]
        if len(sonuc) and len(uygun) > 1 and uygun[0] == sonuc[-1]["konusan"]:
            uygun[0], uygun[1] = uygun[1], uygun[0]
        for rol in uygun[:adet - len(sonuc)]:
            sonuc.append(kuyruklar[rol].popleft())
    return {"schema_version": paket["schema_version"], "kartlar": sonuc}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ham", type=Path)
    parser.add_argument("deste", type=Path)
    parser.add_argument("rapor", type=Path)
    args = parser.parse_args()
    adaylar, kaynak = olustur(args.ham, normal_sayi=40)
    deste = sec(adaylar, 600)
    metin = (json.dumps(deste, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    args.deste.write_bytes(metin)
    rapor = {
        "source_sha256": kaynak["source_sha256"],
        "deck_sha256": hashlib.sha256(metin).hexdigest(),
        "adet": len(deste["kartlar"]),
        "roller": dict(sorted(Counter(k["konusan"] for k in deste["kartlar"]).items())),
    }
    args.rapor.write_text(json.dumps(rapor, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{rapor['adet']} Gemma kartı, {len(rapor['roller'])} rol")


if __name__ == "__main__":
    main()
