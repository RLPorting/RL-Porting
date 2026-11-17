"""Point d'entree unique du pipeline Rocket League -> Blender.

    python pipeline.py voitures [code ...]   extrait du jeu + construit les voitures (toutes, ou seulement les codes donnes), puis leur donne leurs roues
    python pipeline.py roues                 (re)donne leurs roues propres aux voitures qui en ont (voitures sous licence...)
    python pipeline.py decals [code ...]     extrait les decalcomanies des voitures (longue, facultative) et reconstruit les voitures concernees
    python pipeline.py sockets               ecrit les points d'accroche antenne / topper dans les voitures deja construites
    python pipeline.py verifier              audit des materiaux + test du rig sur toutes les voitures (rapports dans journaux\\)
    python pipeline.py etat                  resume : combien de voitures, de roues, etc.

Les chemins viennent de config.json de l'application RL Porting (ou des valeurs par defaut ci-dessous).
Voir LISEZ-MOI.md pour le detail de la chaine."""
import json, os, subprocess, sys, time

ICI = os.path.dirname(os.path.abspath(__file__))
APP = os.environ.get("RL_PORTING") or os.path.dirname(ICI)          # pipeline.py est dans <depot>\outils
CFG = {}
try:
    CFG = json.load(open(os.path.join(APP, "config.json"), encoding="utf-8"))
except Exception:
    pass
PY = CFG.get("python") or sys.executable
BLENDER = CFG.get("blender") or r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
VOITURES = CFG.get("output") or os.path.join(APP, "Voitures")
SCRIPTS = os.path.join(ICI, "scripts")
JOURNAUX = os.path.join(ICI, "journaux")


def lancer(cmd, sortie=None):
    """lance une commande en affichant sa sortie ; renvoie le code de retour"""
    print(">", " ".join('"%s"' % c if " " in c else c for c in cmd), flush=True)
    if sortie:
        os.makedirs(JOURNAUX, exist_ok=True)
        with open(sortie, "w", encoding="utf-8") as f:
            return subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT).returncode
    return subprocess.run(cmd).returncode


def blender(script, *args, sortie=None):
    return lancer([BLENDER, "-b", "--factory-startup", "--python", os.path.join(SCRIPTS, script), "--"] + list(args), sortie)


def cmd_voitures(codes):
    lancer([PY, "-I", os.path.join(SCRIPTS, "lote.py"), VOITURES, "--apercu"] + codes)
    cmd_roues()


def cmd_roues():
    lancer([PY, "-I", os.path.join(SCRIPTS, "roues_propres_lot.py")])


def cmd_decals(codes):
    lancer([PY, "-I", os.path.join(SCRIPTS, "lote_decals.py"), VOITURES] + codes)
    cmd_roues()


def cmd_sockets():
    blender("sockets_voitures.py", VOITURES, os.path.join(ICI, "export_voitures"), sortie=os.path.join(JOURNAUX, "sockets.log"))


def cmd_verifier():
    audit = os.path.join(JOURNAUX, "audit.jsonl")
    blender("verifier_voitures.py", VOITURES, audit, sortie=os.path.join(JOURNAUX, "audit.out"))
    lignes = [json.loads(l) for l in open(audit, encoding="utf-8")] if os.path.exists(audit) else []
    sains = [r for r in lignes if not r["pb"]]
    print("\nMatieres : %d voitures, %d sans probleme" % (len(lignes), len(sains)))
    for r in lignes:
        if r["pb"]:
            print("  -", r["voiture"], ":", "; ".join(r["pb"][:3]))
    rig = os.path.join(JOURNAUX, "rig.out")
    blender("verifier_rig.py", VOITURES, sortie=rig)
    txt = open(rig, encoding="utf-8", errors="replace").read() if os.path.exists(rig) else ""
    print("\nRig :", next((l for l in txt.splitlines() if l.startswith("BILAN")), "pas de bilan"))
    for l in txt.splitlines():
        if l.startswith("KO"):
            print("  -", l[3:])


def cmd_etat():
    voitures = [d for d in os.listdir(VOITURES) if os.path.isfile(os.path.join(VOITURES, d, d + ".blend"))] if os.path.isdir(VOITURES) else []
    racine = os.path.dirname(VOITURES)
    roues = os.path.join(racine, "Roues")
    flag = os.path.join(racine, "_roues_propres.json")
    propres = len(json.load(open(flag, encoding="utf-8"))) if os.path.exists(flag) else 0
    print("Voitures construites :", len(voitures))
    print("Voitures avec leurs roues propres :", propres)
    print("Jeux de roues extraits :", len(os.listdir(roues)) if os.path.isdir(roues) else 0)
    print("Dossier des voitures :", VOITURES)


def main():
    a = sys.argv[1:]
    cmd = a[0] if a else ""
    t = time.time()
    if cmd == "voitures": cmd_voitures(a[1:])
    elif cmd == "roues": cmd_roues()
    elif cmd == "decals": cmd_decals(a[1:])
    elif cmd == "sockets": cmd_sockets()
    elif cmd == "verifier": cmd_verifier()
    elif cmd == "etat": cmd_etat()
    else:
        print(__doc__); return 1
    print("\nTermine en %d s." % (time.time() - t))
    return 0


if __name__ == "__main__":
    sys.exit(main())
