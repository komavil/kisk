# SPDX-License-Identifier: AGPL-3.0-or-later
import gzip
import json

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("KISK_DATA", str(tmp_path))
    monkeypatch.setenv("KISK_TOKEN", "t0k")
    monkeypatch.setenv("KISK_URL", "https://kisk.example")
    monkeypatch.setenv("KISK_ADRESSE_ANNONCEE", "https://kisk.example")
    monkeypatch.setenv("KISK_CLE_PASSERELLE", "secret")
    monkeypatch.setenv("KISK_DEPOT_MAJ", "")    # pas d'appel GitHub pendant les tests
    import importlib

    from app import main
    importlib.reload(main)                      # le socle lit ses variables au chargement
    # navigateur passé par la passerelle SSO (rôle admin) ; l'en-tête X-Requested-With accompagne toute écriture
    with TestClient(main.app, headers={"X-Kisk-Cle": "secret", "X-Requested-With": "kisk"}) as c:
        c.main = main
        yield c


def rapport(serial="ABC123", files=None):
    files = files or [["DCIM", 1, 0, 1563092523], ["DCIM/IMG_1.JPG", 0, 1000, 1563092523],
                      ["DCIM/sub/v.mp4", 0, 5000, None], ["notes.txt", 0, 10, 1]]
    return {"version": 1, "host": "pc", "scanned_at": "2026-12-20T10:00:00+01:00", "duration_s": 1.5,
            "disk": {"device": "sdb", "vendor": "WD", "model": "Passport", "serial": serial, "size": 2_000_000,
                     "transport": "usb", "rotational": True, "removable": False},
            "partitions": [{"number": 1, "device": "sdb1", "fstype": "exfat", "fslabel": "PH", "fsuuid": "1-2",
                            "size": 1_999_000, "used": 6010, "errors": 0, "entries": files}]}


H = {"Authorization": "Bearer t0k"}


def test_ingest_tree_search_patch_delete(client):
    assert client.post("/api/v1/ingest", json=rapport()).status_code == 401
    r = client.post("/api/v1/ingest", content=gzip.compress(json.dumps(rapport()).encode()), headers=H)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["code"] == "KD-0001" and j["created"] and j["files"] == 3 and j["dirs"] == 2
    did = j["disk_id"]
    t = client.get(f"/api/v1/disks/{did}/tree").json()
    assert [e["name"] for e in t["entries"]] == ["DCIM", "notes.txt"]
    dcim = t["entries"][0]
    assert dcim["is_dir"] and dcim["size"] == 6000 and dcim["child_count"] == 2
    t2 = client.get(f"/api/v1/disks/{did}/tree", params={"path": "/DCIM/sub"}).json()
    assert t2["entries"][0]["category"] == "video" and t2["parent"] == "/DCIM"
    assert client.get(f"/api/v1/disks/{did}/tree", params={"path": "/../etc"}).status_code == 404
    s = client.get("/api/v1/search", params={"q": "img_"}).json()
    assert s["total"] == 1 and s["items"][0]["disk_code"] == "KD-0001"
    assert client.get("/api/v1/search", params={"q": "v."}).json()["total"] == 1
    p = client.patch(f"/api/v1/disks/{did}", json={"name": "Photos", "tags": ["photos", "archive"], "color": "#ff0000",
                                                "kind": "ssd", "location": "Tiroir"}).json()
    assert p["name"] == "Photos" and p["tags"] == ["photos", "archive"] and p["kind"] == "ssd"
    assert client.patch(f"/api/v1/disks/{did}", json={"color": "red"}).status_code == 422
    assert client.patch(f"/api/v1/disks/{did}", json={"kind": "x"}).status_code == 422
    assert client.get("/api/v1/tags").json() == ["archive", "photos"]
    # re-scan : même disque, index remplacé, nom conservé
    r = client.post("/api/v1/ingest", json=rapport(files=[["a.zip", 0, 7, 1]]), headers=H).json()
    assert r["disk_id"] == did and not r["created"]
    d = client.get(f"/api/v1/disks/{did}").json()
    assert d["name"] == "Photos" and d["file_count"] == 1 and len(d["scans"]) == 2
    assert d["categories"][0]["category"] == "archive"
    q = client.get(f"/api/v1/disks/{did}/qr.svg")
    assert q.status_code == 200 and q.text.startswith("<svg")
    assert client.get(f"/api/v1/disks/{did}/top").json()[0]["name"] == "a.zip"
    st = client.get("/api/v1/stats").json()
    assert st["disks"] == 1 and st["files"] == 1
    assert client.delete(f"/api/v1/disks/{did}").json() == {"ok": True}
    assert client.get(f"/api/v1/disks/{did}").status_code == 404
    assert client.get("/api/v1/search", params={"q": "a.zip"}).json()["total"] == 0


def test_ingest_refus(client):
    assert client.post("/api/v1/ingest", json=rapport(), headers={"Authorization": "Bearer faux"}).status_code == 401
    bad = rapport(serial="")
    bad["partitions"][0]["fsuuid"] = ""
    assert client.post("/api/v1/ingest", json=bad, headers=H).status_code == 422
    assert client.post("/api/v1/ingest", json={"version": 2}, headers=H).status_code == 422


def test_passerelle(client):
    nu = TestClient(client.main.app)           # sans en-tête de passerelle ni session
    assert nu.get("/api/stats").status_code == 401
    assert nu.get("/api/stats", headers={"X-Kisk-Cle": "faux"}).status_code == 401
    assert nu.get("/api/stats", headers={"X-Kisk-Cle": "secret"}).status_code == 200
    assert nu.get("/api/health").status_code == 200
    assert nu.get("/api/scanner/kisk-scan.py").status_code == 200
    assert nu.get("/api/scanner/autre.sh").status_code == 401                 # seuls les deux scanners sont publics
    assert nu.get("/api/scanner/autre.sh", headers={"X-Kisk-Cle": "secret"}).status_code == 404


def test_alias_1x_et_v1(client):
    """Chemins 1.x (/api/disks, /api/search, /api/config…) servis pendant la 1.5 avec l'en-tête Deprecation."""
    r = client.post("/api/ingest", json=rapport(), headers=H)
    assert r.status_code == 200 and r.headers["deprecation"] == "true"
    did = r.json()["disk_id"]
    for p in ("/api/disks", f"/api/disks/{did}", f"/api/disks/{did}/tree", "/api/stats", "/api/tags", "/api/config"):
        a = client.get(p)
        assert a.status_code == 200 and a.headers["deprecation"] == "true", p
        assert client.get(p.replace("/api/", "/api/v1/").replace("/v1/config", "/v1/instance")).json() == a.json(), p
    assert "deprecation" not in client.get("/api/v1/disks").headers
    assert client.get("/api/v1/instance").json() == {"url": "https://kisk.example", "version": client.main.VERSION}
    assert client.get("/api/v1/inconnu").status_code == 404
