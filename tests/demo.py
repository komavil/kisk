# SPDX-License-Identifier: AGPL-3.0-or-later
"""Charge des disques de démonstration dans un kisk local : le scanner réel (scan_disk) parcourt des dossiers
locaux présentés comme des partitions déjà montées. Usage : python tests/demo.py http://127.0.0.1:8099 JETON
Puis des NAS fictifs (demo_nas.py), complets si KISK_DATA est le dossier de données de l'instance locale."""
import gzip
import importlib.util
import json
import os
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("ks", Path(__file__).resolve().parents[1] / "scanner/kisk-scan.py")
ks = importlib.util.module_from_spec(spec); spec.loader.exec_module(ks)
ks.socket.gethostname = lambda: "demo-pc"   # nom d'hôte neutre dans les captures
DEMO = [
    {"name": "sdb", "tran": "usb", "rm": False, "rota": True, "size": 2000398934016, "vendor": "WD", "model": "My Passport 25E2",
         "serial": "575833314141", "children": [{"name": "sdb1", "type": "part", "fstype": "exfat", "label": "DOCS",
         "uuid": "1A2B-3C4D", "size": 2000397795328, "mountpoint": "/usr/share/doc"}]},
    {"name": "sdc", "tran": "usb", "rm": True, "rota": False, "size": 64023257088, "vendor": "SanDisk", "model": "Ultra Fit",
         "serial": "4C530001230918115462", "children": [{"name": "sdc1", "type": "part", "fstype": "vfat", "label": "CLE64",
         "uuid": "5E6F-7A8B", "size": 64021626880, "mountpoint": "/usr/lib/python3"}]},
    {"name": "mmcblk0", "tran": "", "rm": True, "rota": False, "size": 127865454592, "vendor": "", "model": "SD128",
         "serial": "0x1234abcd", "children": [{"name": "mmcblk0p1", "type": "part", "fstype": "exfat", "label": "CAMERA",
         "uuid": "9C8D-7E6F", "size": 127864406016, "mountpoint": "/usr/share/icons"}]},
    {"name": "sdd", "tran": "usb", "rm": False, "rota": False, "size": 1000204886016, "vendor": "Samsung", "model": "Portable SSD T7",
         "serial": "S5SXNG0R123456", "children": [{"name": "sdd1", "type": "part", "fstype": "ext4", "label": "WORK",
         "uuid": "0b8e3f1c-55aa-4d1e-9c1b-7f3e2a1d9c00", "size": 1000203837440,
         "mountpoint": "/usr/share/fonts"}]},
]
srv, tok = sys.argv[1], sys.argv[2]
for d in DEMO:
    d["type"] = "disk"
    rep = ks.scan_disk(d)
    print(ks.send(srv, tok, gzip.compress(json.dumps(rep).encode()), None))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import demo_nas  # noqa: E402
print(demo_nas.charger(lambda corps: ks.send(srv, tok, corps, None), os.environ.get("KISK_DATA")))
