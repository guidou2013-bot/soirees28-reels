"""Lieu qui ne veut plus etre relaye (31/12/2026) : publish.py retient ses publications deja programmees.
Lieux INVENTES : « Le 44 » a Dreux, « Palace Fictif » (@palacefictif) a Bonneval. Meta simule, aucun reseau.
  python -m unittest discover -s tests
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_publier_2412 import FauxMeta, Passage, dans, post, publish  # noqa: E402

ARRETS = (Path(__file__).resolve().parent / "arrets-essai.json").read_text(encoding="utf-8")
CAS_REELS = [  # memes tournures que des publications deja passees par le planning
    dict(titre="Red Night rappel", caption="Story rappel Red Night au 44, Dreux, ce soir, rappel Soirees Chartres"),
    dict(titre="Bad Girls", caption="Bad Girls Night au 44, à Dreux : ce samedi.\nLe 44, 3 rue Inventee, Dreux."),
    dict(titre="Vendredi c'est permis", caption="Story Vendredi c'est permis au Palace Fictif, Bonneval, ce soir"),
    dict(titre="Dancehall", type="story", caption="Story Soiree Dancehall, Le 44, 25 décembre"),
    dict(titre="Ice", caption="Une soiree", id="2026-12-12-au-palace-fictif-rappel"),
    dict(titre="Ice", caption="Une soiree", caption_fb="Vendredi · Palace Fictif, Bonneval"),
    dict(titre="Ice", caption="Vendredi, 23h\nInfos : @palacefictif"),
]
AUTRES = [
    dict(titre="Noel", caption="Vendredi 25 décembre, 22h44 · Bar Imaginaire, Chartres\nLe 24 et le 25"),
    dict(titre="Toit", caption="Vendredi · Palace Fictif Rooftop, Chartres"),  # range parmi les autres lieux
    dict(titre="Quarante", caption="Vendredi 14 · Le 44, Chartres"),
]


class ArretLieu(unittest.TestCase):
    setUp, ecrire, lire, passer = Passage.setUp, Passage.ecrire, Passage.lire, Passage.passer

    def liste(self, texte):
        Path("lieux-arretes.json").write_text(texte, encoding="utf-8")

    def test_cas_reels_retenus_dits_une_fois(self):
        self.liste(ARRETS)
        for cas in CAS_REELS:
            with self.subTest(cas=cas):
                self.ecrire(post(**cas))
                m = FauxMeta()
                p, bilan = self.passer(m)
                self.assertEqual((m.page, m.stories, m.ig), ([], [], []), "rien ne part")
                self.assertEqual(p[0]["statut"], "planifie")
                self.assertIn("RETENUE, lieu qui a demande l'arret", bilan)
                self.assertIn(f"node ajouter.mjs retirer {p[0]['id']}", bilan)
                self.assertNotIn("arret", json.dumps(self.lire()), "depot public : aucun motif dans le planning")
                self.assertEqual(self.passer(m)[1], "", "dite une seule fois")

    def test_autres_lieux_et_liste_vide_publies(self):
        for liste, cas in [(ARRETS, AUTRES), ('{"surs": [], "proches": [], "autres": []}', CAS_REELS)]:
            self.liste(liste)
            for c in cas:
                with self.subTest(cas=c):
                    self.ecrire(post(**c))
                    p, bilan = self.passer(FauxMeta())
                    self.assertTrue(p[0].get("ig_done"), bilan)
                    self.assertNotIn("retenue", p[0])

    def test_accord_couvre_un_nom_proche_jamais_un_nom_sur(self):
        self.liste(ARRETS)
        proches = json.loads(ARRETS)["proches"]
        self.ecrire(post(titre="Soul", caption="Avec le DJ du Palace Fictif", accord_lieu=proches))
        self.assertTrue(self.passer(FauxMeta())[0][0].get("ig_done"))
        self.ecrire(post(titre="Soul", caption="Au Palace Fictif, Bonneval", accord_lieu=proches))
        self.assertIn("RETENUE", self.passer(FauxMeta())[1])

    def test_deja_programmee_sur_facebook_dite(self):
        self.liste(ARRETS)
        self.ecrire(post(fb_done=True, statut="partiel", **CAS_REELS[0]))
        self.assertIn("DEJA envoyee a Facebook", self.passer(FauxMeta())[1])

    def test_retiree_de_la_liste_repart_et_heure_passee_manque(self):
        self.liste(ARRETS)
        self.ecrire(post(**CAS_REELS[0]))
        self.passer(FauxMeta())
        p = self.lire()["posts"][0]
        self.ecrire(dict(p, quand=dans(-20 * 60)))
        self.assertIn("MANQUE", self.passer(FauxMeta())[1])
        self.liste('{"surs": [], "proches": [], "autres": []}')
        self.ecrire(p)
        q = self.passer(FauxMeta())[0][0]
        self.assertTrue(q.get("ig_done"))
        self.assertNotIn("retenue", q)

    def test_liste_absente_ou_abimee_rien_ne_part(self):
        self.ecrire(post())
        for texte in (None, "{", '{"surs": []}', '{"surs": ["Le 44"], "proches": [], "autres": []}'):
            with self.subTest(texte=texte):
                Path("lieux-arretes.json").unlink(missing_ok=True)
                if texte is not None:
                    self.liste(texte)
                m = FauxMeta()
                with self.assertRaisesRegex(RuntimeError, "lieux-arretes.json absent ou illisible"):
                    self.passer(m)
                self.assertEqual((m.page, m.stories, m.ig), ([], [], []))


del Passage  # sinon ses essais tournent deux fois
