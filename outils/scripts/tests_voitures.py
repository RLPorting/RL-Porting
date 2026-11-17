"""python -I tests_voitures.py [--workers=N] [--voitures=<dossier>] [mot1 mot2 ...]
Lance verifier_materiaux.py sur toutes les voitures de la bibliothèque (ou celles dont le nom contient un des mots),
réparties sur N Blender en parallèle (priorité basse). Résumé à l'écran + rapport tests_voitures.jsonl dans le dossier d'outils.
Code de sortie 1 s'il y a au moins une erreur (pour s'en servir avant de livrer une modification des scripts de construction)."""
import os, sys, json, subprocess, glob, concurrent.futures as cf, time
os.environ.setdefault("BLENDER_USER_EXTENSIONS", os.path.join(os.environ.get("LOCALAPPDATA", ""), "RL Porting", "blender_ext_vide")); os.makedirs(os.environ["BLENDER_USER_EXTENSIONS"], exist_ok=True)   # Blender « usine » : extensions à part (sinon il vide celles de l'utilisateur)

BASE = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BLENDER = os.environ.get("RL_BLENDER", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
VOIT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "Voitures")
workers = 4; mots = []
for a in sys.argv[1:]:
    if a.startswith("--workers="): workers = max(1, int(a.split("=", 1)[1]))
    elif a.startswith("--voitures="): VOIT = a.split("=", 1)[1]
    else: mots.append(a.lower())

blends = []
for d in sorted(os.listdir(VOIT)):
    b = os.path.join(VOIT, d, d + ".blend")
    if os.path.isfile(b) and (not mots or any(m in d.lower() for m in mots)): blends.append(b)
rapport = os.path.join(BASE, "tests_voitures.jsonl")
if os.path.exists(rapport): os.remove(rapport)
parts = [blends[i::workers] for i in range(workers) if blends[i::workers]]
t = time.time()


def lot(lst):
    tmp = rapport + ".%d" % id(lst)
    subprocess.run([BLENDER, "-b", "--factory-startup", "--python", os.path.join(BASE, "scripts", "verifier_materiaux.py"), "--", tmp] + lst,
                   capture_output=True, creationflags=0x00004000)
    return tmp


with cf.ThreadPoolExecutor(len(parts) or 1) as ex: fichiers = list(ex.map(lot, parts))
res = []
with open(rapport, "w", encoding="utf-8") as out:
    for f in fichiers:
        if os.path.exists(f):
            for l in open(f, encoding="utf-8"): out.write(l); res.append(json.loads(l))
            os.remove(f)
vus = {r["blend"] for r in res}
for b in blends:
    if b not in vus: res.append({"blend": b, "ok": False, "erreurs": ["non vérifiée (Blender a planté ?)"], "avert": []})
ko = [r for r in res if not r["ok"]]
print("TESTS %d voitures, %d OK, %d en erreur, %d avec avertissements (%.0f s, %d Blender)" % (len(res), len(res) - len(ko), len(ko), sum(1 for r in res if r["avert"]), time.time() - t, len(parts)))
for r in ko: print("  ERREUR", os.path.basename(r["blend"]), "|", " ; ".join(r["erreurs"][:4]))
sys.exit(1 if ko else 0)
