# SPDX-License-Identifier: AGPL-3.0-or-later
"""NAS fictifs de la démonstration (nas.example, 192.0.2.x) : le contenu passe par l'import (/api/v1/ingest, format NAS),
puis, si le dossier de données de l'instance locale est connu (KISK_DATA), ce que seul un vrai NAS fournirait (liste,
accès, identité, relevés) est écrit dans sa base. Aucune connexion à un NAS."""
import gzip
import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

TO = 10**12


def _iso(h=0.0):
    return (datetime.now().astimezone() - timedelta(hours=h)).isoformat(timespec="seconds")


def _photos():
    e = []
    for an in range(2018, 2027):
        for mois in (3, 7, 12):
            d = f"{an}/{an}-{mois:02d}"
            t = int(datetime(an, mois, 14, 10).timestamp())
            e += [[f"{d}/IMG_{an % 100}{mois:02d}_{i:04d}.JPG", 0, 3_800_000 + i * 21_377, t + i * 60] for i in range(1, 41)]
            e += [[f"{d}/VID_{an % 100}{mois:02d}_{i:04d}.MP4", 0, 310_000_000 + i * 9_000_000, t + i * 900] for i in range(1, 4)]
    return e


def _documents():
    t = int(datetime(2026, 2, 3, 9).timestamp())
    e = [[f"Invoices/{an}/invoice-{an}-{i:03d}.pdf", 0, 180_000 + i * 911, t - (2026 - an) * 31_000_000] for an in range(2021, 2027) for i in range(1, 25)]
    e += [[f"Manuals/{n}.pdf", 0, 6_400_000, t] for n in ("router", "printer", "camera", "washing-machine")]
    return e + [["Projects/house/plan.dwg", 0, 48_000_000, t], ["Projects/house/budget.xlsx", 0, 96_000, t], ["readme.txt", 0, 2_100, t]]


def _videos():
    t = int(datetime(2025, 8, 9, 20).timestamp())
    return [[f"{g}/{g.lower()}-{i:02d}.mkv", 0, 4_200_000_000 + i * 130_000_000, t + i * 86_400] for g in ("Family", "Travel", "Concerts") for i in range(1, 19)]


def _envoyer(client_post, adresse, nom, parts, hote="demo-pc"):
    rap = {"version": 1, "host": hote, "scanned_at": _iso(30), "duration_s": 212.4, "nas": {"adresse": adresse, "nom": nom},
           "partitions": [{"proto": p, "partage": n, "size": t, "used": u, "errors": 0, "entries": e} for p, n, t, u, e in parts]}
    return client_post(gzip.compress(json.dumps(rap).encode()))["disk_id"]


def charger(client_post, donnees: str | None) -> list[int]:
    """`client_post(corps gzip) -> réponse JSON de /api/v1/ingest`. Rend les identifiants des NAS."""
    a = _envoyer(client_post, "nas.example", "Office NAS", [
        ("smb", "photos", 16 * TO, 9.4 * TO, _photos()), ("smb", "documents", 16 * TO, 9.4 * TO, _documents()),
        ("smb", "videos", 24 * TO, 21.6 * TO, _videos())])
    b = _envoyer(client_post, "192.0.2.21", "Workshop NAS", [("nfs", "/export/archive", 8 * TO, 2.1 * TO, _documents())])
    if donnees:
        _completer(Path(donnees) / "kisk.sqlite", a)
    return [a, b]


def _completer(base: Path, a: int) -> None:
    con = sqlite3.connect(base, timeout=30)
    con.execute("PRAGMA foreign_keys=ON")
    with con:
        etat = {"smb": {"ok": True, "version": 3}, "nfs": {"ok": True, "version": 4}}
        plan = {"actif": True, "frequence": "semaine", "jour": 6, "heure": "03:00"}
        con.execute("UPDATE disks SET location='Rack, shelf 2', color='#2f7fd8', tags='[\"home\"]', last_scan=?, last_host='kisk' WHERE id=?",
                    (_iso(2), a))
        con.execute("UPDATE nas SET smb=1, nfs=1, utilisateur='kisk-reader', identite='7d1f0c52-9a3b-4e44-8c1e-2b6f0a9d3e71',"
                    " identite_vue='7d1f0c52-9a3b-4e44-8c1e-2b6f0a9d3e71', protection='chiffree', liste_le=?, liste_etat=?, planif=?, planif_dernier=? WHERE disk_id=?",
                    (_iso(1), json.dumps(etat), json.dumps(plan), _iso(), a))
        def part(proto, nom, com, acces="ok", cle=None, choisi=1, taille=16 * TO, utilise=int(9.4 * TO), present=1, version=0, special=0, bilan=None):
            r = con.execute("SELECT partition_id FROM partages WHERE disk_id=? AND proto=? AND nom=?", (a, proto, nom)).fetchone()
            if r:
                pid = r[0]
            else:
                num = con.execute("SELECT MAX(number)+1 FROM partitions WHERE disk_id=?", (a,)).fetchone()[0]
                pid = con.execute("INSERT INTO partitions(disk_id, number, device, fstype, fslabel, size, used) VALUES (?,?,?,?,?,?,?)",
                                  (a, num, proto, proto, nom, taille, utilise)).lastrowid
                con.execute("INSERT INTO partages(partition_id, disk_id, proto, nom) VALUES (?,?,?,?)", (pid, a, proto, nom))
            con.execute("UPDATE partages SET commentaire=?, acces=?, acces_detail=?, choisi=?, present=?, version=?, special=?, origine='serveur' WHERE partition_id=?",
                        (com, acces, json.dumps({"cle": cle, "params": {"objet": nom}} if cle else {}), choisi, present, version, special, pid))
            if bilan is not None:
                av = json.loads(con.execute("SELECT bilan FROM partages WHERE partition_id=?", (pid,)).fetchone()[0])
                con.execute("UPDATE partages SET releve_le=?, bilan=? WHERE partition_id=?", (_iso(2), json.dumps({**av, "source": "kisk", **bilan}), pid))
            return pid
        photos = part("smb", "photos", "Family pictures since 2018", bilan={"duree_s": 74, "ignores": 3, "exclus": 212})
        docs = part("smb", "documents", "Invoices, manuals, projects", bilan={"duree_s": 9, "erreurs": 2})
        part("smb", "videos", "Family films and concerts", bilan={"duree_s": 21, "limites": ["profondeur"]})
        backups = part("smb", "backups", "Workstation backups")
        part("smb", "accounting", "Restricted", "refuse", "nas.refuse", choisi=0, taille=0, utilise=0)
        part("nfs", "/export/media", "", version=4, choisi=0, taille=24 * TO, utilise=int(21.6 * TO))
        def releve(pid, etat, apres=0.0, detail=None, fin=None):
            con.execute("INSERT INTO releves(partition_id, disk_id, etat, origine, demandeur, cree, apres, essais, debut, fin, detail) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (pid, a, etat, "manuel", "kisk-admin", _iso(2), apres, 1, _iso(2) if etat != "attente" else None, fin, json.dumps(detail or {})))
        # la file du serveur refermerait un relevé « en cours » qu'elle n'exécute pas : celui de la démonstration reste
        con.execute("CREATE TRIGGER IF NOT EXISTS demo BEFORE UPDATE ON releves WHEN OLD.etat='en_cours' AND NEW.etat='echec' BEGIN SELECT RAISE(IGNORE); END")
        releve(photos, "ok", fin=_iso(2))
        releve(docs, "ok", fin=_iso(2))
        releve(backups, "en_cours")
    con.close()

