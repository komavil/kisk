# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sauvegarde de l'application kisk (.kbak) par l'API : inventaire (disques, partitions, fichiers, étiquettes),
comptes, jetons et secrets sauvegardés vers un dossier, puis restaurés à l'identique après redémarrage."""
import gzip
import hashlib
import importlib
import json
import os
import sqlite3

from fastapi.testclient import TestClient

from test_api import H, rapport

PHRASE = "phrase-de-passe-kisk-test"


def demarrer(monkeypatch, d):
    for k, v in {"KISK_DATA": str(d), "KISK_TOKEN": "t0k", "KISK_URL": "https://kisk.example",
                 "KISK_CLE_PASSERELLE": "secret", "KISK_DEPOT_MAJ": "",
                 "KISK_REAUTH_PASSERELLE": "1"}.items():     # passerelle de confiance du test (ksocle >= 0.5.2)
        monkeypatch.setenv(k, v)
    from app import main
    importlib.reload(main)
    main.socle.sauvegarde.quitter = lambda: None
    return main


def etat(d) -> dict:
    out = {}
    for base, tables in (("kisk.sqlite", ("disks", "partitions", "files", "scans")),
                         ("socle.sqlite", ("socle_comptes", "socle_jetons"))):
        c = sqlite3.connect(str(d / base))
        for t in tables:
            out[t] = hashlib.sha256(repr(c.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall()).encode()).hexdigest()
        c.close()
    out["secrets"] = sorted(p.name for p in (d / "secrets").iterdir())
    return out


def test_aller_retour(tmp_path, monkeypatch):
    d, nas = tmp_path / "d", tmp_path / "nas"
    nas.mkdir()
    main = demarrer(monkeypatch, d)
    hd = {"X-Kisk-Cle": "secret", "X-Requested-With": "kisk"}
    with TestClient(main.app, headers=hd) as c:
        j = c.post("/api/v1/ingest", content=gzip.compress(json.dumps(rapport()).encode()), headers=H).json()
        assert c.patch(f"/api/v1/disks/{j['disk_id']}", json={"name": "Photos 2019", "tags": ["photos", "famille"]}).status_code == 200
        assert c.post("/api/v1/access/tokens", json={"name": "scanner", "role": "operator", "days": 30}).status_code == 200
        r = c.put("/api/v1/appbackup", json={"phrase": PHRASE, "phrase_confirmation": PHRASE, "hote": "kisk-test",
                                            "destination": {"type": "local", "chemin": str(nas)}})
        assert r.status_code == 200, r.text
        main.socle.stock.poser("essai_volume", os.urandom(2 << 20).hex())        # fichier de plus de 1 Mio
        avant = etat(d)
        r = c.post("/api/v1/appbackup/run", json={}).json()
        assert r["ok"] is True, r
        assert (nas / r["nom"]).is_file() and r["nom"].startswith("kisk-kisk-test-") and r["nom"].endswith(f"-v{main.VERSION}.kbak")
        # l'inventaire change
        c.post("/api/v1/ingest", content=gzip.compress(json.dumps(rapport(serial="ZZZ999")).encode()), headers=H)
        c.delete(f"/api/v1/disks/{j['disk_id']}")
        assert etat(d) != avant
        contenu = (nas / r["nom"]).read_bytes()
        assert len(contenu) > 2 << 20
        f = c.post("/api/v1/appbackup/restore/upload", content=contenu)            # envoyé par le navigateur
        assert f.status_code == 200, f.text
        f = f.json()
        a = c.post("/api/v1/appbackup/restore/preview", json={"id": f["id"], "passphrase": PHRASE}).json()
        assert {x[0]: x[2] for x in a["resume"]["sauvegarde"]}["Disques et cartes"] == 1
        assert c.post("/api/v1/appbackup/restore/apply", json={"id": f["id"]}).json()["redemarrage"] is True
    main.socle.stock.fermer()
    main = demarrer(monkeypatch, d)
    try:
        assert etat(d) == avant
        with TestClient(main.app, headers=hd) as c:
            disques = c.get("/api/v1/disks").json()
            liste = disques if isinstance(disques, list) else disques.get("disks", disques.get("items", []))
            assert [x["name"] for x in liste] == ["Photos 2019"]
    finally:
        main.socle.stock.fermer()
