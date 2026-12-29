"""Objets arrivés dans le jeu après la dernière liste publique des noms (items.json, arrêtée en mai 2026) : leurs vrais noms sont dans noms_ajoutes.json, à côté de ce fichier.
completer() les ajoute à items.json, que tout le reste de l'appli lit déjà ; un objet présent dans la liste publique n'est jamais changé.
« attente » : objets du jeu que l'appli ne sait pas encore reproduire fidèlement, absents des listes."""
import json, os
ICI = os.path.dirname(os.path.abspath(__file__))


def lire():
    try:
        with open(os.path.join(ICI, "noms_ajoutes.json"), encoding="utf-8") as f: return json.load(f)
    except (OSError, ValueError): return {}


def attente(): return {c.lower() for c in lire().get("attente", [])}


def completer(outils):
    """ajoute à items.json les objets qui n'y sont pas -> nombre d'ajouts (0 si la liste manque, est illisible ou déjà complète)"""
    f = os.path.join(outils, "telechargements", "items.json")
    try:
        with open(f, encoding="utf-8-sig") as g: d = json.load(g)
        la = {str(x.get("AssetPackage") or "").lower() for x in d["Items"]}; n = [x for x in lire().get("objets", []) if x["AssetPackage"].lower() not in la]
        if not n: return 0
        d["Items"] += n; t = "%s.%d.tmp" % (f, os.getpid())
        with open(t, "w", encoding="utf-8") as g: json.dump(d, g, ensure_ascii=False)
        os.replace(t, f); return len(n)
    except (OSError, ValueError, KeyError, TypeError, AttributeError): return 0
