"""python -I lote_roues.py <dossier_sortie> [--force] : construit toutes les roues (par paquets de 120 par Blender) puis les apercus."""
import os, sys, subprocess, re
os.environ.setdefault("BLENDER_USER_EXTENSIONS", os.path.join(os.environ.get("LOCALAPPDATA", ""), "RL Porting", "blender_ext_vide")); os.makedirs(os.environ["BLENDER_USER_EXTENSIONS"], exist_ok=True)   # Blender « usine » : extensions à part (sinon il vide celles de l'utilisateur)
BASE = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BLENDER = os.environ.get("RL_BLENDER", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"); BELOW = 0x00004000
sortie = sys.argv[1]; force = "--force" in sys.argv; EXP = BASE + r"\export_roues"; os.makedirs(sortie, exist_ok=True)
fait = set()
if not force:
    for d in os.listdir(sortie):
        m = re.search(r"\((wheel_[^)]*)\)$", d, re.I)
        if m and os.path.exists(os.path.join(sortie, d, d + ".blend")): fait.add(m.group(1).lower())
tous = [d for d in sorted(os.listdir(EXP)) if d.lower() not in fait]
print(len(tous), "roues a construire", flush=True)
rap = open(BASE + r"\lote_roues_rapport.jsonl", "a", encoding="utf-8")
for i in range(0, len(tous), 120):
    lot = tous[i:i + 120]
    r = subprocess.run([BLENDER, "-b", "--factory-startup", "--python", BASE + r"\scripts\construire_roues.py", "--", EXP, sortie] + lot, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=BELOW, env=dict(os.environ, RL_TOOLS=BASE))
    for l in r.stdout.splitlines():
        if l.startswith("ROUE "): rap.write(l[5:] + "\n")
    rap.flush(); print(i + len(lot), "/", len(tous), flush=True)
print("apercus...", flush=True)
subprocess.run([BLENDER, "-b", "--factory-startup", "--python", BASE + r"\scripts\apercu_roues.py", "--", sortie], creationflags=BELOW, capture_output=True)
print("TERMINE", flush=True)
