"""Met a jour le catalogue des voitures (appele par le bouton « Mettre a jour » de RL Porting).
    python -I maj_catalogue.py
Etapes : (1) decrypte les packages d'icones Body_*_T_SF.upk nouveaux ; si des cles manquent -> telecharge la liste de cles a jour
(CrunchyRL/RLUPKTools, depot public) et reessaie ; (2) exporte les miniatures nouvelles avec UModel ; (3) met a jour items.json (noms) ;
(4) relance make_icones.py (vignettes, index CSV, planches). Chaque etape ecrit une ligne « [n/4] ... » lue par l'interface."""
import os, sys, subprocess, time, urllib.request, json
BASE = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
COOKED = os.environ.get("RL_COOKED", r"C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole")
PY = os.environ.get("RL_PYTHON", sys.executable)
DEC = os.path.join(BASE, "decrypte_icones"); EXP = os.path.join(BASE, "export_icones")
BELOW = 0x00004000
RAW = "https://raw.githubusercontent.com/CrunchyRL/RLUPKTools/HEAD/"

def run(cmd, env=None, timeout=1800):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, creationflags=BELOW, encoding="utf-8", errors="replace")

def telecharger(nom, dest):
    try:
        data = urllib.request.urlopen(RAW + nom, timeout=60).read()
        old = open(dest, "rb").read() if os.path.exists(dest) else b""
        if data != old:
            open(dest, "wb").write(data); return True
    except Exception as e:
        print("   (telechargement impossible de %s : %s)" % (nom, e), flush=True)
    return False

os.makedirs(DEC, exist_ok=True); os.makedirs(EXP, exist_ok=True)
for tfc in [f for f in os.listdir(COOKED) if f.lower().startswith("textures") and f.lower().endswith(".tfc")]:
    t = os.path.join(DEC, tfc)
    if not os.path.exists(t):
        try: os.link(os.path.join(COOKED, tfc), t)
        except Exception: pass

# ---- 1. decryptage ----
paquets = sorted(f for f in os.listdir(COOKED) if f.lower().startswith("body_") and f.lower().endswith("_t_sf.upk"))
nouveaux = [p for p in paquets if not os.path.exists(os.path.join(DEC, p))]
print("[1/4] %d packages d'icones, %d nouveaux a decrypter" % (len(paquets), len(nouveaux)), flush=True)
env = dict(os.environ, RL_OUT=DEC, RL_TOOLS=BASE, RL_COOKED=COOKED)
echecs = []
if nouveaux:
    res = run([PY, "-I", os.path.join(BASE, "scripts", "unpack_rl.py")] + nouveaux, env=env)
    echecs = [p for p in nouveaux if not os.path.exists(os.path.join(DEC, p))]
    if echecs:
        print("   %d sans cle -> mise a jour de la liste de cles..." % len(echecs), flush=True)
        if telecharger("keys.txt", os.path.join(BASE, "telechargements", "keys.txt")):
            res = run([PY, "-I", os.path.join(BASE, "scripts", "unpack_rl.py")] + echecs, env=env)
            echecs = [p for p in echecs if not os.path.exists(os.path.join(DEC, p))]
        print("   cles : %d package(s) toujours illisibles (voitures trop recentes)" % len(echecs), flush=True)

# ---- 2. miniatures ----
a_exporter = [p for p in os.listdir(DEC) if p.lower().endswith(".upk") and not os.path.isdir(os.path.join(EXP, os.path.splitext(p)[0]))]
print("[2/4] %d miniature(s) a exporter" % len(a_exporter), flush=True)
for i, p in enumerate(a_exporter, 1):
    run([os.path.join(BASE, "umodel", "umodel_64.exe"), "-game=rocketleague", "-path=" + DEC, "-out=" + EXP, "-export", "-nomesh", "-nostat", "-noanim", "-nolightmap", p])
    if i % 25 == 0: print("   %d/%d" % (i, len(a_exporter)), flush=True)

# ---- 3. noms ----
print("[3/4] liste des noms (items.json)", flush=True)
if telecharger("items.json", os.path.join(BASE, "telechargements", "items.json")): print("   noms mis a jour", flush=True)

# ---- 4. vignettes + index ----
print("[4/4] vignettes et index", flush=True)
res = run([PY, "-I", os.path.join(BASE, "scripts", "make_icones.py")], env=env)
print("   " + (res.stdout.strip().splitlines() or ["?"])[-1], flush=True)
print("TERMINE", flush=True)
