# SPDX-License-Identifier: AGPL-3.0-or-later
"""kisk-ctl (installé dans l'image : /usr/local/bin/kisk-ctl) : secours du compte administrateur.

    docker exec kisk kisk-ctl enroll-code [--new]
    docker exec kisk kisk-ctl reset-admin
    docker exec kisk kisk-ctl version
"""
import os
import sys
from pathlib import Path

from ksocle.admin.ctl import secours

# app.main n'est jamais importé ici : il ouvrirait et migrerait les bases, dans une commande au délai court
if __name__ == "__main__":
    sys.exit(secours("kisk", str(Path(__file__).with_name("main.py")), donnees=os.environ.get("KISK_DATA", "")))
