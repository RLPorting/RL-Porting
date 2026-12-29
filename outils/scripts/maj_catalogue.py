"""Met a jour le catalogue des voitures (appele par le bouton « Mettre a jour » de RL Porting).
    python -I maj_catalogue.py
Etapes : (1) decrypte les packages d'icones Body_*_T_SF.upk nouveaux ; si des cles manquent -> telecharge la liste de cles a jour
(CrunchyRL/RLUPKTools, depot public) et reessaie ; (2) exporte les miniatures nouvelles avec UModel ; (3) met a jour items.json (noms) ;
(4) relance make_icones.py (vignettes, index CSV, planches). Chaque etape ecrit une ligne « [n/4] ... » lue par l'interface."""
import os, sys, subprocess, time, urllib.request, json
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
BASE = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
COOKED = os.environ.get("RL_COOKED", r"C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole")
PY = os.environ.get("RL_PYTHON", sys.executable)
DEC = os.path.join(BASE, "decrypte_icones"); EXP = os.path.join(BASE, "export_icones")
BELOW = 0x00004000
RAW = "https://raw.githubusercontent.com/CrunchyRL/RLUPKTools/HEAD/"

def run(cmd, env=None, timeout=1800):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, creationflags=BELOW, encoding="utf-8", errors="replace")

def liste_valide(nom, data):
    """2026-12-22 : ces listes viennent d'internet (dépôt public) : refusées si la taille ou la forme n'est pas celle attendue ; l'ancienne est alors gardée"""
    import base64
    try:
        if not 1000 < len(data) < 60000000: return False
        if nom == "items.json":
            it = json.loads(data.decode("utf-8-sig"))["Items"]
            return isinstance(it, list) and len(it) > 1000 and all(isinstance(x, dict) for x in it)
        return all(len(base64.b64decode(l, validate=True)) == 32 for l in data.split())
    except Exception: return False

def telecharger(nom, dest):
    try:
        data = urllib.request.urlopen(RAW + nom, timeout=60).read(60000001)
        if not liste_valide(nom, data): print("   (%s recu mais refuse : contenu inattendu, l'ancien est garde)" % nom, flush=True); return False
        old = open(dest, "rb").read() if os.path.exists(dest) else b""
        if data != old:
            open(dest + ".tmp", "wb").write(data); os.replace(dest + ".tmp", dest); return True
    except Exception as e:
        print("   (telechargement impossible de %s : %s)" % (nom, e), flush=True)
    return False

os.makedirs(DEC, exist_ok=True); os.makedirs(EXP, exist_ok=True)
for tfc in [f for f in os.listdir(COOKED) if f.lower().startswith("textures") and f.lower().endswith(".tfc")]:
    t = os.path.join(DEC, tfc)
    if os.path.exists(t) and not (os.path.samefile(t, os.path.join(COOKED, tfc)) or (os.path.getsize(t) == os.path.getsize(os.path.join(COOKED, tfc)) and os.path.getmtime(t) >= os.path.getmtime(os.path.join(COOKED, tfc)))):  # recréé si le jeu a été mis à jour (sinon lien vers l'ancienne version)
        try: os.remove(t)
        except OSError: pass
    if not os.path.exists(t):
        _lier_tfc(os.path.join(COOKED, tfc), t)

# ---- 1. decryptage ----
paquets = sorted(f for f in os.listdir(COOKED) if f.lower().startswith("body_") and f.lower().endswith("_t_sf.upk"))
# le paquet déchiffré ne sert qu'à sortir la miniature : déchiffré seulement si elle manque dans export_icones, effacé juste après (place disque, 2026-12-06)
nouveaux = [p for p in paquets if not os.path.exists(os.path.join(DEC, p)) and not os.path.isdir(os.path.join(EXP, os.path.splitext(p)[0]))]
print("[1/4] %d packages d'icones, %d nouveaux a decrypter" % (len(paquets), len(nouveaux)), flush=True)
env = dict(os.environ, RL_OUT=DEC, RL_TOOLS=BASE, RL_COOKED=COOKED)
echecs = []
if nouveaux:
    # lots indépendants, plusieurs à la fois (2026-12-06, comme lote_decals) ; un seul en mode jeu ou sans liste de clés
    import concurrent.futures as cf
    nb = 1 if (os.environ.get("RL_WORKERS") == "1" or not os.path.isfile(os.path.join(BASE, "telechargements", "keys.txt"))) else max(1, min(4, len(nouveaux) // 30))
    taille = min(120, -(-len(nouveaux) // nb))
    with cf.ThreadPoolExecutor(nb) as ex:
        list(ex.map(lambda lot: run([PY, "-I", os.path.join(BASE, "scripts", "unpack_rl.py")] + lot, env=env), [nouveaux[i:i + taille] for i in range(0, len(nouveaux), taille)]))
    echecs = [p for p in nouveaux if not os.path.exists(os.path.join(DEC, p))]
    if echecs:
        print("   %d sans cle -> mise a jour de la liste de cles..." % len(echecs), flush=True)
        if telecharger("keys.txt", os.path.join(BASE, "telechargements", "keys.txt")):
            res = run([PY, "-I", os.path.join(BASE, "scripts", "unpack_rl.py")] + echecs, env=env)
            echecs = [p for p in echecs if not os.path.exists(os.path.join(DEC, p))]
        print("   cles : %d package(s) toujours illisibles (voitures trop recentes)" % len(echecs), flush=True)

# ---- 2. miniatures ----
a_exporter = [p for p in os.listdir(DEC) if p.lower().endswith(".upk") and not os.path.isdir(os.path.join(EXP, os.path.splitext(p)[0]))]
print("[2/4] %d miniature(s) a exporter" % len(a_exporter), flush=True)
UMODEL = [os.path.join(BASE, "umodel", "umodel_64.exe"), "-game=rocketleague", "-path=" + DEC, "-out=" + EXP, "-export", "-nomesh", "-nostat", "-noanim", "-nolightmap"]
# plusieurs paquets par lancement d'UModel (-pkg=, même export, 2026-12-06) ; si un lot plante, il est effacé et refait un par un juste après
for i in range(0, len(a_exporter), 100):
    lot = a_exporter[i:i + 100]
    if run(UMODEL + [lot[0]] + ["-pkg=" + x for x in lot[1:]]).returncode != 0:
        import shutil
        for x in lot: shutil.rmtree(os.path.join(EXP, os.path.splitext(x)[0]), ignore_errors=True)
    print("   %d/%d" % (min(i + 100, len(a_exporter)), len(a_exporter)), flush=True)
for p in a_exporter:                                                         # repli : un par un, comme avant
    if not os.path.isdir(os.path.join(EXP, os.path.splitext(p)[0])): run(UMODEL + [p])
for p in os.listdir(DEC):                                                    # miniatures sorties : les paquets déchiffrés ne servent plus
    if p.lower().endswith(".upk"):
        try: os.remove(os.path.join(DEC, p))
        except OSError: pass

# ---- 3. noms ----
print("[3/4] liste des noms (items.json)", flush=True)
if telecharger("items.json", os.path.join(BASE, "telechargements", "items.json")): print("   noms mis a jour", flush=True)
sys.path.append(os.path.join(BASE, "scripts")); import noms_ajoutes; noms_ajoutes.completer(BASE)      # objets plus récents que la liste publique (2026-12-28)

# ---- 4. vignettes + index ----
print("[4/4] vignettes et index", flush=True)
res = run([PY, "-I", os.path.join(BASE, "scripts", "make_icones.py")], env=env)
print("   " + (res.stdout.strip().splitlines() or ["?"])[-1], flush=True)

# ---- vignettes des décalcomanies de toutes les voitures (mode léger, 2026-11-24) : seulement la liste et les icônes officielles,
# aucune texture de skin (le décal choisi est fabriqué à l'envoi). Les anciennes listes (version 1) sont refaites.
VOIT = os.environ.get("RL_VOITURES", "")
if VOIT:
    print("[etape] Vignettes des décalcomanies", flush=True)
    res = run([PY, "-I", os.path.join(BASE, "scripts", "lote_decals.py"), VOIT], env=dict(os.environ, RL_TOOLS=BASE, RL_COOKED=COOKED), timeout=6 * 3600)
    lignes = [l for l in res.stdout.splitlines() if " -> " in l]
    print("   décalcomanies : %d voitures, %d mises à jour" % (len(lignes), sum(1 for l in lignes if "-> ok" in l)), flush=True)
print("TERMINE", flush=True)
