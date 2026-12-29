"""Met a jour le catalogue des voitures (premiere partie de « Mettre a jour le catalogue », voir maj_tout.py).
    python -I maj_catalogue.py
[1/4] ouvre les paquets d'icones Body_*_T_SF.upk dont la miniature manque ; cle manquante : liste de cles a jour (CrunchyRL/RLUPKTools, depot public), puis nouvel essai
[2/4] sort ces miniatures avec UModel    [3/4] liste des noms (items.json)    [4/4] make_icones.py : images, index CSV, planches
puis la liste des decalcomanies de chaque voiture (lote_decals.py). Chaque ligne « [n/4] ... » est lue par l'interface."""
import os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chaine, noms_ajoutes
DEC, EXP = os.path.join(chaine.BASE, "decrypte_icones"), os.path.join(chaine.BASE, "export_icones")


def script(nom, *args, delai=1800):
    try: return subprocess.run([sys.executable, "-I", os.path.join(chaine.BASE, "scripts", nom), *args], env=dict(os.environ, RL_TOOLS=chaine.BASE, RL_COOKED=chaine.JEU), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=delai, creationflags=chaine.BAS)
    except subprocess.TimeoutExpired as e: return subprocess.CompletedProcess(e.cmd, 1, "trop long", "")


chaine.lier_tfc(DEC); bien = True
# ---- 1. ouverture : seulement les paquets dont la miniature manque ; ils ne servent qu'à la sortir, et sont effacés juste après (place disque, 2026-12-06)
tous = sorted(f for f in os.listdir(chaine.JEU) if f.lower().startswith("body_") and f.lower().endswith("_t_sf.upk"))
faire = [p for p in tous if not os.path.isdir(os.path.join(EXP, os.path.splitext(p)[0]))]
print("[1/4] %d packages d'icones, %d nouveaux a decrypter" % (len(tous), len(faire)), flush=True)
try:
    rates = chaine.ouvrir_lots(DEC, faire)
    if rates:
        print("   %d sans cle -> mise a jour de la liste de cles..." % len(rates), flush=True)
        if chaine.telecharger("keys.txt"): rates = chaine.ouvrir_lots(DEC, sorted(rates))
        print("   cles : %d package(s) toujours illisibles (voitures trop recentes)" % len(rates), flush=True)
    # ---- 2. miniatures
    prets = [p for p in faire if p not in rates]
    print("[2/4] %d miniature(s) a exporter" % len(prets), flush=True)
    chaine.exporter_lots(DEC, EXP, prets, *chaine.IMAGES, avancement=lambda a, b: print("   %d/%d" % (a, b), flush=True))
finally:
    for p in faire: chaine.effacer(os.path.join(DEC, p))

# ---- 3. noms
print("[3/4] liste des noms (items.json)", flush=True)
if chaine.telecharger("items.json"): print("   noms mis a jour", flush=True)
noms_ajoutes.completer(chaine.BASE)                                     # objets plus récents que la liste publique (2026-12-28)

# ---- 4. images + index
print("[4/4] vignettes et index", flush=True)
res = script("make_icones.py"); bien = res.returncode == 0
print("   " + ((res.stdout if bien else res.stdout + "\n" + res.stderr).strip().splitlines() or ["?"])[-1], flush=True)

# ---- liste et vignettes des décalcomanies de toutes les voitures (mode léger, 2026-11-24) : aucune texture de skin, le décal choisi est fabriqué à l'envoi
if os.environ.get("RL_VOITURES"):
    print("[etape] Vignettes des décalcomanies", flush=True)
    lignes = [l for l in script("lote_decals.py", os.environ["RL_VOITURES"], delai=6 * 3600).stdout.splitlines() if " -> " in l]
    print("   décalcomanies : %d voitures, %d mises à jour" % (len(lignes), sum(1 for l in lignes if "-> ok" in l)), flush=True)
print("TERMINE", flush=True); sys.exit(0 if bien else 1)
