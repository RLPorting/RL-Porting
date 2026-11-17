"""python roues_placement_lot.py : place les roues de chaque voiture déjà construite comme dans le jeu (voir roues_placement.py).
Les voitures déjà traitées (propriété « roues_placees ») sont sautées par le script lui-même."""
import os, re, subprocess, sys
os.environ.setdefault("BLENDER_USER_EXTENSIONS", os.path.join(os.environ.get("LOCALAPPDATA", ""), "RL Porting", "blender_ext_vide")); os.makedirs(os.environ["BLENDER_USER_EXTENSIONS"], exist_ok=True)   # Blender « usine » : extensions à part (sinon il vide celles de l'utilisateur)
BASE = os.environ.get("RL_TOOLS") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VOIT = os.environ.get("RL_VOITURES") or os.path.join(os.path.dirname(BASE), "Voitures")
BLENDER = os.environ.get("RL_BLENDER", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "roues_placement.py")
DEC = os.path.join(BASE, "decrypte_voitures")
paquets = {f.lower(): f for f in os.listdir(DEC)}
ok = ko = deja = 0
for c in sorted(os.listdir(VOIT)):
    cb = os.path.join(VOIT, c, c + ".blend")
    m = re.search(r"\(([^()]*)\)$", c)
    if not m or not os.path.isfile(cb):
        continue
    upk = paquets.get("body_%s_sf.upk" % m.group(1).lower())
    if not upk:
        print("KO ", c, "(paquet introuvable)", flush=True); ko += 1; continue
    res = subprocess.run([BLENDER, "-b", "--factory-startup", "--python", SCRIPT, "--", cb, os.path.join(DEC, upk)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    s = res.stdout + res.stderr
    if "PLACEMENT_OK" in s: ok += 1; print("OK ", c, flush=True)
    elif "PLACEMENT_DEJA" in s: deja += 1
    else: ko += 1; print("KO ", c, s[-200:].replace("\n", " "), flush=True)
print("TERMINE", ok, "ok,", deja, "deja,", ko, "ko")
