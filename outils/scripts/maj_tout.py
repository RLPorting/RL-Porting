"""Met a jour TOUT le catalogue de l'application : voitures (maj_catalogue.py) puis roues, toppers, antennes, bannieres, bordures (generer_catalogue.py).
Appele par « Mettre a jour le catalogue » dans les Reglages."""
import os, subprocess, sys
ICI = os.path.dirname(os.path.abspath(__file__))
rc = 0
for script in ("maj_catalogue.py", "generer_catalogue.py"):
    p = subprocess.Popen([sys.executable, "-I", os.path.join(ICI, script)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    for ligne in p.stdout:
        print(ligne.rstrip().replace("[1/3]", "   objets 1/3").replace("[2/3]", "   objets 2/3").replace("[3/3]", "   objets 3/3"), flush=True)
    p.wait(); rc = rc or p.returncode
sys.exit(rc)
