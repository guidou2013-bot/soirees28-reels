"""Doublon Instagram (audit du 23/12/2026, B1) : si Meta publie mais que la reponse se perd,
rien n'est republie. Aucun appel reseau : api() est remplace.
    python -m unittest tests.test_doublon_ig_2312 -v
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("META_PAGE_TOKEN", "faux-jeton-de-test")
import publish  # noqa: E402


class FauxInstagram:
    """Conteneurs et publications en memoire. perdre : la reponse du prochain media_publish se perd."""
    def __init__(self, perdre=None):
        self.etats, self.en_ligne, self.perdre, self.lecture_ko = {}, [], perdre, False
        self.coupure_apres_publication = False

    def api(self, method, path, token=None, **k):
        if path.endswith("/media"):
            cid = f"c{len(self.etats) + 1}"
            self.etats[cid] = "FINISHED"
            return {"id": cid}
        if path.endswith("/media_publish"):
            cid, mode, self.perdre = k["creation_id"], self.perdre, None
            if mode == "avant":
                raise RuntimeError("coupure avant publication")
            self.etats[cid] = "PUBLISHED"
            self.en_ligne.append(cid)
            self.lecture_ko = self.coupure_apres_publication
            if mode == "apres":
                raise TimeoutError("reponse perdue")
            return {"id": "m-" + cid}
        if self.lecture_ko:
            raise TimeoutError("lecture impossible")
        return {"status_code": self.etats[path]}


class DoublonInstagram(unittest.TestCase):
    def setUp(self):
        publish.BILAN.clear()
        self.p = {"id": "essai", "titre": "Essai", "type": "photo", "image": "https://exemple.invalid/a.jpg"}

    def publier(self, faux):
        with mock.patch.object(publish, "api", faux.api), mock.patch("urllib.request.urlopen", side_effect=AssertionError("reseau")):
            return publish.ig_publier("IG", self.p, False)

    def test_normal(self):
        f = FauxInstagram()
        self.assertEqual(self.publier(f), "m-c1")
        self.assertNotIn("ig_conteneur", self.p)

    def test_reponse_perdue_relue_tout_de_suite(self):
        f = FauxInstagram("apres")
        self.assertIsNone(self.publier(f))
        self.assertEqual(f.en_ligne, ["c1"])
        self.assertIn("deja en ligne", publish.BILAN[0])

    def test_reponse_perdue_puis_passage_suivant(self):
        f = FauxInstagram("apres")
        f.coupure_apres_publication = True
        with self.assertRaises(TimeoutError):
            self.publier(f)
        self.assertEqual(self.p["ig_conteneur"], "c1")
        with self.assertRaises(TimeoutError):  # toujours illisible : on ne publie pas
            self.publier(f)
        f.lecture_ko = False
        self.publier(f)
        self.assertEqual(f.en_ligne, ["c1"], "publie une seule fois")

    def test_echec_reel_reutilise_le_conteneur(self):
        f = FauxInstagram("avant")
        with self.assertRaises(RuntimeError):
            self.publier(f)
        self.assertEqual(self.publier(f), "m-c1")
        self.assertEqual(list(f.etats), ["c1"])

    def test_conteneur_expire_ou_en_cours(self):
        f = FauxInstagram()
        self.p["ig_conteneur"] = "vieux"
        f.etats["vieux"] = "IN_PROGRESS"
        with self.assertRaises(RuntimeError):
            self.publier(f)
        self.assertEqual(f.en_ligne, [])
        f.etats["vieux"] = "EXPIRED"
        self.publier(f)
        self.assertEqual(f.en_ligne, ["c2"])


if __name__ == "__main__":
    unittest.main()
