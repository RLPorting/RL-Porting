"""Exporte les BALLES de Rocket League vers Blender (une dizaine de modeles dans Mutators_Balls_SF.upk).
    python -I lote_balles.py <dossier_balles_sortie>
Etapes : [1/4] decryptage -> [2/4] export UModel (meshes + textures) -> [3/4] un .blend par balle -> [4/4] apercus."""
import os, sys, subprocess
os.environ.setdefault("BLENDER_USER_EXTENSIONS", os.path.join(os.environ.get("LOCALAPPDATA", ""), "RL Porting", "blender_ext_vide")); os.makedirs(os.environ["BLENDER_USER_EXTENSIONS"], exist_ok=True)   # Blender « usine » : extensions à part (sinon il vide celles de l'utilisateur)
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
PY = os.environ.get("RL_PYTHON", sys.executable)
BLENDER = os.environ.get("RL_BLENDER", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
BELOW = 0x00004000
sortie = sys.argv[1]; os.makedirs(sortie, exist_ok=True)
DEC, EXP = BASE + r"\decrypte_balles", BASE + r"\export_balles"
os.makedirs(DEC, exist_ok=True); os.makedirs(EXP, exist_ok=True)

def run(cmd, env=None, timeout=1800):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, creationflags=BELOW, encoding="utf-8", errors="replace")

for tfc in [f for f in os.listdir(RL) if f.lower().startswith("textures") and f.lower().endswith(".tfc")]:
    t = os.path.join(DEC, tfc)
    if os.path.exists(t) and not (os.path.samefile(t, os.path.join(RL, tfc)) or (os.path.getsize(t) == os.path.getsize(os.path.join(RL, tfc)) and os.path.getmtime(t) >= os.path.getmtime(os.path.join(RL, tfc)))):  # recréé si le jeu a été mis à jour (sinon lien vers l'ancienne version)
        try: os.remove(t)
        except OSError: pass
    if not os.path.exists(t):
        _lier_tfc(os.path.join(RL, tfc), t)
print("[1/4] decryptage de Mutators_Balls_SF.upk", flush=True)
if not os.path.exists(os.path.join(DEC, "Mutators_Balls_SF.upk")):
    run([PY, "-I", BASE + r"\scripts\unpack_rl.py", "Mutators_Balls_SF.upk"], env=dict(os.environ, RL_OUT=DEC, RL_TOOLS=BASE, RL_COOKED=RL))
if not os.path.exists(os.path.join(DEC, "Mutators_Balls_SF.upk")): print("ECHEC : paquet illisible (cle manquante ?)"); sys.exit(1)
print("[2/4] export des meshes et textures", flush=True)
if not os.path.isdir(os.path.join(EXP, "Mutators_Balls_SF", "StaticMesh3")):
    run([BASE + r"\umodel\umodel_64.exe", "-game=rocketleague", "-path=" + DEC, "-out=" + EXP, "-export", "Mutators_Balls_SF.upk"])
print("[3/4] construction des balles dans Blender", flush=True)
res = run([BLENDER, "-b", "--factory-startup", "--python", BASE + r"\scripts\construire_balles.py", "--", EXP + r"\Mutators_Balls_SF", sortie], env=dict(os.environ, RL_TOOLS=BASE))
print("   " + ("balles construites" if "RAPPORT_BALLES" in res.stdout else "ECHEC de la construction"), flush=True)
print("[4/4] apercus", flush=True)
for d in sorted(os.listdir(sortie)):
    p = os.path.join(sortie, d); b = os.path.join(p, d + ".blend")
    if os.path.isfile(b) and not os.path.exists(os.path.join(p, "apercu.png")):
        run([BLENDER, "-b", "--factory-startup", b, "--python", BASE + r"\scripts\apercu_voiture.py", "--", os.path.join(p, "apercu.png")])
print("TERMINE", flush=True)
