"""Met a jour TOUT le catalogue de l'application : voitures (maj_catalogue.py) puis roues, toppers, antennes, bannieres, bordures (generer_catalogue.py), et les balles la premiere fois.
Appele par « Mettre a jour le catalogue » dans les Reglages. Les etapes [n/4] des voitures font avancer la barre ; celles des autres sont ecrites autrement pour ne pas la faire reculer."""
import glob, os, re, subprocess, sys
ICI = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, ICI)
import chaine                                          # accents de la progression


def lancer(script, *args, titre=None):
    p = subprocess.Popen([sys.executable, "-I", os.path.join(ICI, script), *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", creationflags=chaine.BAS)
    for l in p.stdout: print(re.sub(r"^\[(\d/\d)\]", r"   %s \1" % titre, l.rstrip()) if titre else l.rstrip(), flush=True)
    return p.wait()


rc = lancer("maj_catalogue.py")
rc = lancer("generer_catalogue.py", titre="objets") or rc
balles = os.environ.get("RL_BALLES")                   # toutes dans un seul paquet du jeu, absentes des listes ci-dessus -> construites d'un coup si le dossier est vide
if balles and not glob.glob(os.path.join(glob.escape(balles), "*", "*.blend")):
    print("Balles (une dizaine de modeles)...", flush=True); rc = lancer("lote_balles.py", balles, titre="balles") or rc
sys.exit(rc)
