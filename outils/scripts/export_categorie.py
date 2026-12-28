"""Decrypte puis exporte (UModel) tous les paquets <prefixe>_*_SF.upk (hors miniatures _T_).  python -I export_categorie.py <prefixe> <nom_dossier>   ex : hat toppers"""
import os, sys, subprocess, time
def _lier_tfc(src, dst):
    """textures pleine resolution (Textures*.tfc du jeu) : lien physique (meme disque), sinon lien symbolique, sinon copie (disques differents : ~21 Go, une seule fois).
    Sans elles UModel n'exporte que les petites versions des textures (balles, roues et voitures floues, normales plates)."""
    import shutil
    for f in (os.link, os.symlink):
        try: f(src, dst); return
        except Exception: pass
    print("textures pleine resolution : copie de %s (%d Mo), une seule fois..." % (os.path.basename(src), os.path.getsize(src) >> 20), flush=True)
    try: shutil.copyfile(src, dst + ".part"); os.replace(dst + ".part", dst)
    except Exception as e: print("textures pleine resolution indisponibles (%s : %s)" % (os.path.basename(src), e), flush=True)
BASE = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RL = os.environ.get("RL_COOKED", r"C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole")
PY = os.environ.get("RL_PYTHON", sys.executable); BELOW = 0x00004000
PRE, NOMD = sys.argv[1].lower(), sys.argv[2]
DEC, EXP = BASE + r"\decrypte_" + NOMD, BASE + r"\export_" + NOMD
os.makedirs(DEC, exist_ok=True); os.makedirs(EXP, exist_ok=True)
for tfc in [f for f in os.listdir(RL) if f.lower().startswith("textures") and f.lower().endswith(".tfc")]:
    t = os.path.join(DEC, tfc)
    if os.path.exists(t) and not (os.path.samefile(t, os.path.join(RL, tfc)) or (os.path.getsize(t) == os.path.getsize(os.path.join(RL, tfc)) and os.path.getmtime(t) >= os.path.getmtime(os.path.join(RL, tfc)))):  # recréé si le jeu a été mis à jour (sinon lien vers l'ancienne version)
        try: os.remove(t)
        except OSError: pass
    if not os.path.exists(t):
        _lier_tfc(os.path.join(RL, tfc), t)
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
