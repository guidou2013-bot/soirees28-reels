"""attendre.py lance a 12h10 depuis le PC (filet du 10/12/2026) : dort-il bien jusqu'au rappel ?

Fenetre de attendre.py : 5 h 30. Le job a timeout-minutes: 350 (5 h 50).
Lancer depuis la racine du depot :  python -m unittest tests.test_attendre_1210 -v
"""
import json
import os
import runpy
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

RACINE = Path(__file__).resolve().parent.parent
POSTS = [
    {"id": "2026-12-11-le22-bad-girls-rappel", "quand": "2026-12-11T17:30", "statut": "planifie"},
    {"id": "2026-12-12-le22-ice-queen-rappel", "quand": "2026-12-12T17:30", "statut": "planifie"},
    {"id": "2026-12-12-cocomoune-girl-on-mic-2-rappel", "quand": "2026-12-12T17:35", "statut": "planifie"},
]


def dormir_a(instant, posts=POSTS):
    """Secondes dormies par attendre.py lance a `instant` (heure de Paris), None s'il ne dort pas."""
    dossier = tempfile.mkdtemp()
    with open(os.path.join(dossier, "schedule.json"), "w", encoding="utf-8") as f:
        json.dump({"timezone": "Europe/Paris", "posts": posts}, f)

    class Fige(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.replace(tzinfo=tz)

    dodo = []
    ancien = os.getcwd()
    os.chdir(dossier)
    try:
        with mock.patch("datetime.datetime", Fige), mock.patch("time.sleep", dodo.append):
            runpy.run_path(str(RACINE / "attendre.py"))
    finally:
        os.chdir(ancien)
    return dodo[0] if dodo else None


class Attendre1210(unittest.TestCase):
    def test_11_12_a_12h10_dort_jusqu_a_17h30(self):
        s = dormir_a(datetime(2026, 12, 11, 12, 10))
        self.assertEqual(s, (5 * 3600 + 20 * 60) + 30)  # 5 h 20 + 30 s
        self.assertLess(s / 60 + 10, 350)  # reste sous timeout-minutes, avec 10 min pour publier

    def test_12_12_a_12h10_dort_jusqu_au_premier_des_deux(self):
        self.assertEqual(dormir_a(datetime(2026, 12, 12, 12, 10)), 5 * 3600 + 20 * 60 + 30)

    def test_trop_tot_ne_dort_pas(self):
        self.assertIsNone(dormir_a(datetime(2026, 12, 11, 11, 55)))  # 17:30 hors des 5 h 30

    def test_apres_l_heure_ne_dort_pas(self):
        self.assertIsNone(dormir_a(datetime(2026, 12, 11, 18, 0)))  # publish.py rattrape (4 h)

    def test_second_lancement_apres_ice_queen_attend_girl_on_mic(self):
        posts = [dict(POSTS[1], statut="publie", ig_done=True), POSTS[2]]
        self.assertEqual(dormir_a(datetime(2026, 12, 12, 17, 31), posts), 4 * 60 + 30)


if __name__ == "__main__":
    unittest.main()
