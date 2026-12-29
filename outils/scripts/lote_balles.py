"""Fabrique les BALLES de Rocket League (une dizaine de modeles, tous dans Mutators_Balls_SF.upk).
    python -I lote_balles.py <dossier_balles_sortie>
Etapes : [1/4] ouverture du paquet -> [2/4] export UModel -> [3/4] un .blend par balle -> [4/4] apercus (le jeu n'a pas de miniature des balles)."""
import os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chaine
os.environ.setdefault("BLENDER_USER_EXTENSIONS", os.path.join(os.environ.get("LOCALAPPDATA", ""), "RL Porting", "blender_ext_vide")); os.makedirs(os.environ["BLENDER_USER_EXTENSIONS"], exist_ok=True)   # Blender « usine » : extensions à part (sinon il vide celles de l'utilisateur)
BASE = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BLENDER = os.environ.get("RL_BLENDER", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"); PAQUET = "Mutators_Balls_SF.upk"
sortie = sys.argv[1]; os.makedirs(sortie, exist_ok=True)
DEC, EXP = BASE + r"\decrypte_balles", BASE + r"\export_balles"; ed = os.path.join(EXP, PAQUET[:-4])

def blender(*args):
    try: return subprocess.run([BLENDER, "-b", "--factory-startup", *args], env=dict(os.environ, RL_TOOLS=BASE), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800, creationflags=chaine.BAS).stdout
    except (subprocess.TimeoutExpired, OSError) as e: return "arret : %s" % e

chaine.lier_tfc(DEC); chaine.effacer(ed); fini = False
try:
    print("[1/4] ouverture de %s" % PAQUET, flush=True); rate = chaine.ouvrir(DEC, [PAQUET])
    if rate: print("ECHEC : %s" % rate[PAQUET], flush=True); sys.exit(1)
    print("[2/4] export des meshes et textures", flush=True)
    for _ in (1, 2):
        if chaine.umodel(DEC, EXP, PAQUET): break
    print("[3/4] construction des balles dans Blender", flush=True)
    fini = "RAPPORT_BALLES" in blender("--python", BASE + r"\scripts\construire_balles.py", "--", ed, sortie)
    print("   " + ("balles construites" if fini else "ECHEC de la construction"), flush=True)
finally: chaine.effacer(ed); chaine.effacer(os.path.join(DEC, PAQUET))          # mode léger : ne servent qu'à la construction
print("[4/4] apercus", flush=True)
B = [os.path.join(sortie, d, d + ".blend") for d in sorted(os.listdir(sortie))]
B = [b for b in B if os.path.isfile(b) and not os.path.exists(os.path.join(os.path.dirname(b), "apercu.png"))]
if B: blender("--python", BASE + r"\scripts\apercu_balles.py", "--", *B)
print("TERMINE", flush=True)
sys.exit(0 if fini else 1)
