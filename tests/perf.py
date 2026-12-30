# SPDX-License-Identifier: AGPL-3.0-or-later
"""Mesure : import d'un disque synthétique de N fichiers (python tests/perf.py 100), recherche, arborescence."""
import os
import resource
import shutil
import sys
import tempfile
import time

os.environ["KISK_DATA"] = tempfile.mkdtemp(prefix="kisk-perf-")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from app import db, ingest

db.init()
n = int(sys.argv[1]) if len(sys.argv) > 1 else 100
ent = []
for a in range(n):
    ent.append([f"dossier{a}", 1, 0, 1])
    for b in range(100):
        ent.append([f"dossier{a}/sous{b}", 1, 0, 1])
        for c in range(100):
            ent.append([f"dossier{a}/sous{b}/photo_{c}.jpg", 0, 123456, 1700000000])
rep = {"version": 1, "host": "x", "disk": {"serial": "P1", "size": 1, "transport": "usb"},
       "partitions": [{"number": 1, "fsuuid": "u", "entries": ent}]}
del ent
t = time.time(); r = ingest.ingest(rep)
print(r, f"import {time.time()-t:.1f}s", "RSS max Mo", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024)
from app.main import app
from fastapi.testclient import TestClient

c = TestClient(app)
t = time.time(); j = c.get("/api/search", params={"q": "photo_42"}).json(); print("recherche", j["total"], f"{time.time()-t:.2f}s")
t = time.time(); j = c.get("/api/disks/1/tree", params={"path": "/dossier7/sous3"}).json(); print("arbo", len(j["entries"]), f"{time.time()-t:.3f}s")
print("base Mo", os.path.getsize(os.environ["KISK_DATA"] + "/kisk.sqlite") // 2**20)
shutil.rmtree(os.environ["KISK_DATA"])
