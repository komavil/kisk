# SPDX-License-Identifier: AGPL-3.0-or-later
"""Non-régression revue de sécurité S3-13 : import borné (bombe gzip, corps trop gros, un import à la fois)."""
import gzip
import io
import json
import zlib

import pytest

from app import ingest
from test_api import H, client, rapport  # noqa: F401  (fixture client)

MIO = 1024**2


def gzip_zeros(mio: int) -> bytes:
    """gzip de `mio` Mio de zéros, produit en flux (quelques centaines de Ko en mémoire)."""
    c = zlib.compressobj(9, zlib.DEFLATED, 31)
    bloc = bytes(MIO)
    out = io.BytesIO()
    for _ in range(mio):
        out.write(c.compress(bloc))
    out.write(c.flush())
    return out.getvalue()


def test_bombe_gzip_600_mio_refusee_sans_depasser_la_borne(monkeypatch):
    bombe = gzip_zeros(600)
    assert len(bombe) < 5 * MIO
    produit = []
    vrai = zlib.decompressobj

    class Espion:
        def __init__(self, *a, **k):
            self._d = vrai(*a, **k)

        def decompress(self, data, max_length=0):
            assert max_length > 0           # sortie toujours bornée
            out = self._d.decompress(data, max_length)
            produit.append(len(out))
            return out

        def __getattr__(self, nom):
            return getattr(self._d, nom)

    monkeypatch.setattr(ingest.zlib, "decompressobj", Espion)
    with pytest.raises(ingest.RapportTropGros):
        ingest.parse_body(io.BytesIO(bombe), 512 * MIO)
    assert sum(produit) == 512 * MIO + 1   # arrêt au premier octet au-delà de la borne


def test_bornes_par_defaut_et_variables(monkeypatch):
    monkeypatch.delenv("KISK_IMPORT_MAX_CORPS_MIO", raising=False)
    monkeypatch.delenv("KISK_IMPORT_MAX_JSON_MIO", raising=False)
    assert ingest.max_corps() == 256 * MIO and ingest.max_json() == 512 * MIO
    monkeypatch.setenv("KISK_IMPORT_MAX_CORPS_MIO", "64")
    monkeypatch.setenv("KISK_IMPORT_MAX_JSON_MIO", "abc")
    assert ingest.max_corps() == 64 * MIO and ingest.max_json() == 512 * MIO


def test_parse_body_normal():
    r = rapport()
    assert ingest.parse_body(gzip.compress(json.dumps(r).encode())) == r
    assert ingest.parse_body(json.dumps(r).encode()) == r
    with pytest.raises(ingest.RapportTropGros):
        ingest.parse_body(b'{"a": "' + b"x" * 100 + b'"}', 50)
    with pytest.raises(ValueError):
        ingest.parse_body(gzip.compress(json.dumps(r).encode())[:-20])   # gzip tronqué


def test_route_import_borne(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("KISK_IMPORT_MAX_JSON_MIO", "1")
    monkeypatch.setenv("KISK_IMPORT_MAX_CORPS_MIO", "1")
    # bombe : 2 Mio décompressés > 1 Mio -> 413
    r = client.post("/api/v1/ingest", content=gzip_zeros(2), headers=H)
    assert r.status_code == 413, r.text
    # corps brut > 1 Mio -> 413 (Content-Length annoncé)
    r = client.post("/api/v1/ingest", content=b" " * (MIO + 1), headers=H)
    assert r.status_code == 413
    # corps envoyé en flux sans Content-Length -> 413 aussi
    r = client.post("/api/v1/ingest", content=iter([b" " * MIO, b" " * 10]), headers=H)
    assert r.status_code == 413
    # import normal (gzip comme les scanners, puis JSON brut) toujours accepté, verrou relâché entre les deux
    r = client.post("/api/v1/ingest", content=gzip.compress(json.dumps(rapport()).encode()), headers=H)
    assert r.status_code == 200 and r.json()["created"], r.text
    r = client.post("/api/v1/ingest", json=rapport(), headers=H)
    assert r.status_code == 200 and not r.json()["created"]
    assert not client.main.IMPORT_EN_COURS.locked()


def test_un_import_a_la_fois(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("KISK_IMPORT_ATTENTE_S", "0")
    assert client.main.IMPORT_EN_COURS.acquire(blocking=False)
    try:
        r = client.post("/api/v1/ingest", json=rapport(), headers=H)
        assert r.status_code == 429 and r.headers["retry-after"] == "60"
    finally:
        client.main.IMPORT_EN_COURS.release()
    assert client.post("/api/v1/ingest", json=rapport(), headers=H).status_code == 200


@pytest.mark.parametrize("route", ["/api/v1/ingest", "/api/ingest"])
@pytest.mark.parametrize("annonce", [True, False], ids=["taille annoncee", "par morceaux"])
def test_rapport_de_plus_d_un_mio_accepte(client, route, annonce):  # noqa: F811
    """Les scanners envoient des rapports bien plus gros que la limite des requêtes ordinaires (1 Mio)."""
    brut = json.dumps(rapport()).encode() + b" " * (2 * MIO)
    r = client.post(route, content=brut if annonce else iter([brut[:MIO], brut[MIO:]]), headers=H)
    assert r.status_code == 200 and r.json()["files"] > 0, r.text


def test_requete_ordinaire_trop_grande_refusee(client):  # noqa: F811
    r = client.post("/api/v1/auth/login", content=b" " * (MIO + 1), headers={"X-Requested-With": "kisk"})
    assert r.status_code == 413 and r.json()["key"] == "corps.trop_grand"
