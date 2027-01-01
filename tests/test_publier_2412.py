"""publish.py, passage complet (24/12/2026, C13) : jeton absent, Instagram non relie, reponse de
Facebook perdue, etat jamais arrive sur GitHub, arret au milieu, entree abimee. Aucun appel reseau.
    python -m unittest tests.test_publier_2412 -v
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
os.environ["META_PAGE_TOKEN"] = "faux-jeton-de-test"
os.environ["DRY_RUN"] = "0"
os.environ.pop("CHECK_ONLY", None)
import publish  # noqa: E402

TZ = ZoneInfo("Europe/Paris")
Refus = getattr(publish, "Refus", RuntimeError)


def dans(minutes):
    return (datetime.now(TZ) + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M")


def post(i="a", minutes=-10, **x):
    return {"id": i, "titre": i.upper(), "type": "photo", "image": f"https://exemple.invalid/{i}.jpg", "caption": f"Samedi, {i}", "quand": dans(minutes), "statut": "planifie", **x}


class Arret(BaseException):
    """La machine s'arrete : rien ne le rattrape."""


class FauxMeta:
    """La Page et le compte Instagram, en memoire. pannes : {fin du chemin POST: [mode, ...]} ;
    « perdu » = fait mais reponse perdue, « refus » = 4xx, « arret » = fait puis machine arretee."""
    def __init__(self, **pannes):
        self.pannes = {k: list(v) for k, v in pannes.items()}
        self.page, self.stories, self.ig, self.conteneurs, self.photos, self.illisible = [], [], [], {}, 0, set()
        self.vus = []  # planning tel qu'ecrit sur le disque au moment de chaque publication Instagram

    def api(self, method, path, token=None, **k):
        fin = path.rsplit("/", 1)[-1]
        if method == "GET":
            if fin in self.illisible:
                raise TimeoutError("lecture impossible")
            if fin == "scheduled_posts":
                return {"data": [x for x in self.page if x.get("scheduled_publish_time")]}
            if fin == "published_posts":
                return {"data": [x for x in self.page if not x.get("scheduled_publish_time")]}
            if fin == "stories":
                return {"data": self.stories}
            if fin == "media":
                return {"data": self.ig}
            return {"status_code": self.conteneurs[path]}
        mode = (self.pannes.get(fin) or [None]).pop(0) if self.pannes.get(fin) else None
        if mode == "refus":
            raise Refus("POST -> HTTP 400: image refusee")
        maintenant = datetime.now(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%S+0000")
        if fin == "photos":
            self.photos += 1
            r = {"id": f"ph{self.photos}"}
            if "caption" in k:
                self.page.append({"id": f"fb{len(self.page) + 1}", "message": k["caption"], "created_time": maintenant,
                                  **({"scheduled_publish_time": int(k["scheduled_publish_time"])} if "scheduled_publish_time" in k else {})})
                r["post_id"] = self.page[-1]["id"]
        elif fin == "photo_stories":
            self.stories.append({"post_id": f"st{len(self.stories) + 1}", "media_id": k["photo_id"], "status": "PUBLISHED"})
            r = {"post_id": self.stories[-1]["post_id"]}
        elif fin == "media":
            r = {"id": f"c{len(self.conteneurs) + 1}"}
            self.conteneurs[r["id"]] = "FINISHED"
            self.legende = k.get("caption", "")
        elif fin == "media_publish":
            with open("schedule.json", encoding="utf-8") as f:
                self.vus.append(json.load(f)["posts"])
            self.conteneurs[k["creation_id"]] = "PUBLISHED"
            self.ig.append({"id": f"m{len(self.ig) + 1}", "caption": self.legende, "timestamp": maintenant})
            r = {"id": self.ig[-1]["id"]}
        if mode == "perdu":
            raise TimeoutError("reponse perdue")
        if mode == "arret":
            raise Arret()
        return r


class Passage(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.addCleanup(os.chdir, os.getcwd())
        self.addCleanup(setattr, publish, "SCHED", None)  # sinon test_doublon_ig (sans planning a lui) ecrit celui-ci dans le vrai depot
        os.chdir(self.d)
        Path("lieux-arretes.json").write_text('{"surs": [], "proches": [], "autres": []}', encoding="utf-8")

    def ecrire(self, *posts, **tete):
        with open("schedule.json", "w", encoding="utf-8") as f:
            json.dump({"timezone": "Europe/Paris", **tete, "posts": list(posts)}, f)

    def lire(self):
        with open("schedule.json", encoding="utf-8") as f:
            return json.load(f)

    def passer(self, meta, ig="IG"):
        publish.BILAN.clear()
        with mock.patch.object(publish, "resolve", lambda: ({"id": "PAGE", "name": "Essai"}, ig)), \
             mock.patch.object(publish, "api", meta.api), mock.patch.object(publish.time, "sleep", lambda s: None), \
             mock.patch("urllib.request.urlopen", side_effect=AssertionError("reseau")):
            publish.main()
        return self.lire()["posts"], "\n".join(publish.BILAN)

    def test_normal(self):
        self.ecrire(post())
        m = FauxMeta()
        (p,), _ = self.passer(m)
        self.assertEqual((p["statut"], len(m.page), len(m.ig)), ("publie", 1, 1))
        self.assertFalse([k for k in p if k in ("fb_essai", "ig_conteneur", "fb_error", "ig_error")])

    def test_rien_a_faire_ne_change_pas_le_fichier(self):
        texte = (RACINE / "schedule.json").read_text(encoding="utf-8")
        sched = json.loads(texte)
        sched["posts"] = [p for p in sched["posts"] if p.get("statut") in ("publie", "manque", "annule")]
        texte = json.dumps(sched, ensure_ascii=False, indent=2) + "\n"
        Path("schedule.json").write_text(texte, encoding="utf-8")
        self.passer(FauxMeta())
        self.assertEqual(Path("schedule.json").read_text(encoding="utf-8"), texte)

    def test_jeton_absent_sort_en_erreur_et_le_dit(self):
        r = subprocess.run([sys.executable, str(RACINE / "publish.py")], cwd=self.d, capture_output=True, text=True, env={**os.environ, "META_PAGE_TOKEN": " "})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("META_PAGE_TOKEN", Path(self.d, "bilan.txt").read_text(encoding="utf-8"))

    def test_instagram_non_relie_dit_jamais_publie(self):
        self.ecrire(post(), post("b", 600))
        (a, b), bilan = self.passer(FauxMeta(), ig=None)
        self.assertEqual((a["statut"], b["statut"]), ("partiel", "partiel"))
        self.assertIn("NON RELIE", bilan)
        self.ecrire(dict(a, quand=dans(-13 * 60)))
        (a,), bilan = self.passer(FauxMeta(), ig=None)
        self.assertEqual(a["statut"], "manque")
        self.assertIn("MANQUE", bilan)

    def test_facebook_reponse_perdue_programme_ou_publie(self):
        for minutes in (-10, 600):
            self.ecrire(post(minutes=minutes))
            m = FauxMeta(photos=["perdu"])
            (p,), bilan = self.passer(m)
            self.assertNotIn("fb_done", p)
            self.assertIn("ERREUR Facebook", bilan)
            (p,), bilan = self.passer(m)
            self.assertTrue(p["fb_done"])
            self.assertEqual((p["fb_post_id"], len(m.page)), ("fb1", 1), "une seule fois")

    def test_facebook_reponse_perdue_et_page_illisible(self):
        self.ecrire(post(minutes=600))
        m = FauxMeta(photos=["perdu"])
        self.passer(m)
        m.illisible = {"scheduled_posts"}
        (p,), bilan = self.passer(m)
        self.assertEqual(len(m.page), 1)
        self.assertIn("pas republie", bilan)
        m.illisible = set()
        (p,), _ = self.passer(m)
        self.assertEqual((p.get("fb_done"), len(m.page)), (True, 1))

    def test_premiere_fois_page_illisible_publie_quand_meme(self):
        self.ecrire(post())
        m = FauxMeta()
        m.illisible = {"scheduled_posts", "media"}
        (p,), _ = self.passer(m)
        self.assertEqual((p["statut"], len(m.page), len(m.ig)), ("publie", 1, 1))

    def test_facebook_refus_net_reessaye(self):
        self.ecrire(post(minutes=600))
        m = FauxMeta(photos=["refus"])
        (p,), _ = self.passer(m)
        self.assertNotIn("fb_essai", p)
        m.illisible = {"scheduled_posts"}
        self.passer(m)
        self.assertEqual(len(m.page), 1)

    def test_meme_texte_a_une_autre_heure_n_est_pas_un_doublon(self):
        self.ecrire(post(minutes=600, caption="Reel"), post("b", 3000, caption="Reel"))
        m = FauxMeta()
        self.passer(m)
        self.assertEqual(len(m.page), 2)

    def test_story_facebook_reponse_perdue(self):
        self.ecrire(post(type="story"))
        m = FauxMeta(photo_stories=["perdu"])
        self.passer(m)
        (p,), _ = self.passer(m)
        self.assertEqual((p["statut"], len(m.stories), m.photos), ("publie", 1, 1))

    def test_etat_jamais_arrive_sur_github(self):
        """Publie partout, puis l'envoi de l'etat rate : le passage suivant repart de l'ancien planning."""
        a = post()
        self.ecrire(a)
        m = FauxMeta()
        self.passer(m)
        self.ecrire(a)
        (p,), bilan = self.passer(m)
        self.assertEqual((p["statut"], len(m.page), len(m.ig)), ("publie", 1, 1))
        self.assertIn("pas republie", bilan)

    def test_planning_ecrit_avant_media_publish_puis_arret(self):
        self.ecrire(post(), post("b"))
        m = FauxMeta(media_publish=[None, "arret"])
        with self.assertRaises(Arret):
            self.passer(m)
        self.assertEqual(m.vus[0][0]["ig_conteneur"], "c1")
        a, b = self.lire()["posts"]
        self.assertEqual((a["statut"], b["ig_conteneur"], b["fb_done"]), ("publie", "c2", True))
        (a, b), _ = self.passer(m)
        self.assertEqual((b["statut"], len(m.page), len(m.ig)), ("publie", 2, 2))

    def test_entree_abimee_n_arrete_pas_les_autres(self):
        self.ecrire({"id": "x", "titre": "Cassee", "statut": "planifie", "quand": "demain"}, post())
        m = FauxMeta()
        (x, a), bilan = self.passer(m)
        self.assertEqual(a["statut"], "publie")
        self.assertIn("Cassee", bilan)
        _, bilan = self.passer(m)
        self.assertNotIn("Cassee", bilan, "dite une fois")

    def test_doute_ou_refus_selon_la_reponse_de_meta(self):
        for code, corps, refus in [(400, b'{"error":{"code":100}}', True), (400, b'{"error":{"is_transient": true}}', False), (500, b"", False), (429, b"", False)]:
            err = urllib.error.HTTPError("https://exemple.invalid", code, "x", {}, io.BytesIO(corps))
            with mock.patch("urllib.request.urlopen", side_effect=err), self.assertRaises(RuntimeError) as c:
                publish.api("POST", "x")
            self.assertEqual(isinstance(c.exception, Refus), refus, (code, corps))


if __name__ == "__main__":
    unittest.main()
