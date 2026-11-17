"""python -I preparer_commun.py : prepare les objets du paquet commun « Startup.upk » dont certaines voitures ont besoin.
L'Octane n'a pas ses materiaux dans Body_Octane_SF.upk : ses materiaux (MIC_Body_Octane, OctaneChassis_MIC), son modele complet (Body_Octane_SK) et ses textures
(Pepe_Body_D, Pepe_Parts_RGB, Chasis_Pepe_D/N...) sont dans le paquet que le jeu charge au demarrage. D'autres voitures (Psyclops...) les reutilisent.
Etapes : decryptage de Startup.upk -> decrypte_commun\\, export UModel des objets utiles -> export_commun\\Startup\\ (sans rien refaire si c'est deja fait).
Variables : RL_TOOLS (outils), RL_COOKED (dossier CookedPCConsole)."""
import os, subprocess, sys

def _lier_tfc(src, dst):
    """textures pleine resolution (Textures*.tfc du jeu) : lien physique (meme disque), sinon lien symbolique, sinon copie (disques differents : ~21 Go, une seule fois).
    Sans elles UModel n'exporte que les petites versions des textures (balles, roues et voitures floues, normales plates)."""
    import shutil
    for f in (os.link, os.symlink):
        try: f(src, dst); return
        except Exception: pass
    print("textures pleine resolution : copie de %s (%d Mo), une seule fois..." % (os.path.basename(src), os.path.getsize(src) >> 20), flush=True)
    try: shutil.copyfile(src, dst + ".part"); os.replace(dst + ".part", dst)
    except Exception as e: print("textures pleine resolution indisponibles (%s : %s)" % (os.path.basename(src), e), flush=True)

BASE = os.environ.get("RL_TOOLS") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COOKED = os.environ.get("RL_COOKED", r"C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole")
DEC, EXP = os.path.join(BASE, "decrypte_commun"), os.path.join(BASE, "export_commun")
BELOW = 0x00004000
OBJETS = [("MIC_Body_Octane", "MaterialInstanceConstant"), ("OctaneChassis_MIC", "MaterialInstanceConstant"), ("Body_Octane_SK", "SkeletalMesh"),
          ("Body_Octane_Curvature_New", "Texture2D"), ("Pepe_Body_BlankSkin", "Texture2D"), ("Pepe_Body_D", "Texture2D"), ("Pepe_Parts_RGB", "Texture2D")]
MARQUEUR = os.path.join(EXP, "Startup", "MaterialInstanceConstant", "MIC_Body_Octane.props.txt")


def pret():
    return os.path.isfile(MARQUEUR) and os.path.isfile(os.path.join(EXP, "Startup", "SkeletalMesh3", "Body_Octane_SK.psk"))


def main():
    if pret():
        print("deja pret"); return 0
    os.makedirs(DEC, exist_ok=True)
    if not os.path.isfile(os.path.join(DEC, "Startup.upk")):
        print("[1/2] decryptage de Startup.upk (150 Mo)...", flush=True)
        subprocess.run([sys.executable, "-I", os.path.join(BASE, "scripts", "unpack_rl.py"), "Startup.upk"],
                       env=dict(os.environ, RL_OUT=DEC, RL_COOKED=COOKED, RL_TOOLS=BASE), creationflags=BELOW)
    for f in os.listdir(COOKED):                       # textures en pleine resolution : fichiers .tfc du jeu (liens, pas de copie)
        if f.lower().startswith("textures") and f.lower().endswith(".tfc") and os.path.exists(os.path.join(DEC, f)) and not os.path.samefile(os.path.join(DEC, f), os.path.join(COOKED, f)):  # recréé si le jeu a été mis à jour (sinon lien vers l'ancienne version)
            try: os.remove(os.path.join(DEC, f))
            except OSError: pass
        if f.lower().startswith("textures") and f.lower().endswith(".tfc") and not os.path.exists(os.path.join(DEC, f)):
            _lier_tfc(os.path.join(COOKED, f), os.path.join(DEC, f))
    print("[2/2] export des materiaux et textures...", flush=True)
    for nom, classe in OBJETS:
        subprocess.run([os.path.join(BASE, "umodel", "umodel_64.exe"), "-game=rocketleague", "-path=" + DEC, "-out=" + EXP, "-export", "Startup.upk", nom, classe],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BELOW)
    ok = pret()
    print("TERMINE" if ok else "ECHEC : objets introuvables dans Startup.upk", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
