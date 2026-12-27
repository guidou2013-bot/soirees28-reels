"""publish.yml lu tel quel (10/12/2026) : l'etape d'attente tourne-t-elle quand il faut ?

On evalue la vraie condition `if:` des etapes, avec un mini-evaluateur d'expressions GitHub
(seuls ==, !=, ||, &&, !, parentheses, chaines et chemins de contexte sont acceptes : toute
autre syntaxe fait echouer le test plutot que de deviner).
Lancer depuis la racine du depot :  python -m unittest tests.test_workflow_conditions -v
"""
import re
import unittest
from pathlib import Path

import yaml

RACINE = Path(__file__).resolve().parent.parent
JETON = re.compile(r"\s+|'(?:[^']|'')*'|==|!=|\|\||&&|!|\(|\)|[A-Za-z_][A-Za-z0-9_.\-]*")


def evaluer(expr, contexte):
    """Evalue une expression GitHub Actions (sous-ensemble) ; `contexte` = chemins a plat."""
    expr = expr.strip()
    if expr.startswith("${{") and expr.endswith("}}"):
        expr = expr[3:-2]
    morceaux, pos = [], 0
    while pos < len(expr):
        m = JETON.match(expr, pos)
        if not m:
            raise ValueError(f"syntaxe non geree a la position {pos} : {expr!r}")
        j = m.group(0)
        pos = m.end()
        if j.isspace():
            continue
        if j.startswith("'"):
            morceaux.append(repr(j[1:-1].replace("''", "'")))
        elif j in ("==", "!="):
            morceaux.append(j)
        elif j == "||":
            morceaux.append(" or ")
        elif j == "&&":
            morceaux.append(" and ")
        elif j == "!":
            morceaux.append(" not ")
        elif j in "()":
            morceaux.append(j)
        elif j in ("true", "false", "null"):
            morceaux.append({"true": "True", "false": "False", "null": "None"}[j])
        else:
            if expr[pos:].lstrip().startswith("("):
                raise ValueError(f"appel de fonction non gere : {j}(")
            morceaux.append(repr(contexte.get(j)))  # chemin absent = null, comme chez GitHub
    # eval sur une chaine construite ICI a partir de jetons filtres : litteraux passes par repr(),
    # operateurs de comparaison et booleens, parentheses ; aucun nom, aucun builtin. Fichier de test local.
    return bool(eval("".join(morceaux), {"__builtins__": {}}, {}))


def contexte(evenement, **entrees):
    c = {"github.event_name": evenement}
    for nom, val in entrees.items():
        c[f"inputs.{nom}"] = val
        c[f"github.event.inputs.{nom}"] = val
    return c


# workflow_dispatch : GitHub remplit les entrees absentes avec leur valeur par defaut ("0")
CRON = contexte("schedule")
MANUEL_SANS_OPTION = contexte("workflow_dispatch", dry_run="0", check_only="0", attendre="0")
MANUEL_ATTENDRE = contexte("workflow_dispatch", dry_run="0", check_only="0", attendre="1")


class ConditionsDuWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(RACINE / ".github" / "workflows" / "publish.yml", encoding="utf-8") as f:
            wf = yaml.safe_load(f)
        cls.etapes = {e.get("name"): e for e in wf["jobs"]["publish"]["steps"]}
        cls.declencheurs = wf.get("on", wf.get(True))  # YAML 1.1 lit la cle `on` comme True

    def condition(self, nom):
        self.assertIn(nom, self.etapes, f"etape introuvable : {nom}")
        return self.etapes[nom].get("if", "true")

    def test_entree_attendre_declaree(self):
        self.assertEqual(self.declencheurs["workflow_dispatch"]["inputs"]["attendre"]["default"], "0")

    def test_attente_tourne_pour_le_cron(self):
        self.assertTrue(evaluer(self.condition("Attendre l'heure du prochain post"), CRON))

    def test_attente_tourne_pour_attendre_1(self):
        self.assertTrue(evaluer(self.condition("Attendre l'heure du prochain post"), MANUEL_ATTENDRE))

    def test_attente_ne_tourne_pas_en_manuel_sans_option(self):
        self.assertFalse(evaluer(self.condition("Attendre l'heure du prochain post"), MANUEL_SANS_OPTION))

    def test_planning_rafraichi_apres_l_attente_dans_les_memes_cas(self):
        nom = "Recuperer la derniere version du planning"
        self.assertTrue(evaluer(self.condition(nom), CRON))
        self.assertTrue(evaluer(self.condition(nom), MANUEL_ATTENDRE))
        self.assertFalse(evaluer(self.condition(nom), MANUEL_SANS_OPTION))

    def test_bilan_telegram_curl_borne_et_echec_visible(self):
        script = self.etapes["Bilan Telegram"]["run"]
        ligne_curl = script[script.index("curl"):]
        self.assertRegex(ligne_curl, r"(^|\s)(-f|--fail)(\s|$)|\s-[a-zA-Z]*f[a-zA-Z]*\s")
        self.assertRegex(ligne_curl, r"--max-time\s+\d+")
        self.assertIn("exit 1", ligne_curl)  # un envoi rate fait echouer l'etape (bilan rouge sur GitHub)

    def test_etat_sauvegarde_meme_si_la_publication_echoue(self):
        e = self.etapes["Sauvegarder l'etat"]
        self.assertEqual(e.get("if"), "always()")
        self.assertIn("node depot.mjs", e["run"])
        self.assertNotIn("-X theirs", e["run"])  # effacait une publication ajoutee par le PC entre-temps

    def test_evaluateur_refuse_la_syntaxe_inconnue(self):
        with self.assertRaises(ValueError):
            evaluer("contains(github.ref, 'main')", CRON)


if __name__ == "__main__":
    unittest.main()
