# SPDX-License-Identifier: AGPL-3.0-or-later
"""Langue de l'interface (static/i18n.js) : chaque texte français passé à t()/tp()/plural() dans app.js et nas.js, et chaque
texte marqué data-i18n dans index.html, a sa traduction anglaise ; chaque message d'erreur de kisk (detail des
réponses HTTP de main.py, en français) est couvert par ERREURS_EN ; aucune traduction ne contient de français.
Administration commune : chaque clé t('…') de socle/socle.js et des écrans de kisk existe en français et en anglais
(socle/i18n.js + noyau.js) ; les messages du serveur du socle arrivent déjà dans la langue demandée ({detail, key})."""
import ast
import json
import re
from html.parser import HTMLParser
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1] / "backend" / "app"
STATIC = RACINE / "static"
# écrans communs (socle/) : ceux de ksocle, copie figée app/_vendor, servis sous /socle/
import ksocle  # noqa: E402
SOCLE = Path(ksocle.chemin_web()) / "socle"
LIT = r"'((?:[^'\\\n]|\\.)*)'"


def _js(s: str) -> str:
    """Décode les échappements d'un littéral JS entre apostrophes (\\', \\\\, \\n, \\uXXXX)."""
    return re.sub(r"\\(u[0-9a-fA-F]{4}|.)", lambda m: chr(int(m[1][1:], 16)) if m[1][0] == "u" and len(m[1]) == 5
                  else {"n": "\n", "t": "\t"}.get(m[1], m[1]), s)


def _bloc(nom: str):
    src = (STATIC / "i18n.js").read_text(encoding="utf-8")
    m = re.search(rf"/\*<{nom}>\*/(.*?)/\*</{nom}>\*/", src, re.DOTALL)
    assert m, f"bloc {nom} introuvable dans i18n.js"
    return json.loads(m[1])


def cles_js() -> set[str]:
    cles = set()
    for f in ("i18n.js", "app.js", "nas.js"):
        src = (STATIC / f).read_text(encoding="utf-8")
        cles.update(_js(m) for m in re.findall(r"(?<![\w.$])t\(\s*" + LIT, src) if not re.fullmatch(r"[a-z]+(\.[\w]+)+", _js(m)))
        for m in re.finditer(r"(?<![\w.$])(?:tp|plural)\([^'\"]*?,\s*" + LIT + r"\s*,\s*" + LIT, src):
            cles.update((_js(m[1]), _js(m[2])))
    return cles


class _Html(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cles, self._pile = set(), []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        for nom in (a.get("data-i18n-attr") or "").split():
            if a.get(nom):
                self.cles.add(a[nom])
        self._pile.append("data-i18n" in a)
        self._txt = ""

    def handle_data(self, data):
        if self._pile and self._pile[-1]:
            self.cles.add(data.strip())

    def handle_endtag(self, tag):
        if self._pile:
            self._pile.pop()


def cles_html() -> set[str]:
    p = _Html()
    p.feed((STATIC / "index.html").read_text(encoding="utf-8"))
    return {c for c in p.cles if c}


def messages_backend() -> list[str]:
    """detail des HTTPException / JSONResponse de main.py ; {X} = valeur variable."""
    def lit(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            return n.value
        if isinstance(n, ast.JoinedStr):
            return "".join(v.value if isinstance(v, ast.Constant) else "XYZ" for v in n.values)
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
            return (lit(n.left) or "XYZ") + (lit(n.right) or "XYZ")
        if isinstance(n, ast.Name) and n.id.isupper():
            return consts.get(n.id)
        return None

    out = []
    for f in ("main.py",):
        arbre = ast.parse((RACINE / f).read_text(encoding="utf-8"))
        consts = {t.id: n.value.value for n in arbre.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
                  for t in n.targets if isinstance(t, ast.Name)}
        for n in ast.walk(arbre):
            if not isinstance(n, ast.Call):
                continue
            nom = getattr(n.func, "id", getattr(n.func, "attr", ""))
            if nom in ("HTTPException", "Refus") and len(n.args) >= 2:
                arg = n.args[1]
            elif nom in ("ValueError", "TypeError") and f == "maj.py" and n.args:
                arg = n.args[0]
            elif nom in ("JSONResponse", "urlencode") and n.args and isinstance(n.args[0], ast.Dict):
                arg = next((v for k, v in zip(n.args[0].keys, n.args[0].values)
                            if isinstance(k, ast.Constant) and k.value in ("detail", "erreur")), None)
            else:
                continue
            m = lit(arg) if arg is not None else None
            if m is not None:
                out.append(m)
    return out


FRANCAIS = re.compile(r"[éèêëàâçùûôîïœ«»’]|\b(le|la|les|des|du|une|est|pour|avec|sans|aucun|aucune|disque|disques|fichier"
                      r"|fichiers|étiquette|dossier|connexion|réglages|mot de passe|compte|annuaire)\b", re.IGNORECASE)


def test_toutes_les_cles_ont_une_traduction():
    en = _bloc("en")
    manquantes = sorted((cles_js() | cles_html()) - set(en))
    assert not manquantes, "traductions anglaises manquantes :\n" + "\n".join(manquantes)


def test_traductions_sans_francais_et_parametres_conserves():
    en = _bloc("en")
    fautes = []
    for fr, anglais in en.items():
        if FRANCAIS.search(re.sub(r"\{\w+\}", " ", anglais)):
            fautes.append(f"français dans la traduction : {anglais!r}")
        if sorted(re.findall(r"\{\w+\}", fr)) != sorted(re.findall(r"\{\w+\}", anglais)):
            fautes.append(f"paramètres différents : {fr!r} -> {anglais!r}")
    assert not fautes, "\n".join(fautes)


def test_messages_du_backend_traduits():
    regles = [(re.compile("(?:" + r + ")"), en) for r, en in _bloc("erreurs")]
    msgs = messages_backend()
    assert len(msgs) >= 10
    # clé du catalogue de ksocle (« auth.humain_requis ») : traduite par le serveur, pas par ERREURS_EN
    msgs = [m for m in msgs if not re.fullmatch(r"[a-z]+\.[a-z_]+", m)]
    non_couverts = [m for m in msgs if m not in ("XYZ",) and not any(r.fullmatch(m) for r, _ in regles)]
    assert not non_couverts, "messages du backend sans traduction (ERREURS_EN) :\n" + "\n".join(non_couverts)
    for r, en in regles:
        assert not FRANCAIS.search(re.sub(r"\$\d", "", en)), f"français dans {en!r}"


def _dico(src: str, langue: str) -> set[str]:
    cles = set()
    # socle/i18n.js (1.5.1) : Object.assign(I18N.fr, socleTextes({…})) ; noyau.js : Object.assign(I18N.fr, {…})
    for m in re.finditer(r"Object\.assign\(I18N\." + langue + r", (?:\w+\()?\{(.*?)\n\}\)?\);", src, re.DOTALL):
        cles.update(re.findall(r"^\s*['\"]([\w.]+)['\"]\s*:", m[1], re.MULTILINE))
        cles.update(re.findall(r",\s*['\"]([\w.]+)['\"]\s*:", m[1]))
    return cles


def test_cles_du_socle_traduites():
    """Clés t('x.y') de socle/socle.js, de noyau.js et des écrans de kisk : présentes en français et en anglais."""
    src = (SOCLE / "i18n.js").read_text(encoding="utf-8") + (STATIC / "noyau.js").read_text(encoding="utf-8")
    fr, en = _dico(src, "fr"), _dico(src, "en")
    assert len(fr) > 300 and fr == en, sorted(fr ^ en)
    utilisees = set()
    for f in (SOCLE / "socle.js", STATIC / "noyau.js", STATIC / "app.js", STATIC / "nas.js"):
        js = f.read_text(encoding="utf-8")
        utilisees.update(m for m in re.findall(r"(?<![\w.$])(?:ts?|T|window\.t)\(\s*'([a-z]+(?:\.[\w]+)+)'", js))
        utilisees.update(m + ".1" for m in re.findall(r"(?<![\w.$])tn\(\s*'([a-z]+(?:\.[\w]+)+)'", js))
    # préfixe de clé composée (ksocle 0.5.0 : t('sec.d_' + id)) : au moins une clé de ce préfixe dans les deux langues
    manquantes = sorted(k for k in utilisees - fr if not (k.endswith("_") and any(x.startswith(k) for x in fr)))
    assert not manquantes, "clés absentes de socle/i18n.js et noyau.js :\n" + "\n".join(manquantes)
