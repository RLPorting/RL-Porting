"""RL Porting : exporte les voitures de Rocket League vers Blender (serveur local + interface web).
Lancer : python app.py   (ouvre le navigateur sur http://127.0.0.1:8765).  Aucune dependance hors bibliotheque standard ;
les scripts d'outils (decryptage, export, Blender) se trouvent dans le dossier « outils » (ou celui indique dans les reglages)."""
import os, sys, re, json, csv, glob, string, threading, subprocess, webbrowser, urllib.parse, time, socket, shutil, hashlib, secrets, hmac, platform
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
sys.dont_write_bytecode = True          # pas de dossier __pycache__ à côté de l'exe (rangement du 2026-12-06)

APP = os.path.dirname(os.path.abspath(__file__))
CFG_PATH = os.path.join(APP, "config.json")
DONNEES = os.path.join(os.environ.get("LOCALAPPDATA", APP), "RL Porting")      # caches, journaux, copies de secours : jamais à côté de l'exe
BELOW = 0x00004000

# ------------------------------------------------------------------ profil du jeu (HUB multi-jeux, audit 2026-11-17)
# jeux/<id>/profil.json décrit le jeu (détection, catégories, dossiers de bibliothèque). Absent ou illisible : valeurs Rocket League ci-dessous.
PROFIL_DEFAUT = {"id": "rocketleague", "nom": "Rocket League", "moteur": "UE3",
    "detection": {"epic_appname": "rocketleague", "sous_dossier": r"TAGame\CookedPCConsole",
                  "chemins": [r"C:\Program Files\Epic Games\rocketleague", r"C:\Program Files (x86)\Steam\steamapps\common\rocketleague"],
                  "chemins_par_lecteur": [r"{L}:\Epic Games\rocketleague", r"{L}:\SteamLibrary\steamapps\common\rocketleague", r"{L}:\Program Files\Epic Games\rocketleague"]},
    "categories": None, "bibliotheques": ["output", "balles", "roues", "toppers", "antennes", "bannieres", "bordures", "maps", "boosts", "trainees", "explosions", "finitions"]}
def charger_profil(jeu="rocketleague"):
    p = dict(PROFIL_DEFAUT)
    try: p.update(json.load(open(os.path.join(APP, "jeux", jeu, "profil.json"), encoding="utf-8")))
    except Exception: pass
    return p
PROFIL = charger_profil()

# ------------------------------------------------------------------ fichiers de l'appli (config.json, tenues.json)
# 2026-12-29 : ils étaient réécrits sur place. Une coupure à ce moment-là laissait un fichier à moitié écrit : l'appli ne démarrait plus (config.json) ou
# toutes les tenues étaient perdues à la suivante enregistrée (tenues.json). Maintenant : écrits à côté puis échangés d'un coup, avec une copie de secours.
_ECRIT = threading.Lock()
def _cacher(p):
    """à côté de l'exe, seuls l'exe et le LISEZ-MOI se voient : tout le reste porte l'attribut « caché »"""
    if os.name != "nt": return
    try:
        import ctypes
        k = ctypes.windll.kernel32; a = k.GetFileAttributesW(p)
        if a != -1 and not a & 0x2: k.SetFileAttributesW(p, a | 0x2)
    except Exception: pass

def lire_json(chemin, defaut):
    """contenu d'un fichier de l'appli ; abîmé : mis de côté (%LOCALAPPDATA%\\RL Porting\\abimes) et remplacé par sa copie de secours"""
    nom = os.path.basename(chemin)
    for p in (chemin, os.path.join(DONNEES, "secours", nom)):
        for essai in (1, 2, 3):
            try:
                with open(p, encoding="utf-8-sig") as f: v = json.load(f)
                if not isinstance(v, type(defaut)): raise ValueError("contenu inattendu")
                if p == chemin and not os.path.exists(os.path.join(DONNEES, "secours", nom)):
                    try: os.makedirs(os.path.join(DONNEES, "secours"), exist_ok=True); shutil.copyfile(chemin, os.path.join(DONNEES, "secours", nom))
                    except OSError: pass
                return v
            except FileNotFoundError:
                if p == chemin: return defaut                         # premier lancement
                break
            except ValueError as e:                                    # illisible
                print("%s abîmé (%s)%s" % (nom, e, " : copie de secours reprise" if p == chemin else ""), flush=True)
                if p == chemin:
                    try: os.makedirs(os.path.join(DONNEES, "abimes"), exist_ok=True); shutil.copyfile(p, os.path.join(DONNEES, "abimes", nom))
                    except OSError: pass
                break
            except OSError: time.sleep(0.1)                            # tenu un instant par un antivirus ou une sauvegarde
    return defaut

def ecrire_fichier(chemin, texte):
    """écrit un fichier de l'appli (caché) d'un bloc, seulement s'il change, et garde une copie de secours"""
    with _ECRIT:
        try:
            with open(chemin, encoding="utf-8") as f:
                if f.read() == texte: return
        except (OSError, ValueError): pass
        for but in (chemin, os.path.join(DONNEES, "secours", os.path.basename(chemin))):
            tmp = but + ".tmp"
            try:
                os.makedirs(os.path.dirname(but), exist_ok=True)
                if os.path.exists(tmp): os.remove(tmp)
                with open(tmp, "w", encoding="utf-8") as f: f.write(texte); f.flush(); os.fsync(f.fileno())
                if but == chemin: _cacher(tmp)
                for essai in range(20):
                    try: os.replace(tmp, but); break
                    except PermissionError: time.sleep(0.05)
                else:                                                  # tenu ouvert par un autre programme : sur place, comme avant
                    with open(but, "r+", encoding="utf-8") as f: f.write(texte); f.truncate()
                    os.remove(tmp)
            except OSError as e:
                if but == chemin: raise
                print("copie de secours impossible : %s" % e, flush=True)

# ------------------------------------------------------------------ detection
def lecteurs():
    """disques branchés sur ce PC (fixes, amovibles) : un lecteur réseau absent ferait attendre plusieurs secondes"""
    try:
        import ctypes
        k = ctypes.windll.kernel32; m = k.GetLogicalDrives()
        return [d for i, d in enumerate(string.ascii_uppercase) if m >> i & 1 and k.GetDriveTypeW(d + ":\\") in (2, 3)]
    except Exception: return ["C", "D"]

def _registre(racine, cle, valeur=None):
    """une valeur du registre de Windows, chaîne vide si elle n'existe pas"""
    try:
        import winreg
        with winreg.OpenKey(getattr(winreg, racine), cle) as k: return str(winreg.QueryValueEx(k, valeur)[0])
    except Exception: return ""

def bibliotheques_steam():
    """dossiers « steamapps\\common » de toutes les bibliothèques Steam du PC (Steam les note dans libraryfolders.vdf)"""
    out = []
    for b in (_registre("HKEY_CURRENT_USER", r"Software\Valve\Steam", "SteamPath"), _registre("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
        if not b: continue
        ds = [b]
        try: ds += [x.replace("\\\\", "\\") for x in re.findall(r'"path"\s+"([^"]+)"', open(os.path.join(b, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace").read())]
        except OSError: pass
        out += [c for c in (os.path.normpath(os.path.join(d, "steamapps", "common")) for d in ds) if c not in out]
    return out

def detect_game():
    det = PROFIL["detection"]; cands = []; epic = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "Epic")
    def retenir(j):                                                       # « Sugar » : le nom de Rocket League chez Epic, même installé dans un dossier rebaptisé
        d = j.get("InstallLocation") or ""
        if d and (det["epic_appname"] in (j.get("AppName", "") + d).lower().replace(" ", "") or j.get("AppName") == "Sugar" or PROFIL["nom"].lower() in j.get("DisplayName", "").lower()): cands.append(d)
    for f in glob.glob(os.path.join(epic, "EpicGamesLauncher", "Data", "Manifests", "*.item")):
        try: retenir(json.load(open(f, encoding="utf-8")))
        except Exception: pass
    try:
        for j in json.load(open(os.path.join(epic, "UnrealEngineLauncher", "LauncherInstalled.dat"), encoding="utf-8"))["InstallationList"]: retenir(j)
    except Exception: pass
    cands += list(det["chemins"]) + [os.path.join(b, "rocketleague") for b in bibliotheques_steam()]
    for d in lecteurs():
        cands += [c.replace("{L}", d) for c in det["chemins_par_lecteur"]]
    for c in cands:
        p = os.path.join(c, det["sous_dossier"])
        if os.path.isdir(p): return p
    return ""

_VERSIONS = {}
def version_exe(p):
    """(5, 2, 2) pour un blender.exe, lue dans le programme lui-même ; (0, 0, 0) si on ne sait pas"""
    try: cle = (p, os.stat(p).st_mtime_ns)
    except OSError: return (0, 0, 0)
    if cle not in _VERSIONS:
        v = (0, 0, 0)
        try:
            import ctypes
            from ctypes import wintypes
            d = ctypes.windll.version; n = d.GetFileVersionInfoSizeW(p, None); b = ctypes.create_string_buffer(n); q = ctypes.c_void_p(); t = wintypes.UINT()
            if n and d.GetFileVersionInfoW(p, 0, n, b) and d.VerQueryValueW(b, "\\", ctypes.byref(q), ctypes.byref(t)):
                h, l = ctypes.cast(q, ctypes.POINTER(wintypes.DWORD * 4)).contents[2:4]; v = (h >> 16, h & 0xFFFF, l >> 16)
        except Exception: pass
        if not v[0]:
            m = re.search(r"[Bb]lender[ -](\d+)\.(\d+)(?:\.(\d+))?", p); v = tuple(int(x or 0) for x in m.groups()) if m else v
        _VERSIONS[cle] = v
    return _VERSIONS[cle]

def detect_blender():
    """le Blender le plus récent du PC : dossiers habituels de chaque disque, Steam, et programme associé aux fichiers .blend"""
    found = []
    for d in lecteurs():
        for m in (r"Program Files\Blender Foundation\Blender *", r"Blender Foundation\Blender *", r"Blender*"): found += glob.glob(d + ":\\" + m + r"\blender.exe")
    found += [os.path.join(b, "Blender", "blender.exe") for b in bibliotheques_steam()]
    ids = [_registre("HKEY_CLASSES_ROOT", ".blend"), "blendfile"]
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r".blend\OpenWithProgids") as k:
            for i in range(winreg.QueryInfoKey(k)[1]): ids.append(winreg.EnumValue(k, i)[0])
    except Exception: pass
    for i in ids:
        m = re.match(r'"?(.+?\.exe)', _registre("HKEY_CLASSES_ROOT", i + r"\shell\open\command"), re.I) if i else None
        if m: found.append(os.path.join(os.path.dirname(m.group(1)), "blender.exe"))
    found = sorted({os.path.normpath(p) for p in found if os.path.isfile(p)}, key=lambda p: (version_exe(p), p))
    return found[-1] if found else ""

def load_cfg():
    cfg = lire_json(CFG_PATH, {})
    # 2026-12-29 : dossier de l'appli déplacé ou recopié ailleurs : ses propres chemins suivent (avant, la copie se servait des outils de l'ancienne version)
    vieux = cfg.get("app")
    if isinstance(vieux, str) and os.path.normcase(vieux) != os.path.normcase(APP):
        for k in ("tools", "python", "destination", "output"):
            v = cfg.get(k)
            if isinstance(v, str) and (os.path.normcase(v) + os.sep).startswith(os.path.normcase(vieux) + os.sep): cfg[k] = APP + v[len(vieux):]
    cfg["app"] = APP
    tools_default = os.path.join(APP, "outils")
    if not os.path.isdir(str(cfg.get("tools") or "")): cfg["tools"] = tools_default
    if not os.path.isfile(str(cfg.get("python") or "")): cfg["python"] = sys.executable
    # détection au 1er lancement, puis seulement quand le chemin noté n'existe plus (jeu déplacé, Blender remplacé par une version plus récente) ; sans résultat, le chemin noté reste
    if not os.path.isdir(str(cfg.get("cooked") or "")): cfg["cooked"] = detect_game() or str(cfg.get("cooked") or "")
    if not os.path.isfile(str(cfg.get("blender") or "")): cfg["blender"] = detect_blender() or str(cfg.get("blender") or "")
    # UN seul dossier de destination : chaque catégorie y a son sous-dossier (créé au besoin par l'extraction).
    # Ancienne config sans « destination » : on la déduit du dossier des voitures (…\Voitures -> son parent), donc mêmes dossiers qu'avant.
    if not cfg.get("destination"):
        out = cfg.get("output") or ""
        cfg["destination"] = os.path.dirname(os.path.abspath(out)) if out and os.path.basename(os.path.normpath(out)).lower() == "voitures" else APP
    appliquer_destination(cfg)
    cfg.setdefault("bridge_port", 47820)
    cfg.setdefault("workers", 3)          # nombre de Blender en parallèle pour les lots (1 = l'un après l'autre, conseillé quand tu joues)
    cfg.setdefault("mode_jeu", False)     # vrai : une seule extraction à la fois (PC libre pour jouer)
    return cfg

SOUS_DOSSIERS = {"output": "Voitures", "miniatures": "Miniatures", "balles": "Balles", "roues": "Roues", "toppers": "Toppers", "antennes": "Antennes",
                 "boosts": "Boosts", "trainees": "Traînées", "explosions": "Explosions", "finitions": "Finitions", "bannieres": "Bannières",
                 "bordures": "Bordures", "maps": "Maps", "sons": "Sons"}
def appliquer_destination(cfg):
    for k, n in SOUS_DOSSIERS.items(): cfg[k] = os.path.join(cfg["destination"], n)

def nb_workers():
    return 1 if CFG.get("mode_jeu") else max(1, int(CFG.get("workers", 3) or 1))

CFG = load_cfg()
def save_cfg(): ecrire_fichier(CFG_PATH, json.dumps(CFG, indent=2, ensure_ascii=False))
save_cfg()

# Les Blender lancés en arrière-plan en mode « usine » (--factory-startup) VIDAIENT les bibliothèques des extensions de
# l'utilisateur (extensions\.local, ex. Higgsfield : 119 paquets) : on leur donne un dossier d'extensions à part.
EXT_VIDE = os.path.join(os.environ.get("LOCALAPPDATA", APP), "RL Porting", "blender_ext_vide")
SERVICE = [None]          # Blender de travail gardés ouverts tant que l'appli l'est (service_blender.py, 2026-12-05)
# Jeu installé sur un autre disque que l'appli (2026-12-28). Les textures du jeu (21 Go) sont « liées » dans outils\\decrypte_*, sans prendre de place, mais Windows ne lie
# que sur un même disque : ailleurs, les scripts les recopiaient à CHAQUE envoi. Ces dossiers de travail sont donc posés sur le disque du jeu (jonctions, aucun droit
# particulier à avoir) : plus aucune copie. Ils ne contiennent rien d'utile à garder.
TRAVAIL = ("voitures", "commun", "roues", "maps", "balles", "toppers", "antennes", "boosts", "trainees", "explosions", "finitions", "bannieres", "bordures", "catalogue", "icones", "icones_objets", "decals")
_DISQUE = {}
def travail_sur_le_disque_du_jeu():
    jeu, outils = CFG["cooked"], CFG["tools"]
    if os.name != "nt" or not jeu or not os.path.isdir(jeu) or _DISQUE.get("cle") == (jeu, outils): return
    try:
        dj = os.stat(jeu).st_dev; _DISQUE["cle"] = (jeu, outils)
        if dj == os.stat(outils).st_dev: return
        import _winapi
        base = os.path.join(os.path.splitdrive(os.path.abspath(jeu))[0] + os.sep, "RL Porting (travail)"); vrai = os.path.realpath(outils)
        for n in TRAVAIL:
            d, c = os.path.join(outils, "decrypte_" + n), os.path.join(base, "decrypte_" + n)
            if os.path.isdir(d) and os.stat(d).st_dev == dj: continue                 # déjà posé sur le disque du jeu
            os.makedirs(c, exist_ok=True)
            if os.path.lexists(d):
                if os.path.realpath(d) == os.path.join(vrai, "decrypte_" + n): shutil.rmtree(d)      # anciennes copies des textures
                else: os.rmdir(d)                                                      # jonction vers un disque où le jeu n'est plus : le lien seul est retiré
            _winapi.CreateJunction(c, d)
        note = os.path.join(base, "LISEZ-MOI.txt")
        if not os.path.isfile(note):
            with open(note, "w", encoding="utf-8-sig") as g: g.write("Dossier de travail de RL Porting, posé ici parce que l'application et Rocket League sont sur deux disques.\n"
                "Les gros fichiers Textures*.tfc sont des liens vers ceux du jeu : ils ne prennent pas de place en plus.\nSi tu désinstalles RL Porting, tu peux supprimer ce dossier : le jeu n'est pas touché.\n")
    except Exception as e: print("dossiers de travail laissés sur le disque de l'appli : %s" % e, flush=True)

def env_outils(usine=True):
    e = dict(os.environ, RL_TOOLS=CFG["tools"], RL_COOKED=CFG["cooked"], RL_BLENDER=CFG["blender"], RL_PYTHON=CFG["python"], RL_MINIATURES=CFG["miniatures"], RL_BALLES=CFG["balles"], RL_VOITURES=CFG["output"], RL_WORKERS=str(nb_workers()))
    if CFG.get("mode_jeu"): e["RL_CALME"] = "1"                              # [maps] une map se fabrique alors en priorité minimale
    travail_sur_le_disque_du_jeu()
    if usine:
        os.makedirs(EXT_VIDE, exist_ok=True); e["BLENDER_USER_EXTENSIONS"] = EXT_VIDE
        if SERVICE[0] is not None: e["RL_BLENDER_SERVICE"] = SERVICE[0].adresse()
    return e

def demarrer_service():
    """N Blender de travail (N = Blender en parallèle + 1, 1 en mode jeu), relancés si un réglage change ; sans eux, un Blender neuf par objet comme avant.
    + 1 (2026-12-06) : une tenue lance N + 1 constructions à la fois (voiture + roues + antenne + topper) ; avec N Blender, la dernière (souvent la voiture)
    trouvait tout occupé et démarrait un Blender neuf (~3 s de plus). Mesuré sur une tenue complète : 5,6 s -> 3,0 s, fichiers identiques."""
    try:
        if APP not in sys.path: sys.path.insert(0, APP)
        import service_blender
        SERVICE[0] = service_blender.Service(lambda: CFG["blender"], lambda: os.path.join(CFG["tools"], "scripts", "travailleur_blender.py"),
                                             lambda: env_outils(), lambda: 1 if CFG.get("mode_jeu") else nb_workers() + 1)
        SERVICE[0].demarrer()
    except Exception as e:
        SERVICE[0] = None; print("Blender de travail indisponibles (%s) : un Blender neuf par objet" % e, flush=True)

# ------------------------------------------------------------------ vignettes (réduites + détourées, en cache disque)
# Les miniatures du jeu sont des PNG sur fond noir (256 px) et les vues des maps font 2048 px : la page recevait tout en
# taille réelle et détourait chaque image elle-même à chaque ouverture. Le serveur fabrique une fois pour toutes une
# version à la taille affichée, avec le noir des bords rendu transparent (la couleur de rareté passe derrière l'objet).
VIGN = os.path.join(os.environ.get("LOCALAPPDATA", APP), "RL Porting", "vignettes")
_PIL = []
def pil():
    if not _PIL:
        try:
            pl = os.path.join(CFG["tools"], "pylibs")
            if os.path.isdir(pl) and pl not in sys.path: sys.path.append(pl)
            from PIL import Image
            _PIL.append(Image)
        except Exception:
            _PIL.append(None)
    return _PIL[0]

_FONDU = bytes(0 if v <= 22 else (int(255 * (v - 22) / 26) if v <= 48 else 0) for v in range(256))
# 2026-12-12 : roues : le côté du pneu dans l'ombre est presque noir et touche le bord -> avec 22/48 il partait avec le fond (minia coupée à gauche)
_FONDU_ROUES = bytes(0 if v <= 5 else (int(255 * (v - 5) / 7) if v <= 12 else 0) for v in range(256))
def _est_roue(path):
    p = os.path.normcase(os.path.abspath(path))
    return any(os.path.normcase(os.path.abspath(r)) + os.sep in p for r in (CFG.get("roues") or "", os.path.join(APP, "Catalogue", "roues")) if r)
def detourer(im, strict=False):
    """noir relié aux bords -> transparent (fondu de 22 à 48 sur le canal le plus clair), comme le faisait la page.
    Même algorithme qu'avant, mais sur des tableaux d'octets : 2,2x plus rapide, résultat identique au pixel près (audit 2026-11-17)."""
    from PIL import ImageChops
    im = im.convert("RGBA"); w, h = im.size
    r, g, b, a = im.split(); m = ImageChops.lighter(ImageChops.lighter(r, g), b).tobytes()
    al = bytearray(a.tobytes()); vu = bytearray(w * h)
    pile = list(range(w)) + list(range((h - 1) * w, h * w)) + list(range(0, h * w, w)) + list(range(w - 1, h * w, w))
    pop, push, fin = pile.pop, pile.append, (h - 1) * w
    F, bas, haut = (_FONDU_ROUES, 5, 12) if strict else (_FONDU, 22, 48)
    while pile:
        i = pop()
        if vu[i]: continue
        v = m[i]
        if v > haut: continue
        vu[i] = 1; al[i] = F[v]
        if v > bas: continue
        x = i % w
        if x > 0: push(i - 1)
        if x < w - 1: push(i + 1)
        if i >= w: push(i - w)
        if i < fin: push(i + w)
    im.putalpha(pil().frombytes("L", (w, h), bytes(al)))
    return im

_EXACT = []
def _decoupe_exacte():
    """module de découpe partagé avec generer_catalogue.py (outils\\scripts\\detourage.py), chargé une fois"""
    if not _EXACT:
        try:
            import importlib.util
            s_ = importlib.util.spec_from_file_location("detourage", os.path.join(CFG["tools"], "scripts", "detourage.py")); m_ = importlib.util.module_from_spec(s_); s_.loader.exec_module(m_); _EXACT.append(m_)
        except Exception as e:
            print("découpe exacte indisponible (%s) : ancienne méthode" % e, flush=True); _EXACT.append(None)
    return _EXACT[0]
def _est_voiture(path):
    return os.path.normcase(os.path.dirname(os.path.abspath(path))) == os.path.normcase(os.path.abspath(CFG.get("miniatures") or "."))

def vignette(path, largeur=0, detour=False):
    """chemin d'une version réduite (largeur max) et/ou détourée de `path`, fabriquée une seule fois ; `path` sinon"""
    Image = pil()
    if not Image or not os.path.isfile(path) or (not largeur and not detour): return path
    # 2026-12-22 : les roues du catalogue (.webp) sont déjà découpées, sur l'image d'origine du jeu : servies telles quelles, sans copie dans le cache
    if detour and path.lower().endswith(".webp"):
        try:
            with Image.open(path) as im:
                if im.mode == "RGBA" and (not largeur or im.width <= largeur): return path
        except Exception: return ""
    st = os.stat(path)
    strict = bool(detour) and _est_roue(path)
    exact = bool(detour) and path.lower().endswith(".png") and (strict or _est_voiture(path))    # image sans perte : découpe sur le noir exact (vitres, ailerons et pneus sombres gardés)
    cle = "%s_%x_%s_%d_%d" % (hashlib.md5(os.path.normcase(path).encode("utf-8")).hexdigest()[:12], int(st.st_mtime), st.st_size, largeur, (3 if exact else 2 if strict else 1) if detour else 0)   # md5 : stable d'un lancement à l'autre
    out = os.path.join(VIGN, cle + ".png")
    if os.path.isfile(out): _servi(out); return out
    try:
        im = Image.open(path); dx = _decoupe_exacte() if exact else None
        if dx and dx.fond_exact(im): im = dx.detourer_exact(im); detour = False      # avant de réduire : après, le noir n'est plus exact
        if largeur and im.width > largeur: im = im.resize((largeur, max(1, round(im.height * largeur / im.width))), Image.LANCZOS)
        if detour: im = detourer(im, strict)
        os.makedirs(VIGN, exist_ok=True)
        tmp = out + ".%d.tmp" % threading.get_ident()
        im.save(tmp, "PNG", optimize=False)
        try: os.replace(tmp, out)
        except PermissionError: os.remove(tmp)                       # la même image, faite au même moment pour une autre demande : la sienne est aussi bonne
        return out if os.path.isfile(out) else ""
    except Exception:
        # image illisible ou en cours d'écriture (miniature tronquée) : on ne la renvoie jamais telle quelle, le navigateur l'afficherait corrompue
        return ""

# ------------------------------------------------------------------ ménage des caches (2026-12-22) : ils grossissaient sans limite (sons 2,7 Go, vignettes 0,5 Go, fenêtre 0,8 Go)
_SERVI = {}
def _servi(p):
    """note qu'un fichier du cache sert encore (sa date devient celle d'aujourd'hui, une fois par jour au plus)"""
    j = int(time.time() // 86400)
    if _SERVI.get(p) == j: return
    _SERVI[p] = j
    try:
        if os.path.getmtime(p) < time.time() - 86400: os.utime(p)
    except OSError: pass

def menage_caches(max_sons=300, jours=30):
    """sons écoutés (.wav, refaits en moins d'une seconde) : les plus anciens partent au-delà de max_sons Mo ; vignettes pas affichées depuis `jours` jours : effacées (refaites au besoin)"""
    def liste(d, ext):
        try: return sorted((e.stat().st_mtime, e.stat().st_size, e.path) for e in os.scandir(d) if e.is_file() and e.name.lower().endswith(ext))
        except OSError: return []
    L = liste(SONS_CACHE, ".wav"); total = sum(t for _, t, _ in L)
    for _, t, p in L:
        if total <= max_sons * 1e6: break
        try: os.remove(p); total -= t
        except OSError: pass
    for m, _, p in liste(VIGN, (".png", ".tmp")):
        if m < time.time() - jours * 86400:
            try: os.remove(p)
            except OSError: pass

def purger_liens_jeu():
    """dossiers decrypte_* : ils contiennent des liens vers les Textures*.tfc du jeu (aucune place). Quand le jeu se met à jour, il remplace ses fichiers et
    nos anciens liens gardaient l'ANCIENNE version en vie (26,5 Go trouvés le 2026-12-22) : retirés ici, chaque script recrée les siens au besoin.
    Même disque que le jeu seulement : ailleurs ce sont des copies volontaires (~21 Go), les scripts les gèrent."""
    try: jeu = {f.lower(): os.stat(os.path.join(CFG["cooked"], f)) for f in os.listdir(CFG["cooked"]) if f.lower().endswith(".tfc")}
    except OSError: return 0
    n = 0
    for d in glob.glob(os.path.join(glob.escape(CFG["tools"]), "decrypte_*")):
        for f in os.listdir(d):
            g = jeu.get(f.lower()); p = os.path.join(d, f)
            if g is None or JOB["running"] or os.path.islink(p): continue
            try:
                st = os.stat(p)
                if st.st_dev == g.st_dev and st.st_ino != g.st_ino: os.remove(p); n += 1
            except OSError: pass
    return n

TRAVAIL_GARDE = ("export_commun", "export_icones", "export_decals_icones", "decrypte_commun", "decrypte_maps")      # gardés exprès : images partagées par les voitures, vignettes ; les maps ont leur propre ménage
def menage_travail(age=0):
    """dossiers de travail de la chaîne (outils\\decrypte_*, export_*) : chaque script retire les siens, sauf quand il est coupé au milieu (« Arrêter », PC éteint) -> nombre de restes retirés.
    age (secondes) : au lancement, seulement ce qui ne bouge plus depuis une heure. Jamais les textures du jeu (.tfc), ni la roue OEM+ (roue de base de toutes les voitures)"""
    n = 0
    for d in glob.glob(os.path.join(glob.escape(CFG["tools"]), "decrypte_*")) + glob.glob(os.path.join(glob.escape(CFG["tools"]), "export_*")):
        nom = os.path.basename(d).lower()
        if nom in TRAVAIL_GARDE or not os.path.isdir(d): continue
        if "_en_cours_" in nom: L = [d]
        elif nom.startswith("decrypte_"): L = [os.path.join(d, f) for f in os.listdir(d) if f.lower().endswith((".upk", ".part", ".tmp")) or f.lower() == "notify.log"]
        else: L = [os.path.join(d, f) for f in os.listdir(d) if f.lower() != "wheel_oemplus_sf"]
        for p in L:
            try:
                if time.time() - os.path.getmtime(p) >= age: _oter(p); n += 1
            except OSError: pass
    try: os.remove(os.path.join(DONNEES, "notify.log"))          # journal d'UModel laissé là par les versions d'avant la bêta 12
    except OSError: pass
    return n

def retirer_inacheves(debut):
    """bibliothèque, après une tâche coupée : images déjà écrites d'un objet dont le .blend n'a pas été fait depuis « debut » ; la liste des décals et ses vignettes restent"""
    for k in SOUS_DOSSIERS:
        if k in ("miniatures", "maps", "sons") or not os.path.isdir(CFG[k]): continue
        for n in os.listdir(CFG[k]):
            d = os.path.join(CFG[k], n); t = os.path.join(d, "textures")
            if not os.path.isdir(d) or os.path.isfile(os.path.join(d, n + ".blend")) or os.path.isfile(os.path.join(d, "variantes.json")): continue
            try:
                if os.path.getmtime(t) >= debut - 2: _oter(t)
                os.rmdir(d)                                   # seulement s'il est vide
            except OSError: pass

def purger_anciennes_roues():
    """anciennes miniatures de roues (.jpg réduites, 2026-12-22) : inutiles dès que la nouvelle (.webp, découpée) existe"""
    d = os.path.join(APP, "Catalogue", "roues"); noms = _noms(d); n = 0
    for f in noms:
        if f.endswith(".jpg") and f[:-4] + ".webp" in noms:
            try: os.remove(os.path.join(d, f)); n += 1
            except OSError: pass
    return n

def compacter_rapport():
    """lote_rapport.jsonl : une ligne par construction depuis toujours, relue à chaque liste des voitures -> seule la dernière de chaque voiture est gardée"""
    p = os.path.join(CFG["tools"], "lote_rapport.jsonl"); d = {}
    try:
        L = open(p, encoding="utf-8", errors="replace").read().splitlines()
        for l in L:
            try: j = json.loads(l); d.pop(j["code"], None); d[j["code"]] = l
            except Exception: pass
        if d and len(L) > len(d) + 200 and not JOB["running"]:
            open(p + ".tmp", "w", encoding="utf-8").write("\n".join(d.values()) + "\n"); os.replace(p + ".tmp", p)
    except OSError: pass

# ------------------------------------------------------------------ catalogue
def label(nom, code):
    nom = nom or "(sans nom) " + code
    return re.sub(r'[<>:"/\\|?*]', "", "%s (%s)" % (nom, code)).replace("[", "(").replace("]", ")")

_RAPPORT = {"m": None, "v": {}}
def etats_rapport():
    """dernier état de chaque voiture ; relu seulement quand le rapport change (2026-12-22)"""
    p = os.path.join(CFG["tools"], "lote_rapport.jsonl")
    try: st = os.stat(p); m = (st.st_mtime_ns, st.st_size)
    except OSError: return {}
    if _RAPPORT["m"] != m:
        out = {}
        for l in open(p, encoding="utf-8", errors="replace"):
            try: j = json.loads(l); out[j["code"]] = j["etat"]
            except Exception: pass
        _RAPPORT.update(m=m, v=out)
    return _RAPPORT["v"]

QUAL = None; _QUAL_DATE = [None, 0.0]; _VERROU_QUAL = threading.Lock()
def qualite(paquet="", nom=""):
    """rareté officielle (items.json : Common, Rare, VeryRare, Import, Exotic, BlackMarket, Limited...) d'un objet, par son paquet ou à défaut son nom.
    Relue quand items.json change (bêta : chez un nouvel utilisateur il n'existe pas au lancement, la mise à jour du catalogue le télécharge ensuite)."""
    global QUAL
    f_items = os.path.join(CFG["tools"], "telechargements", "items.json"); date = _QUAL_DATE[0]
    if QUAL is None or time.time() - _QUAL_DATE[1] > 2.0:            # date vérifiée toutes les 2 s, plus une fois par objet (1 214 fois pour les roues : 80 % du temps de la liste)
        _QUAL_DATE[1] = time.time()
        try: date = os.path.getmtime(f_items)
        except OSError: date = None
    if QUAL is None or date != _QUAL_DATE[0]:
        with _VERROU_QUAL:                                           # 2026-12-29 : la liste n'est montrée qu'une fois complète ; au lancement, la page tombait parfois sur une liste vide (voitures sans leur rareté)
            if QUAL is None or date != _QUAL_DATE[0]:
                d = ({}, {})
                try:
                    for it in json.load(open(f_items, encoding="utf-8-sig"))["Items"]:
                        q = it.get("Quality", "")
                        if not q: continue
                        d[0].setdefault(os.path.splitext(it.get("AssetPackage", ""))[0].lower(), q)
                        d[1].setdefault(it.get("Product", "").lower(), q)
                except Exception: pass
                QUAL = d; _QUAL_DATE[0] = date
    return QUAL[0].get((paquet or "").lower()) or QUAL[1].get((nom or "").lower(), "")

# ------------------------------------------------------------------ sons (moteurs, hymnes) : catégorie à part
# Banques Wwise du jeu (.bnk, + <id>.wem rangés à part pour les sons longs), converties en .wav par vgmstream (outils\vgmstream).
SONS_CACHE = os.path.join(os.environ.get("LOCALAPPDATA", APP), "RL Porting", "sons")
_SONS = {}
def _mod_sons():
    d = os.path.join(CFG["tools"], "scripts")
    if d not in sys.path: sys.path.insert(0, d)
    import sons_bnk, sons_catalogue
    return sons_bnk, sons_catalogue

_VERROU_SONS = threading.Lock()
def catalogue_sons():
    """{"moteurs": [...], "hymnes": [...], "boosts": [...]} gardé sur disque (refait si le jeu, items.json ou le lecteur de sons change)"""
    if "c" in _SONS: return _SONS["c"]
    with _VERROU_SONS:
        return _catalogue_sons()

def _catalogue_sons():
    if "c" in _SONS: return _SONS["c"]
    items = os.path.join(CFG["tools"], "telechargements", "items.json")
    scr = os.path.join(CFG["tools"], "scripts", "sons_catalogue.py")
    marque = "%s|%s|%s" % (os.path.getmtime(CFG["cooked"]) if os.path.isdir(CFG["cooked"]) else 0, os.path.getmtime(items) if os.path.isfile(items) else 0,
                           os.path.getmtime(scr) if os.path.isfile(scr) else 0)
    f = os.path.join(SONS_CACHE, "catalogue.json")
    try:
        c = json.load(open(f, encoding="utf-8"))
        if c.get("marque") == marque: _SONS["c"] = c; return c
    except Exception: pass
    try:
        _, cat = _mod_sons(); c = cat.construire(CFG["cooked"], items); c["marque"] = marque
        os.makedirs(SONS_CACHE, exist_ok=True); json.dump(c, open(f, "w", encoding="utf-8"), ensure_ascii=False)
    except Exception as e:
        c = {"moteurs": [], "hymnes": [], "erreur": str(e)}
    _SONS["c"] = c; return c

def sons_de(banque):
    """liste des ids de .wem présents d'une banque, dans l'ordre"""
    bnk, _ = _mod_sons(); p = os.path.join(CFG["cooked"], os.path.basename(banque) + ".bnk")
    if not os.path.isfile(p): return None, None, None
    info = bnk.lire_bnk(p)
    return p, [w for w in info["sons"] if bnk.disponible(info, w, CFG["cooked"])], info

def wav_de(banque, i):
    """chemin du .wav du i-ème son de la banque (converti une fois par vgmstream, puis gardé en cache)"""
    banque = os.path.basename(banque)
    out = os.path.join(SONS_CACHE, "%s_%02d.wav" % (banque, i))
    if os.path.isfile(out): _servi(out); return out
    p, ids, info = sons_de(banque)
    if not p or i < 0 or i >= len(ids): return None
    bnk, _ = _mod_sons(); data = bnk.octets_wem(p, info, ids[i], CFG["cooked"])
    if not data: return None
    os.makedirs(SONS_CACHE, exist_ok=True)
    wem = out[:-4] + ".%d.wem" % threading.get_ident(); open(wem, "wb").write(data)
    cli = os.path.join(CFG["tools"], "vgmstream", "vgmstream-cli.exe")
    try:
        subprocess.run([cli, "-o", out + ".tmp.wav", wem], capture_output=True, timeout=120, creationflags=BELOW)
        if os.path.isfile(out + ".tmp.wav"): os.replace(out + ".tmp.wav", out)
    finally:
        try: os.remove(wem)
        except OSError: pass
    return out if os.path.isfile(out) else None

def enregistrer_sons(banque, cat, nom):
    """tous les sons de la banque en .wav dans <Sons>/<Moteurs|Hymnes>/<nom>/ ; renvoie le dossier"""
    p, ids, _ = sons_de(banque)
    if not p: return None, 0
    propre = re.sub(r'[<>:"/\\|?*]', "", nom).strip() or banque
    d = os.path.join(CFG["sons"], {"moteurs": "Moteurs", "hymnes": "Hymnes", "boosts": "Boosts", "explosions": "Explosions de but", "musiques": "Musiques", "ambiances": "Ambiances et voix", "effets": "Effets de jeu"}.get(cat, "Autres"), propre); os.makedirs(d, exist_ok=True)
    n = 0
    for i in range(len(ids)):
        w = wav_de(banque, i)
        if w:
            shutil.copyfile(w, os.path.join(d, propre + (" - %d" % (i + 1) if len(ids) > 1 else "") + ".wav")); n += 1
    return d, n

_NBDEC = {}
def nb_decals(j):
    """nombre de décalcomanies préparées d'une voiture (decals.json), mémorisé tant que le fichier ne change pas"""
    try: m = os.path.getmtime(j)
    except OSError: return 0
    if _NBDEC.get(j, (None,))[0] != m:
        try: _NBDEC[j] = (m, len([x for x in json.load(open(j, encoding="utf-8")).get("decals", []) if not (x.get("jamais_sorti") or x.get("non_reproductible") or x.get("rien_a_poser"))]))
        except Exception: _NBDEC[j] = (m, 0)
    return _NBDEC[j][1]

# 2026-12-28 : décals d'équipes (RLCS 2025, 2026, 2027...) : un seul dessin pour toutes les voitures qui les acceptent. Liste et vignettes communes, numéros à partir
# de 9001 (outils\scripts\decals_universelles.py) ; dans l'appli, ils viennent après les décals de la voiture.
EQUIPES = 9001; _EQ = []
def equipes():
    """le module des décals d'équipes, None s'il manque"""
    if not _EQ:
        try:
            import importlib.util
            s_ = importlib.util.spec_from_file_location("decals_universelles", sc("decals_universelles.py")); m_ = importlib.util.module_from_spec(s_); s_.loader.exec_module(m_); _EQ.append(m_)
        except Exception as e: print("décals d'équipes indisponibles : %s" % e, flush=True); _EQ.append(None)
    return _EQ[0]
def decals_equipes(code):
    """les décals d'équipes que le jeu accepte sur cette voiture"""
    m = equipes(); return m.liste(CFG["tools"]) if m and code and m.accepte(CFG["tools"], code) else []
def maj_equipes():
    """liste et vignettes communes refaites quand le jeu ou les clés changent (3 s, en arrière-plan au lancement)"""
    m = equipes()
    if m and not m.a_jour(CFG["tools"], CFG["cooked"]):
        subprocess.run([CFG["python"], "-I", sc("lote_decals.py"), CFG["output"], "--equipes"], capture_output=True, env=env_outils(), creationflags=BELOW, timeout=300); listes_perimees()
def addon_trop_ancien(n):
    """raison si l'addon ouvert dans Blender ne connaît pas encore les décals d'équipes, sinon une chaîne vide"""
    if int(n or 0) < EQUIPES or "equipes" in ((PONT_ETAT.get("r") or {}).get("capacites") or []): return ""
    p = pont({"action": "ping"}, 2.0)
    return "" if p is None or "equipes" in (p.get("capacites") or []) else "l'addon de Blender est à mettre à jour (Réglages > Installer l'addon, puis relance Blender)"

def _noms(d):
    """noms des éléments d'un dossier (vide s'il n'existe pas) : une seule lecture au lieu d'une question par fichier"""
    try: return {e.name for e in os.scandir(d)}
    except OSError: return set()
def _dates(d):
    """{nom: date} des fichiers d'un dossier, en une seule lecture"""
    try: return {e.name: int(e.stat().st_mtime) for e in os.scandir(d) if e.is_file()}
    except OSError: return {}
VERSION_VIGNETTES = 3           # à augmenter si le détourage change : l'adresse de chaque image change alors, le navigateur la redemande
def version_image(date):
    """version de l'image mise dans son adresse : le navigateur la garde sans jamais redemander, et une miniature remplacée s'affiche quand même tout de suite"""
    return "%x.%d" % (int(date), VERSION_VIGNETTES) if date else ""

_CARS = {"t": 0.0, "v": []}
_LISTES = {}                    # listes des onglets gardées en mémoire (voir balles)
def listes_perimees():
    """à appeler dès que la bibliothèque change (fin de tâche, envoi, ménage, réglages)"""
    _CARS["t"] = 0.0; _LISTES.clear()
def cars():
    """voitures : gardées 20 s (3 s pendant une tâche) ; tout changement fait par l'appli les périme tout de suite (listes_perimees)"""
    if time.time() - _CARS["t"] < (3.0 if JOB["running"] else 20.0): return _CARS["v"]
    _CARS["v"] = _cars(); _CARS["t"] = time.time(); return _CARS["v"]

_JEU = {"m": None, "v": set()}
def paquets_jeu():
    """noms (minuscules) des paquets du jeu, relus seulement quand le dossier du jeu change ; vide si le jeu est introuvable"""
    try: m = os.path.getmtime(CFG["cooked"])
    except (OSError, KeyError): return set()
    if _JEU["m"] != m:
        try: _JEU["v"] = {f.lower() for f in os.listdir(CFG["cooked"])}; _JEU["m"] = m
        except OSError: return set()
    return _JEU["v"]

# 2026-12-23 : la roue qui va avec chaque voiture, présélectionnée dans le panneau. outils\scripts\roues_voitures.json : code de la voiture -> dossier de sa roue
# (même nom, même code, ou roue que le jeu montre sur la miniature officielle). Pas dans la liste (Octane, Fennec...) : roue de base OEM+.
_ROUES_V = {"m": None, "v": {}}
def roues_voitures():
    f = sc("roues_voitures.json")
    try: m = os.stat(f).st_mtime_ns
    except OSError: return {}
    if _ROUES_V["m"] != m:
        try: _ROUES_V.update(m=m, v={k: v for k, v in json.load(open(f, encoding="utf-8")).items() if isinstance(v, str)})
        except Exception: _ROUES_V.update(m=m, v={})
    return _ROUES_V["v"]
def roue_de(code, nom, rv, dispo, par_nom):
    """dossier de la roue de cette voiture, ou None (OEM+). Voiture sortie après la liste : roue du même nom, si le jeu en a une"""
    r = rv.get(code.lower()) or par_nom.get((nom or "").strip().lower()); return r if r in dispo else None

def _cars():
    idx = os.path.join(CFG["miniatures"], "Index des voitures.csv")
    if not os.path.exists(idx): return []
    rap = etats_rapport(); res = []; jeu = paquets_jeu(); la = _noms(CFG["output"]); dm = _dates(CFG["miniatures"])
    rv = roues_voitures(); lr = balles("roues"); dispo = {x["code"] for x in lr}; par_nom = {x["nom"].strip().lower(): x["code"] for x in lr if x.get("nom")}
    m = equipes(); eq = m.voitures(CFG["tools"]) if m else {}; nb_eq = len(m.liste(CFG["tools"])) if m else 0
    for r in csv.DictReader(open(idx, encoding="utf-8-sig")):
        # 2026-12-06 : vignette en double rangée dans le paquet d'icônes d'une vraie voiture (dub_t1_02, enspier_tier1_02, Lemonade_Tier2…) :
        # sans nom et sans carrosserie dans le jeu (body_<code>_SF absent, lote.py dit « pas de package ») -> jamais envoyable, pas montrée
        if not r["Nom"] and jeu and ("body_%s_sf.upk" % r["Code"].lower()) not in jeu: continue
        lb = label(r["Nom"], r["Code"]); d = os.path.join(CFG["output"], lb)
        dedans = _noms(d) if lb in la else ()
        fait = lb + ".blend" in dedans
        etat = "fait" if fait else ("cle" if "cle" in rap.get(r["Code"], "") else ("erreur" if rap.get(r["Code"], "ok") not in ("ok", "deja fait", "?") else "afaire"))
        res.append({"code": r["Code"], "nom": r["Nom"] or "", "fichier": r["Fichier"], "etat": etat, "iv": version_image(dm.get(r["Fichier"])),
                    "qualite": qualite(r.get("Paquet", ""), r["Nom"]), "nb_decals": (nb_decals(os.path.join(d, "decals", "decals.json")) if "decals" in dedans else 0) + (nb_eq if (eq.get(r["Code"].lower()) or [0] * 7)[6] else 0)})
        ro = roue_de(r["Code"], r["Nom"], rv, dispo, par_nom)
        if ro: res[-1]["roue"] = ro
    return res

def sans_reponse(r): return (r or {}).get("erreur") or "Blender ne répond pas"
CATS = tuple(PROFIL.get("categories") or ("balles", "roues", "toppers", "antennes", "bannieres", "bordures", "maps"))          # onglets d'objets (une liste ; un ancien profil.json donnait en plus le script de chacun)
def cat_de(v): return v if v in CATS else "balles"
def nom_simple(l):
    """un nom de fichier ou de dossier, jamais un chemin : « .. », « . », « C: » et les séparateurs deviennent un nom vide qui n'existe pas (sécurité 2026-12-22)"""
    l = os.path.basename(str(l or "")).strip()
    return "_" if l.strip(". ") == "" or ":" in l else l

def catalogue(cat):
    """catalogue fourni avec l'application (Catalogue\\<categorie>\\index.json + vignettes) : elements pas encore extraits du jeu"""
    try:
        with open(os.path.join(APP, "Catalogue", cat, "index.json"), encoding="utf-8") as f: L = json.load(f)
    except Exception: return []
    try:                                                                      # objets que l'appli ne sait pas refaire : cachés sans attendre la prochaine mise à jour du catalogue
        with open(sc("noms_ajoutes.json"), encoding="utf-8") as f: pas_prets = {c.lower() for c in json.load(f)["attente"]}
    except Exception: pas_prets = ()
    out = []
    for e in L:
        c = e["code"]
        if c.lower() in pas_prets: continue
        if e["nom"] == c:                                                     # sans vrai nom : même nom court que les scripts qui fabriquent (construire_*.py), sinon l'objet fabriqué n'est jamais retrouvé (2026-12-29)
            n = re.sub(r"_SF$", "", re.sub(r"^wheel_" if cat == "roues" else r"^[a-z]+_", "", c, count=1, flags=re.I), flags=re.I)
            e = dict(e, nom=n, dossier=re.sub(r'[<>:"/\\|?*]', "", "%s (%s)" % (n, c)))
        out.append(e)
    return out

def balles(cat="balles"):
    """objets d'un onglet : construits (un dossier « Nom (code) » avec son .blend) + catalogue. Gardés en mémoire tant que rien ne change (2026-12-22)."""
    cat = cat_de(cat)
    if cat == "maps": return maps_liste()                                     # [maps]
    root = CFG[cat]; cata = os.path.join(APP, "Catalogue", cat)
    def date(p):
        try: return os.stat(p).st_mtime_ns
        except OSError: return 0
    cle = (root, date(root), date(cata), date(os.path.join(cata, "index.json")), date(os.path.join(CFG["tools"], "telechargements", "items.json")))
    g = _LISTES.get(cat)
    if g and g[0] == cle and time.time() - g[1] < 30: return g[2]
    v = _balles(cat, root, cata)
    if not JOB["running"]: _LISTES[cat] = (cle, time.time(), v)            # pendant une tâche, les dossiers changent sans cesse : rien n'est gardé
    return v

def _balles(cat, root, cata):
    out = []
    for d in sorted(_noms(root), key=str.lower):
        p = os.path.join(root, d); dedans = _noms(p)
        if d + ".blend" not in dedans and "variantes.json" not in dedans: continue
        m = re.match(r"(.*) \((.*)\)$", d)
        it = {"code": d, "nom": m.group(1) if m else d, "fichier": "", "etat": "fait", "qualite": qualite(m.group(2) if m else "", m.group(1) if m else d)}
        n_ = next((x for x in ("miniature.png", "apercu.png") if x in dedans), None)
        if n_: it["iv"] = version_image(os.path.getmtime(os.path.join(p, n_)))
        if "variantes.json" in dedans:                                       # groupe de variantes : un seul modele, une matiere par variante
            try:
                vv = json.load(open(os.path.join(p, "variantes.json"), encoding="utf-8")); it["variantes"] = [{"code": v["code"], "nom": v["nom"]} for v in vv]; it["blends"] = any(v.get("blend") for v in vv)
            except Exception: pass
        out.append(it)
    deja = {code_de(x["code"]).lower() for x in out}; dm = _dates(cata)         # par code (2026-12-29) : un objet rebaptisé par le jeu depuis sa fabrication s'affichait deux fois
    for e in catalogue(cat):
        if code_de(e["dossier"]).lower() in deja: continue
        mq = re.match(r"(.*) \((.*)\)$", e["dossier"])
        it = {"code": e["dossier"], "nom": e["nom"], "fichier": "", "etat": "afaire", "catalogue": True,
              "qualite": e.get("qualite") or qualite(mq.group(2) if mq else "", e["nom"])}
        s_ = re.sub(r'[<>:"/\\|?*]', "", code_de(e["dossier"]) if cat != "maps" else e["dossier"])
        v_ = version_image(dm.get(s_ + ".webp") or dm.get(s_ + ".jpg"))
        if v_: it["iv"] = v_
        if e.get("variantes"): it["variantes"] = [{"code": v["code"], "nom": v["nom"]} for v in e["variantes"]]; it["blends"] = True
        out.append(it)
    out.sort(key=lambda x: x["code"].lower())
    return out

# >>> maps (2026-12-28) : onglet Maps, même système que les voitures. shaders_maps.zip (calculs et réglages, aucun fichier du jeu) donne la liste ;
# l'appli fabrique la map choisie avec le jeu installé (outils\scripts\maps_jeu.py), la met dans Blender, puis n'en garde rien.
# Une bibliothèque de maps déjà prêtes passe avant : ces fichiers-là partent tels quels, ne sont jamais refaits et jamais effacés.
# Maps\maps_validees.json : [{"code", "nom", "ambiances": [{"code", "nom", "blend", "miniature"}]}], chemins à partir du dossier Maps.
_MAPS = {}
def maps_connues():
    """[{code, nom, ambiances: [{code, nom, chemin (None = à fabriquer), image, refaite}]}] ; vide = l'onglet reste caché"""
    racine = os.path.abspath(CFG["maps"]); f, z = os.path.join(racine, "maps_validees.json"), sc("shaders_maps.zip")
    def date(p):
        try: return os.stat(p).st_mtime_ns
        except OSError: return 0
    cle = (f, date(f), z, date(z))
    if _MAPS.get("cle") == cle and time.time() - _MAPS["t"] < 30: return _MAPS["v"]
    def dedans(p, ext):                                                     # le fichier doit exister et rester dans le dossier Maps
        q = os.path.abspath(os.path.join(racine, str(p or "")))
        return q if os.path.normcase(q).startswith(os.path.normcase(racine) + os.sep) and q.lower().endswith(ext) and os.path.isfile(q) else None
    biblio, paquet, out = [], [], []
    try: biblio = json.load(open(f, encoding="utf-8")) if cle[1] else []
    except Exception as e: print("maps_validees.json illisible : %s" % e, flush=True)
    try:
        if cle[3]:
            import zipfile
            with zipfile.ZipFile(z) as q: paquet = json.loads(q.read("index.json").decode("utf-8"))
    except Exception as e: print("shaders_maps.zip illisible : %s" % e, flush=True)
    try:
        pretes = {str(a["code"]): a for m in biblio for a in m["ambiances"] if dedans(a.get("blend"), ".blend")}
        for m, sait in [(m, True) for m in paquet] + [(m, False) for m in biblio]:      # ce que l'appli sait fabriquer, puis ce que la bibliothèque a en plus
            g = next((x for x in out if x["code"] == str(m["code"])), None)
            if g is None: g = {"code": str(m["code"]), "nom": str(m["nom"]), "ambiances": []}; out.append(g)
            for a in m["ambiances"]:
                c = str(a["code"]); p = pretes.get(c)
                if not (p or sait) or any(x["code"] == c for x in g["ambiances"]): continue
                jpg = os.path.join(APP, "Catalogue", "maps", c + ".jpg")
                g["ambiances"].append({"code": c, "nom": str(a["nom"]), "chemin": dedans((p or a).get("blend"), ".blend"), "refaite": not p,
                                       "image": dedans((p or {}).get("miniature"), ".png") or (jpg if os.path.isfile(jpg) else None)})
        out = [g for g in out if g["ambiances"]]
    except Exception as e: print("liste des maps illisible : %s" % e, flush=True)
    _MAPS.update(cle=cle, t=time.time(), v=out); return out

def maps_liste():
    """les mêmes, sous la forme attendue par la page (une carte par map, une ambiance par version)"""
    res = []
    for m in maps_connues():
        im = m["ambiances"][0]["image"]
        res.append({"code": m["code"], "nom": m["nom"], "fichier": "", "etat": "fait" if all(a["chemin"] for a in m["ambiances"]) else "afaire", "qualite": "", "blends": True,
                    "variantes": [{"code": a["code"], "nom": a["nom"]} for a in m["ambiances"]]})
        if im: res[-1]["iv"] = version_image(os.path.getmtime(im))
    return res

def ambiance_map(l, v=None):
    """(map, ambiance choisie, ou la première) ; (None, None) si elle n'est pas dans la liste"""
    m = next((x for x in maps_connues() if x["code"] == l), None)
    return (m, next((a for a in m["ambiances"] if a["code"] == v), m["ambiances"][0])) if m else (None, None)

def image_map(l, v=None):
    f = (ambiance_map(l, v)[1] or {}).get("image") or ""
    return f, "image/png" if f.lower().endswith(".png") else "image/jpeg"

# [style] images des menus du jeu (boutons, onglets, accueil), lues une seule fois dans le jeu installé (outils\scripts\style_jeu.py) ; sans elles, la page garde un habillage simple
STYLE = os.path.join(APP, "Catalogue", "style"); STYLE_N = 12
def style_pret():
    """version des images des menus quand elles sont toutes là, sinon une chaîne vide"""
    try: L = [e.stat().st_mtime for e in os.scandir(STYLE) if e.name.endswith((".png", ".jpg"))]
    except OSError: return ""
    return str(int(max(L))) if len(L) >= STYLE_N else ""
def images_style():
    if style_pret() or not os.path.isdir(CFG["cooked"]) or not os.path.isfile(sc("style_jeu.py")) or not os.path.isfile(os.path.join(CFG["tools"], "umodel", "umodel_64.exe")): return
    try: subprocess.run([CFG["python"], "-I", sc("style_jeu.py"), STYLE], env=env_outils(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BELOW, timeout=600)
    except Exception as e: print("images des menus : %s" % e, flush=True)

def images_maps():
    """images officielles des maps, lues une seule fois dans le jeu (quelques secondes) ; celles de la bibliothèque passent avant"""
    if not os.path.isdir(CFG["cooked"]) or not os.path.isfile(sc("maps_jeu.py")) or all(a["image"] for m in maps_connues() for a in m["ambiances"]): return
    subprocess.run([CFG["python"], "-I", sc("maps_jeu.py"), "--images", os.path.join(APP, "Catalogue", "maps")], env=env_outils(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BELOW, timeout=600)
    _MAPS.clear(); listes_perimees()

def poser_map(m, a):
    """une map arrive en entier (ciel, lumières, étalonnage, sol) dans SA scène du projet ouvert dans Blender ; rien n'y est effacé.
    Fabriquée par l'appli, elle n'est pas gardée sur le disque ensuite (même règle que les voitures) ; un fichier de la bibliothèque n'est jamais touché.
    Renvoie (phrase, None) ou (None, erreur), ou (None, None) s'il faut d'abord la fabriquer."""
    nom = "%s - %s" % (m["nom"], a["nom"]); r = pont({"action": "map", "blend": a["chemin"] or "", "code": a["code"]}, 180)
    if r and r.get("ok"):
        if a["refaite"] and a["chemin"]:
            try: os.remove(a["chemin"]); os.rmdir(os.path.dirname(a["chemin"]))
            except OSError: pass
            _MAPS.clear()
        return "%s est déjà dans ton projet : je l'ai affichée" % nom if r.get("deja") else "%s ajoutée à ton projet, dans sa propre scène : les voitures que tu envoies maintenant arrivent dessus" % nom, None
    e = (r or {}).get("erreur") or "Blender ne répond pas"
    if not a["chemin"] and e == "fichier introuvable": return None, None
    return None, "%s : %s" % (nom, "erreur, l'addon de Blender est à mettre à jour (Réglages > Installer l'addon, puis relance Blender)" if "action inconnue" in e else e)

def envoyer_maps(codes, variantes):
    """les maps prêtes partent tout de suite ; les autres sont d'abord fabriquées avec le jeu, en arrière-plan, puis partent toutes seules"""
    ok, err, info, faire, lance = [], [], [], [], False
    for l in codes:
        m, a = ambiance_map(l, (variantes or {}).get(l))
        if not m: err.append("%s : introuvable" % l); continue
        t, e = poser_map(m, a)
        if t: ok.append(l); info.append(t)
        elif e: err.append(e)
        else: faire.append((l, a["code"], "%s - %s" % (m["nom"], a["nom"])))
    if faire:
        def suite():
            _MAPS.clear(); faits, rates = [], []
            for l, v, nom in faire:
                m, a = ambiance_map(l, v); t, e = poser_map(m, a) if m and a["chemin"] else (None, None)
                if t: faits.append(nom)
                else:
                    r_ = next((x for x in reversed(JOB["log"]) if x.startswith(v + " -> echec (")), "")
                    rates.append(e or "%s : %s" % (nom, "pas fabriquée, " + r_.split("echec (", 1)[1].rstrip(")") if r_ else "arrêtée avant la fin"))
            if rates:                                                       # tâche arrêtée en cours de route : rien ne doit rester sur le disque
                try: subprocess.run([CFG["python"], "-I", sc("maps_jeu.py"), "--menage"], env=env_outils(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BELOW, timeout=120)
                except Exception: pass
            return faits, rates
        n = len(faire); noms = ", ".join(x[2] for x in faire)
        if not umodel_ok(): err.append("%s : impossible sans UModel (voir Réglages)" % noms)
        else:
            lance = lancer("Map" if n == 1 else "%d maps" % n, [CFG["python"], "-I", sc("maps_jeu.py"), CFG["maps"]] + [x[1] for x in faire], n, apres_fn=suite, meme_arretee=True)
            if lance: info.append("%s : je %s fabrique avec ton jeu (%s), %s toute%s seule%s dans Blender" % (noms, "la" if n == 1 else "les", "une à trois minutes" if n == 1 else "une à trois minutes chacune", "elle arrivera" if n == 1 else "elles arriveront", *("s" if n > 1 else "",) * 2))
            else: err.append("%s : impossible maintenant, une tâche est déjà en cours" % noms)
    return {"ok": True, "envoyees": ok, "erreurs": err, "a_exporter": [x[0] for x in faire], "export_lance": bool(lance), "info": " | ".join(info + err)}

def sans_blender():
    """message si le Blender des réglages n'existe pas (plus), sinon une chaîne vide"""
    return "" if os.path.isfile(CFG["blender"]) else "Blender est introuvable : indique blender.exe dans Réglages > Avancé"

def ouvrir_dans_blender(*args):
    """une nouvelle fenêtre de Blender, indépendante de l'appli ; renvoie un message d'erreur ou une chaîne vide"""
    e = sans_blender()
    if e: return e
    try: subprocess.Popen([CFG["blender"], *args], creationflags=0x00000008 | 0x00000200); return ""
    except OSError as x: return "Blender n'a pas pu démarrer : %s" % (x.strerror or x)

def blender_en_fond(script, *args, **k):
    """un petit script dans un Blender sans fenêtre (installer l'addon, déclarer la bibliothèque) -> (bien fini, texte)"""
    e = sans_blender()
    if e: return False, e
    try: x = subprocess.run([CFG["blender"], "-b", "--python", sc(script), "--", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", env=env_outils(**k), timeout=300, creationflags=BELOW)
    except subprocess.TimeoutExpired: return False, "Blender n'a pas répondu en 5 minutes"
    except OSError as x: return False, "Blender n'a pas pu démarrer : %s" % (x.strerror or x)
    return True, (x.stdout or "") + (x.stderr or "")

def ouvrir_map(l, v):
    """nouvelle fenêtre Blender, comme un projet neuf sans nom : Ctrl+S demande où enregistrer, la map d'origine reste propre"""
    m, a = ambiance_map(l, v)
    if not m: return {"ok": False, "erreur": "introuvable"}
    if not a["chemin"]: return {"ok": False, "erreur": "Impossible d'ouvrir une map pas encore fabriquée : clique sur « Envoyer dans Blender »"}
    autre = bool((pont({"action": "ping"}, 1.5) or {}).get("ok"))
    e = ouvrir_dans_blender("--python", sc("ouvrir_map.py"), "--", a["chemin"])
    if e: return {"ok": False, "erreur": e}
    return {"ok": True, "info": "%s - %s s'ouvre dans un nouveau projet : Ctrl+S te demandera un nom, la map d'origine ne bouge pas%s" % (m["nom"], a["nom"],
            ". Un autre Blender est déjà ouvert : les voitures envoyées iront dans celui-là, ferme-le si tu les veux sur la map" if autre else "")}
# <<< maps

def element_connu(cat, l):
    """nom d'objet reçu de la page -> le même s'il existe vraiment dans l'onglet, sinon None. Rien d'autre qu'un objet connu ne devient un chemin ou un argument
    (avant : « . » aurait désigné le dossier Roues entier, vidé après l'envoi) (sécurité 2026-12-22)."""
    if not isinstance(l, str) or not l or cat not in CATS: return None
    return l if any(x["code"] == l for x in balles(cat)) else None

def voiture_connue(code): return isinstance(code, str) and any(x["code"] == code for x in cars())

def image_objet(cat, l):
    """(chemin, type) de l'image d'un objet : miniature OFFICIELLE du jeu, sinon celle du catalogue ;
    l'aperçu rendu ne sert plus que pour ce qui n'a aucune miniature dans le jeu (balles…)"""
    if cat_de(cat) == "maps": return image_map(l)                              # [maps]
    l = nom_simple(l); cat_ = cat_de(cat); dd = os.path.join(CFG[cat_], l)
    if os.path.exists(os.path.join(dd, "miniature.png")): return os.path.join(dd, "miniature.png"), "image/png"
    stem = re.sub(r'[<>:"/\\|?*]', "", code_de(l) if cat_ != "maps" else l)
    jpg = os.path.join(APP, "Catalogue", cat_, stem + ".jpg")
    if os.path.isfile(jpg[:-4] + ".webp"): return jpg[:-4] + ".webp", "image/webp"
    if not os.path.exists(jpg) and os.path.exists(os.path.join(dd, "apercu.png")): return os.path.join(dd, "apercu.png"), "image/png"
    return jpg, "image/jpeg"

def blend_variante(cat, dossier, code):
    """variante qui est un .blend a part (ex. les ambiances d'une map) : (chemin du .blend, nom de collection) ou None"""
    try:
        for v in json.load(open(os.path.join(CFG[cat_de(cat)], dossier, "variantes.json"), encoding="utf-8")):
            if v["code"] == code and v.get("blend"):
                b = os.path.join(CFG[cat_de(cat)], dossier, v["blend"]); return b, os.path.splitext(os.path.basename(b))[0]
    except Exception: pass
    return None

def materiau_variante(cat, dossier, code):
    """nom de la matiere Blender de la variante `code` du groupe `dossier` (lu dans variantes.json)"""
    try:
        for v in json.load(open(os.path.join(CFG[cat_de(cat)], dossier, "variantes.json"), encoding="utf-8")):
            if v["code"] == code: return v["materiau"]
    except Exception: pass
    return None

# ------------------------------------------------------------------ taches (une a la fois)
JOB = {"running": False, "nom": "", "done": 0, "total": 0, "log": [], "pid": None, "fin": None, "apres": None, "arret": False}
LOCK = threading.Lock()
ENVOI = threading.Lock()          # un envoi vers Blender à la fois : un double-clic en faisait partir deux

# pourquoi un objet n'a pas pu être fabriqué : l'état écrit par les scripts (« nom -> état (…) »), dit clairement (2026-12-29 ; avant : « pas encore exportée », ou rien du tout)
RAISONS = (("cle aes", "aucune clé connue n'ouvre encore ce fichier du jeu : réessaie plus tard, après « Mettre à jour »"), ("cle manquante", "aucune clé connue n'ouvre encore ce fichier du jeu : réessaie plus tard, après « Mettre à jour »"),
           ("decryptage", "fichier du jeu illisible : vérifie les fichiers de Rocket League, puis réessaie"), ("export sans mesh", "UModel n'a pas sorti le modèle du jeu : réessaie"),
           ("pas de package", "absente de ton jeu : mets Rocket League à jour"), ("introuvable dans le jeu", "absent de ton jeu : mets Rocket League à jour"),
           ("export impossible", "UModel n'a pas sorti le modèle du jeu : réessaie"), ("absente de la liste", "absente de la liste : clique sur « Mettre à jour » dans Réglages"),
           ("blender echoue", "la construction dans Blender a échoué"), ("construction ratee", "la construction dans Blender a échoué"), ("aucun resultat", "la construction dans Blender a échoué"), ("erreur de construction", "la construction dans Blender a échoué"), ("trop long", "trop long : arrêté, réessaie"), ("connexion internet", "liste de clés introuvable : vérifie ta connexion internet, puis réessaie"))
def raison_echec(code, defaut="pas fabriqué"):
    """cherche dans le journal de la tâche ce qui est arrivé à cet objet (« code » : celui d'une voiture ou d'un paquet)"""
    c = code.lower()
    for l in reversed(JOB["log"]):
        g, _, etat = l.partition(" -> ")
        if not etat or not (g.strip().lower() == c or g.strip().lower().endswith("(%s)" % c)): continue
        for k, v in RAISONS:
            if k in etat.lower(): return v
        return defaut + " : " + etat.rsplit(" (", 1)[0][:160]
    e = [l for l in JOB["log"] if re.match(r"\w*(Error|Exception)\b", l)]
    return defaut + (" : " + e[-1][:160] if e else "")

def noter_echec(nom, lignes):
    """%LOCALAPPDATA%\\RL Porting\\erreurs.log : ce qu'il faut pour comprendre un échec (versions, dernières lignes), sans nom d'utilisateur ; 200 Ko au plus"""
    f = os.path.join(DONNEES, "erreurs.log"); chez = os.path.expanduser("~")
    try:
        v = ".".join(map(str, version_exe(CFG["blender"]))); d = time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(os.path.abspath(__file__))))
        t = "===== %s | %s | Blender %s | Windows %s | appli du %s\n%s\n\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), nom, v, platform.version(), d, "\n".join(lignes))
        for c in (chez.replace("\\", "\\\\"), chez, chez.replace("\\", "/")): t = re.sub(re.escape(c), "~", t, flags=re.I)
        t = re.sub(r"""[a-z]:[\\/]+(?:users|utilisateurs)[\\/]+[^\\/"'<>|:*?\r\n]+(?=[\\/])""", "~", t, flags=re.I)        # forme courte de Windows (NOMDUT~1) ou autre compte
        try: vieux = open(f, encoding="utf-8", errors="replace").read()
        except OSError: vieux = ""
        os.makedirs(DONNEES, exist_ok=True)
        with open(f + ".tmp", "w", encoding="utf-8") as g: g.write((vieux + t)[-200000:])
        os.replace(f + ".tmp", f)
    except Exception as e: print("journal des échecs : %s" % e, flush=True)

# ------------------------------------------------------------------ pont vers Blender (addon rl_porting_bridge)
PONT_ETAT = {"vu": time.time()}
JETON_PONT = secrets.token_hex(16)
def _veille_pont():
    """interroge le pont Blender toutes les 3 s en arrière-plan : la page lit le dernier résultat sans attendre"""
    while True:
        if time.time() - PONT_ETAT["vu"] < 20:                       # fenêtre réduite (la page ne demande plus rien) : Blender n'est plus interrogé pour rien
            try: PONT_ETAT["r"] = pont({"action": "ping"}, 1.5)
            except Exception: PONT_ETAT["r"] = None
        time.sleep(3)

def ecrire_autorisation_pont():
    """jeton du pont + dossiers que Blender a le droit d'ouvrir, relus par l'addon à chaque message (voir rl_porting_bridge.py)"""
    racines = sorted({os.path.abspath(CFG[k]) for k in PROFIL["bibliotheques"] if isinstance(CFG.get(k), str) and CFG.get(k)})
    d = os.path.join(os.environ.get("LOCALAPPDATA", APP), "RL Porting"); os.makedirs(d, exist_ok=True)
    f = os.path.join(d, "pont.json"); tmp = f + ".tmp"
    # outils, python, jeu, miniatures : le panneau N > Voiture de Blender fabrique lui-même le décal choisi, sans que l'appli soit ouverte (2026-12-23)
    d_ = {"jeton": JETON_PONT, "racines": racines, "outils": CFG["tools"], "python": CFG["python"], "jeu": CFG["cooked"], "miniatures": CFG["miniatures"], "langue": CFG.get("langue", "fr")}
    with open(tmp, "w", encoding="utf-8") as g: json.dump(d_, g, ensure_ascii=False)
    os.replace(tmp, f)

def pont(msg, timeout=30.0):
    """Envoie un message JSON a l'addon dans Blender ; renvoie sa reponse, ou None si Blender n'ecoute pas."""
    msg = dict(msg, jeton=JETON_PONT)
    try:
        s = socket.create_connection(("127.0.0.1", int(CFG["bridge_port"])), timeout=1.5)
        s.settimeout(timeout); s.sendall((json.dumps(msg) + "\n").encode("utf-8")); buf = b""
        while b"\n" not in buf:
            p = s.recv(4096)
            if not p: break
            buf += p
        s.close(); return json.loads(buf.decode("utf-8"))
    except Exception:
        return None

def lire_asset(dossier):
    """fiche asset.json d'un élément de bibliothèque (None si absente : anciens dossiers, comportement inchangé)"""
    try: return json.load(open(os.path.join(dossier, "asset.json"), encoding="utf-8"))
    except Exception: return None

# ------------------------------------------------------------------ bibliothèque : compter / vider (2026-11-22)
# Seulement les catégories qui se refont toutes seules à l'import (voitures : lote.py ; les autres : extraire_objet.py).
BIB_CATS = [("output", "Voitures", ("construire_voiture.py", "rl_voiture_auto.py", "Groupes RL simplifiés.blend", "rig_os_du_jeu.py", "shaders_jeu.py", "shaders_voitures.zip", "pieces_voiture.py", "shaders_pieces.zip")),
            ("roues", "Roues", ("construire_roues.py", "shaders_roues.py", "shaders_roues.zip")), ("toppers", "Toppers", ("construire_objets.py",)), ("antennes", "Antennes", ("construire_objets.py",)),
            ("boosts", "Boosts", ("construire_objets.py",)), ("trainees", "Traînées", ("construire_objets.py",)), ("explosions", "Explosions", ("construire_objets.py",)),
            ("finitions", "Finitions", ("construire_images.py",)), ("bannieres", "Bannières", ("construire_images.py",)), ("bordures", "Bordures", ("construire_images.py",))]

def bib_elements(cle, refs):
    """[(dossier, périmé)] des éléments construits d'une catégorie (un dossier contenant un .blend)"""
    racine = CFG.get(cle) or ""
    if not os.path.isdir(racine): return []
    t_ref = max([os.path.getmtime(sc(r)) for r in refs if os.path.isfile(sc(r))] or [0])
    out = []
    for d in os.listdir(racine):
        p = os.path.join(racine, d)
        if not os.path.isdir(p): continue
        bl = [os.path.join(p, f) for f in os.listdir(p) if f.lower().endswith(".blend")]
        if bl: out.append((p, min(os.path.getmtime(b) for b in bl) < t_ref))
    return out

def bib_resume():
    return [{"id": cle, "nom": nom, "total": len(el), "perimes": sum(1 for _, x in el if x)} for cle, nom, refs in BIB_CATS for el in [bib_elements(cle, refs)] if el]

def corbeille(chemins):
    """envoie des dossiers à la corbeille Windows (récupérables), sans fenêtre"""
    import ctypes
    from ctypes import wintypes
    class OP(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", ctypes.c_void_p), ("pTo", ctypes.c_void_p), ("fFlags", ctypes.c_uint16),
                    ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", ctypes.c_void_p)]
    if not chemins: return True
    buf = ctypes.create_unicode_buffer("\0".join(os.path.abspath(c) for c in chemins) + "\0\0")
    op = OP(None, 3, ctypes.cast(buf, ctypes.c_void_p), None, 0x40 | 0x10 | 0x04 | 0x400, False, None, None)     # FO_DELETE, ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI
    return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) == 0 and not op.fAnyOperationsAborted

def bib_vider(cats, perimes_seulement):
    dest = os.path.abspath(CFG["destination"]); a_jeter = []
    for cle, nom, refs in BIB_CATS:
        if cle not in cats: continue
        for p, perime in bib_elements(cle, refs):
            if perimes_seulement and not perime: continue
            if os.path.abspath(p).startswith(dest + os.sep): a_jeter.append(p)      # garde-fou : jamais hors du dossier de destination
    ok = corbeille(a_jeter)
    listes_perimees()                                       # listes relues
    return {"ok": ok, "n": len(a_jeter)}

def voiture_perimee(code):
    """.blend construit AVANT la dernière version de l'export (scripts ou groupes modèles) -> à reconstruire (mise à jour 2026-11-22)"""
    b = blend_de(code)[2]
    if not b or not os.path.isfile(b): return False
    refs = [sc(s) for s in ("construire_voiture.py", "rl_voiture_auto.py", "Groupes RL simplifiés.blend", "recettes_voitures.json", "rig_os_du_jeu.py", "shaders_jeu.py", "shaders_voitures.zip", "pieces_voiture.py", "shaders_pieces.zip")]
    refs = [os.path.getmtime(r) for r in refs if os.path.isfile(r)]
    return bool(refs) and os.path.getmtime(b) < max(refs)

def blend_de(code):
    c = next((x for x in cars() if x["code"] == code), None)
    if not c: return None, None, None
    lb = label(c["nom"], c["code"]); d = os.path.join(CFG["output"], lb)
    a = lire_asset(d)
    if a and a.get("blend") and os.path.isfile(os.path.join(d, a["blend"])):      # fiche : nom exact du .blend
        return c, lb, os.path.join(d, a["blend"])
    return c, lb, os.path.join(d, lb + ".blend")

def decals_de(code):
    c, lb, _ = blend_de(code)
    if not c: return None, None
    d = os.path.join(CFG["output"], lb, "decals"); j = os.path.join(d, "decals.json")
    if not os.path.exists(j): return None, d
    try: return json.load(open(j, encoding="utf-8")), d
    except Exception: return None, d

# 2026-12-06 : raison d'un décal impossible, lue dans la sortie de lote_decals (« label -> etat (0.7s) »), pour la dire dans l'appli
# au lieu d'un échec muet (envoi, tenue) ou d'un « elle sera posée à l'envoi » qui n'arrivait jamais
RAISON_DECAL = {}
RAISONS_DECAL = (("pas de parametre de skin", "ce skin est un effet calculé par le jeu (animé ou procédural) : pas reproductible en décalcomanie"),
                 ("finition chrome", "ce skin ne change que la finition (chrome de la couleur d'équipe) : baisse « Rugosité peinture » dans Blender pour l'imiter"),
                 ("export impossible", "paquet du jeu illisible (pas de clé : skin pas encore sorti ?)"),
                 ("repeint vide", "ce skin ne peint aucune zone de la carrosserie"),
                 ("apparence de base", "ce skin est l'apparence d'origine de la voiture (identique sans décalcomanie) : rien à poser"),
                 ("n'accepte pas", "le jeu n'accepte pas les décals d'équipes sur cette voiture"), ("cle AES", "paquet du jeu illisible (pas de clé : skin pas encore sorti ?)"),
                 ("connexion internet", "liste de clés introuvable : vérifie ta connexion internet, puis réessaie"), ("decryptage", "fichier du jeu illisible : vérifie les fichiers de Rocket League, puis réessaie"),
                 ("trop long", "trop long : arrêté, réessaie"), ("paquet absent du jeu", "paquet absent du jeu"))

def raison_decal(code, n):
    e = RAISON_DECAL.get((code, int(n or 0)), "")
    for k, v in RAISONS_DECAL:
        if k in e: return v
    return "ce skin n'a pas de dessin utilisable comme décalcomanie" + (" (%s)" % e if e else "")

def preparer_decal(code, n):
    """mode léger (2026-11-24) : seul le décal demandé est fabriqué, au moment de l'envoi (export d'un seul skin) -> chemin du .png ou None"""
    c, lb, _ = blend_de(code)
    if not c or int(n) <= 0: return None
    png = os.path.join(CFG["output"], lb, "decals", "decal_%04d.png" % int(n))
    if not os.path.isfile(png):
        JOB["etape"] = "Décalcomanie" if JOB.get("running") else JOB.get("etape", "")
        try:
            p_ = subprocess.run([CFG["python"], "-I", sc("lote_decals.py"), CFG["output"], "--decal=%d" % int(n), code], capture_output=True, text=True,
                                encoding="utf-8", errors="replace", env=env_outils(), creationflags=BELOW, timeout=900)
            for l_ in (p_.stdout or "").splitlines():
                if " -> " in l_: RAISON_DECAL[(code, int(n))] = l_.split(" -> ", 1)[1].rsplit("(", 1)[0].strip()
        except Exception: pass
    return png if os.path.isfile(png) else None

def masquer_si_vide(code, n):
    """2026-12-06 : un skin qui n'a rien à poser (apparence d'origine, repeint vide) sort de la liste dès le premier essai (« rien_a_poser » dans decals.json)"""
    e = RAISON_DECAL.get((code, int(n or 0)), "")
    if "apparence de base" not in e and "repeint vide" not in e: return False
    try:
        dj, d = decals_de(code); j = os.path.join(d, "decals.json")
        for x in (dj or {}).get("decals", []):
            if x.get("n") == int(n): x["rien_a_poser"] = True
        json.dump(dj, open(j + ".tmp", "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(j + ".tmp", j); listes_perimees()
        return True
    except Exception: return False

def poser_decal(code, n, collection=None):
    """n = 0 : retire la decalcomanie ; sinon fabrique (si besoin) puis pose decal_000n.png sur la voiture dans Blender."""
    c, lb, _ = blend_de(code)
    if not c: return {"ok": False, "erreur": "voiture inconnue"}
    png = ""
    if int(n) > 0:
        vieux = addon_trop_ancien(n)
        if vieux: return {"ok": False, "erreur": vieux, "definitif": True}
        png = preparer_decal(code, n)
        if not png: return {"ok": False, "erreur": raison_decal(code, n), "definitif": True, "masque": masquer_si_vide(code, n)}
    r = pont({"action": "decal", "collection": collection or lb, "png": png})
    return r if r is not None else {"ok": False, "erreur": "Blender ne répond pas"}

# ------------------------------------------------------------------ mode léger (2026-11-24) : rien n'est gardé après l'envoi
# Le pont intègre les textures dans le .blend ouvert ; l'appli supprime ensuite ce qu'elle a construit (et les scripts suppriment les exports du jeu).
# Restent seulement : la liste et les vignettes des décals de chaque voiture (choix avant l'envoi) et la roue OEM+ (roue de base des voitures).
def _oter(p):
    """fichier ou dossier de la bibliothèque retiré ; tenu ouvert par un autre programme : il reste, sans erreur"""
    if os.path.isdir(p): shutil.rmtree(p, ignore_errors=True); return
    try: os.remove(p)
    except OSError: pass

def nettoyer_apres_envoi(dossier, garder_decals=False):
    d = os.path.abspath(dossier or ""); dest = os.path.abspath(CFG["destination"])
    if (os.path.normcase(d) + os.sep).startswith(os.path.normcase(os.path.abspath(CFG["maps"])) + os.sep): return False      # [maps] les maps ont leur propre règle (poser_map) : la bibliothèque n'est jamais touchée
    if not d.startswith(dest + os.sep) or not os.path.isdir(d): return False          # garde-fou : jamais hors du dossier de destination
    if os.path.normcase(os.path.dirname(d)) not in {os.path.normcase(os.path.abspath(CFG[k])) for k in SOUS_DOSSIERS}: return False      # ni un dossier de catégorie entier (2026-12-22)
    if re.search(r"\(wheel_oemplus_SF\)$", os.path.basename(d), re.I): return False     # roue de base de toutes les voitures
    if garder_decals:
        for f in os.listdir(d):
            q = os.path.join(d, f)
            if f == "decals" and os.path.isdir(q):
                for g in os.listdir(q):
                    if g not in ("decals.json", "mini"): _oter(os.path.join(q, g))
            else: _oter(q)
    else: _oter(d)
    listes_perimees()
    return True

def envoyer(code, decal=0):
    c, lb, blend = blend_de(code)
    if not c or not os.path.exists(blend): return {"ok": False, "erreur": "pas encore exportée", "absente": True}
    r = pont({"action": "importer", "blend": blend, "collection": lb})
    if r is None: return {"ok": False, "erreur": "Blender ne répond pas"}
    if r.get("ok") and int(decal or 0) > 0:
        r["decal"] = poser_decal(code, decal, r.get("collection"))
    if r.get("ok"): nettoyer_apres_envoi(os.path.dirname(blend), garder_decals=True)
    return r

FICHIER_TENUES = os.path.join(APP, "tenues.json")

def lire_tenues():
    return [t for t in lire_json(FICHIER_TENUES, []) if isinstance(t, dict) and t.get("nom")]

def ecrire_tenues(l):
    ecrire_fichier(FICHIER_TENUES, json.dumps(l, ensure_ascii=False, indent=1))

def _tenue_en_lot(b, blend, lb, c):
    """Même tenue que ci-dessous, mais en UN seul message au pont (action « lot », mesuré 1,60 s -> 0,84 s par tenue).
    Renvoie None si l'addon installé est trop ancien pour connaître « lot »."""
    if "lot" not in ((PONT_ETAT.get("r") or {}).get("capacites") or []):
        if "lot" not in ((pont({"action": "ping"}, 2.0) or {}).get("capacites") or []): return None
    actions, etiq, manque, avert = [{"action": "importer", "blend": blend, "collection": lb}], ["voiture"], [], []
    dec = int(b.get("decal") or 0)
    if dec > 0:
        vieux = addon_trop_ancien(dec); png_ = None if vieux else preparer_decal(b.get("voiture"), dec)
        if vieux: avert.append("décal : " + vieux)
        elif png_: actions.append({"action": "decal", "collection": "$collection", "png": png_}); etiq.append("décal")
        else: avert.append("décal : " + raison_decal(b.get("voiture"), dec))      # avant : « manquants », jamais affiché après une construction
    pe = b.get("peinture")
    if isinstance(pe, dict) and (pe.get("c") or pe.get("metal") is not None or pe.get("vernis") is not None):
        actions.append({"action": "peinture", "collection": "$collection", "peinture": pe}); etiq.append("peinture")
    for cat, cle, nom in (("roues", "roues", "roues"), ("antennes", "antennes", "antenne"), ("toppers", "toppers", "topper")):
        l = os.path.basename(b.get(cle) or "")
        if not l: continue
        ch = (b.get("variantes") or {}).get(cle); bl = os.path.join(CFG[cat], l, l + ".blend"); coll = l
        bv = blend_variante(cat, l, ch) if ch else None
        if bv: bl, coll = bv[0], bv[1]
        if not os.path.isfile(bl): manque.append(nom); continue
        if cat == "roues": a = {"action": "roues", "collection": "$collection", "blend": bl}
        else:
            a = {"action": "importer", "blend": bl, "collection": coll, "attacher": "antenne" if cat == "antennes" else "chapeau", "voiture": "$collection"}
            if ch and not bv: a["variante"] = materiau_variante(cat, l, ch)
        actions.append(a); etiq.append(nom)
    r = pont({"action": "lot", "actions": actions}, 120.0)
    if not r: return {"ok": False, "erreur": "Voiture : Blender ne répond pas"}
    reps = r.get("reponses") or []
    if not reps or not reps[0].get("ok"): return {"ok": False, "erreur": "Voiture : %s" % ((reps[0] if reps else r).get("erreur") or "échec")}
    vu, err = [], []
    for e, x in zip(etiq, reps):
        (vu if x.get("ok") else err).append(e if x.get("ok") else "%s : %s" % (e, x.get("erreur")))
    return {"ok": True, "envoye": vu, "manquants": manque, "erreurs": avert + err}

ACCESSOIRES = (("roues", "roues"), ("antennes", "antennes"), ("toppers", "toppers"))

def _accessoire_construit(cat, l):
    return os.path.isfile(os.path.join(CFG[cat], l, l + ".blend")) or os.path.isfile(os.path.join(CFG[cat], l, "variantes.json"))

def envoyer_tenue(b):
    """mode léger : construit d'abord ce qui manque (voiture, roues, antenne, topper), puis envoie la tenue et nettoie"""
    for cat, cle in ACCESSOIRES:                                     # seulement des objets qui existent dans l'onglet (sécurité 2026-12-22)
        if b.get(cle) and not element_connu(cat, b.get(cle)): return {"ok": False, "erreur": "objet inconnu (%s) : choisis-le à nouveau" % cat}
    if not str(b.get("decal") or 0).isdigit(): return {"ok": False, "erreur": "décalcomanie inconnue"}
    code = b.get("voiture")
    if not code: return {"ok": False, "erreur": "Choisis au moins une voiture."}
    c, lb, blend = blend_de(code)
    if not c: return {"ok": False, "erreur": "voiture inconnue"}
    cmds, a_faire = [], []
    if not os.path.exists(blend) or voiture_perimee(code):
        cmds.append([CFG["python"], "-I", sc("lote.py"), CFG["output"], "--workers=1"] + (["--force"] if voiture_perimee(code) else []) + [code]); a_faire.append("voiture")
    for cat, cle in ACCESSOIRES:
        l = os.path.basename(b.get(cle) or "")
        if l and not _accessoire_construit(cat, l):
            cmds.append([CFG["python"], "-I", sc("extraire_objet.py"), cat, CFG[cat], code_de(l)]); a_faire.append(cle)
    if not cmds: return _envoyer_tenue_construite(b)
    dec = int(b.get("decal") or 0)
    if dec > 0 and (dec >= EQUIPES or decals_de(code)[0] is not None) and not os.path.isfile(os.path.join(CFG["output"], lb, "decals", "decal_%04d.png" % dec)):
        # la liste des décals existe (le décal a été choisi dedans) : son image se fabrique en même temps que le reste (dossiers à part)
        cmds.append([CFG["python"], "-I", sc("lote_decals.py"), CFG["output"], "--decal=%d" % dec, code]); a_faire.append("décal")
    NL = chr(10)
    # 2026-12-05 : voiture, roues, antenne, topper et décal sont indépendants (chacun ses dossiers de déchiffrement et d'export) :
    # construits EN MÊME TEMPS au lieu de l'un après l'autre (chaque Blender coûte déjà 2,5 s rien qu'à démarrer). Mode jeu : un à la fois.
    script = ("import subprocess,sys,concurrent.futures as cf" + NL + "cmds = " + repr(cmds) + NL +
              "with cf.ThreadPoolExecutor(%d) as ex: codes = list(ex.map(lambda c: subprocess.run(c).returncode, cmds))" % (1 if CFG.get("mode_jeu") else max(1, min(nb_workers() + 1, len(cmds)))) + NL +
              "sys.exit(max(codes))")
    def apres():
        r = _envoyer_tenue_construite(b); noms = {"roues": "roues", "antenne": "antennes", "topper": "toppers"}
        manque = ["%s : %s" % (n, raison_echec(code_de(os.path.basename(b.get(noms[n]) or "")))) for n in r.get("manquants") or []]          # avant : la tenue partait sans eux et rien ne le disait
        return (r.get("envoye") or [], manque + (r.get("erreurs") or []) + ([r["erreur"]] if r.get("erreur") else []))
    lance = lancer("Construction puis envoi de la tenue", [CFG["python"], "-I", "-c", script], len(cmds), apres_fn=apres)
    return {"ok": True, "envoye": [], "manquants": [], "erreurs": [] if lance else ["une tâche est déjà en cours"], "a_exporter": a_faire, "export_lance": lance}

def _nettoyer_tenue(b):
    c, _, blend = blend_de(b.get("voiture"))
    if c: nettoyer_apres_envoi(os.path.dirname(blend), garder_decals=True)
    for cat, cle in ACCESSOIRES:
        l = os.path.basename(b.get(cle) or "")
        if l: nettoyer_apres_envoi(os.path.join(CFG[cat], l))

def _envoyer_tenue_construite(b):
    r = _envoyer_tenue_anc(b)
    if r.get("ok"): _nettoyer_tenue(b)
    return r

def _envoyer_tenue_anc(b):
    """Une tenue = voiture (+ décal) + roues + antenne + topper, envoyés d'un coup dans Blender (tout est déjà construit)."""
    if b.get("voiture"):
        c0, lb0, blend0 = blend_de(b.get("voiture"))
        if c0 and os.path.exists(blend0):
            r0 = _tenue_en_lot(b, blend0, lb0, c0)
            if r0 is not None: return r0
    vu, manque, err = [], [], []
    code = b.get("voiture")
    if not code: return {"ok": False, "erreur": "Choisis au moins une voiture."}
    c, lb, blend = blend_de(code)
    if not c or not os.path.exists(blend): return {"ok": False, "erreur": "Voiture : %s" % raison_echec(code, "pas fabriquée")}
    r = pont({"action": "importer", "blend": blend, "collection": lb})
    if not r or not r.get("ok"): return {"ok": False, "erreur": "Voiture : %s" % ((r or {}).get("erreur") or "Blender ne répond pas")}
    col = r.get("collection"); vu.append("voiture")
    dec = int(b.get("decal") or 0)
    if dec > 0:
        rd = poser_decal(code, dec, col); (vu if rd.get("ok") else err).append("décal" if rd.get("ok") else "décal : %s" % rd.get("erreur"))
    pe = b.get("peinture")
    if isinstance(pe, dict) and (pe.get("c") or pe.get("metal") is not None or pe.get("vernis") is not None):
        rp = pont({"action": "peinture", "collection": col, "peinture": pe})
        (vu if rp and rp.get("ok") else err).append("peinture" if rp and rp.get("ok") else "peinture : %s" % sans_reponse(rp))
    for cat, cle, etiq in (("roues", "roues", "roues"), ("antennes", "antennes", "antenne"), ("toppers", "toppers", "topper")):
        l = os.path.basename(b.get(cle) or "")
        if not l: continue
        ch = (b.get("variantes") or {}).get(cle); bl = os.path.join(CFG[cat], l, l + ".blend"); coll = l
        bv = blend_variante(cat, l, ch) if ch else None
        if bv: bl, coll = bv[0], bv[1]
        if not os.path.isfile(bl): manque.append(etiq); continue
        if cat == "roues": rr = pont({"action": "roues", "collection": col, "blend": bl})
        else:
            msg = {"action": "importer", "blend": bl, "collection": coll, "attacher": "antenne" if cat == "antennes" else "chapeau", "voiture": col}
            if ch and not bv: msg["variante"] = materiau_variante(cat, l, ch)
            rr = pont(msg)
        (vu if rr and rr.get("ok") else err).append(etiq if rr and rr.get("ok") else "%s : %s" % (etiq, sans_reponse(rr)))
    return {"ok": True, "envoye": vu, "manquants": manque, "erreurs": err}

def _tuer_tache(pid): subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, creationflags=0x08000000)

def lancer(nom, cmd, total, apres=None, apres_decals=None, apres_fn=None, meme_arretee=False):
    """une tâche en arrière-plan, puis ce qui suit (l'envoi). Arrêtée par l'utilisateur : rien ne part dans Blender, sauf meme_arretee (maps : celles déjà finies partent, le reste est nettoyé)"""
    with LOCK:
        if JOB["running"]: return False
        JOB.update(running=True, nom=nom, done=0, total=total, log=[], pid=None, fin=None, apres=apres, apres_decals=apres_decals, apres_fn=apres_fn, etape="", arret=False)
    def go():
        fin = "erreur"; debut = time.time()
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=env_outils(), creationflags=BELOW)
            JOB["pid"] = p.pid
            if JOB["arret"]: _tuer_tache(p.pid)                       # « Arrêter » cliqué juste avant le départ
            for line in p.stdout:
                line = line.rstrip()
                if not line: continue
                JOB["log"].append(line); JOB["log"] = JOB["log"][-400:]
                if line.startswith("[etape] "): JOB["etape"] = line[8:].strip()
                if " -> " in line and "(" in line: JOB["done"] += 1
                m = re.match(r"\[(\d)/4\]", line)
                if m: JOB["done"] = int(m.group(1)) - 1
            p.wait(); JOB["pid"] = None                                 # 2026-12-29 : Windows peut redonner ce numéro à un autre programme (Blender…) ; gardé, la fermeture de l'appli l'arrêtait
            arret = JOB["arret"]; fin = "arret" if arret else "ok" if p.returncode == 0 else "code %s" % p.returncode
            if JOB.get("apres_fn") and (meme_arretee or not arret):
                JOB["etape"] = "Envoi dans Blender et nettoyage"
                try:
                    okk, errr = JOB["apres_fn"](); JOB["log"].append("[envoi] %d envoye(s)%s" % (len(okk), (" ; erreurs : " + " | ".join(errr)) if errr else ""))
                except Exception as e: JOB["log"].append("[envoi] ERREUR : %s" % e)
            if JOB.get("apres") and not arret:                          # « Envoyer » une voiture pas encore exportee : on l'envoie des qu'elle est prete
                JOB["etape"] = "Envoi dans Blender et nettoyage"
                for code in JOB["apres"]:
                    r = envoyer(code, (JOB.get("apres_decals") or {}).get(code, 0)); JOB["log"].append("[envoi] %s : %s" % (code, "ok" if r.get("ok") else "erreur : %s" % (raison_echec(code, "pas fabriquée") if r.get("absente") else r.get("erreur"))))
                    if r.get("ok") and isinstance(r.get("decal"), dict) and not r["decal"].get("ok"): JOB["log"].append("[envoi] %s : décalcomanie non posée — %s" % (code, r["decal"].get("erreur")))
        except Exception as e:
            JOB["log"].append("ERREUR : %s" % e); fin = "erreur"
        if fin != "ok":                                                 # coupée au milieu : ses fichiers de travail (170 Mo pour une voiture) restaient sur le disque
            JOB["etape"] = "Nettoyage"; time.sleep(0.5); menage_travail(); retirer_inacheves(debut)
        if fin not in ("ok", "arret") or any(l.startswith("[envoi]") and "erreur" in l.lower() for l in JOB["log"]): noter_echec(nom, JOB["log"][-80:])
        JOB.update(etape="", fin=fin, pid=None, running=False); listes_perimees()          # fin de tâche : les objets « faits » changent
    threading.Thread(target=go, daemon=True).start(); return True

def sc(nom): return os.path.join(CFG["tools"], "scripts", nom)

def envoi_objets(cat, codes, variantes=None):
    """envoie vers Blender (pont) les elements deja construits ; renvoie (envoyes, erreurs)"""
    ok, err = [], []
    for l in codes:
        l = os.path.basename(l); b = os.path.join(CFG[cat_de(cat)], l, l + ".blend")
        choix = (variantes or {}).get(l); msg = {"action": "importer", "blend": b, "collection": l}
        bv = blend_variante(cat, l, choix) if choix and choix != "*" else None
        if bv: b = bv[0]; msg = {"action": "importer", "blend": b, "collection": bv[1]}
        elif choix == "*": msg["toutes"] = True
        elif choix: msg["variante"] = materiau_variante(cat, l, choix)
        if cat in ("antennes", "toppers"): msg["attacher"] = "antenne" if cat == "antennes" else "chapeau"     # se pose sur la voiture sélectionnée / la dernière importée
        if cat == "roues" and not choix: msg["action"] = "roue"                 # voiture sélectionnée dans Blender : ses 4 roues sont remplacées ; sinon la roue arrive seule
        r = pont(msg) if os.path.isfile(b) else {"ok": False, "erreur": raison_echec(code_de(l))}
        (ok if r and r.get("ok") else err).append(l if r and r.get("ok") else "%s : %s" % (l, sans_reponse(r)))
        if r and r.get("ok"): nettoyer_apres_envoi(os.path.join(CFG[cat_de(cat)], l))
    return ok, err

def code_de(dossier):
    m = re.match(r".*\((.*)\)$", dossier); return m.group(1) if m else dossier

def extraire_et_envoyer(cat, dossiers, variantes=None):
    """extrait du jeu (en arriere-plan) les elements demandes qui ne sont pas encore construits, puis les envoie"""
    cmd = [CFG["python"], "-I", sc("extraire_objet.py"), cat, CFG[cat]] + [code_de(d) for d in dossiers]
    return lancer("Extraction : %s" % cat, cmd, len(dossiers), apres_fn=lambda: envoi_objets(cat, dossiers, variantes))

# ------------------------------------------------------------------ HTTP
# Sécurité (audit 2026-11-17) : sans ces contrôles, n'importe quelle page web ouverte sur le PC pouvait envoyer des POST
# « simples » au serveur (sans pré-vérification du navigateur), changer les chemins python/blender des réglages puis les faire exécuter.
# -> jeton aléatoire par lancement (injecté dans la page), origine et hôte vérifiés, corps JSON obligatoire.
# Renforcé le 2026-12-22 : en-têtes de protection (la page ne peut ni être mise dans un cadre par un autre site, ni exécuter un script qui n'est pas le sien :
# les noms d'objets viennent d'une liste téléchargée), requêtes venues d'un autre site refusées même en lecture, taille et forme des messages vérifiées,
# réglages « Blender / Python / outils » limités à de vrais programmes, objets reçus vérifiés un par un.
JETON = secrets.token_hex(16)
PORT = [8765]
MAX_CORPS = 1 << 20              # 1 Mo : le plus gros message légitime (tout sélectionner) fait ~60 Ko
def _hotes_ok(): return {"127.0.0.1:%d" % PORT[0], "localhost:%d" % PORT[0]}
CSP = ("default-src 'none'; script-src 'nonce-%s'; style-src 'unsafe-inline'; img-src 'self' data:; media-src 'self'; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")

def reglage_ok(cle, v):
    """les réglages qui servent à LANCER des programmes n'acceptent que ce qu'ils annoncent ; renvoie un message d'erreur ou None"""
    n = os.path.basename(v).lower()
    if cle == "blender" and not (os.path.isfile(v) and re.fullmatch(r"blender[\w.-]*\.exe", n)): return "Blender : indique le fichier blender.exe"
    if cle == "python" and not (os.path.isfile(v) and re.fullmatch(r"pythonw?[\d.]*\.exe", n)): return "Python : indique le fichier python.exe"
    if cle == "tools" and not os.path.isfile(os.path.join(v, "scripts", "lote.py")): return "Dossier des outils : « scripts\\lote.py » n'y est pas"
    if cle == "cooked" and not os.path.isdir(v): return "Dossier de Rocket League introuvable"
    if v.startswith(("\\\\", "//")): return "Chemin réseau refusé"

# Alerte de nouvelle version (2026-12-30) : au lancement, en tâche de fond, on lit la dernière version publiée sur GitHub. Aucune donnée envoyée ; hors ligne ou au
# moindre doute, rien ne s'affiche. Le numéro vient du tag (v1.0, v1.0.1) : à changer ici ET dans le tag à chaque sortie.
VERSION = "1.0"
MAJ_API = "https://api.github.com/repos/RLPorting/RL-Porting/releases?per_page=1"
MAJ_PAGE = "https://github.com/RLPorting/RL-Porting/"
MAJ = {}                         # {"version": "1.0.1", "url": page de la version} s'il y a plus récent que VERSION
def numero_version(t):
    """« v1.0.1 » -> (1, 0, 1), « v1.0 » -> (1,) ; None si ce n'est pas un numéro simple (bêta)"""
    if not isinstance(t, str) or not re.fullmatch(r"v?[0-9]{1,4}(\.[0-9]{1,4}){0,3}", t): return None
    n = [int(x) for x in t.lstrip("v").split(".")]
    while len(n) > 1 and not n[-1]: n.pop()
    return tuple(n)
def chercher_maj():
    try:
        import urllib.request
        with urllib.request.urlopen(urllib.request.Request(MAJ_API, headers={"User-Agent": "RL-Porting", "Accept": "application/vnd.github+json"}), timeout=6) as r: L = json.loads(r.read(1 << 20))
        v = L[0]; n = numero_version(v["tag_name"]); url = v["html_url"]
        if v.get("draft") or v.get("prerelease") or not n or n <= numero_version(VERSION) or not url.startswith(MAJ_PAGE): return
        MAJ.update(version=v["tag_name"].lstrip("v"), url=url)
    except Exception: pass

class H(BaseHTTPRequestHandler):
    # 2026-12-22 : connexions gardées ouvertes (HTTP/1.1) et réponses envoyées d'un bloc ; avant, chaque image ouvrait et fermait la sienne
    protocol_version = "HTTP/1.1"; disable_nagle_algorithm = True; wbufsize = 1 << 16; timeout = 60
    server_version = "RL"; sys_version = ""
    def log_message(self, *a): pass
    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff"); self.send_header("Cross-Origin-Resource-Policy", "same-origin"); self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()
    def _meme_site(self):
        """le navigateur dit d'où part la requête : la page elle-même ou l'ouverture de la fenêtre, jamais un autre site (images comprises)"""
        return (self.headers.get("Sec-Fetch-Site") or "none") in ("same-origin", "none")
    def _hote_ok(self):
        """refuse les requêtes dont l'en-tête Host n'est pas le serveur local (protection contre le « DNS rebinding »)"""
        return (self.headers.get("Host") or "") in _hotes_ok()
    def _post_ok(self):
        o = self.headers.get("Origin")
        if o is not None and o.replace("http://", "", 1) not in _hotes_ok(): return False
        if not (self.headers.get("Content-Type") or "").lower().startswith("application/json"): return False
        return hmac.compare_digest(self.headers.get("X-RL-Jeton") or "", JETON)
    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8"); self.send_header("Content-Length", str(len(b))); self.send_header("Cache-Control", "no-store")
        if code >= 400: self.send_header("Connection", "close")           # corps peut-être pas lu : la connexion ne resservira pas
        self.end_headers(); self.wfile.write(b)
    def _file(self, path, ctype):
        if not os.path.isfile(path): return self._json({"erreur": "introuvable"}, 404)
        if not ctype.startswith("text/html"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            w = int(q.get("w", ["0"])[0] or 0) if q.get("w", ["0"])[0].isdigit() else 0
            path = vignette(path, min(w, 1024), q.get("d", ["0"])[0] == "1")
            if not path: return self._json({"erreur": "image illisible"}, 404)
            if path.endswith(".png"): ctype = "image/png"
            st = os.stat(path); etag = '"%x-%x"' % (int(st.st_mtime), st.st_size)
            if self.headers.get("If-None-Match") == etag:            # déjà dans le cache du navigateur
                self.send_response(304); self.send_header("ETag", etag); self.end_headers(); return
            b = open(path, "rb").read()
            rg = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range", "") or "")
            if rg and ctype.startswith("audio/"):                  # avancer dans la lecture d'un son
                a = int(rg.group(1)); z = min(int(rg.group(2)) if rg.group(2) else len(b) - 1, len(b) - 1)
                self.send_response(206); self.send_header("Content-Type", ctype); self.send_header("Content-Range", "bytes %d-%d/%d" % (a, z, len(b)))
                self.send_header("Content-Length", str(z - a + 1)); self.send_header("Accept-Ranges", "bytes"); self.end_headers(); self.wfile.write(b[a:z + 1]); return
            self.send_response(200); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b)))
            if ctype.startswith("audio/"): self.send_header("Accept-Ranges", "bytes")
            # adresse avec la version de l'image (&v=…) : gardée par le navigateur sans redemander ; sinon revalidée comme avant
            fixe = q.get("v") and self.path.startswith(("/thumb?", "/balleimg?"))
            self.send_header("ETag", etag); self.send_header("Cache-Control", "private, max-age=31536000, immutable" if fixe else "no-cache"); self.end_headers(); self.wfile.write(b); return
        b = open(path, "rb").read()
        nonce = secrets.token_urlsafe(16)                                 # seuls NOS <script> portent ce numéro, tiré à chaque ouverture : un script glissé dans un nom d'objet est refusé
        b = b.replace(b"__RL_JETON__", JETON.encode("ascii")).replace(b"<script>", b'<script nonce="%s">' % nonce.encode("ascii"))
        self.send_response(200); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b))); self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP % nonce); self.send_header("X-Frame-Options", "DENY"); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if not (self._hote_ok() and self._meme_site()): return self._json({"erreur": "refusé"}, 403)
        try: self._get()
        except (ConnectionError, TimeoutError): self.close_connection = True
        except Exception as e: self._panne(e)
    def _panne(self, e):
        """une requête mal formée ne fait plus tomber la connexion sans réponse ; le détail va dans le journal, pas dans la page"""
        print("requête %s : %s: %s" % (self.path.split("?")[0], type(e).__name__, e), flush=True)
        try: self._json({"ok": False, "erreur": "demande impossible"}, 400)
        except Exception: self.close_connection = True
    def _get(self):
        u = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(u.query)
        if u.path in ("/", "/index.html"): return self._file(os.path.join(APP, "web", "index.html"), "text/html; charset=utf-8")
        if u.path == "/api/tenues": return self._json(lire_tenues())
        if u.path == "/api/state":
            PONT_ETAT["vu"] = time.time(); pg = PONT_ETAT.get("r")
            etat_ = ({"cfg": CFG, "umodel_inconnu": UMODEL_INCONNU[0], "jeu_ok": os.path.isdir(CFG["cooked"]), "blender_ok": os.path.isfile(CFG["blender"]), "blender_v": list(version_exe(CFG["blender"])), "outils_ok": os.path.isfile(sc("lote.py")), "umodel_ok": installer_umodel(),
                               "miniatures_ok": os.path.isfile(os.path.join(CFG["miniatures"], "Index des voitures.csv")),
                               "pont_ok": bool(pg and pg.get("ok")), "pont_info": (pg or {}).get("fichier", "")})
            etat_["version"] = VERSION; etat_["maj"] = MAJ.get("version", "")
            etat_["style"] = style_pret()                                     # [style]
            etat_["maps"] = len(maps_connues())                               # [maps] la page montre l'onglet s'il y en a
            return self._json(etat_)
        if u.path == "/api/cars": return self._json(cars())
        if u.path == "/api/job": return self._json({k: JOB.get(k) for k in ("running", "nom", "done", "total", "fin", "etape")} | {"log": JOB["log"][-60:]})
        if u.path == "/api/balles": return self._json(balles(q.get("cat", ["balles"])[0]))
        if u.path == "/balleimg":
            f, ct = image_objet(q.get("cat", ["balles"])[0], q.get("l", [""])[0])
            return self._file(f, ct)
        if u.path.startswith("/style/"): f = nom_simple(u.path[7:]); return self._file(os.path.join(STYLE, f), "image/png" if f.endswith(".png") else "image/jpeg")      # [style]
        if u.path == "/varmini" and q.get("cat", [""])[0] == "maps": return self._file(*image_map(q.get("l", [""])[0], q.get("v", [""])[0]))      # [maps]
        if u.path == "/varmini":
            l = nom_simple(q.get("l", [""])[0]); v = nom_simple(q.get("v", [""])[0])
            f = os.path.join(CFG[cat_de(q.get("cat", ["toppers"])[0])], l, "miniatures_variantes", v + ".png")
            if os.path.isfile(f): return self._file(f, "image/png")
            return self._file(os.path.join(APP, "Catalogue", cat_de(q.get("cat", ["toppers"])[0]), re.sub(r'[<>:"/\\|?*]', "", l) + "__" + v + ".jpg"), "image/jpeg")
        if u.path == "/api/sons": return self._json(catalogue_sons().get(q.get("cat", ["moteurs"])[0], []))
        if u.path == "/api/son_liste":
            p, ids, _ = sons_de(q.get("b", [""])[0])
            return self._json({"ok": bool(p), "n": len(ids or [])})
        if u.path == "/son":
            w = wav_de(q.get("b", [""])[0], int(q.get("i", ["0"])[0] or 0))
            return self._file(w, "audio/wav") if w else self._json({"erreur": "son introuvable"}, 404)
        if u.path == "/api/decals":
            dj, _ = decals_de(q.get("code", [""])[0])
            eq = decals_equipes(q.get("code", [""])[0])                     # « partiel » : seulement ceux des équipes, la voiture n'a pas encore la liste des siens
            return self._json({"ok": bool(dj or eq), "partiel": not dj, "decals": [{"n": x["n"], "nom": x["nom"].split(": ", 1)[-1], "type": x.get("type", ""), "qualite": x.get("qualite", "")} for x in (dj or {}).get("decals", []) + eq if not (x.get("jamais_sorti") or x.get("non_reproductible") or x.get("rien_a_poser"))]})   # 2026-12-06 : skins jamais sortis + animés/procéduraux masqués (decals_sans_cle.py)
        if u.path == "/decalmini":
            n = int(q.get("n", ["0"])[0] or 0)
            if n >= EQUIPES and equipes(): return self._file(equipes().vignette(CFG["tools"], n), "image/png")
            c = next((x for x in cars() if x["code"] == q.get("code", [""])[0]), None)
            if c: return self._file(os.path.join(CFG["output"], label(c["nom"], c["code"]), "decals", "mini", "decal_%04d.png" % n), "image/png")
        if u.path == "/thumb": return self._file(os.path.join(CFG["miniatures"], nom_simple(q.get("f", [""])[0])), "image/png")
        return self._json({"erreur": "inconnu"}, 404)
    def do_POST(self):
        arret_lanceur = self.path == "/api/stop" and self.headers.get("Origin") is None      # RL Porting.exe arrête la tâche en cours à la fermeture (pas un navigateur, sans danger)
        if not (self._hote_ok() and (arret_lanceur or (self._meme_site() and self._post_ok()))): return self._json({"erreur": "refusé"}, 403)
        try:
            n = int(self.headers.get("Content-Length", 0) or 0)
            if not 0 <= n <= MAX_CORPS: return self._json({"erreur": "message trop gros"}, 413)
            body = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(body, dict): raise ValueError("objet attendu")
            self._post(body)
        except (ConnectionError, TimeoutError): self.close_connection = True
        except Exception as e: self._panne(e)
    def _post(self, body):
        if self.path in ("/api/send", "/api/send_tenue", "/api/send_balles", "/api/decal"):
            if not ENVOI.acquire(blocking=self.path == "/api/decal"): return self._json({"ok": False, "erreur": "Un envoi est déjà en cours : patiente quelques secondes."})
            try: return self._action(body)
            finally: ENVOI.release()
        return self._action(body)
    def _action(self, body):
        if self.path == "/api/maj_page":                                  # l'adresse vient du serveur (déjà vérifiée), jamais de la page
            if not MAJ.get("url"): return self._json({"ok": False, "erreur": "aucune nouvelle version"})
            return self._json({"ok": bool(webbrowser.open(MAJ["url"]))})
        if self.path == "/api/config":
            neufs = {k: body[k].strip().strip('"') for k in ("tools", "cooked", "blender", "python") if isinstance(body.get(k), str) and body[k].strip()}
            for k, v in neufs.items():
                e = None if v == CFG.get(k) else reglage_ok(k, v)
                if e: return self._json({"ok": False, "erreur": e})
            if "destination" in body and not (isinstance(body["destination"], str) and re.match(r"[A-Za-z]:[\\/]", body["destination"].strip().strip('"'))):
                return self._json({"ok": False, "erreur": "Destination : indique un dossier complet (ex. D:\\Rocket League)"})
            CFG.update(neufs)
            if isinstance(body.get("destination"), str) and body["destination"].strip():
                CFG["destination"] = os.path.abspath(body["destination"].strip().strip('"')); appliquer_destination(CFG)
                os.makedirs(CFG["destination"], exist_ok=True)
            if body.get("langue") in ("fr", "en"): CFG["langue"] = body["langue"]          # le panneau de Blender suit (pont.json)
            if isinstance(body.get("mode_jeu"), bool): CFG["mode_jeu"] = body["mode_jeu"]
            if str(body.get("bridge_port", "")).isdigit() and 1024 <= int(body["bridge_port"]) <= 65535: CFG["bridge_port"] = int(body["bridge_port"])
            if str(body.get("workers", "")).isdigit(): CFG["workers"] = max(1, min(8, int(body["workers"])))
            save_cfg(); ecrire_autorisation_pont(); listes_perimees()
            if SERVICE[0] is not None:
                if any(k in body for k in ("tools", "blender")): SERVICE[0].fermer_tout()      # autre Blender / autres outils : on relance
                threading.Thread(target=SERVICE[0].ajuster, daemon=True).start()
            return self._json({"ok": True})
        if self.path == "/api/update":
            return self._json({"ok": lancer("Mise à jour du catalogue", [CFG["python"], "-I", sc("maj_tout.py")], 4)})
        if self.path == "/api/send":
            codes = [c for c in body.get("codes", []) if voiture_connue(c)]
            if not codes: return self._json({"ok": False, "erreur": "Voiture inconnue : choisis-la à nouveau."})
            if not (pont({"action": "ping"}, 2.0) or {}).get("ok"):
                return self._json({"ok": False, "erreur": "Blender ne répond pas. Ouvre Blender (addon « RL Porting Bridge » activé) puis réessaie. Réglages > « Installer l'addon » si besoin."})
            faits = [c for c in codes if (blend_de(c)[0] or {}).get("etat") == "fait" and not voiture_perimee(c)]; manquants = [c for c in codes if c not in faits]
            envoyees, erreurs = [], []
            dec = {k: int(v) for k, v in (body.get("decals") or {}).items() if str(v).isdigit()}
            for c in faits:
                r = envoyer(c, dec.get(c, 0)); (envoyees if r.get("ok") else erreurs).append(c if r.get("ok") else "%s : %s" % (c, r.get("erreur")))
                if r.get("ok") and isinstance(r.get("decal"), dict) and not r["decal"].get("ok"): erreurs.append("%s : décalcomanie non posée — %s" % (c, r["decal"].get("erreur")))
            lance = False
            if manquants:
                # plus d'aperçu rendu : la miniature officielle suffit (2026-11-22). Les codes DOIVENT suivre : sans eux, lote.py construit TOUTES les voitures
                cmd = [CFG["python"], "-I", sc("lote.py"), CFG["output"], "--workers=%d" % nb_workers()] + (["--force"] if any(voiture_perimee(c) for c in manquants) else []) + manquants
                lance = lancer("Export puis envoi de %d voiture(s)" % len(manquants), cmd, len(manquants), apres=manquants, apres_decals=dec)
            return self._json({"ok": True, "envoyees": envoyees, "erreurs": erreurs, "a_exporter": manquants, "export_lance": lance})
        if self.path == "/api/tenue_save":
            nom = (body.get("nom") or "").strip()[:60]
            if not nom or not isinstance(body.get("tenue"), dict): return self._json({"ok": False, "erreur": "Donne un nom à la tenue."})
            l = [t for t in lire_tenues() if t.get("nom") != nom]; l.append({"nom": nom, "tenue": body["tenue"], "noms": body.get("noms") or {}, "variantes": body.get("variantes") or {}})
            ecrire_tenues(l); return self._json({"ok": True})
        if self.path == "/api/tenue_del":
            ecrire_tenues([t for t in lire_tenues() if t.get("nom") != body.get("nom")]); return self._json({"ok": True})
        if self.path == "/api/send_tenue":
            if not (pont({"action": "ping"}, 2.0) or {}).get("ok"):
                return self._json({"ok": False, "erreur": "Blender ne répond pas. Ouvre Blender (addon « RL Porting Bridge » activé) puis réessaie."})
            return self._json(envoyer_tenue(body))
        if self.path == "/api/send_balles":
            if not (pont({"action": "ping"}, 2.0) or {}).get("ok"):
                return self._json({"ok": False, "erreur": "Blender ne répond pas. Ouvre Blender (addon « RL Porting Bridge » activé) puis réessaie."})
            cat = cat_de(body.get("cat")); codes = [x for x in body.get("codes", []) if element_connu(cat, x)]
            if cat == "maps": return self._json(envoyer_maps(codes, body.get("variantes")))      # [maps]
            faits = [l for l in codes if os.path.isfile(os.path.join(CFG[cat_de(cat)], l, l + ".blend")) or os.path.isfile(os.path.join(CFG[cat_de(cat)], l, "variantes.json"))]
            manquants = [l for l in codes if l not in faits]
            ok, err = envoi_objets(cat, faits, body.get("variantes"))
            lance = False
            if manquants: lance = extraire_et_envoyer(cat_de(cat), manquants, body.get("variantes"))
            return self._json({"ok": True, "envoyees": ok, "erreurs": err, "a_exporter": manquants, "export_lance": lance})
        if self.path == "/api/open_balle" and body.get("cat") == "maps": return self._json(ouvrir_map(body.get("code"), body.get("variante")))      # [maps]
        if self.path == "/api/open_balle":
            l = nom_simple(body.get("code", "")); b = os.path.join(CFG[cat_de(body.get("cat"))], l, l + ".blend")
            bv = blend_variante(body.get("cat"), l, body.get("variante")) if body.get("variante") else None
            if bv: b = bv[0]
            if not os.path.isfile(b): return self._json({"ok": False, "erreur": "introuvable"})
            e = ouvrir_dans_blender(b); return self._json({"ok": not e, "erreur": e})
        if self.path == "/api/decal":
            return self._json(poser_decal(body.get("code", ""), body.get("n", 0)))
        if self.path == "/api/addon":
            _, t = blender_en_fond("installer_addon.py", os.path.join(APP, "blender_addon", "rl_porting_bridge.py"))
            return self._json({"ok": "ADDON_OK" in t, "detail": t.strip()[-300:]})
        if self.path == "/api/son_enregistrer":
            d, n = enregistrer_sons(body.get("b", ""), body.get("cat", "moteurs"), body.get("nom", ""))
            return self._json({"ok": bool(d and n), "dossier": d, "n": n})
        if self.path == "/api/ouvrir_dossier":
            d = os.path.abspath(body.get("dossier") or CFG["destination"]); racine = os.path.abspath(CFG["destination"])
            if (d == racine or d.startswith(racine.rstrip(os.sep) + os.sep)) and os.path.isdir(d): os.startfile(d); return self._json({"ok": True})     # startfile : un nom avec une virgule n'est plus lu comme une option
            return self._json({"ok": False})
        if self.path == "/api/bibliotheque":
            return self._json({"cats": bib_resume()})
        if self.path == "/api/vider":
            if JOB["running"]: return self._json({"ok": False, "erreur": "Une extraction est en cours : attends qu'elle finisse."})
            cats = [c for c in (body.get("cats") or []) if c in {k for k, _, _ in BIB_CATS}]
            if not cats: return self._json({"ok": False, "erreur": "Aucune catégorie choisie."})
            return self._json(bib_vider(cats, bool(body.get("perimes", True))))
        if self.path == "/api/stop":
            if JOB["running"]:                                              # rien en cours : rien à arrêter (le lanceur appelle ceci à chaque fermeture)
                JOB["arret"] = True; pid = JOB.get("pid")
                if pid: _tuer_tache(pid)
                if SERVICE[0] is not None: SERVICE[0].arreter_taches()      # la construction en cours tourne dans un Blender de travail : il est remplacé
            return self._json({"ok": True})
        if self.path == "/api/open":
            c = next((x for x in cars() if x["code"] == body.get("code")), None)
            if not c or c["etat"] != "fait": return self._json({"ok": False, "erreur": "voiture pas encore exportée"})
            e = ouvrir_dans_blender(blend_de(c["code"])[2]); return self._json({"ok": not e, "erreur": e})
        if self.path == "/api/library":
            _, t = blender_en_fond("bib_prefs.py", CFG["output"], usine=False)
            return self._json({"ok": "BIB_OK" in t, "detail": t.strip()[-300:]})
        return self._json({"erreur": "inconnu"}, 404)

class Srv(ThreadingHTTPServer):
    allow_reuse_address = False      # Windows : sinon deux instances peuvent se lier au meme port sans erreur
    daemon_threads = True
    def handle_error(self, request, client_address):
        """connexion coupée par la fenêtre qui se ferme : normal, pas une panne à écrire dans le journal"""
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)): super().handle_error(request, client_address)

OPTIONS_EDGE = ["--disable-component-update", "--disable-background-networking", "--disable-sync", "--disable-extensions", "--no-pings", "--disk-cache-size=125829120"]      # mêmes options dans lanceur\\Lanceur.cs (2026-12-22)
def ouvrir_fenetre(url):
    """Ouvre l'application dans sa propre fenêtre (Edge en mode « application » : ni onglets ni barre d'adresse).
    Profil Edge séparé : la fenêtre ne touche pas à ta navigation. Sans Edge : navigateur par défaut."""
    for base in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", ""), os.environ.get("LOCALAPPDATA", "")):
        edge = os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe")
        if base and os.path.isfile(edge):
            profil = os.path.join(os.environ.get("LOCALAPPDATA", APP), "RL Porting", "fenetre")
            subprocess.Popen([edge, "--app=" + url, "--window-size=1440,900", "--user-data-dir=" + profil, "--no-first-run", "--no-default-browser-check"] + OPTIONS_EDGE)
            return
    webbrowser.open(url)

def umodel_ok():
    return os.path.isfile(os.path.join(CFG["tools"], "umodel", "umodel_64.exe"))

# Empreintes de l'UModel officiel (gildor.org, umodel_win32.zip du 2023-07-07). Avant le 2026-12-22, n'importe quel « umodel*.zip » arrivé dans Téléchargements était
# dézippé puis LANCÉ tout seul : un faux zip glissé par un site aurait suffi.
UMODEL_SHA = {"umodel_64.exe": "eb6cd8263f9a34af4a322b3cbd314c05b842ef9896ffb70911176dd22e8ef503", "sdl2_64.dll": "5d66bd7c48a61ff952475ec3492fcad67a81e626d849f00824d2b6442adf8d2f"}
UMODEL_INCONNU = [False]          # un zip est là, mais ce n'est pas l'officiel : la page le dit au lieu de l'installer
_UMODEL_VUS = set()
def installer_umodel():
    """UModel n'est pas fourni (on ne redistribue pas l'outil de son auteur) : si son zip officiel est dans Téléchargements (ou le dossier outils),
    on le dézippe tout seul dans outils\\umodel. Renvoie True s'il est disponible."""
    if umodel_ok(): UMODEL_INCONNU[0] = False; return True
    import zipfile
    for z in glob.glob(os.path.join(glob.escape(CFG["tools"]), "umodel*.zip")) + glob.glob(os.path.join(os.path.expanduser("~"), "Downloads", "umodel*.zip")):
        try:
            st = os.stat(z); cle = (z, st.st_mtime_ns, st.st_size)
            if cle in _UMODEL_VUS or st.st_size > 64 << 20: continue
            _UMODEL_VUS.add(cle)
            with zipfile.ZipFile(z) as f: bons = {os.path.basename(n).lower(): (os.path.basename(n), f.read(n)) for n in f.namelist() if os.path.basename(n).lower() in UMODEL_SHA}
            if set(bons) != set(UMODEL_SHA) or any(hashlib.sha256(o).hexdigest() != UMODEL_SHA[k] for k, (_, o) in bons.items()): UMODEL_INCONNU[0] = True; continue
            d = os.path.join(CFG["tools"], "umodel"); os.makedirs(d, exist_ok=True)
            for n, o in bons.values(): open(os.path.join(d, n), "wb").write(o)          # ces deux fichiers seulement, vérifiés
            if umodel_ok(): UMODEL_INCONNU[0] = False; return True
        except Exception: pass
    return False

def prechauffer():
    """Au lancement, en arrière-plan (audit 2026-11-17) : ce qui rendait le 1er clic lent est préparé avant qu'on le demande.
    items.json (1,5 s au 1er affichage des voitures), vignettes des voitures, catalogue des sons (8,8 s), puis vignettes des autres onglets.
    Mêmes tailles que la page (web/index.html, vsrc) pour retomber sur les mêmes fichiers du cache."""
    def voitures():
        for c in cars():
            if c.get("fichier"): vignette(os.path.join(CFG["miniatures"], os.path.basename(c["fichier"])), 256, True); time.sleep(0.002)
    def autres():
        for cat in ("roues", "toppers", "antennes", "balles", "bannieres", "bordures", "maps"):
            for it in balles(cat):
                f, _ = image_objet(cat, it["code"])
                if os.path.isfile(f): vignette(f, 520 if cat == "maps" else 256, cat not in ("maps", "bannieres", "bordures")); time.sleep(0.002)
    # chaque étape à part (2026-12-29) : une seule en panne ne prive plus la page de toutes les suivantes. images_style : [style] ; maj_equipes : les nouveaux décals d'équipes du
    # jeu entrent dans la liste ; images_maps : [maps] ; menage_caches en dernier : ce qui vient de servir est daté d'aujourd'hui
    for f in (installer_umodel, images_style, lambda: qualite(""), maj_equipes, purger_liens_jeu, lambda: menage_travail(3600), compacter_rapport, purger_anciennes_roues, voitures, catalogue_sons, images_maps, autres, menage_caches):
        try: f()
        except Exception as e: print("préparation au lancement (%s) : %s" % (getattr(f, "__name__", "?"), e), flush=True)

# Rangement (2026-12-06, demandé) : à côté de RL Porting.exe on ne voit que l'exe et le LISEZ-MOI ; le reste est caché (rien n'est déplacé).
INTERNES = ("app.py", "service_blender.py", "preparer_depot.py", "config.json", "tenues.json", "Lancer RL Porting.bat", "outils", "web", "blender_addon",
            "lanceur", "Catalogue", "jeux", "scripts_blender", "python", "_paquet", "_telechargements", "_sauvegardes", "Audit_2026-11-17")
def cacher_internes():
    for n in INTERNES: _cacher(os.path.join(APP, n))

def main():
    cacher_internes()
    # dossier de travail hors de l'appli : UModel écrit son journal (notify.log) là où on le lance
    try: os.makedirs(DONNEES, exist_ok=True); os.chdir(DONNEES)
    except OSError: pass
    ecrire_autorisation_pont()
    threading.Thread(target=prechauffer, daemon=True).start()
    threading.Thread(target=_veille_pont, daemon=True).start()
    threading.Thread(target=chercher_maj, daemon=True).start()
    port, srv = 8765, None
    while srv is None:
        try: srv = Srv(("127.0.0.1", port), H)
        except OSError as e:
            port += 1
            if port > 8785: print("aucun port libre entre 8765 et 8785 : %s" % e, flush=True); sys.exit(1)
    PORT[0] = port
    url = "http://127.0.0.1:%d" % port
    print("RL Porting : %s  (ferme cette fenetre pour arreter)" % url, flush=True)
    if "--no-browser" not in sys.argv: ouvrir_fenetre(url)
    demarrer_service()
    try: srv.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        if SERVICE[0] is not None: SERVICE[0].fermer_tout()

if __name__ == "__main__": main()
