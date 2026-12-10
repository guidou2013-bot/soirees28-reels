"""Garde « rappel tardif » de publish.py (10/12/2026, borne fixe le 10/12 au soir).

Une story dont l'id finit par -rappel (« ce soir ») ne part plus apres 21h30, heure de Paris,
le jour du rappel : elle passe en « manque » avec une ligne dans le bilan Telegram.
Les autres posts gardent 12 h de rattrapage.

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
RAPPEL_MIDI = dict(RAPPEL, id="2026-12-11-essai-midi-rappel", titre="Midi rappel", quand="2026-12-11T12:00")
NORMAL = {"id": "2026-12-11-le22-bad-girls-story", "titre": "Bad Girls story", "type": "story",
          "quand": "2026-12-11T17:30", "image": "https://exemple.invalid/b.jpg", "statut": "planifie"}
ICE = {"id": "2026-12-12-le22-ice-queen-rappel", "titre": "Ice Queen rappel", "type": "story",
       "quand": "2026-12-12T17:30", "image": "https://exemple.invalid/c.jpg", "statut": "planifie"}
GIRL = {"id": "2026-12-12-cocomoune-girl-on-mic-2-rappel", "titre": "Girl On Mic 2 rappel", "type": "story",
        "quand": "2026-12-12T17:30", "image": "https://exemple.invalid/d.jpg", "statut": "planifie"}


def heure_fixe(instant):
    class Fige(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.replace(tzinfo=tz)
    return Fige


def reseau_interdit(*a, **k):
    raise AssertionError("appel reseau interdit pendant le test")


class GraceRappel(unittest.TestCase):
    def passer_tous(self, posts, instant):
        """Lance publish.main() a `instant` (heure de Paris) sur ce planning ; rend posts, appels, bilan."""
        dossier = tempfile.mkdtemp()
        with open(os.path.join(dossier, "schedule.json"), "w", encoding="utf-8") as f:
            json.dump({"timezone": "Europe/Paris", "posts": [dict(p) for p in posts]}, f)
        appels = []
        publish.BILAN.clear()
        ancien = os.getcwd()
        os.chdir(dossier)
        try:
            with mock.patch.object(publish, "datetime", heure_fixe(instant)), \
                 mock.patch.object(publish, "resolve", lambda: ({"id": "PAGE", "name": "Essai"}, "IG")), \
                 mock.patch.object(publish, "ig_publier", lambda ig, p, v: appels.append(("ig", p["id"])) or "ig-1"), \
                 mock.patch.object(publish, "fb_story", lambda pid, p, v: appels.append(("fb", p["id"])) or "fb-1"), \
                 mock.patch.object(publish, "api", reseau_interdit), \
                 mock.patch.object(socket.socket, "connect", reseau_interdit), \
                 mock.patch("urllib.request.urlopen", reseau_interdit):
                publish.main()
            with open("schedule.json", encoding="utf-8") as f:
                apres = json.load(f)["posts"]
        finally:
            os.chdir(ancien)
        return apres, appels, list(publish.BILAN)

    def passer(self, post, instant):
        apres, appels, bilan = self.passer_tous([post], instant)
        return apres[0], sorted(r for r, _ in appels), bilan

    # --- rappel : borne fixe 21h30 le jour du rappel ---
    def test_rappel_a_l_heure_publie(self):
        p, appels, bilan = self.passer(RAPPEL, datetime(2026, 12, 11, 17, 31))
        self.assertEqual(p["statut"], "publie")
        self.assertEqual(appels, ["fb", "ig"])
        self.assertIn("Instagram publie : Bad Girls rappel", bilan)

    def test_rappel_21h29_publie(self):
        p, appels, _ = self.passer(RAPPEL, datetime(2026, 12, 11, 21, 29))
        self.assertEqual(p["statut"], "publie")
        self.assertEqual(appels, ["fb", "ig"])

    def test_rappel_21h30_pile_publie(self):
        p, appels, _ = self.passer(RAPPEL, datetime(2026, 12, 11, 21, 30))
        self.assertEqual(p["statut"], "publie")

    def test_rappel_21h31_manque(self):
        p, appels, bilan = self.passer(RAPPEL, datetime(2026, 12, 11, 21, 31))
        self.assertEqual(p["statut"], "manque")
        self.assertEqual(appels, [])  # rien n'est parti chez Meta
        self.assertIn("MANQUE (pas parti avant 21h30, a replanifier) : Bad Girls rappel", bilan)

    def test_rappel_de_midi_publie_a_18h(self):
        # 6 h de retard : l'ancienne regle des 4 h l'aurait jete, la borne 21h30 le publie
        p, appels, _ = self.passer(RAPPEL_MIDI, datetime(2026, 12, 11, 18, 0))
        self.assertEqual(p["statut"], "publie")
        self.assertEqual(appels, ["fb", "ig"])

    def test_rappel_lendemain_matin_manque(self):
        p, appels, bilan = self.passer(RAPPEL, datetime(2026, 12, 12, 8, 0))
        self.assertEqual(p["statut"], "manque")
        self.assertEqual(appels, [])

    def test_rappel_en_avance_rien(self):
        p, appels, bilan = self.passer(RAPPEL, datetime(2026, 12, 11, 17, 20))
        self.assertEqual(p["statut"], "planifie")
        self.assertEqual((appels, bilan), ([], []))

    # --- post normal : 12 h inchangees ---
    def test_post_normal_cinq_heures_de_retard_publie(self):
        p, appels, _ = self.passer(NORMAL, datetime(2026, 12, 11, 22, 30))
        self.assertEqual(p["statut"], "publie")
        self.assertEqual(appels, ["fb", "ig"])

    def test_post_normal_douze_heures_pile_publie(self):
        p, _, _ = self.passer(NORMAL, datetime(2026, 12, 12, 5, 30))
        self.assertEqual(p["statut"], "publie")

    def test_post_normal_treize_heures_manque(self):
        p, appels, bilan = self.passer(NORMAL, datetime(2026, 12, 12, 6, 30))
        self.assertEqual(p["statut"], "manque")
        self.assertEqual(appels, [])
        self.assertIn("MANQUE (plus de 12 h de retard, a replanifier) : Bad Girls story", bilan)

    # --- un seul passage publie TOUS les posts dus (vendredi 12/12 : deux rappels a 17h30) ---
    def test_un_passage_publie_les_deux_rappels_du_vendredi(self):
        apres, appels, _ = self.passer_tous([ICE, GIRL], datetime(2026, 12, 12, 17, 30, 30))
        self.assertEqual([p["statut"] for p in apres], ["publie", "publie"])
        self.assertEqual(sorted(appels), sorted([("fb", ICE["id"]), ("ig", ICE["id"]),
                                                 ("fb", GIRL["id"]), ("ig", GIRL["id"])]))


class PlanningDuVendredi(unittest.TestCase):
    def test_les_deux_rappels_du_12_12_sont_a_la_meme_heure(self):
        with open(RACINE / "schedule.json", encoding="utf-8") as f:
            posts = {p["id"]: p for p in json.load(f)["posts"]}
        self.assertEqual(posts[ICE["id"]]["quand"], "2026-12-12T17:30")
        self.assertEqual(posts[GIRL["id"]]["quand"], "2026-12-12T17:30")


if __name__ == "__main__":
    unittest.main()
