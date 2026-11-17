"""Decrypte puis exporte (UModel) tous les paquets <prefixe>_*_SF.upk (hors miniatures _T_).  python -I export_categorie.py <prefixe> <nom_dossier>   ex : hat toppers"""
import os, sys, subprocess, time
BASE = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RL = os.environ.get("RL_COOKED", r"C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole")
PY = os.environ.get("RL_PYTHON", sys.executable); BELOW = 0x00004000
PRE, NOMD = sys.argv[1].lower(), sys.argv[2]
DEC, EXP = BASE + r"\decrypte_" + NOMD, BASE + r"\export_" + NOMD
os.makedirs(DEC, exist_ok=True); os.makedirs(EXP, exist_ok=True)
for tfc in [f for f in os.listdir(RL) if f.lower().startswith("textures") and f.lower().endswith(".tfc")]:
    t = os.path.join(DEC, tfc)
    if not os.path.exists(t):
        try: os.link(os.path.join(RL, tfc), t)
        except Exception: pass
noms = sorted(f for f in os.listdir(RL) if f.lower().startswith(PRE + "_") and f.lower().endswith("_sf.upk") and "_t_sf" not in f.lower())
print(len(noms), "paquets", flush=True); t0 = time.time(); ok = 0
for i, n in enumerate(noms):
    stem = n[:-4]
    if os.path.isdir(os.path.join(EXP, stem)): ok += 1; continue
    if not os.path.exists(os.path.join(DEC, n)):
        subprocess.run([PY, "-I", BASE + r"\scripts\unpack_rl.py", n], capture_output=True, creationflags=BELOW, env=dict(os.environ, RL_OUT=DEC, RL_TOOLS=BASE, RL_COOKED=RL))
    if not os.path.exists(os.path.join(DEC, n)): print("illisible", n, flush=True); continue
    subprocess.run([BASE + r"\umodel\umodel_64.exe", "-game=rocketleague", "-path=" + DEC, "-out=" + EXP, "-export", n], capture_output=True, creationflags=BELOW, timeout=300)
    ok += os.path.isdir(os.path.join(EXP, stem))
    if i % 50 == 0: print(i, "/", len(noms), "%.0fs" % (time.time() - t0), flush=True)
print("TERMINE", ok, "/", len(noms), flush=True)
