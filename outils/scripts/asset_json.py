"""Fiche commune d'un asset (base du HUB multi-jeux, audit 2026-11-17) : « asset.json » à côté du .blend de chaque élément.
    python -I asset_json.py <dossier_bibliotheque> <categorie> [--jeu=rocketleague]    -> écrit les fiches manquantes d'une bibliothèque existante
Utilisé aussi par construire_voiture.py (fiche écrite à chaque construction). Aucune dépendance (bibliothèque standard).
Format (version 1) :
  {"version": 1, "jeu": "rocketleague", "categorie": "voitures", "code": "edison", "nom": "Dodge Charger Daytona Scat Pack",
   "blend": "<nom>.blend", "collection": "<nom de la collection asset>", "vignette": "miniature.png" | "apercu.png" | null,
   "decals": <nombre>, "variantes": <nombre>, "cree": "AAAA-MM-JJ HH:MM"}"""
import os, sys, json, re, time

VERSION = 1


def fiche(dossier, categorie, jeu="rocketleague", code=None, nom=None, collection=None):
    d = os.path.basename(os.path.normpath(dossier))
    m = re.match(r"(.*) \((.*)\)$", d)
    nom = nom or (m.group(1) if m else d); code = code or (m.group(2) if m else d)
    blend = d + ".blend" if os.path.isfile(os.path.join(dossier, d + ".blend")) else None
    dj = os.path.join(dossier, "decals", "decals.json"); vj = os.path.join(dossier, "variantes.json")
    try: nd = len(json.load(open(dj, encoding="utf-8")).get("decals", [])) if os.path.isfile(dj) else 0
    except Exception: nd = 0
    try: nv = len(json.load(open(vj, encoding="utf-8"))) if os.path.isfile(vj) else 0
    except Exception: nv = 0
    vign = next((n for n in ("miniature.png", "apercu.png") if os.path.isfile(os.path.join(dossier, n))), None)
    return {"version": VERSION, "jeu": jeu, "categorie": categorie, "code": code, "nom": nom, "blend": blend,
            "collection": collection or d, "vignette": vign, "decals": nd, "variantes": nv, "cree": time.strftime("%Y-%m-%d %H:%M")}


def ecrire(dossier, f):
    p = os.path.join(dossier, "asset.json"); tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as o: json.dump(f, o, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def lire(dossier):
    try:
        with open(os.path.join(dossier, "asset.json"), encoding="utf-8") as f: return json.load(f)
    except Exception:
        return None


if __name__ == "__main__":
    racine, cat = sys.argv[1], sys.argv[2]
    jeu = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--jeu=")), "rocketleague")
    n = 0
    for d in sorted(os.listdir(racine)):
        p = os.path.join(racine, d)
        if not os.path.isdir(p) or lire(p) is not None: continue
        if not (os.path.isfile(os.path.join(p, d + ".blend")) or os.path.isfile(os.path.join(p, "variantes.json"))): continue
        ecrire(p, fiche(p, cat, jeu)); n += 1
    print("ASSET_JSON", cat, n, "fiche(s) écrite(s)")
