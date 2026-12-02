"""S1 filtresinden sürümlü, rol ve tercih bakımından dengeli hikâye destesi üretir."""
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from ai.filtre.filtre import kayit_sorunlari
from ai.ortak.kart_bicimi import ANAHTAR_UNVAN, EKSIK, KART_SOZLESME_SURUMU, KAYNAKLAR
from ai.ortak.kart_bicimi import UNVAN_ANAHTAR, oyun_json, tercih_oku


def olustur(ham, normal_sayi=16, taraf_sayi=24):
    havuz = defaultdict(list)
    roller = {rol: Counter() for rol in ANAHTAR_UNVAN}
    diger = Counter()
    tekrarlar = set()
    kimlikler = set()
    kaynak_ozeti = hashlib.sha256()
    with ham.open("rb") as girdi:
        if girdi.read(42).startswith(b"version https://git-lfs.github.com/spec/"):
            raise ValueError("Git LFS işaretçisi yerine ham veri gerekli. git lfs pull çalıştırın.")
        girdi.seek(0)
        for satir in girdi:
            kaynak_ozeti.update(satir)
            try:
                kayit = json.loads(satir)
                if not isinstance(kayit, dict):
                    raise ValueError("kayıt nesne olmalı")
            except ValueError:
                diger["bozuk_json"] += 1
                continue
            if kayit.get("tur") != "kart":
                diger["kart_disinda"] += 1
                continue
            malzeme = kayit.get("malzeme")
            rol = UNVAN_ANAHTAR.get(malzeme.get("karakter")) if isinstance(malzeme, dict) else None
            if rol is None:
                diger["bilinmeyen_rol"] += 1
                continue
            sayac = roller[rol]
            sayac["ham"] += 1
            try:
                tercih = tercih_oku(kayit.get("kart") or {}, malzeme, kayit.get("istedigi", EKSIK))
                if tercih is EKSIK or tercih is None:
                    sayac["ham_etiketsiz"] += 1
                _, kart, sorunlar, _ = kayit_sorunlari(kayit)
                if sorunlar:
                    sayac["filtre_elendi"] += 1
                    sayac.update("filtre:" + sorun for sorun in sorunlar)
                    continue
                kaynak = kayit.get("kaynak")
                if kaynak not in KAYNAKLAR:
                    kaynak = "ogretmen"  # Ham birleştirmedeki dosya adı, oyun kaynak türü değildir.
                oyun = oyun_json(kart, malzeme, kaynak, istedigi=tercih, lisans=kayit.get("lisans", "sadece_ders"),
                                 id=kayit.get("id"), olay_grubu=kayit.get("olay_grubu"))
                if not oyun.get("id") or not oyun["konu"] or not oyun["lisans"]:
                    raise ValueError("kimlik, konu veya lisans eksik")
                parmak_izi = rol, oyun["metin"]
                if parmak_izi in tekrarlar or oyun["id"] in kimlikler:
                    sayac["tekrar"] += 1
                    continue
                tekrarlar.add(parmak_izi)
                kimlikler.add(oyun["id"])
                belirlilik = tercih if tercih in ("Sol", "Sağ", "Belirsiz") else "Etiketsiz"
                havuz[rol, belirlilik].append(oyun)
                sayac["gecerli"] += 1
                sayac[belirlilik] += 1
            except (TypeError, ValueError, KeyError, AttributeError):
                sayac["bozuk"] += 1
    sonuc = []
    for rol, sayac in sorted(roller.items()):
        sol, sag = havuz[rol, "Sol"], havuz[rol, "Sağ"]
        esit_adet = min(len(sol), len(sag), taraf_sayi)
        if bool(sol) != bool(sag):
            raise ValueError(f"{rol}: iki tercih yönüne ait geçerli kart gerekli")
        normal = havuz[rol, "Etiketsiz"] + havuz[rol, "Belirsiz"]
        for kartlar, kota in ((sol, esit_adet), (sag, esit_adet), (normal, normal_sayi)):
            sonuc.extend(sorted(kartlar, key=lambda k: hashlib.sha256(k["id"].encode()).digest())[:kota])
        if not normal and not esit_adet:
            raise ValueError(f"{rol}: geçerli normal kart eksik")
        sayac["secili_sol"] = sayac["secili_sag"] = esit_adet
        sayac["secili_normal"] = min(len(normal), normal_sayi)
        sayac["kota_disinda"] = sayac["gecerli"] - 2 * esit_adet - sayac["secili_normal"]
        sayac["etiketli"] = sayac["Sol"] + sayac["Sağ"] + sayac["Belirsiz"]
        sayac["elenen"] = sayac["ham"] - sayac["gecerli"]
        for alan in ("ham_etiketsiz", "Sol", "Sağ", "Belirsiz", "Etiketsiz", "bozuk", "tekrar", "filtre_elendi"):
            sayac.setdefault(alan, 0)
    for alan in ("bozuk_json", "kart_disinda", "bilinmeyen_rol"):
        diger.setdefault(alan, 0)
    return {"schema_version": KART_SOZLESME_SURUMU, "kartlar": sonuc}, {
        "source_sha256": kaynak_ozeti.hexdigest(), "card_schema_version": KART_SOZLESME_SURUMU,
        "roller": roller, "diger": diger,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ham", type=Path)
    parser.add_argument("deste", type=Path)
    parser.add_argument("rapor", type=Path)
    args = parser.parse_args()
    deste, rapor = olustur(args.ham)
    for hedef, veri in ((args.deste, deste), (args.rapor, rapor)):
        hedef.parent.mkdir(parents=True, exist_ok=True)
        hedef.write_text(json.dumps(veri, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(deste['kartlar'])} kart yazıldı")


if __name__ == "__main__":
    main()
