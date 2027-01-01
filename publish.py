#!/usr/bin/env python3
"""Publieur des Reels promo @soireeschartres28 (28/09/2026). Copie du robot PSK, adaptee.
- Facebook : programmation NATIVE Meta (scheduled_publish_time) des qu'on entre dans la fenetre de 29 jours.
- Instagram : publication a l'heure dite (l'API IG ne sait pas programmer).
- Stories autonomes (type "story") : Instagram + Facebook a l'heure dite.
Token = secret META_PAGE_TOKEN (utilisateur systeme ou token de Page) -> Page resolue via me/accounts.
Medias heberges par GitHub Pages sur ce depot (dossier media/).
"""
import hashlib, json, os, re, sys, time, unicodedata, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

GRAPH = "https://graph.facebook.com/v23.0"
SYS_TOKEN = os.environ.get("META_PAGE_TOKEN", "").strip()
PAGE_TOKEN = None
DRY = os.environ.get("DRY_RUN", "") == "1"
GRACE_HOURS = 12
RAPPEL_LIMITE = (21, 30)  # story « rappel ce soir » (id en -rappel) : plus rien apres 21h30 (Paris) le jour meme (10/12/2026)
FB_MIN_LEAD = timedelta(minutes=15)
FB_MAX_LEAD = timedelta(days=28)  # Meta refuse au-dela de 29 jours : on garde une marge
PAGE_NAME_HINT = "soireeschartres28"
BILAN = []  # lignes envoyees sur Telegram en fin de run
SCHED = None  # planning en cours : ecrit au fil de l'eau par sauver() (24/12/2026, C13)
ARRETS = {"surs": set(), "proches": set(), "autres": set()}  # lieux a ne plus relayer (31/12/2026), lus a chaque passage
MOTS_MAX = 14


DEJA_DIT = "arret-deja-dit"  # present : l'etape Telegram de publish.yml se tait
REDIRE = timedelta(hours=23)  # passages a heures presque fixes : 24 h pile sauteraient un jour


def sans_reference(texte):
    """Meta met une reference differente dans chaque reponse : la meme erreur semblerait nouvelle."""
    return re.sub(r'"fbtrace_id":\s*"[^"]*"?', "", texte or "")


def noter_erreur(p, champ, e, dire):
    """Note l'erreur sur la publication ; `dire` n'est envoye que si elle n'y etait pas deja (24/12/2026, G5)."""
    avant, p[champ] = p.get(champ), sans_reference(str(e))[:300]
    if p[champ] != sans_reference(avant):
        BILAN.append(f"{dire} : {p[champ][:150]}")


def arret(e):
    """Plus rien ne part (jeton mort, Meta illisible) : dit tout de suite, puis une fois par jour tant que
    la cause est la meme (G5). Le depot est public : seule une empreinte de la cause y est gardee."""
    global SCHED
    texte = str(e).replace(SYS_TOKEN or "sans-jeton", "...")
    cause = hashlib.sha256(sans_reference(texte).encode()).hexdigest()[:16]
    if not DRY and os.environ.get("CHECK_ONLY") != "1":  # un essai a la main repond toujours
        try:
            if SCHED is None:
                with open("schedule.json", encoding="utf-8") as f:
                    SCHED = json.load(f)
            maintenant, avant = datetime.now(timezone.utc), SCHED.get("arret") or {}
            if avant.get("cause") == cause and maintenant - datetime.fromisoformat(avant["dit"]) < REDIRE and not BILAN:
                open(DEJA_DIT, "w").close()
                return
            SCHED["arret"] = {"cause": cause, "dit": maintenant.isoformat(timespec="seconds")}
            sauver()
        except Exception as x:  # planning illisible : on le dit a chaque passage plutot que jamais
            print(f"Arret non memorise : {x}")
    BILAN.append(f"ARRET : {texte[:250]}")


def lire_arrets():
    """Lieux a ne plus relayer (31/12/2026). Depot PUBLIC : des empreintes seulement, ecrites par la releve du robot des
    soirees. Fichier absent ou abime = rien ne part, et c'est dit (arret)."""
    try:
        with open("lieux-arretes.json", encoding="utf-8-sig") as f:
            liste = json.load(f)
        r = {k: set(liste[k]) for k in ("surs", "proches", "autres") if isinstance(liste[k], list)}
        if len(r) != 3 or not all(re.fullmatch("[0-9a-f]{16}", str(x)) for s in r.values() for x in s):
            raise ValueError("mal forme")
        return r
    except Exception as e:
        raise RuntimeError(f"lieux-arretes.json absent ou illisible ({type(e).__name__}) : AUCUNE publication ne part, par prudence. A transmettre a Claude.")


def mots(s):
    """Meme decoupage que ajouter.mjs et que le robot des soirees (lib/lieuArrete.js) : changer les trois ensemble."""
    s = "".join(c for c in unicodedata.normalize("NFKD", s or "") if unicodedata.category(c)[0] != "M").lower().replace("œ", "oe")
    return [m for m in re.split(r"[^a-z0-9]+", re.sub(r"([a-z]{2,})['’‘`´]([a-z])", r"\1\2", s)) if m]


def empreinte(forme):
    return hashlib.sha256(f"soirees28|{forme}".encode()).hexdigest()[:16]


def sans_autres(l):
    """Mots coupes en morceaux la ou le nom d'un AUTRE lieu (liste `autres`) a ete retire."""
    for n in range(min(MOTS_MAX, len(l)) if ARRETS["autres"] else 0, 0, -1):
        for i in range(len(l) - n + 1):
            if empreinte(" ".join(l[i:i + n])) in ARRETS["autres"]:
                return sans_autres(l[:i]) + sans_autres(l[i + n:])
    return [l] if l else []


def lieu_arrete(p):
    """Titre, identifiant ou legendes nomment-ils un lieu a ne plus relayer ? Un nom seulement proche, accepte a l'ajout, passe."""
    if not ARRETS["surs"] and not ARRETS["proches"]:
        return False
    texte = "\n".join(str(p[k]) for k in ("titre", "id", "caption", "caption_fb") if p.get(k))
    formes = {"@" + c for c in re.findall(r"@([a-z0-9_]+(?:\.[a-z0-9_]+)*)", texte.lower())}
    for l in sans_autres(mots(texte)):
        formes |= {" ".join(l[i:i + n]) for i in range(len(l)) for n in range(1, min(MOTS_MAX, len(l) - i) + 1)}
    for l in (mots(x) for x in re.split(r"[\n·,|]", texte)):
        if sans_autres(l) == [l]:
            formes.add("=" + " ".join(l))
    ligne = str(p.get("caption") or "").split("\n")[0]  # « Jeudi, 22h · Le Smile, Chartres » ou « Story Titre, Le Smile, jeudi »
    formes.add("nom:" + " ".join(mots(", ".join(ligne.split(", ")[1:-1]) if p.get("type") == "story" else " · ".join(ligne.split(" · ")[1:]))))
    vues = {empreinte(f) for f in formes}
    return bool(vues & ARRETS["surs"] or vues & (ARRETS["proches"] - set(p.get("accord_lieu") or [])))


class Refus(RuntimeError):
    """Meta a repondu non (4xx) : rien n'a ete publie. Toute autre erreur laisse un doute."""


def sauver():
    """Ecrit le planning tout de suite : si le robot s'arrete apres une publication, elle est notee
    et l'etape « Sauvegarder l'etat » (always) l'envoie. Remplacement d'un bloc, jamais a moitie ecrit."""
    if SCHED is None or DRY:
        return
    with open("schedule.json.tmp", "w", encoding="utf-8") as f:
        json.dump(SCHED, f, ensure_ascii=False, indent=2)
        f.write("\n")  # meme forme que ajouter.mjs : pas d'enregistrement quand rien n'a change
    os.replace("schedule.json.tmp", "schedule.json")


def api(method, path, token=None, **params):
    params["access_token"] = token or PAGE_TOKEN or SYS_TOKEN
    data = urllib.parse.urlencode(params).encode()
    url = f"{GRAPH}/{path}"
    req = urllib.request.Request(f"{url}?{data.decode()}") if method == "GET" \
        else urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        corps = e.read().decode(errors="replace")
        doute = e.code >= 500 or e.code in (408, 429) or '"is_transient":true' in corps.replace(" ", "")
        raise (RuntimeError if doute else Refus)(f"{method} {path} -> HTTP {e.code}: {corps[:300]}")


def resolve():
    global PAGE_TOKEN
    pages = api("GET", "me/accounts", token=SYS_TOKEN,
                fields="id,name,access_token,instagram_business_account")
    data = pages.get("data", [])
    if not data:
        # Token de Page directement (pas d'utilisateur systeme) : me = la Page
        me = api("GET", "me", token=SYS_TOKEN, fields="id,name,instagram_business_account")
        PAGE_TOKEN = SYS_TOKEN
        return me, (me.get("instagram_business_account") or {}).get("id")
    page = next((p for p in data if PAGE_NAME_HINT in p.get("name", "").lower()), None)
    if not page:
        noms = ", ".join(p.get("name", "?") for p in data)
        raise RuntimeError(f"Page SoireesChartres28 introuvable parmi : {noms}")
    PAGE_TOKEN = page.get("access_token") or SYS_TOKEN
    return page, (page.get("instagram_business_account") or {}).get("id")


def attendre(cid, essais, pause=5):
    for _ in range(essais):
        sc = api("GET", cid, fields="status_code").get("status_code")
        if sc == "FINISHED":
            return
        if sc == "ERROR":
            raise RuntimeError("conteneur IG en erreur")
        time.sleep(pause)
    raise RuntimeError("conteneur IG : delai de traitement depasse")


def legende(p, reseau):
    # Facebook : pas de @ (les profils perso ne se taguent pas depuis une Page)
    if reseau == "fb":
        return p.get("caption_fb") or p.get("caption", "")
    return p.get("caption", "")


def ig_publier(ig_id, p, est_video):
    """Publie UNE fois (audit du 23/12/2026, B1). Le numero du conteneur est garde dans le planning
    avant media_publish : si Meta publie et que la reponse se perd, l'etat du conteneur le dit
    (PUBLISHED) et rien n'est republie. Un conteneur encore pret est reutilise, jamais double."""
    cid = p.get("ig_conteneur")
    if cid:
        etat = api("GET", cid, fields="status_code").get("status_code")  # illisible = exception : on ne publie pas
        if etat == "PUBLISHED":
            return ig_deja_publie(p)
        if etat == "IN_PROGRESS":
            raise RuntimeError("publication precedente encore en cours chez Instagram, nouvel essai au prochain passage")
        if etat not in ("FINISHED", "ERROR", "EXPIRED"):
            raise RuntimeError(f"etat du conteneur inconnu ({etat}), rien republie")
        if etat != "FINISHED":
            cid = p["ig_conteneur"] = None  # rate ou expire, jamais publie : on repart de zero
    if not cid:
        cid = ig_conteneur(ig_id, p, est_video)
        p["ig_conteneur"] = cid
    sauver()  # avant media_publish : un arret juste apres ne fait pas republier
    try:
        mid = api("POST", f"{ig_id}/media_publish", creation_id=cid).get("id")
    except Exception:
        try:
            publie = api("GET", cid, fields="status_code").get("status_code") == "PUBLISHED"
        except Exception:
            publie = False  # inconnu : le conteneur est garde, relu au prochain passage
        if not publie:
            raise
        return ig_deja_publie(p)
    p.pop("ig_conteneur", None)
    return mid


def ig_deja_publie(p):
    p.pop("ig_conteneur", None)
    BILAN.append(f"Instagram : {p.get('titre', p['id'])} etait deja en ligne (reponse perdue), pas republie")
    return None


def ig_conteneur(ig_id, p, est_video):
    if p.get("type") == "story":
        champ = {"video_url": p["video"]} if est_video else {"image_url": p["image"]}
        c = api("POST", f"{ig_id}/media", media_type="STORIES", **champ)
    elif est_video:
        c = api("POST", f"{ig_id}/media", media_type="REELS", video_url=p["video"],
                caption=legende(p, "ig"), share_to_feed="true")
    elif p.get("type") == "carousel" and p.get("images"):
        enfants = []
        for url in p["images"][:10]:
            e = api("POST", f"{ig_id}/media", image_url=url, is_carousel_item="true")
            attendre(e["id"], 20, 3)
            enfants.append(e["id"])
        c = api("POST", f"{ig_id}/media", media_type="CAROUSEL", caption=legende(p, "ig"),
                children=",".join(enfants))
    else:
        c = api("POST", f"{ig_id}/media", image_url=p["image"], caption=legende(p, "ig"))
    attendre(c["id"], 60 if est_video else 20)
    return c["id"]


def quand_iso(s):
    try:
        return datetime.fromisoformat(str(s).replace("+0000", "+00:00")) if not str(s).isdigit() else datetime.fromtimestamp(int(s), ZoneInfo("UTC"))
    except ValueError:
        return None


def meme_texte(a, b):
    return " ".join((a or "").split()) == " ".join((b or "").split())


def fb_deja(page_id, p, quand):
    """Cette publication est-elle deja sur la Page, programmee ou parue ? Rend son id, ou None.
    Reperee par son texte et son heure. Une lecture impossible leve une erreur."""
    texte = legende(p, "fb")
    for e in api("GET", f"{page_id}/scheduled_posts", fields="id,message,scheduled_publish_time", limit="100").get("data", []):
        t = e.get("scheduled_publish_time")
        # Heure pas rendue par Meta : le texte suffit seulement apres un essai sans reponse.
        proche = abs((quand_iso(t) - quand).total_seconds()) <= 120 if t and quand_iso(t) else bool(p.get("fb_essai"))
        if proche and meme_texte(e.get("message"), texte):
            return e["id"]
    for e in api("GET", f"{page_id}/published_posts", fields="id,message,created_time", limit="50").get("data", []):
        t = quand_iso(e.get("created_time"))
        if t and t >= quand - timedelta(minutes=20) and meme_texte(e.get("message"), texte):
            return e["id"]
    return None


def fb_publier(page_id, p, est_video, quand, programme):
    """Publie ou programme UNE fois (24/12/2026, C13). La Page est relue avant : un essai precedent a
    pu aboutir sans que la reponse, ou l'etat, nous parvienne. Apres un essai sans reponse, une
    lecture impossible interdit de recommencer ; au premier essai elle n'empeche pas de publier."""
    try:
        deja = fb_deja(page_id, p, quand)
    except Exception as e:
        if p.get("fb_essai"):
            raise RuntimeError(f"essai precedent sans reponse et Page illisible, pas republie ({e})")
        deja = None
    if not deja:
        extra = {"published": "false", "scheduled_publish_time": str(int(quand.timestamp()))} if programme else {}
        p["fb_essai"] = True
        sauver()
        try:
            if est_video:
                r = api("POST", f"{page_id}/videos", file_url=p["video"], description=legende(p, "fb"), **extra)
            else:
                r = api("POST", f"{page_id}/photos", url=p["image"], caption=legende(p, "fb"), **extra)
        except Refus:
            p.pop("fb_essai", None)
            raise
        p.pop("fb_essai", None)
        return r.get("post_id") or r.get("id")
    p.pop("fb_essai", None)
    BILAN.append(f"Facebook : {p.get('titre', p['id'])} y etait deja (reponse perdue), pas republie")
    return deja


def ig_deja(ig_id, p, quand):
    """Post deja sur Instagram (etat jamais arrive sur GitHub apres la publication) ? Meme texte, depuis l'heure dite."""
    for e in api("GET", f"{ig_id}/media", fields="id,caption,timestamp", limit="25").get("data", []):
        t = quand_iso(e.get("timestamp"))
        if t and t >= quand - timedelta(minutes=5) and legende(p, "ig").strip() and meme_texte(e.get("caption"), legende(p, "ig")):
            return e["id"]
    return None


def fb_story(page_id, p, est_video):
    """Le numero du media est garde AVANT de publier : apres un essai sans reponse, les stories de la
    Page sont relues, et le meme media est repris au lieu d'en envoyer un second."""
    media = p.get("fb_story_media")
    if media:
        for e in api("GET", f"{page_id}/stories", fields="post_id,media_id,status", limit="50").get("data", []):
            if str(e.get("media_id")) == str(media):
                p.pop("fb_story_media", None)
                BILAN.append(f"Story Facebook : {p.get('titre', p['id'])} y etait deja (reponse perdue), pas republiee")
                return e.get("post_id") or media
    if est_video:
        # Story video Facebook : demarrer, envoyer par URL, terminer
        if not media:
            d = api("POST", f"{page_id}/video_stories", upload_phase="start")
            req = urllib.request.Request(d["upload_url"], method="POST",
                                         headers={"Authorization": f"OAuth {PAGE_TOKEN}", "file_url": p["video"]})
            urllib.request.urlopen(req, timeout=120).read()
            media = p["fb_story_media"] = d["video_id"]
        sauver()
        fin = {"upload_phase": "finish", "video_id": media}
    else:
        if not media:
            media = p["fb_story_media"] = api("POST", f"{page_id}/photos", url=p["image"], published="false")["id"]
        sauver()
        fin = {"photo_id": media}
    try:
        r = api("POST", f"{page_id}/{'video_stories' if est_video else 'photo_stories'}", **fin)
    except Refus:
        p.pop("fb_story_media", None)  # media peut-etre en cause : on repart de zero au prochain passage
        raise
    p.pop("fb_story_media", None)
    return r.get("post_id") or media


def main():
    global SCHED, ARRETS
    if not SYS_TOKEN:
        # 24/12/2026 (C13) : sortait en vert, donc plus rien ne partait sans que personne le sache.
        raise RuntimeError("META_PAGE_TOKEN absent ou vide : AUCUNE publication ne part. Secret a poser sur GitHub.")
    page, ig_id = resolve()
    print(f"Page: {page['name']} ({page['id']}) | Instagram lie: {ig_id or 'NON LIE'}")
    if os.environ.get("CHECK_ONLY") == "1":
        sp = api("GET", f"{page['id']}/scheduled_posts", fields="id,scheduled_publish_time")
        print(f"Posts deja programmes sur la Page (Business Suite compris) : {len(sp.get('data', []))}")
        if ig_id:
            ig = api("GET", ig_id, fields="username,followers_count")
            print(f"Instagram : @{ig.get('username')} ({ig.get('followers_count')} abonnes)")
        BILAN.append(f"Test de connexion OK : {page['name']} + Instagram {'lie' if ig_id else 'NON LIE'}")
        return

    with open("schedule.json", encoding="utf-8") as f:
        sched = SCHED = json.load(f)
    ARRETS = lire_arrets()
    tz = ZoneInfo(sched.get("timezone", "Europe/Paris"))
    now = datetime.now(tz)
    changed = 0

    for p in sched["posts"]:
        try:
            changed += traiter(p, page, ig_id, tz, now)
            p.pop("erreur", None)
        except Exception as e:  # une entree abimee n'arrete pas les autres ; dite une fois, pas toutes les 30 min
            noter_erreur(p, "erreur", f"{type(e).__name__} : {e}", f"ERREUR, publication ignoree : {p.get('titre') or p.get('id', '?')}")
            print(f"ENTREE EN ERREUR {p.get('id', '?')}: {p['erreur']}")

    sched.pop("arret", None)
    sauver()
    print(f"\n{now:%d/%m %H:%M} | {changed} action(s).")


def traiter(p, page, ig_id, tz, now):
    """Une publication. Le planning est ecrit apres chaque publication reussie. Rend le nombre d'actions."""
    st = p.get("statut", "planifie")
    if st not in ("planifie", "partiel"):
        return 0
    changed = 0
    quand = datetime.fromisoformat(p["quand"]).replace(tzinfo=tz)
    lead = quand - now
    est_video = bool(p.get("video"))
    story = p.get("type") == "story"
    titre = p.get("titre", p["id"])
    if str(p["id"]).endswith("-rappel"):
        limite = quand.replace(hour=RAPPEL_LIMITE[0], minute=RAPPEL_LIMITE[1], second=0, microsecond=0)
        motif_manque = f"pas parti avant {RAPPEL_LIMITE[0]}h{RAPPEL_LIMITE[1]:02d}"
    else:
        limite = quand + timedelta(hours=GRACE_HOURS)
        motif_manque = f"plus de {GRACE_HOURS} h de retard"
    dans_fenetre = quand <= now <= limite

    # LIEU QUI NE VEUT PLUS ETRE RELAYE (31/12/2026) : rien ne part, dit une fois. Statut inchange : heure passee, « manque ».
    # Depot et journal publics : le planning ne garde qu'un drapeau, le detail part sur Telegram.
    if lieu_arrete(p) and now <= limite:
        print(f"RETENUE {p['id']}")
        if not p.get("retenue"):
            p["retenue"] = True
            deja = [r for r, k in (("Facebook (Business Suite, Programme)", "fb_done"), ("Instagram", "ig_done")) if p.get(k)]
            BILAN.append(f"RETENUE, lieu qui a demande l'arret : {titre} ({quand:%d/%m %H:%M}). Rien ne partira."
                         + (f" DEJA envoyee a {' et '.join(deja)} : a supprimer a la main." if deja else "")
                         + f" L'enlever du planning : node ajouter.mjs retirer {p['id']}")
        return 0
    p.pop("retenue", None)

    # FACEBOOK (feed) : programmation native, une seule fois
    if not story and not p.get("fb_done"):
        if FB_MIN_LEAD <= lead <= FB_MAX_LEAD or timedelta(0) < lead < FB_MIN_LEAD or dans_fenetre:
            programme = lead >= FB_MIN_LEAD
            if DRY:
                print(f"[dry] FB {'programmerait' if programme else 'publierait'} {p['id']} @ {p['quand']}")
            else:
                try:
                    p["fb_post_id"] = fb_publier(page["id"], p, est_video, quand, programme); p["fb_done"] = True
                    p.pop("fb_error", None); sauver()
                    print(f"FB ok {p['id']}"); changed += 1
                    BILAN.append(f"Facebook {'programme' if programme else 'publie'} : {titre} ({quand:%d/%m %H:%M})")
                except Exception as e:
                    noter_erreur(p, "fb_error", e, f"ERREUR Facebook : {titre}"); print(f"FB ERREUR {p['id']}: {p['fb_error']}")

    # FACEBOOK (story) : a l'heure dite
    if story and not p.get("fb_done") and dans_fenetre and not DRY:
        try:
            p["fb_post_id"] = fb_story(page["id"], p, est_video); p["fb_done"] = True
            p.pop("fb_error", None); sauver()
            print(f"FB story ok {p['id']}"); changed += 1
            BILAN.append(f"Story Facebook publiee : {titre}")
        except Exception as e:
            noter_erreur(p, "fb_error", e, f"ERREUR story Facebook : {titre}"); print(f"FB STORY ERREUR {p['id']}: {p['fb_error']}")

    # INSTAGRAM : a l'heure dite
    if not p.get("ig_done") and dans_fenetre:
        if DRY:
            print(f"[dry] IG publierait {p['id']}")
        else:
            try:
                if not ig_id:
                    raise RuntimeError("compte Instagram NON RELIE a la Page Facebook, a relier dans Meta Business Suite")
                deja = None
                if not story and not p.get("ig_conteneur"):  # apres un conteneur, son etat repond mieux
                    try:
                        deja = ig_deja(ig_id, p, quand)
                    except Exception as e:
                        print(f"IG relecture impossible, publication quand meme : {str(e)[:150]}")
                if deja:
                    BILAN.append(f"Instagram : {titre} y etait deja (etat perdu), pas republie")
                p["ig_media_id"] = deja or ig_publier(ig_id, p, est_video); p["ig_done"] = True
                p.pop("ig_error", None); sauver()
                print(f"IG ok {p['id']}"); changed += 1
                BILAN.append(f"Instagram publie : {titre}")
            except Exception as e:
                noter_erreur(p, "ig_error", e, f"ERREUR Instagram : {titre}"); print(f"IG ERREUR {p['id']}: {p['ig_error']}")

    if p.get("fb_done") and p.get("ig_done"):  # Instagram non relie = jamais « publie » (24/12, C13)
        p["statut"] = "publie"
    elif p.get("fb_done") or p.get("ig_done"):
        p["statut"] = "partiel"
    if now > limite and p.get("statut") != "publie":
        p["statut"] = "manque"
        BILAN.append(f"MANQUE ({motif_manque}, a replanifier) : {titre}")
    sauver()
    return changed


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # la cause dans le message Telegram, pas seulement « en panne »
        arret(e)
        raise
    finally:
        with open("bilan.txt", "w", encoding="utf-8") as f:
            f.write("\n".join(BILAN))
