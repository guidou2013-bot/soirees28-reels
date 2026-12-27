"""publish.py et publish.yml (24/12/2026, G5) : la meme erreur est dite une fois, pas a chaque passage ;
un arret general (jeton mort) est rappele une fois par jour. Aucun appel reseau.
    python -m unittest tests.test_redites_2412 -v
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from tests import test_publier_2412 as banc
from tests.test_publier_2412 import RACINE, FauxMeta, Refus, dans, post, publish

SH = shutil.which("sh") or r"C:\Program Files\Git\bin\sh.exe"


class Meta(FauxMeta):
    """Refuse toute publication ; Meta met une reference differente dans chaque reponse."""
    def __init__(self):
        super().__init__()
        self.n, self.cause = 0, "image refusee"

    def api(self, method, path, token=None, **k):
        if method == "POST":
            self.n += 1
            raise Refus(f'POST -> HTTP 400: {{"error":{{"message":"{self.cause}","code":9,"fbtrace_id":"A{self.n}xZ"}}}}')
        return super().api(method, path, token, **k)


class Outils(unittest.TestCase):
    """Le banc de test_publier_2412, sans rejouer ses tests."""
    setUp, ecrire, lire, passer = (getattr(banc.Passage, n) for n in ("setUp", "ecrire", "lire", "passer"))


class Publications(Outils):
    def erreurs(self, meta):
        return [x for x in self.passer(meta)[1].split("\n") if x.startswith("ERREUR")]

    def test_meme_erreur_dite_une_fois_par_reseau(self):
        for quoi in ({}, {"type": "story"}):
            self.ecrire(post(**quoi))
            m = Meta()
            self.assertEqual(len(self.erreurs(m)), 2, "Facebook et Instagram")
            self.assertEqual(self.erreurs(m), [], "meme cause, autre reference Meta")
            m.cause = "compte bloque"
            self.assertEqual(len(self.erreurs(m)), 2, "autre cause : dite")
        self.assertIn("compte bloque", self.lire()["posts"][0]["ig_error"])

    def test_erreur_revenue_apres_un_succes_redite(self):
        self.ecrire(post(minutes=600))
        self.assertEqual(len(self.erreurs(Meta())), 1)
        self.passer(FauxMeta())
        self.assertNotIn("fb_error", self.lire()["posts"][0])

    def test_publication_perdue_toujours_dite(self):
        self.ecrire(post())
        m = Meta()
        self.passer(m)
        p = self.lire()["posts"][0]
        self.ecrire(dict(p, quand=dans(-20 * 60)))
        self.assertIn("MANQUE", self.passer(m)[1])


class ArretGeneral(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.planning = self.d / "schedule.json"
        self.planning.write_text(json.dumps({"timezone": "Europe/Paris", "posts": [post()]}), encoding="utf-8")

    def passer(self, **env):
        (self.d / "arret-deja-dit").unlink(missing_ok=True)  # chez GitHub, chaque passage part d'une copie neuve
        r = subprocess.run([sys.executable, str(RACINE / "publish.py")], cwd=self.d, capture_output=True, text=True,
                           env={**os.environ, "META_PAGE_TOKEN": " ", "DRY_RUN": "0", "CHECK_ONLY": "0", **env})
        self.assertNotEqual(r.returncode, 0, "le passage reste rouge")
        return (self.d / "bilan.txt").read_text(encoding="utf-8"), (self.d / "arret-deja-dit").exists()

    def test_dit_puis_tu_puis_rappele_le_lendemain(self):
        bilan, tu = self.passer()
        self.assertIn("META_PAGE_TOKEN", bilan)
        self.assertFalse(tu)
        self.assertEqual(self.passer(), ("", True))
        s = json.loads(self.planning.read_text(encoding="utf-8"))
        self.assertEqual(len(s["posts"]), 1)
        self.assertNotIn("META", json.dumps(s["arret"]), "depot public : la cause n'y est pas ecrite")
        s["arret"]["dit"] = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        self.planning.write_text(json.dumps(s), encoding="utf-8")
        bilan, tu = self.passer()
        self.assertIn("META_PAGE_TOKEN", bilan)
        self.assertFalse(tu)

    def test_autre_cause_essai_a_la_main_ou_planning_illisible_jamais_tus(self):
        self.passer()
        self.assertFalse(self.passer(CHECK_ONLY="1")[1])
        self.assertFalse(self.passer(DRY_RUN="1")[1])
        s = json.loads(self.planning.read_text(encoding="utf-8"))
        s["arret"]["cause"] = "autre"
        self.planning.write_text(json.dumps(s), encoding="utf-8")
        self.assertFalse(self.passer()[1])
        self.planning.write_text("{", encoding="utf-8")
        for _ in range(2):
            bilan, tu = self.passer()
            self.assertIn("META_PAGE_TOKEN", bilan)
            self.assertFalse(tu)


class Reprise(Outils):
    def test_passage_reussi_oublie_l_arret(self):
        self.ecrire(post(), arret={"cause": "x", "dit": datetime.now(timezone.utc).isoformat()})
        self.passer(FauxMeta())
        self.assertNotIn("arret", self.lire())

    def test_arret_apres_une_publication_jamais_tu(self):
        self.ecrire(post())
        for ligne in ([], ["Instagram publie : A"]):
            publish.BILAN[:], publish.SCHED = ligne, None
            publish.arret(RuntimeError("disque plein"))
        self.assertEqual(len(publish.BILAN), 2)
        self.assertFalse(os.path.exists("arret-deja-dit"))


@unittest.skipUnless(os.path.exists(SH), "sh introuvable")
class EtapeTelegram(unittest.TestCase):
    """Le vrai script de l'etape, avec un faux curl."""
    def envoyer(self, bilan, **env):
        with open(RACINE / ".github" / "workflows" / "publish.yml", encoding="utf-8") as f:
            etapes = yaml.safe_load(f)["jobs"]["publish"]["steps"]
        e = next(x for x in etapes if x.get("name") == "Bilan Telegram")
        self.assertIn("outcome", e["env"]["SAUVE"])
        self.assertTrue(any(f"steps.{x.get('id')}.outcome" in e["env"]["SAUVE"] and x["name"] == "Sauvegarder l'etat" for x in etapes))
        with tempfile.TemporaryDirectory() as d:
            Path(d, "bilan.txt").write_text(bilan, encoding="utf-8")
            if env.pop("tu", False):
                Path(d, "arret-deja-dit").touch()
            Path(d, "s.sh").write_text('curl() { echo "ENVOI $*" >&2; }\n' + re.sub(r"\$\{\{.*?\}\}", "x", e["run"]), encoding="utf-8", newline="\n")
            r = subprocess.run([SH, "s.sh"], cwd=d, capture_output=True, text=True, encoding="utf-8",
                               env={**os.environ, "TELEGRAM_BOT_TOKEN": "faux", "TELEGRAM_CHAT_ID": "1", **env})
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stderr

    def test_panne_deja_dite_tue_seulement_si_l_etat_est_sauve(self):
        self.assertIn("EN PANNE", self.envoyer("", ETAT="failure", SAUVE="success"))
        self.assertEqual(self.envoyer("", ETAT="failure", SAUVE="success", tu=True), "")
        self.assertIn("EN PANNE", self.envoyer("", ETAT="failure", SAUVE="failure", tu=True))
        self.assertIn("publie", self.envoyer("Instagram publie : A", ETAT="success", SAUVE="success"))
        self.assertEqual(self.envoyer("", ETAT="success", SAUVE="success"), "")


if __name__ == "__main__":
    unittest.main()
