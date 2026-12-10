"""Garde « rappel tardif » de publish.py (10/12/2026).

Une story dont l'id finit par -rappel (« ce soir ») ne part plus apres 4 h de retard :
elle passe en « manque » avec une ligne dans le bilan Telegram. Les autres posts gardent 12 h.

Aucun appel reseau : resolve, ig_publier, fb_story et api sont remplaces, et toute
ouverture de socket fait echouer le test. Lancer depuis la racine du depot :
    python -m unittest tests.test_grace_rappel -v
"""
import json
import os
import socket
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
os.environ["META_PAGE_TOKEN"] = "faux-jeton-de-test"  # jamais envoye : api() est remplace
os.environ["DRY_RUN"] = "0"
os.environ.pop("CHECK_ONLY", None)
import publish  # noqa: E402

RAPPEL = {"id": "2026-12-11-le22-bad-girls-rappel", "titre": "Bad Girls rappel", "type": "story",
          "quand": "2026-12-11T17:30", "image": "https://exemple.invalid/a.jpg", "statut": "planifie"}
NORMAL = {"id": "2026-12-11-le22-bad-girls-story", "titre": "Bad Girls story", "type": "story",
          "quand": "2026-12-11T17:30", "image": "https://exemple.invalid/b.jpg", "statut": "planifie"}


def heure_fixe(instant):
    class Fige(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.replace(tzinfo=tz)
    return Fige


def reseau_interdit(*a, **k):
    raise AssertionError("appel reseau interdit pendant le test")


class GraceRappel(unittest.TestCase):
    def passer(self, post, retard):
        """Lance publish.main() a quand + retard, sur un planning d'un seul post."""
        dossier = tempfile.mkdtemp()
        with open(os.path.join(dossier, "schedule.json"), "w", encoding="utf-8") as f:
            json.dump({"timezone": "Europe/Paris", "posts": [dict(post)]}, f)
        instant = datetime.fromisoformat(post["quand"]) + retard
        appels = []
        publish.BILAN.clear()
        ancien = os.getcwd()
        os.chdir(dossier)
        try:
            with mock.patch.object(publish, "datetime", heure_fixe(instant)), \
                 mock.patch.object(publish, "resolve", lambda: ({"id": "PAGE", "name": "Essai"}, "IG")), \
                 mock.patch.object(publish, "ig_publier", lambda ig, p, v: appels.append("ig") or "ig-1"), \
                 mock.patch.object(publish, "fb_story", lambda pid, p, v: appels.append("fb") or "fb-1"), \
                 mock.patch.object(publish, "api", reseau_interdit), \
                 mock.patch.object(socket.socket, "connect", reseau_interdit), \
                 mock.patch("urllib.request.urlopen", reseau_interdit):
                publish.main()
            with open("schedule.json", encoding="utf-8") as f:
                apres = json.load(f)["posts"][0]
        finally:
            os.chdir(ancien)
        return apres, appels, list(publish.BILAN)

    def test_rappel_a_l_heure_publie(self):
        p, appels, bilan = self.passer(RAPPEL, timedelta(minutes=1))
        self.assertEqual(p["statut"], "publie")
        self.assertEqual(sorted(appels), ["fb", "ig"])
        self.assertIn("Instagram publie : Bad Girls rappel", bilan)

    def test_rappel_trois_heures_de_retard_publie(self):
        p, appels, bilan = self.passer(RAPPEL, timedelta(hours=3))
        self.assertEqual(p["statut"], "publie")
        self.assertEqual(sorted(appels), ["fb", "ig"])

    def test_rappel_borne_quatre_heures_publie(self):
        p, appels, _ = self.passer(RAPPEL, timedelta(hours=4))
        self.assertEqual(p["statut"], "publie")

    def test_rappel_cinq_heures_de_retard_manque(self):
        p, appels, bilan = self.passer(RAPPEL, timedelta(hours=5))
        self.assertEqual(p["statut"], "manque")
        self.assertEqual(appels, [])  # rien n'est parti chez Meta
        self.assertIn("MANQUE (plus de 4 h de retard, a replanifier) : Bad Girls rappel", bilan)

    def test_rappel_en_avance_rien(self):
        p, appels, bilan = self.passer(RAPPEL, timedelta(minutes=-10))
        self.assertEqual(p["statut"], "planifie")
        self.assertEqual((appels, bilan), ([], []))

    def test_post_normal_garde_douze_heures(self):
        p, appels, _ = self.passer(NORMAL, timedelta(hours=5))
        self.assertEqual(p["statut"], "publie")
        self.assertEqual(sorted(appels), ["fb", "ig"])

    def test_post_normal_treize_heures_manque(self):
        p, appels, bilan = self.passer(NORMAL, timedelta(hours=13))
        self.assertEqual(p["statut"], "manque")
        self.assertEqual(appels, [])
        self.assertIn("MANQUE (plus de 12 h de retard, a replanifier) : Bad Girls story", bilan)


if __name__ == "__main__":
    unittest.main()
