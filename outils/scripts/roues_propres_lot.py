"""python roues_propres_lot.py [--force] : donne a chaque voiture SA roue quand un jeu de roues de meme nom existe (voitures sous licence...).
Appariement par nom affiche (« BMW M3 (E30) » <-> « BMW M3 (E30) (wheel_chrisp_SF) »). Saute les voitures deja faites (propriete roues_propres de la collection)."""
import os, re, subprocess, sys, json
os.environ.setdefault("BLENDER_USER_EXTENSIONS", os.path.join(os.environ.get("LOCALAPPDATA", ""), "RL Porting", "blender_ext_vide")); os.makedirs(os.environ["BLENDER_USER_EXTENSIONS"], exist_ok=True)   # Blender « usine » : extensions à part (sinon il vide celles de l'utilisateur)
BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BLENDER = os.environ.get("RL_BLENDER", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "roues_propres.py")
force = "--force" in sys.argv
nom = lambda d: re.sub(r"\s*\([^()]*\)$", "", d).strip().lower()
roues = {}
for d in os.listdir(os.path.join(BASE, "Roues")):
    roues.setdefault(nom(d), []).append(d)
fait = ok = ko = 0
flag = os.path.join(BASE, "_roues_propres.json")
deja = set(json.load(open(flag, encoding="utf-8"))) if os.path.exists(flag) and not force else set()
for c in sorted(os.listdir(os.path.join(BASE, "Voitures"))):
    cb = os.path.join(BASE, "Voitures", c, c + ".blend")
    cands = roues.get(nom(c))
    if not cands or not os.path.isfile(cb) or c in deja:
        continue
    r = sorted(cands, key=lambda x: (len(x), x))[0]
    rb = os.path.join(BASE, "Roues", r, r + ".blend")
    if not os.path.isfile(rb):
        continue
    res = subprocess.run([BLENDER, "-b", "--factory-startup", "--python", SCRIPT, "--", cb, rb], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if "ROUES_OK" in res.stdout:
        ok += 1; deja.add(c)
        print("OK ", c, "<-", r, flush=True)
    else:
        ko += 1; print("KO ", c, "<-", r, (res.stdout + res.stderr)[-200:].replace("\n", " "), flush=True)
    json.dump(sorted(deja), open(flag, "w", encoding="utf-8"), ensure_ascii=False)
print("BILAN ok", ok, "ko", ko)
