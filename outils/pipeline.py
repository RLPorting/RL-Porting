"""La chaîne Rocket League -> Blender en ligne de commande, sans ouvrir l'application.

    python pipeline.py voitures [--force] [code ...]     fabrique ces voitures (sans code : toutes) ; --force : même celles déjà faites
    python pipeline.py decals [code ...]                 liste et vignettes des décalcomanies de ces voitures
    python pipeline.py objets <catégorie> <code ...>     roues, toppers, antennes, bannieres ou bordures
    python pipeline.py balles                            toutes les balles
    python pipeline.py maps <code ...>                   ces maps (une à trois minutes chacune, Blender 5 ou plus)
    python pipeline.py catalogue                         comme « Mettre à jour le catalogue » dans les Réglages
    python pipeline.py etat                              ce qui est déjà fabriqué, dossier par dossier

Les dossiers et les réglages sont ceux de l'application (config.json). Le détail de la chaîne est dans LISEZ-MOI.md."""
import os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app

OBJETS = ("roues", "toppers", "antennes", "bannieres", "bordures")


def lancer(script, *args):
    return subprocess.run([app.CFG["python"], "-I", app.sc(script), *args], env=app.env_outils()).returncode


def etat():
    for cle in app.PROFIL["bibliotheques"]:
        d = app.CFG.get(cle) or ""; n = [x for x in os.listdir(d) if any(f.endswith(".blend") for f in os.listdir(os.path.join(d, x)))] if os.path.isdir(d) else []
        if n: print("%5d  %s" % (len(n), d))
    return 0


def main():
    cmd, a = (sys.argv[1:2] or [""])[0], sys.argv[2:]; t = time.time()
    if cmd == "voitures": rc = lancer("lote.py", app.CFG["output"], "--workers=%d" % app.nb_workers(), *a)
    elif cmd == "decals": rc = lancer("lote_decals.py", app.CFG["output"], *a)
    elif cmd == "objets" and a and a[0] in OBJETS and a[1:]: rc = lancer("extraire_objet.py", a[0], app.CFG[a[0]], *a[1:])
    elif cmd == "balles": rc = lancer("lote_balles.py", app.CFG["balles"])
    elif cmd == "maps" and a: rc = lancer("maps_jeu.py", app.CFG["maps"], *a)
    elif cmd == "catalogue": rc = lancer("maj_tout.py")
    elif cmd == "etat": rc = etat()
    else: print(__doc__); return 1
    print("\nTerminé en %d s." % (time.time() - t)); return rc


if __name__ == "__main__": sys.exit(main())
