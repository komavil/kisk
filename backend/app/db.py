# SPDX-License-Identifier: AGPL-3.0-or-later
"""kisk — base SQLite : disques, partitions, fichiers (index plein texte trigram), scans.

Comptes, réglages d'accès, audit… : tables du socle dans <données>/socle.sqlite (main.py). Les tables 1.x
`reglages` et `comptes_locaux` d'une base 1.4 restent en place, lues une fois par main.migrer_1x."""
from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from ksocle.admin.messages import Refus

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS disks (
  id INTEGER PRIMARY KEY,
  code TEXT UNIQUE NOT NULL,
  uid TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL DEFAULT '',
  vendor TEXT NOT NULL DEFAULT '',
  model TEXT NOT NULL DEFAULT '',
  serial TEXT NOT NULL DEFAULT '',
  transport TEXT NOT NULL DEFAULT 'autre',
  kind TEXT NOT NULL DEFAULT 'autre',
  size INTEGER NOT NULL DEFAULT 0,
  used INTEGER NOT NULL DEFAULT 0,
  file_count INTEGER NOT NULL DEFAULT 0,
  dir_count INTEGER NOT NULL DEFAULT 0,
  location TEXT NOT NULL DEFAULT '',
  notes TEXT NOT NULL DEFAULT '',
  tags TEXT NOT NULL DEFAULT '[]',
  color TEXT,
  first_seen TEXT NOT NULL,
  last_scan TEXT,
  last_host TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS partitions (
  id INTEGER PRIMARY KEY,
  disk_id INTEGER NOT NULL REFERENCES disks(id) ON DELETE CASCADE,
  number INTEGER NOT NULL DEFAULT 0,
  device TEXT NOT NULL DEFAULT '',
  fstype TEXT NOT NULL DEFAULT '',
  fslabel TEXT NOT NULL DEFAULT '',
  fsuuid TEXT NOT NULL DEFAULT '',
  size INTEGER NOT NULL DEFAULT 0,
  used INTEGER NOT NULL DEFAULT 0,
  file_count INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS files (
  id INTEGER PRIMARY KEY,
  disk_id INTEGER NOT NULL REFERENCES disks(id) ON DELETE CASCADE,
  partition_id INTEGER NOT NULL REFERENCES partitions(id) ON DELETE CASCADE,
  path TEXT NOT NULL,
  parent TEXT NOT NULL,
  name TEXT NOT NULL,
  is_dir INTEGER NOT NULL,
  size INTEGER NOT NULL DEFAULT 0,
  mtime INTEGER,
  category TEXT,
  child_count INTEGER
);
CREATE INDEX IF NOT EXISTS files_parent ON files(partition_id, parent);
CREATE INDEX IF NOT EXISTS files_disk ON files(disk_id);
CREATE VIRTUAL TABLE IF NOT EXISTS files_fts USING fts5(
  name, content='files', content_rowid='id', tokenize='trigram'
);
-- Index plein texte alimenté en bloc par ingest.py / vidé avant suppression (pas de trigger : ×6 plus lent).
DROP TRIGGER IF EXISTS files_ai;
DROP TRIGGER IF EXISTS files_ad;
CREATE TABLE IF NOT EXISTS scans (
  id INTEGER PRIMARY KEY,
  disk_id INTEGER NOT NULL REFERENCES disks(id) ON DELETE CASCADE,
  at TEXT NOT NULL,
  host TEXT NOT NULL DEFAULT '',
  file_count INTEGER NOT NULL DEFAULT 0,
  bytes INTEGER NOT NULL DEFAULT 0,
  duration_s REAL NOT NULL DEFAULT 0,
  errors INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS scans_disk ON scans(disk_id, at);
-- NAS : un NAS est une ligne de disks (kind « nas »), chacun de ses partages une ligne de partitions ; leurs fichiers
-- sont dans files / files_fts comme ceux d'un disque. Le mot de passe SMB n'est pas ici : secrets/<secret>, scellé.
CREATE TABLE IF NOT EXISTS nas (
  disk_id INTEGER PRIMARY KEY REFERENCES disks(id) ON DELETE CASCADE,
  adresse TEXT NOT NULL UNIQUE,
  smb INTEGER NOT NULL DEFAULT 0,
  nfs INTEGER NOT NULL DEFAULT 0,
  smb_port INTEGER NOT NULL DEFAULT 0,
  nfs_port INTEGER NOT NULL DEFAULT 0,
  mountd_port INTEGER NOT NULL DEFAULT 0,
  utilisateur TEXT NOT NULL DEFAULT '',
  domaine TEXT NOT NULL DEFAULT '',
  secret TEXT NOT NULL,
  masquer_admin INTEGER NOT NULL DEFAULT 1,
  identite TEXT,
  identite_vue TEXT,
  protection TEXT NOT NULL DEFAULT '',
  exclusions TEXT NOT NULL DEFAULT '[]',
  profondeur INTEGER NOT NULL DEFAULT 32,
  max_entrees INTEGER NOT NULL DEFAULT 1000000,
  duree_min INTEGER NOT NULL DEFAULT 360,
  planif TEXT NOT NULL DEFAULT '{}',
  planif_dernier TEXT,
  liste_le TEXT,
  liste_etat TEXT NOT NULL DEFAULT '{}',
  mdp_refuse INTEGER NOT NULL DEFAULT 0,
  mdp_requis INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS partages (
  partition_id INTEGER PRIMARY KEY REFERENCES partitions(id) ON DELETE CASCADE,
  disk_id INTEGER NOT NULL REFERENCES disks(id) ON DELETE CASCADE,
  proto TEXT NOT NULL,
  nom TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 0,
  commentaire TEXT NOT NULL DEFAULT '',
  special INTEGER NOT NULL DEFAULT 0,
  acces TEXT NOT NULL DEFAULT '',
  acces_detail TEXT NOT NULL DEFAULT '',
  present INTEGER NOT NULL DEFAULT 1,
  choisi INTEGER NOT NULL DEFAULT 0,
  origine TEXT NOT NULL DEFAULT 'serveur',
  releve_le TEXT,
  bilan TEXT NOT NULL DEFAULT '{}',
  UNIQUE (disk_id, proto, nom)
);
CREATE TABLE IF NOT EXISTS releves (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  partition_id INTEGER NOT NULL REFERENCES partitions(id) ON DELETE CASCADE,
  disk_id INTEGER NOT NULL REFERENCES disks(id) ON DELETE CASCADE,
  etat TEXT NOT NULL,
  origine TEXT NOT NULL,
  demandeur TEXT NOT NULL DEFAULT '',
  cree TEXT NOT NULL,
  apres REAL NOT NULL DEFAULT 0,
  essais INTEGER NOT NULL DEFAULT 0,
  debut TEXT,
  fin TEXT,
  detail TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS releves_etat ON releves(etat, id);
CREATE INDEX IF NOT EXISTS releves_partition ON releves(partition_id, id);
"""

_lock = threading.Lock()
ATTENTE = 20                                            # secondes, requêtes de l'interface
ATTENTE_LONGUE = 600                                    # import d'un scanner, file des relevés


def somme(expr: str) -> str:
    """Somme bornée : SUM() d'entiers s'arrête en erreur au-delà de 2^63 (un fichier creux peut annoncer 4 Eio)."""
    return f"CAST(MIN(TOTAL({expr}), 4e18) AS INTEGER)"


def purge_fts(con: sqlite3.Connection, disk_id: int) -> None:
    """Retire de l'index plein texte les fichiers d'un disque (à appeler AVANT de supprimer ses lignes)."""
    con.execute("INSERT INTO files_fts(files_fts, rowid, name) SELECT 'delete', id, name FROM files WHERE disk_id=?",
                (disk_id,))


def fill_fts(con: sqlite3.Connection, disk_id: int) -> None:
    con.execute("INSERT INTO files_fts(rowid, name) SELECT id, name FROM files WHERE disk_id=?", (disk_id,))


def purge_fts_partition(con: sqlite3.Connection, partition_id: int) -> None:
    con.execute("INSERT INTO files_fts(files_fts, rowid, name) SELECT 'delete', id, name FROM files"
                " WHERE partition_id=?", (partition_id,))


def fill_fts_partition(con: sqlite3.Connection, partition_id: int) -> None:
    con.execute("INSERT INTO files_fts(rowid, name) SELECT id, name FROM files WHERE partition_id=?", (partition_id,))


def recalculer_nas(con: sqlite3.Connection, disk_id: int) -> None:
    """Totaux d'un NAS d'après ses partages. Deux partages de même taille totale sont sur le même volume : la place
    n'est comptée qu'une fois."""
    con.execute(
        "UPDATE disks SET"
        f" file_count=(SELECT {somme('file_count')} FROM partitions WHERE disk_id=:d),"
        " dir_count=(SELECT COUNT(*) FROM files WHERE disk_id=:d AND is_dir=1),"
        f" size=(SELECT {somme('t')} FROM (SELECT DISTINCT size t FROM partitions WHERE disk_id=:d)),"
        f" used=(SELECT {somme('u')} FROM (SELECT MAX(used) u FROM partitions WHERE disk_id=:d GROUP BY"
        " CASE WHEN size>0 THEN size ELSE -id END))"
        " WHERE id=:d", {"d": disk_id})


def db_path() -> Path:
    return Path(os.environ.get("KISK_DATA", "/data")) / "kisk.sqlite"


def connect() -> sqlite3.Connection:
    p = db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p, timeout=30, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


def init() -> None:
    (db_path().parent / "releves").mkdir(mode=0o700, parents=True, exist_ok=True)
    with connect() as con:
        con.executescript(SCHEMA)


@contextmanager
def tx(attacher: Path | None = None, attente: float = ATTENTE):
    """Transaction d'écriture sérialisée (SQLite = un seul écrivain) ; `attacher` : base jointe sous le nom « rel ».
    L'enregistrement d'un très gros relevé tient le verrou une minute ou plus : au-delà d'`attente`, refus clair (503)."""
    if not _lock.acquire(timeout=attente):
        raise Refus(503, "nas.enregistrement")
    try:
        con = connect()
        try:
            if attacher is not None:
                con.execute("ATTACH DATABASE ? AS rel", (str(attacher),))
            con.execute("BEGIN IMMEDIATE")
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()
    finally:
        _lock.release()


@contextmanager
def ro():
    con = connect()
    try:
        yield con
    finally:
        con.close()

