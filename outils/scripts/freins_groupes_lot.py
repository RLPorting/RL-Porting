"""python freins_groupes_lot.py [--force] : ajoute le groupe « RL_Freins » (disques + etriers) aux voitures deja construites (sans les reconstruire).
Saute celles qui l'ont deja (liste _freins_groupes.json)."""
import os, re, subprocess, sys, json
os.environ.setdefault("BLENDER_USER_EXTENSIONS", os.path.join(os.environ.get("LOCALAPPDATA", ""), "RL Porting", "blender_ext_vide")); os.makedirs(os.environ["BLENDER_USER_EXTENSIONS"], exist_ok=True)   # Blender « usine » : extensions à part (sinon il vide celles de l'utilisateur)
BASE = os.environ.get("RL_TOOLS") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VOIT = os.environ.get("RL_VOITURES") or os.path.join(os.path.dirname(BASE), "Voitures")
BLENDER = os.environ.get("RL_BLENDER", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "freins_groupes.py")
EXP = os.path.join(BASE, "export_voitures")
force = "--force" in sys.argv
flag = os.path.join(VOIT, "_freins_groupes.json")
deja = set(json.load(open(flag, encoding="utf-8"))) if os.path.exists(flag) and not force else set()
dossiers = {d.lower(): d for d in os.listdir(EXP)}
ok = ko = 0
for c in sorted(os.listdir(VOIT)):
    cb = os.path.join(VOIT, c, c + ".blend")
    m = re.search(r"\(([^()]*)\)$", c)
    if not m or not os.path.isfile(cb) or c in deja:
        continue
    exp = dossiers.get("body_%s_sf" % m.group(1).lower())
    if not exp:
        print("KO ", c, "(pas d'export)", flush=True); ko += 1; continue
    res = subprocess.run([BLENDER, "-b", "--factory-startup", "--python", SCRIPT, "--", cb, os.path.join(EXP, exp)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    sortie = res.stdout + res.stderr
    if "FREINS_OK" in sortie:
        ok += 1; deja.add(c); print("OK ", c, re.search(r"FREINS_OK (\d+)", sortie).group(1), flush=True)
    else:
        ko += 1; print("KO ", c, sortie[-160:].replace("\n", " "), flush=True)
    json.dump(sorted(deja), open(flag, "w", encoding="utf-8"), ensure_ascii=False)
print("TERMINE", ok, "ok,", ko, "ko")
