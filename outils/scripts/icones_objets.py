"""python -I icones_objets.py : miniatures OFFICIELLES (vignettes du jeu <paquet>_T_SF.upk) pour chaque element des categories (Roues, Toppers...).
Ecrit « miniature.png » dans le dossier de chaque element. Etapes : liste -> decryptage -> export UModel -> conversion."""
import os, re, sys, subprocess, shutil
BASE = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, BASE + r"\pylibs")
from PIL import Image
COOKED = r"C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole"
RACINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CATS = ["Balles", "Roues", "Toppers", "Antennes", "Boosts", "Traînées", "Explosions", "Finitions", "Bannières", "Bordures"]
DEC = BASE + r"\decrypte_icones_objets"; EXP = BASE + r"\export_icones_objets"
os.makedirs(DEC, exist_ok=True)
fichiers = {f.lower(): f for f in os.listdir(COOKED) if f.lower().endswith(".upk")}
def vignette_pkg(code):
    base = re.sub(r"_sf$", "", code, flags=re.I)
    for cand in (base + "_T_SF.upk", base + "_t_sf.upk"):
        if cand.lower() in fichiers: return fichiers[cand.lower()]
    return None
travail = []   # (dossier_element, fichier_upk)
for c in CATS:
    d = os.path.join(RACINE, c)
    if not os.path.isdir(d): continue
    for e in os.listdir(d):
        m = re.search(r"\(([^()]+)\)\s*$", e)
        if not m or not os.path.isdir(os.path.join(d, e)): continue
        f = vignette_pkg(m.group(1))
        if f: travail.append((os.path.join(d, e), f))
print("elements avec vignette:", len(travail), flush=True)
uniques = sorted({f for _, f in travail})
# decryptage par lots (la ligne de commande reste courte)
for i in range(0, len(uniques), 40):
    lot = [f for f in uniques[i:i + 40] if not os.path.isfile(os.path.join(DEC, f))]
    if lot: subprocess.run([sys.executable, "-I", BASE + r"\scripts\unpack_rl.py"] + lot, env=dict(os.environ, RL_OUT=DEC), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print("decryptes", len(os.listdir(DEC)), flush=True)
for i, f in enumerate(uniques):
    nom = f[:-4]
    if os.path.isdir(os.path.join(EXP, nom)): continue
    subprocess.run([BASE + r"\umodel\umodel_64.exe", "-game=rocketleague", "-path=" + DEC, "-out=" + EXP, "-export", nom], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if i % 200 == 0: print("export", i, "/", len(uniques), flush=True)
ok = 0
for dossier, f in travail:
    td = os.path.join(EXP, f[:-4], "Texture2D")
    if not os.path.isdir(td): continue
    tgas = [x for x in os.listdir(td) if x.lower().endswith(".tga")]
    base_ = f[:-4].lower().replace("_t_sf", "")
    # la vignette DE CET objet (<code>_Thumbnail) avant tout ; jamais « PaintedThumbnail » / masques génériques (72 roues sans miniature le 2026-11-17)
    th = next((x for x in tgas if x.lower().startswith(base_) and "thumbnail" in x.lower()), None)          or next((x for x in tgas if "thumb" in x.lower() and not re.search(r"painted|colormask|product_", x, re.I)), None)          or next((x for x in tgas if "thumbnail" in x.lower()), tgas[0] if tgas else None)      # « …_Thumb » aussi (Pulsus : Tech_01_Thumb, pas PaintedThumbnail)
    if th:
        try: Image.open(os.path.join(td, th)).convert("RGBA").save(os.path.join(dossier, "miniature.png")); ok += 1
        except Exception: pass
print("miniatures ecrites:", ok, "/", len(travail), flush=True)
