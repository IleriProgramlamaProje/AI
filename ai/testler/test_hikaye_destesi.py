import json
import subprocess
import sys

import pytest

from ai.disa_aktarma.hikaye_destesi import olustur
from ai.filtre import filtre
from ai.ortak.kart_bicimi import KART_SOZLESME_SURUMU, KartBicimHatasi, egitimden_oyun_json, oyun_json
from ai.testler.test_filtre import KOK, _kart, _kayit


@pytest.mark.parametrize("sira,tercih", list(enumerate(("Sol", "Sağ", "Belirsiz", None))))
def test_hamdan_egitim_ve_oyun_bicimine(tmp_path, sira, tercih):
    ham = tmp_path / "ham"
    ham.mkdir()
    kayit = _kayit(sira, _kart())
    kayit.update(istedigi=tercih, kaynak="altin_set", lisans="sadece_ders", olay_grubu="test_otlak")
    (ham / "kart.jsonl").write_text(json.dumps(kayit, ensure_ascii=False), encoding="utf-8")
    cikti = tmp_path / "filtre"
    filtre.filtrele(tmp_path, cikti)
    temiz_yol = cikti / "temiz/kart.jsonl"
    temiz = json.loads(temiz_yol.read_text())
    metin = tmp_path / "egitim.txt"
    subprocess.run([sys.executable, "-m", "ai.ortak.kart_bicimi", str(temiz_yol), str(metin)], cwd=KOK, check=True)
    oyun = egitimden_oyun_json(metin.read_text(), temiz)
    sozlesme = json.loads((KOK / "ai/testler/veri/kart_sozlesmesi_v2.json").read_text())
    assert sozlesme["schema_version"] == KART_SOZLESME_SURUMU == 2
    assert oyun == sozlesme["kartlar"][sira]


def test_bilinmeyen_ve_celisen_tercih():
    with pytest.raises(KartBicimHatasi, match="uyuşmuyor"):
        oyun_json({"istedigi": "Sol"}, {"istedigi": "Sağ"})
    with pytest.raises(KartBicimHatasi, match="geçersiz"):
        oyun_json({}, {"istedigi": "sol"})


def test_lfs_isaretcisi_veri_degil(tmp_path):
    ham = tmp_path / "kart.jsonl"
    ham.write_text("version https://git-lfs.github.com/spec/v1\noid sha256:0\nsize 20\n")
    with pytest.raises(ValueError, match="Git LFS"):
        olustur(ham)
