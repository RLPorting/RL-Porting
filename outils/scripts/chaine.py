"""Ce que tous les scripts de fabrication ont en commun (2026-12-29 ; avant : la même fonction recopiée dans neuf fichiers, avec des différences).
  lier_tfc(dossier)            textures pleine résolution du jeu visibles dans un dossier de travail, sans prendre de place
  ouvrir(dossier, paquets)     paquets du jeu rendus lisibles dans ce dossier ; refaits si le jeu a été mis à jour depuis
  umodel(dossier, sortie, …)   UModel, avec un délai maximum : un extracteur bloqué n'arrête plus toute la tâche
  ouvrir_lots, exporter_lots   la même chose pour des centaines de petits paquets (miniatures)
  telecharger(nom)             listes publiques des noms et des clés, vérifiées avant d'être gardées
  ecrire(chemin, texte)        écrit à côté puis échangé d'un coup : jamais de fichier à moitié écrit
  Seul(nom)                    un seul programme à la fois sur ces fichiers ; se libère tout seul si l'un s'arrête
Variables : RL_TOOLS (dossier « outils »), RL_COOKED (dossier CookedPCConsole du jeu)."""
import glob, json, os, shutil, subprocess, sys, threading, time
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")                    # accents de la progression, lus par l'appli
except Exception: pass

BASE = os.environ.get("RL_TOOLS") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JEU = os.environ.get("RL_COOKED", r"C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole")
BAS = 0x00004000                                      # priorité basse : le PC reste utilisable pendant une fabrication
UMODEL = os.path.join(BASE, "umodel", "umodel_64.exe")
_MUET = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}


def effacer(p):
    """fichier ou dossier de travail retiré ; déjà parti ou tenu ouvert : sans erreur"""
    if os.path.isdir(p) and not os.path.islink(p): shutil.rmtree(p, ignore_errors=True); return
    try: os.remove(p)
    except OSError: pass


def echanger(tmp, chemin):
    for _ in range(40):
        try: os.replace(tmp, chemin); return
        except PermissionError: time.sleep(0.05)      # lu au même instant par l'appli
    os.replace(tmp, chemin)


def ecrire(chemin, texte, codage="utf-8"):
    tmp = "%s.%d.tmp" % (chemin, os.getpid())
    with open(tmp, "w", encoding=codage, newline="") as f: f.write(texte)
    echanger(tmp, chemin)


def ecrire_json(chemin, valeur, indent=1): ecrire(chemin, json.dumps(valeur, ensure_ascii=False, indent=indent))


class Seul:
    def __init__(s, nom): s.chemin = os.path.join(BASE, "decrypte_" + nom, "verrou")
    def __enter__(s):
        os.makedirs(os.path.dirname(s.chemin), exist_ok=True); s.f = open(s.chemin, "a+b")
        try: import msvcrt
        except ImportError: return s
        for _ in range(3600):
            try: s.f.seek(0); msvcrt.locking(s.f.fileno(), msvcrt.LK_NBLCK, 1); break
            except OSError: time.sleep(0.5)
        return s
    def __exit__(s, *a): s.f.close()


# ------------------------------------------------------------------ textures pleine résolution
def lier(a, b):
    """un fichier du jeu rendu visible ici : lien physique (même disque), sinon lien symbolique, sinon copie (jeu sur un autre disque, une seule fois) -> vrai si c'est fait"""
    try:
        if os.path.samefile(a, b) or (os.path.getsize(a) == os.path.getsize(b) and os.path.getmtime(b) >= os.path.getmtime(a) - 2): return True      # le même, ou une copie faite après
    except OSError: pass                              # pas encore là, ou lien vers un jeu déplacé
    if os.path.lexists(b):                            # version d'avant la dernière mise à jour du jeu
        try: os.remove(b)
        except OSError: return os.path.exists(b)      # tenue ouverte par un autre programme : elle sert encore cette fois
    for f in (os.link, os.symlink):
        try: f(a, b); return True
        except FileExistsError: return True           # posé entre-temps par un autre programme (voiture et roue se fabriquent en même temps) : surtout pas de copie
        except OSError: pass
    nom, taille = os.path.basename(a), os.path.getsize(a); part = "%s.%d.part" % (b, os.getpid())
    if shutil.disk_usage(os.path.dirname(b)).free < taille + (2 << 30): print("pas assez de place pour les textures du jeu (%s) : elles seront moins nettes" % nom, flush=True); return False
    print("textures pleine résolution : copie de %s (%d Mo), une seule fois : le jeu est sur un autre disque" % (nom, taille >> 20), flush=True)
    try: shutil.copy2(a, part); os.replace(part, b); return True
    except OSError as e: effacer(part); print("textures pleine résolution indisponibles (%s : %s)" % (nom, e), flush=True); return False


def lier_tfc(dossier):
    """Textures*.tfc du jeu : sans elles, UModel ne sort que les petites versions des images (voitures et roues floues).
    Les autres .tfc du jeu (un par objet récent) sont chiffrés : surtout ne pas les lier, UModel s'arrête dès qu'il en ouvre un."""
    os.makedirs(dossier, exist_ok=True)
    return all([lier(os.path.join(JEU, f), os.path.join(dossier, f)) for f in os.listdir(JEU) if f.lower().startswith("textures") and f.lower().endswith(".tfc")])


# ------------------------------------------------------------------ paquets du jeu
def a_jour(dossier, paquet):
    """vrai si ce paquet est déjà ouvert ici, et pas plus vieux que celui du jeu"""
    try: return os.path.getmtime(os.path.join(dossier, paquet)) >= os.path.getmtime(os.path.join(JEU, paquet)) - 2
    except OSError: return False


def ouvrir(dossier, paquets, delai=600, creationflags=BAS):
    """[« body_octane_SF.upk », …] rendus lisibles dans ce dossier -> {paquet: raison} de ceux qui ne le sont pas"""
    faire = [p for p in paquets if not a_jour(dossier, p)]; sortie = ""
    if not faire: return {}
    os.makedirs(dossier, exist_ok=True)
    for p in faire: effacer(os.path.join(dossier, p))              # ancienne version : ne doit pas passer pour la nouvelle si l'ouverture échoue
    try:
        r = subprocess.run([sys.executable, "-I", os.path.join(BASE, "scripts", "unpack_rl.py"), *faire], env=dict(os.environ, RL_OUT=dossier, RL_COOKED=JEU, RL_TOOLS=BASE, PYTHONIOENCODING="utf-8"),
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=delai, creationflags=creationflags); sortie = r.stdout
    except subprocess.TimeoutExpired: sortie = "ECHEC : trop long"
    rates = {}
    for p in faire:
        if os.path.isfile(os.path.join(dossier, p)): continue
        if not os.path.isfile(CLES): rates[p] = "liste de cles absente : connexion internet impossible"; continue
        l = next((l for l in sortie.splitlines() if l.startswith("ECHEC %s " % p)), sortie.strip().splitlines()[-1] if sortie.strip() else "")
        rates[p] = "cle AES manquante" if "aucune cle" in l else "decryptage echoue : " + " ".join(l.replace("ECHEC", "").replace(p, "").split())[-160:]
    return rates


def ouvrir_lots(dossier, paquets, avancement=None):
    """beaucoup de petits paquets : plusieurs lots en même temps ; un seul à la fois en mode jeu, ou tant que la liste de clés n'est pas téléchargée -> {paquet: raison}"""
    import concurrent.futures as cf
    seul = os.environ.get("RL_WORKERS") == "1" or not os.path.isfile(CLES); nb = 1 if seul else max(1, min(4, len(paquets) // 30)); k = min(120, -(-len(paquets) // nb)) or 1
    rates, faits, verrou = {}, [0], threading.Lock()
    def un(lot):
        r = ouvrir(dossier, lot)
        with verrou:
            rates.update(r); faits[0] += len(lot)
            if avancement: avancement(faits[0], len(paquets))
    with cf.ThreadPoolExecutor(nb) as ex: list(ex.map(un, [paquets[i:i + k] for i in range(0, len(paquets), k)]))
    return rates


def umodel(dossier, sortie, paquets, *options, objet=(), delai=300, creationflags=BAS):
    """un ou plusieurs paquets, ou un seul objet d'un paquet (objet=(nom, classe)) -> vrai si UModel est allé au bout"""
    P = [paquets] if isinstance(paquets, str) else list(paquets)
    try: return subprocess.run([UMODEL, "-game=rocketleague", "-path=" + dossier, "-out=" + sortie, "-export", *options, P[0], *objet, *["-pkg=" + x for x in P[1:]]], timeout=delai, creationflags=creationflags, cwd=dossier, **_MUET).returncode == 0          # cwd : UModel y écrit son journal, retiré juste après
    except (subprocess.TimeoutExpired, OSError): return False
    finally:
        try: os.remove(os.path.join(dossier, "notify.log"))
        except OSError: pass


IMAGES = ("-nomesh", "-nostat", "-noanim", "-nolightmap")          # UModel : seulement les images et les matériaux


def exporter_lots(dossier, sortie, paquets, *options, avancement=None):
    """beaucoup de petits paquets (miniatures) : 100 par lancement d'UModel, faits à l'écart puis rangés dans « sortie » une fois complets.
    Un arrêt en route ne laisse donc plus un dossier à moitié rempli, pris ensuite pour une miniature déjà faite. Un lot qui plante est refait un par un."""
    debut = sortie.rstrip("\\/") + "_en_cours_"; prov = debut + str(os.getpid()); os.makedirs(sortie, exist_ok=True)
    for d in glob.glob(glob.escape(debut) + "*"):                  # laissés par une tâche arrêtée
        if time.time() - os.path.getmtime(d) > 3600: effacer(d)
    def ranger(L):
        la = {d.lower(): d for d in os.listdir(prov)} if os.path.isdir(prov) else {}
        for p in L:
            d = la.get(os.path.splitext(p)[0].lower())
            if d: c = os.path.join(sortie, os.path.splitext(p)[0]); effacer(c); os.replace(os.path.join(prov, d), c)
    try:
        for i in range(0, len(paquets), 100):
            lot = paquets[i:i + 100]; effacer(prov)
            if umodel(dossier, prov, lot, *options, delai=900): ranger(lot)
            else:
                for p in lot:
                    effacer(prov); umodel(dossier, prov, p, *options, delai=120); ranger([p])
            if avancement: avancement(min(i + 100, len(paquets)), len(paquets))
    finally: effacer(prov)


# ------------------------------------------------------------------ listes publiques (noms des objets, clés des paquets)
CLES = os.path.join(BASE, "telechargements", "keys.txt")
SOURCE = "https://raw.githubusercontent.com/CrunchyRL/RLUPKTools/HEAD/"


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


def telecharger(nom):
    """« items.json » ou « keys.txt » -> vrai si une nouvelle version vient d'être posée"""
    import urllib.request
    dest = os.path.join(BASE, "telechargements", nom); os.makedirs(os.path.dirname(dest), exist_ok=True); tmp = "%s.%d.tmp" % (dest, os.getpid())
    try:
        with urllib.request.urlopen(SOURCE + nom, timeout=60) as f: data = f.read(60000001)
        if not liste_valide(nom, data): print("   (%s recu mais refuse : contenu inattendu, l'ancien est garde)" % nom, flush=True); return False
        if os.path.isfile(dest):
            with open(dest, "rb") as f:
                if f.read() == data: return False
        with open(tmp, "wb") as f: f.write(data)
        echanger(tmp, dest); return True
    except Exception as e: effacer(tmp); print("   (telechargement impossible de %s : %s)" % (nom, e), flush=True); return False
