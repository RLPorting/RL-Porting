"""Met a jour TOUT le catalogue de l'application : voitures (maj_catalogue.py) puis roues, toppers, antennes, bannieres, bordures (generer_catalogue.py).
Appele par « Mettre a jour le catalogue » dans les Reglages."""
import glob, os, subprocess, sys
ICI = os.path.dirname(os.path.abspath(__file__))
rc = 0
for script in ("maj_catalogue.py", "generer_catalogue.py"):
    p = subprocess.Popen([sys.executable, "-I", os.path.join(ICI, script)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    for ligne in p.stdout:
        print(ligne.rstrip().replace("[1/3]", "   objets 1/3").replace("[2/3]", "   objets 2/3").replace("[3/3]", "   objets 3/3"), flush=True)
    p.wait(); rc = rc or p.returncode
# balles : toutes dans un seul paquet du jeu (Mutators_Balls_SF.upk), absentes des listes ci-dessus -> construites d'un coup si le dossier est vide
balles = os.environ.get("RL_BALLES")
if balles and not glob.glob(os.path.join(balles, "*", "*.blend")):
    print("Balles (une dizaine de modeles)...", flush=True)
    p = subprocess.Popen([sys.executable, "-I", os.path.join(ICI, "lote_balles.py"), balles], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    for ligne in p.stdout:
        print(ligne.rstrip().replace("[1/4]", "   balles 1/4").replace("[2/4]", "   balles 2/4").replace("[3/4]", "   balles 3/4").replace("[4/4]", "   balles 4/4"), flush=True)
    p.wait(); rc = rc or p.returncode
sys.exit(rc)
