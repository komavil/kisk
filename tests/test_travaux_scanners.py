# SPDX-License-Identifier: AGPL-3.0-or-later
"""Mise en service d'une mise à jour de l'appliance, vue par l'import des scanners et la file des NAS : pause posée par le
moteur root (KISK_PAUSE), refus clair avant de recevoir le rapport, scanners qui renvoient le même rapport."""
import http.server
import importlib.util
import io
import json
import re
import shutil
import subprocess
import threading
import time
import urllib.error
from pathlib import Path

import pytest

from test_api import client  # noqa: F401  (fixture client)

RACINE = Path(__file__).resolve().parents[1]


@pytest.fixture
def pause(client, tmp_path, monkeypatch):  # noqa: F811
    from app import main
    from ksocle.appliance import travaux
    f = tmp_path / "pause.json"
    monkeypatch.setattr(travaux, "_dossier", tmp_path / "travaux")
    monkeypatch.setattr(travaux, "_pause", str(f))

    def poser(oui=True):
        if oui:
            f.write_text(json.dumps({"voie": "services", "fin": time.clock_gettime(time.CLOCK_BOOTTIME) + 60}))
        else:
            f.unlink()
    return main, travaux, poser


def test_import_refuse_puis_repris(pause, monkeypatch):
    from fastapi.testclient import TestClient
    main, travaux, poser = pause
    vus = []
    monkeypatch.setattr(main, "parse_body", lambda c, n: {})
    monkeypatch.setattr(main, "ingest", lambda rep: vus.append([p.name.split("-")[0] for p in travaux._dossier.iterdir()]) or
                        {"code": "x", "files": 0, "dirs": 0, "created": False})
    c = TestClient(main.app, base_url="https://testserver")
    e = {"Authorization": "Bearer t0k"}
    poser()
    r = c.post("/api/v1/ingest", content=b"{}", headers=e)
    assert r.status_code == 503 and r.headers["retry-after"] == "60" and "réessayer" in r.json()["detail"] and not vus
    assert not main.IMPORT_EN_COURS.locked()
    poser(False)
    assert c.post("/api/v1/ingest", content=b"{}", headers=e).status_code == 200 and vus == [["import"]]
    assert list(travaux._dossier.iterdir()) == [] and not main.IMPORT_EN_COURS.locked()


def test_import_en_echec_ne_laisse_pas_d_annonce(pause, monkeypatch):
    from fastapi.testclient import TestClient
    main, travaux, poser = pause
    monkeypatch.setattr(main, "parse_body", lambda c, n: (_ for _ in ()).throw(ValueError("rapport illisible")))
    c = TestClient(main.app, base_url="https://testserver")
    assert c.post("/api/v1/ingest", content=b"{}", headers={"Authorization": "Bearer t0k"}).status_code == 422
    assert list(travaux._dossier.iterdir()) == [] and not main.IMPORT_EN_COURS.locked()


# ------------------------------------------------------------------------------------------ scanners
@pytest.fixture
def serveur():
    """Serveur kisk factice : répond la suite de codes donnée, puis 200."""
    codes, recus = [], []

    class G(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            recus.append(self.rfile.read(int(self.headers["content-length"])))
            code = codes.pop(0) if codes else 200
            if code == "coupe":
                self.connection.close()
                return
            self.send_response(code)
            if code in (429, 503):
                self.send_header("Retry-After", "1")
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"code": "HDD-0001", "files": 1, "dirs": 0, "created": true}')

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), G)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}", codes, recus
    s.shutdown()
    s.server_close()


@pytest.fixture
def scan(monkeypatch):
    spec = importlib.util.spec_from_file_location("kisk_scan_envoi", RACINE / "scanner/kisk-scan.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.attentes = []
    monkeypatch.setattr(m.time, "sleep", m.attentes.append)
    return m


def test_scanner_linux_renvoie_le_rapport(serveur, scan):
    url, codes, recus = serveur
    codes += [503, "coupe", 502, 429]
    assert scan.send(url, "j", b"rapport", None)["code"] == "HDD-0001"
    assert recus == [b"rapport"] * 5 and scan.attentes == [1, 15, 15, 1]
    codes += [503] * 50
    with pytest.raises(SystemExit, match="HTTP 503"):
        scan.send(url, "j", b"rapport", None)
    assert len(recus) == 5 + scan.ESSAIS + 1


def test_scanner_linux_n_insiste_pas_sur_une_vraie_erreur(serveur, scan):
    url, codes, recus = serveur
    codes += [401]
    with pytest.raises(SystemExit, match="HTTP 401"):
        scan.send(url, "j", b"x", None)
    with pytest.raises(SystemExit, match="injoignable"):
        scan.send("https://nom-inconnu.invalid", "j", b"x", None)
    assert len(recus) == 1 and scan.attentes == []


@pytest.mark.skipif(not shutil.which("pwsh"), reason="pwsh absent")
def test_scanner_windows_renvoie_le_rapport(serveur):
    url, codes, recus = serveur
    codes += [503, 429]
    f = re.search(r"(?ms)^function Send-Report.*?^}", (RACINE / "scanner/kisk-scan.ps1").read_text(encoding="utf-8-sig"))[0]
    script = f"$Server='{url}'; $Token='j'; $Version='x'; function Write-Info($m) {{ [Console]::Error.WriteLine($m) }}\n{f}\n" \
             "(Send-Report ([Text.Encoding]::UTF8.GetBytes('rapport'))).code; " \
             "try { Send-Report ([Text.Encoding]::UTF8.GetBytes('faux')) } catch { 'refus' }"
    # deux premiers envois retardés, réussite, puis 401 : refus immédiat
    codes += [200, 401]
    p = subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, timeout=100)
    assert p.stdout.split() == ["HDD-0001", "refus"], p.stdout + p.stderr
    assert recus == [b"rapport"] * 3 + [b"faux"]


@pytest.mark.parametrize("valeur", ["Wed, 21 Oct 2026 07:28:00 GMT", "\u00b2", "9" * 5000])
def test_retry_after_illisible_ne_perd_pas_l_inventaire(monkeypatch, scan, valeur):
    """502 d'un mandataire avec un Retry-After quelconque : 15 s, comme s'il n'y en avait pas."""
    m, codes = scan, [502, 200]

    def ouvrir(req, timeout):
        if codes.pop(0) == 502:
            raise urllib.error.HTTPError(req.full_url, 502, "x", {"Retry-After": valeur}, io.BytesIO(b""))
        return io.BytesIO(b'{"code": "HDD-0001"}')
    monkeypatch.setattr(m.urllib.request, "build_opener", lambda *a: type("O", (), {"open": staticmethod(ouvrir)}))
    assert m.send("http://essai", "t0k", b"{}", None) == {"code": "HDD-0001"} and m.attentes == [15]


def test_redirection_refusee_jeton_jamais_renvoye(scan):
    vus = []

    class G(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            vus.append(self.path)
            self.rfile.read(int(self.headers["content-length"]))
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{s.server_port}/ailleurs")
            self.end_headers()

        def do_GET(self):
            vus.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), G)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        with pytest.raises(SystemExit, match="302"):
            scan.send(f"http://127.0.0.1:{s.server_port}", "t0k", b"{}", None)
    finally:
        s.shutdown()
        s.server_close()
    assert vus == ["/api/v1/ingest"]


def test_rapport_recu_trop_lentement(pause, monkeypatch):
    from fastapi.testclient import TestClient
    main, travaux, poser = pause
    monkeypatch.setattr(main, "RECEPTION_MAX", -1)      # déjà dépassée : même un client muet est coupé
    c = TestClient(main.app, base_url="https://testserver")
    assert c.post("/api/v1/ingest", content=b"{}", headers={"Authorization": "Bearer t0k"}).status_code == 408
    assert list(travaux._dossier.iterdir()) == [] and not main.IMPORT_EN_COURS.locked()
