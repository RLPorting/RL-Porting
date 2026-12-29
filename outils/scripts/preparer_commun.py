"""python -I preparer_commun.py : prepare les objets du paquet commun « Startup.upk » dont certaines voitures ont besoin.
L'Octane n'a pas ses materiaux dans Body_Octane_SF.upk : ses materiaux (MIC_Body_Octane, OctaneChassis_MIC), son modele complet (Body_Octane_SK) et ses textures
(Pepe_Body_D, Pepe_Parts_RGB, Chasis_Pepe_D/N...) sont dans le paquet que le jeu charge au demarrage. D'autres voitures (Psyclops...) les reutilisent.
Etapes : decryptage de Startup.upk -> decrypte_commun\\, export UModel des objets utiles -> export_commun\\Startup\\ (sans rien refaire si c'est deja fait).
Variables : RL_TOOLS (outils), RL_COOKED (dossier CookedPCConsole)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chaine

DEC, EXP = os.path.join(chaine.BASE, "decrypte_commun"), os.path.join(chaine.BASE, "export_commun")
OBJETS = [("MIC_Body_Octane", "MaterialInstanceConstant"), ("OctaneChassis_MIC", "MaterialInstanceConstant"), ("Body_Octane_SK", "SkeletalMesh"),
          ("Body_Octane_Curvature_New", "Texture2D"), ("Pepe_Body_BlankSkin", "Texture2D"), ("Pepe_Body_D", "Texture2D"), ("Pepe_Parts_RGB", "Texture2D")]
MARQUEUR = os.path.join(EXP, "Startup", "MaterialInstanceConstant", "MIC_Body_Octane.props.txt")


def pret():
    return os.path.isfile(MARQUEUR) and os.path.isfile(os.path.join(EXP, "Startup", "SkeletalMesh3", "Body_Octane_SK.psk"))


def dechiffrer():
    """Startup.upk ouvert (refait après une mise à jour du jeu) -> vrai si c'est fait"""
    if not chaine.a_jour(DEC, "Startup.upk"): print("[1/2] decryptage de Startup.upk (150 Mo)...", flush=True)
    rate = chaine.ouvrir(DEC, ["Startup.upk"]); chaine.lier_tfc(DEC)
    if rate: print("   Startup.upk : %s" % rate["Startup.upk"], flush=True)
    return not rate


def exporter(noms):
    """ces textures de Startup.upk ; une par une ensuite, car UModel s'arrête parfois sur un nom"""
    chaine.umodel(DEC, EXP, "Startup.upk", *["-obj=" + n for n in noms])
    for n in manquantes(noms): chaine.umodel(DEC, EXP, "Startup.upk", objet=(n, "Texture2D"))


def manquantes(noms):
    """textures communes des matériaux du jeu (shaders_jeu.py, 2026-12-22) pas encore exportées ; absentes.txt : celles que UModel n'a pas su sortir"""
    f = os.path.join(EXP, "Startup", "absentes.txt")
    try:
        with open(f, encoding="utf-8") as g: vues = set(g.read().split())
    except OSError: vues = set()
    return [n for n in noms if n not in vues and not os.path.isfile(os.path.join(EXP, "Startup", "Texture2D", n + ".tga"))]


def textures(noms):
    """exporte ces textures du paquet commun, une seule fois"""
    with chaine.Seul("commun"): return _textures(noms)


JEU = {"Flow_03", "T_Tile_GrillGrid00_D"}      # rangées dans TAGame.upk : flammes de l'Emperor II: Scorched, grille du Harbinger GXT (2026-12-24)


def _du_jeu(noms):
    """images rangées dans TAGame.upk : paquet ouvert une seule fois, images mises avec les communes, puis paquet effacé (170 Mo)"""
    e = os.path.join(EXP, "TAGame"); s = os.path.join(EXP, "Startup", "Texture2D"); os.makedirs(s, exist_ok=True)
    try:
        if chaine.ouvrir(DEC, ["TAGame.upk"]): return
        for n in noms:
            chaine.umodel(DEC, EXP, "TAGame.upk", objet=(n, "Texture2D")); f = os.path.join(e, "Texture2D", n + ".tga")
            if os.path.isfile(f): os.replace(f, os.path.join(s, n + ".tga"))
    finally: chaine.effacer(os.path.join(DEC, "TAGame.upk")); chaine.effacer(e)


def _textures(noms):
    noms = manquantes(noms)
    if not noms: return 0
    if not dechiffrer(): return 1                                      # rien n'est noté « absent » : ce sera retenté la prochaine fois
    if JEU & set(noms): _du_jeu([n for n in noms if n in JEU]); noms = manquantes(noms)
    if not noms: return 0
    exporter(noms); reste = manquantes(noms)
    if reste:
        os.makedirs(os.path.join(EXP, "Startup"), exist_ok=True)
        with open(os.path.join(EXP, "Startup", "absentes.txt"), "a", encoding="utf-8") as g: g.write("\n".join(reste) + "\n")
    print("textures communes : %d exportees, %d absentes %s" % (len(noms) - len(reste), len(reste), reste), flush=True)
    return 0


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--textures": return textures(sys.argv[2].split(","))
    with chaine.Seul("commun"): return _preparer()


def _preparer():
    if pret():
        print("deja pret"); return 0
    if not dechiffrer(): return 1
    print("[2/2] export des materiaux et textures...", flush=True)
    for nom, classe in OBJETS: chaine.umodel(DEC, EXP, "Startup.upk", objet=(nom, classe))
    ok = pret()
    print("TERMINE" if ok else "ECHEC : objets introuvables dans Startup.upk", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
