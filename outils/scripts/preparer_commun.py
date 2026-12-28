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
        except FileExistsError: return                 # posé entre-temps par l'autre programme (voiture et roue se construisent en même temps, 2026-12-23) : surtout pas de copie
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


class Seul:
    """une seule préparation du paquet commun à la fois, même demandée par deux programmes (voiture et roue se construisent en même temps, 2026-12-23) ; se libère tout seul si l'un s'arrête"""
    def __enter__(s):
        import time; os.makedirs(DEC, exist_ok=True); s.f = open(os.path.join(DEC, "verrou"), "a+b")
        try: import msvcrt
        except ImportError: return s
        for _ in range(3600):
            try: s.f.seek(0); msvcrt.locking(s.f.fileno(), msvcrt.LK_NBLCK, 1); break
            except OSError: time.sleep(0.5)
        return s
    def __exit__(s, *a): s.f.close()


def pret():
    return os.path.isfile(MARQUEUR) and os.path.isfile(os.path.join(EXP, "Startup", "SkeletalMesh3", "Body_Octane_SK.psk"))


def dechiffrer():
    os.makedirs(DEC, exist_ok=True)
    d_, j_ = os.path.join(DEC, "Startup.upk"), os.path.join(COOKED, "Startup.upk")
    if not os.path.isfile(d_) or (os.path.isfile(j_) and os.path.getmtime(d_) < os.path.getmtime(j_)):      # refait après une mise à jour du jeu (2026-12-22)
        print("[1/2] decryptage de Startup.upk (150 Mo)...", flush=True)
        subprocess.run([sys.executable, "-I", os.path.join(BASE, "scripts", "unpack_rl.py"), "Startup.upk"],
                       env=dict(os.environ, RL_OUT=DEC, RL_COOKED=COOKED, RL_TOOLS=BASE), creationflags=BELOW)
    for f in os.listdir(COOKED):                       # textures en pleine resolution : fichiers .tfc du jeu (liens, pas de copie)
        if f.lower().startswith("textures") and f.lower().endswith(".tfc") and os.path.exists(os.path.join(DEC, f)) and not (os.path.samefile(os.path.join(DEC, f), os.path.join(COOKED, f)) or (os.path.getsize(os.path.join(DEC, f)) == os.path.getsize(os.path.join(COOKED, f)) and os.path.getmtime(os.path.join(DEC, f)) >= os.path.getmtime(os.path.join(COOKED, f)))):  # recréé si le jeu a été mis à jour (sinon lien vers l'ancienne version)
            try: os.remove(os.path.join(DEC, f))
            except OSError: pass
        if f.lower().startswith("textures") and f.lower().endswith(".tfc") and not os.path.exists(os.path.join(DEC, f)):
            _lier_tfc(os.path.join(COOKED, f), os.path.join(DEC, f))


def manquantes(noms):
    """textures communes des matériaux du jeu (shaders_jeu.py, 2026-12-22) pas encore exportées ; absentes.txt : celles que UModel n'a pas su sortir"""
    f = os.path.join(EXP, "Startup", "absentes.txt")
    vues = set(open(f, encoding="utf-8").read().split()) if os.path.isfile(f) else set()
    return [n for n in noms if n not in vues and not os.path.isfile(os.path.join(EXP, "Startup", "Texture2D", n + ".tga"))]


def textures(noms):
    """exporte ces textures du paquet commun, une seule fois"""
    with Seul(): return _textures(noms)


JEU = {"Flow_03", "T_Tile_GrillGrid00_D"}      # rangées dans TAGame.upk : flammes de l'Emperor II: Scorched, grille du Harbinger GXT (2026-12-24)


def _du_jeu(noms):
    """images rangées dans TAGame.upk : paquet ouvert une seule fois, images mises avec les communes, puis paquet effacé (170 Mo)"""
    import shutil
    d = os.path.join(DEC, "TAGame.upk"); e = os.path.join(EXP, "TAGame"); s = os.path.join(EXP, "Startup", "Texture2D"); os.makedirs(s, exist_ok=True)
    subprocess.run([sys.executable, "-I", os.path.join(BASE, "scripts", "unpack_rl.py"), "TAGame.upk"], env=dict(os.environ, RL_OUT=DEC, RL_COOKED=COOKED, RL_TOOLS=BASE), creationflags=BELOW)
    for n in noms:
        subprocess.run([os.path.join(BASE, "umodel", "umodel_64.exe"), "-game=rocketleague", "-path=" + DEC, "-out=" + EXP, "-export", "TAGame.upk", n, "Texture2D"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BELOW)
        f = os.path.join(e, "Texture2D", n + ".tga")
        if os.path.isfile(f): os.replace(f, os.path.join(s, n + ".tga"))
    if os.path.isfile(d): os.remove(d)
    shutil.rmtree(e, ignore_errors=True)


def _textures(noms):
    noms = manquantes(noms)
    if not noms: return 0
    if JEU & set(noms): dechiffrer(); _du_jeu([n for n in noms if n in JEU]); noms = manquantes(noms)
    if not noms: return 0
    dechiffrer()
    subprocess.run([os.path.join(BASE, "umodel", "umodel_64.exe"), "-game=rocketleague", "-path=" + DEC, "-out=" + EXP, "-export", *["-obj=" + n for n in noms], "Startup.upk"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BELOW)
    reste = [n for n in noms if not os.path.isfile(os.path.join(EXP, "Startup", "Texture2D", n + ".tga"))]
    for n in reste:                                    # une par une : UModel s'arrête parfois sur un nom
        subprocess.run([os.path.join(BASE, "umodel", "umodel_64.exe"), "-game=rocketleague", "-path=" + DEC, "-out=" + EXP, "-export", "Startup.upk", n, "Texture2D"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BELOW)
    reste = manquantes(reste)
    if reste:
        os.makedirs(os.path.join(EXP, "Startup"), exist_ok=True); open(os.path.join(EXP, "Startup", "absentes.txt"), "a", encoding="utf-8").write("\n".join(reste) + "\n")
    print("textures communes : %d exportees, %d absentes %s" % (len(noms) - len(reste), len(reste), reste), flush=True)
    return 0


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--textures": return textures(sys.argv[2].split(","))
    with Seul(): return _preparer()


def _preparer():
    if pret():
        print("deja pret"); return 0
    dechiffrer()
    print("[2/2] export des materiaux et textures...", flush=True)
    for nom, classe in OBJETS:
        subprocess.run([os.path.join(BASE, "umodel", "umodel_64.exe"), "-game=rocketleague", "-path=" + DEC, "-out=" + EXP, "-export", "Startup.upk", nom, classe],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BELOW)
    ok = pret()
    print("TERMINE" if ok else "ECHEC : objets introuvables dans Startup.upk", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
