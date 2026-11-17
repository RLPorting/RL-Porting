"""Installation (a faire une fois) :   python setup.py
1. installe les modules Python necessaires (cryptography, pillow) dans outils\\pylibs ;
2. installe UModel (outil d'export de Gildor) dans outils\\umodel s'il est deja telecharge, sinon explique ou le prendre ;
3. verifie le jeu et Blender, et cree config.json.
Les cles de dechiffrement ne sont PAS fournies : elles sont telechargees au premier besoin depuis le depot public CrunchyRL/RLUPKTools."""
import glob, os, subprocess, sys, zipfile

ICI = os.path.dirname(os.path.abspath(__file__))
OUTILS = os.path.join(ICI, "outils")
UMODEL = os.path.join(OUTILS, "umodel")


def etape(n, titre):
    print("\n[%d/3] %s" % (n, titre), flush=True)


def modules():
    etape(1, "Modules Python")
    cible = os.path.join(OUTILS, "pylibs")
    os.makedirs(cible, exist_ok=True)
    try:
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--upgrade", "--target", cible, "cryptography", "pillow"], check=True)
        print("   ok")
    except Exception as e:
        print("   ECHEC (%s). Verifie ta connexion et que pip est installe." % e)
        return False
    return True


def umodel():
    etape(2, "UModel")
    if os.path.isfile(os.path.join(UMODEL, "umodel_64.exe")):
        print("   deja installe")
        return True
    candidats = glob.glob(os.path.join(OUTILS, "umodel*.zip")) + glob.glob(os.path.join(ICI, "umodel*.zip")) + glob.glob(os.path.join(os.path.expanduser("~"), "Downloads", "umodel*.zip"))
    for z in candidats:
        try:
            os.makedirs(UMODEL, exist_ok=True)
            zipfile.ZipFile(z).extractall(UMODEL)
            if os.path.isfile(os.path.join(UMODEL, "umodel_64.exe")):
                print("   installe depuis", z)
                return True
        except Exception:
            pass
    print("   A FAIRE : telecharge UModel (Windows) sur la page de son auteur : https://www.gildor.org/en/projects/umodel")
    print("   puis relance simplement ' python setup.py ' (le zip est trouve tout seul dans Telechargements), ou dezippe-le dans :", UMODEL)
    return False


def vgmstream():
    """lecteur des sons du jeu (onglet Sons) : vgmstream-cli, depuis les versions officielles du projet vgmstream sur GitHub"""
    print("\n[+] vgmstream (sons)", flush=True)
    d = os.path.join(OUTILS, "vgmstream")
    if os.path.isfile(os.path.join(d, "vgmstream-cli.exe")):
        print("   deja installe"); return True
    try:
        import urllib.request, io
        z = urllib.request.urlopen("https://github.com/vgmstream/vgmstream/releases/latest/download/vgmstream-win64.zip", timeout=60).read()
        os.makedirs(d, exist_ok=True); zipfile.ZipFile(io.BytesIO(z)).extractall(d)
        print("   ok"); return True
    except Exception as e:
        print("   ECHEC (%s) : l'onglet Sons ne pourra pas lire les sons. Telecharge vgmstream-win64.zip sur https://github.com/vgmstream/vgmstream/releases et dezippe-le dans %s" % (e, d)); return False


def verifier():
    etape(3, "Jeu et Blender")
    sys.path.insert(0, ICI)
    import app
    jeu = os.path.isdir(app.CFG["cooked"]); bl = os.path.isfile(app.CFG["blender"])
    print("   Rocket League :", app.CFG["cooked"] if jeu else "INTROUVABLE (Reglages > dossier CookedPCConsole)")
    print("   Blender       :", app.CFG["blender"] if bl else "INTROUVABLE (Blender 4.2 ou plus, Reglages)")
    return jeu and bl


if __name__ == "__main__":
    a = modules(); b = umodel(); c = verifier()
    print("\n" + ("Tout est pret." if (a and b and c) else "Il reste des points a regler (voir ci-dessus)."))
    v = vgmstream()
    print("Ensuite : python app.py, puis Reglages > ' Installer l'addon ' (Blender ferme) > ' Mettre a jour le catalogue '.")
