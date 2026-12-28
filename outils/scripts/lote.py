"""Pilote du lot « voitures Rocket League » : decrypte -> exporte (UModel) -> construit (Blender) -> apercu.
    python -I lote.py <dossier_sortie> [--apercu] [--force] [--workers=N] [code1 code2 ...]      (sans codes : toutes les voitures de l'index)
Reprend la ou il s'est arrete (saute ce qui existe deja). Rapport : lote_rapport.jsonl dans le dossier d'outils.
Parallele (audit 2026-11-17, mesure x3,45 avec 4 Blender) : dechiffrement + UModel restent UN A LA FOIS (ils ecrivent des fichiers
partages : .tfc, paquets communs) ; seules la construction Blender et l'apercu tournent a plusieurs. --workers=N ou RL_WORKERS (defaut 1)."""
import csv, os, sys, json, subprocess, time, re, threading, concurrent.futures as cf
os.environ.setdefault("BLENDER_USER_EXTENSIONS", os.path.join(os.environ.get("LOCALAPPDATA", ""), "RL Porting", "blender_ext_vide")); os.makedirs(os.environ["BLENDER_USER_EXTENSIONS"], exist_ok=True)   # Blender « usine » : extensions à part (sinon il vide celles de l'utilisateur)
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
BASE = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RL = os.environ.get("RL_COOKED", r"C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole")
PY = os.environ.get("RL_PYTHON", sys.executable)
BLENDER = os.environ.get("RL_BLENDER", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
MINIA = os.environ.get("RL_MINIATURES", os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "Miniatures"))
DEC, EXP = BASE + r"\decrypte_voitures", BASE + r"\export_voitures"
BELOW = 0x00004000
COMMUN = {"octane", "tritip", "genericmystery"}      # voitures qui utilisent des materiaux du paquet Startup.upk
MARQUEUR_COMMUN = BASE + r"\export_commun\Startup\MaterialInstanceConstant\MIC_Body_Octane.props.txt"

args = [a for a in sys.argv[1:]]
sortie = args.pop(0); apercu = "--apercu" in args; force = "--force" in args
codes = [a for a in args if not a.startswith("--")]
WORKERS = max(1, int(next((a.split("=", 1)[1] for a in args if a.startswith("--workers=")), os.environ.get("RL_WORKERS", "1")) or 1))
os.makedirs(DEC, exist_ok=True); os.makedirs(EXP, exist_ok=True); os.makedirs(sortie, exist_ok=True)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try: import blender_tache          # Blender de travail gardés ouverts par l'appli (2026-12-05) ; absent : un Blender neuf par voiture comme avant
except ImportError: blender_tache = None
def run(cmd, env=None, timeout=900):
    if blender_tache is not None and cmd and cmd[0] == BLENDER: return blender_tache.run(cmd, env=env, timeout=timeout, creationflags=BELOW)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, creationflags=BELOW, encoding="utf-8", errors="replace")

dispo = {f.lower(): f for f in os.listdir(RL)}
rows = list(csv.DictReader(open(MINIA + r"\Index des voitures.csv", encoding="utf-8-sig")))
if codes: rows = [r for r in rows if r["Code"] in codes]
for tfc in [f for f in os.listdir(RL) if f.lower().startswith("textures") and f.lower().endswith(".tfc")]:
    t = os.path.join(DEC, tfc)
    if os.path.exists(t) and not (os.path.samefile(t, os.path.join(RL, tfc)) or (os.path.getsize(t) == os.path.getsize(os.path.join(RL, tfc)) and os.path.getmtime(t) >= os.path.getmtime(os.path.join(RL, tfc)))):  # recréé si le jeu a été mis à jour (sinon lien vers l'ancienne version)
        try: os.remove(t)
        except OSError: pass
    if not os.path.exists(t):
        _lier_tfc(os.path.join(RL, tfc), t)

# roue par défaut (OEM+) : construire_voiture.py pose ses 4 roues à partir de cet export ; sans lui, voiture SANS roues et donc sans rig
# (bêta 2026-11-17 : absent chez un nouvel utilisateur). Extrait une fois, avant tout le reste.
ROUE_DEFAUT = os.path.join(EXP, "wheel_oemplus_SF")
if not os.path.isdir(os.path.join(ROUE_DEFAUT, "StaticMesh3")):
    pk_r = dispo.get("wheel_oemplus_sf.upk")
    if pk_r:
        print("roue par defaut (OEM+) : extraction", flush=True)
        if not os.path.exists(os.path.join(DEC, pk_r)):
            run([PY, "-I", BASE + r"\scripts\unpack_rl.py", pk_r], env=dict(os.environ, RL_OUT=DEC))
        run([BASE + r"\umodel\umodel_64.exe", "-game=rocketleague", "-path=" + DEC, "-out=" + EXP, "-export", pk_r])
        if not os.path.isdir(os.path.join(ROUE_DEFAUT, "StaticMesh3")):
            for d in os.listdir(EXP):                                  # UModel garde la casse du paquet (wheel_oemplus_SF)
                if d.lower() == "wheel_oemplus_sf" and d != "wheel_oemplus_SF": os.rename(os.path.join(EXP, d), ROUE_DEFAUT)
    print("roue par defaut :", "ok" if os.path.isdir(os.path.join(ROUE_DEFAUT, "StaticMesh3")) else "ECHEC (voitures sans roues)", flush=True)

# roue OEM+ de la bibliothèque (roue de base de toutes les voitures, gardée en mode léger) : construite une fois si absente
import glob as _glob, shutil as _shutil
ROUES_BIB = os.path.join(os.path.dirname(os.path.abspath(sortie)), "Roues")
if not _glob.glob(os.path.join(_glob.escape(ROUES_BIB), "*(wheel_oemplus_SF)", "*.blend")):
    print("[etape] Roue de base (OEM+)", flush=True)
    run([PY, "-I", BASE + r"\scripts\extraire_objet.py", "roues", ROUES_BIB, "wheel_oemplus_SF"], env=dict(os.environ, RL_TOOLS=BASE, RL_COOKED=RL), timeout=1800)

def decals_a_refaire(dossier):
    """mode léger : seules la liste et les vignettes des décals restent après l'envoi -> images à refaire si elles manquent"""
    j = os.path.join(dossier, "decals", "decals.json")
    if not os.path.exists(j): return True
    try: dd = json.load(open(j, encoding="utf-8")).get("decals", [])
    except Exception: return True
    return any(not os.path.exists(os.path.join(dossier, "decals", "decal_%04d.png" % x["n"])) for x in dd)

def racines_recette(code):
    """textures que la recette de cette voiture prend dans le paquet d'une AUTRE voiture ou d'un skin (« export_voitures/body_brick_SF »…)"""
    out = set()
    for f in ("recettes_voitures.json", "familles_voitures.json"):
        try: v = json.load(open(os.path.join(BASE, "scripts", f), encoding="utf-8"))["voitures"].get(code.lower()) or {}
        except Exception: continue
        for s_ in v.get("slots", {}).values():
            for t in s_.get("images", {}).values():
                if t and t.get("racine") and "/" in t["racine"]: out.add(t["racine"])
    return out

# Exports en cours d'utilisation : une voiture qui emprunte les textures d'une autre (Maple, Rye…) effaçait son export pendant que l'autre se construisait
# dans le même lot (2026-12-23). Un export n'est effacé que par le DERNIER qui s'en sert.
USAGES, VERROU_USAGES = {}, threading.Lock()
def prend(ex):
    with VERROU_USAGES: USAGES[ex.lower()] = USAGES.get(ex.lower(), 0) + 1
def rend(ex):
    with VERROU_USAGES:
        USAGES[ex.lower()] = USAGES.get(ex.lower(), 1) - 1
        return USAGES[ex.lower()] <= 0

def exporter_racines(code):
    """mode léger : ces paquets ont été supprimés après usage -> ré-exportés pour la construction (puis supprimés par menage_racines)"""
    faits = []
    for r in racines_recette(code):
        sorte, pq = r.split("/", 1)
        if not sorte.startswith("export_"): continue
        ex = os.path.join(BASE, sorte); de = os.path.join(BASE, "decrypte_" + sorte[len("export_"):])
        if os.path.isdir(os.path.join(ex, pq)):
            if USAGES.get(os.path.join(ex, pq).lower(), 0) > 0:            # l'export d'une voiture du même lot : on le partage
                prend(os.path.join(ex, pq)); faits.append((os.path.join(ex, pq), os.path.join(de, dispo.get(pq.lower() + ".upk") or pq + ".upk")))
            continue
        f = dispo.get(pq.lower() + ".upk")
        if not f: continue
        os.makedirs(ex, exist_ok=True); os.makedirs(de, exist_ok=True)
        for tfc in [x for x in os.listdir(RL) if x.lower().startswith("textures") and x.lower().endswith(".tfc")]:      # pleine résolution (2026-12-23 : la livrée de Lightning McQueen sortait floue)
            if not os.path.exists(os.path.join(de, tfc)): _lier_tfc(os.path.join(RL, tfc), os.path.join(de, tfc))
        if not os.path.exists(os.path.join(de, f)):
            run([PY, "-I", BASE + r"\scripts\unpack_rl.py", f], env=dict(os.environ, RL_OUT=de, RL_TOOLS=BASE, RL_COOKED=RL))
        if os.path.exists(os.path.join(de, f)):
            run([BASE + r"\umodel\umodel_64.exe", "-game=rocketleague", "-path=" + de, "-out=" + ex, "-export", "-nomesh", "-nostat", "-noanim", "-nolightmap", f])
            faits.append((os.path.join(ex, os.path.splitext(f)[0]), os.path.join(de, f))); prend(faits[-1][0])
    return faits

def communs_shaders(code):
    """matériaux du jeu (shaders_jeu.py, 2026-12-22) : les textures partagées de Startup.upk, exportées une seule fois pour toutes les voitures"""
    f = BASE + r"\scripts\shaders_voitures.zip"
    if not os.path.isfile(f) or os.environ.get("RL_SHADERS_JEU", "1") == "0": return
    try:
        import zipfile
        with zipfile.ZipFile(f) as z:
            if code.lower() + ".json" not in z.namelist(): return
            noms = json.loads(z.read("communs.json").decode("utf-8"))
        g = BASE + r"\scripts\shaders_pieces.zip"                # pièces accrochées à cette voiture (2026-12-24)
        if os.path.isfile(g):
            with zipfile.ZipFile(g) as z: noms = noms + [n for n in json.loads(z.read("communs.json").decode("utf-8")).get("body_%s_sf" % code.lower(), []) if n not in noms]
        import preparer_commun
        if preparer_commun.manquantes(noms):
            print("[etape] Textures communes du jeu (une seule fois)", flush=True)
            run([PY, "-I", BASE + r"\scripts\preparer_commun.py", "--textures", ",".join(noms)], env=dict(os.environ, RL_TOOLS=BASE, RL_COOKED=RL), timeout=600)
    except Exception as e: print("textures communes : %s (les matériaux concernés garderont l'ancienne méthode)" % e, flush=True)

def menage_racines(faits):
    for ex, up in faits:
        if not rend(ex): continue
        _shutil.rmtree(ex, ignore_errors=True)
        try: os.remove(up)
        except OSError: pass

def menage_export(ed, pk):
    """mode léger (2026-11-24) : l'export brut du jeu et le paquet déchiffré ne servent qu'à la construction"""
    if os.path.basename(ed).lower() == "wheel_oemplus_sf" or not rend(ed): return
    _shutil.rmtree(ed, ignore_errors=True)
    try: os.remove(os.path.join(DEC, pk))
    except OSError: pass

rap = open(BASE + r"\lote_rapport.jsonl", "a", encoding="utf-8")
VERROU_EXPORT = threading.Lock(); VERROU_SORTIE = threading.Lock()

def traiter(r):
    code, nom = r["Code"], (r["Nom"] or "(sans nom) " + r["Code"])
    label = re.sub(r'[<>:"/\\|?*]', "", "%s (%s)" % (nom, code)).replace("[", "(").replace("]", ")")
    dossier = os.path.join(sortie, label); blend = os.path.join(dossier, label + ".blend")
    st = {"code": code, "nom": nom, "etat": "?", "t": time.strftime("%H:%M:%S")}
    t0 = time.time()
    if "--si-ancien" in sys.argv and not os.path.exists(blend):          # ne touche QUE les voitures deja construites (le lot principal fait les autres)
        return
    try:
        ancien = False
        if "--si-ancien" in sys.argv and os.path.exists(blend):          # refaire si le .blend est plus vieux que les scripts de construction
            ref = max(os.path.getmtime(os.path.join(BASE, "scripts", s)) for s in ("construire_voiture.py", "rl_voiture_auto.py", "shaders_jeu.py", "shaders_voitures.zip", "pieces_voiture.py", "shaders_pieces.zip") if os.path.isfile(os.path.join(BASE, "scripts", s)))
            ancien = os.path.getmtime(blend) < ref
        if os.path.exists(blend) and not force and not ancien: st["etat"] = "deja fait"
        else:
            pk = dispo.get("body_%s_sf.upk" % code.lower())
            if not pk: st["etat"] = "pas de package"
            else:
                ed = os.path.join(EXP, os.path.splitext(pk)[0])
                with VERROU_EXPORT:                                       # une seule extraction a la fois
                    prend(ed)
                    print("[etape] Export du jeu : %s" % nom, flush=True)
                    if not os.path.exists(os.path.join(DEC, pk)):
                        env = dict(os.environ, RL_OUT=DEC)
                        res = run([PY, "-I", BASE + r"\scripts\unpack_rl.py", pk], env=env)
                        if "aucune cle" in res.stdout: st["etat"] = "cle AES manquante"
                        elif not os.path.exists(os.path.join(DEC, pk)): st["etat"] = "decryptage echoue: " + res.stdout[-200:]
                    if not st["etat"].startswith(("cle", "decryptage")):
                        if not os.path.isdir(os.path.join(ed, "SkeletalMesh3")):
                            run([BASE + r"\umodel\umodel_64.exe", "-game=rocketleague", "-path=" + DEC, "-out=" + EXP, "-export", pk])
                        if not os.path.isdir(os.path.join(ed, "SkeletalMesh3")): st["etat"] = "export sans mesh"
                        elif code.lower() in COMMUN and not os.path.exists(MARQUEUR_COMMUN):      # materiaux partages du paquet Startup.upk, prepares une fois
                            run([PY, "-I", BASE + r"\scripts\preparer_commun.py"], env=dict(os.environ, RL_TOOLS=BASE, RL_COOKED=RL), timeout=1800)
                        if st["etat"] == "?" and "--sans-decals" not in sys.argv and not os.path.exists(os.path.join(dossier, "decals", "decals.json")):
                            # décalcomanies préparées AVANT la construction : la voiture sort directement avec son menu de décals (bêta 2026-11-17)
                            print("[etape] Liste des décalcomanies : %s" % nom, flush=True)          # seulement la liste et les vignettes ; le décal choisi est fait à l'envoi
                            run([PY, "-I", BASE + r"\scripts\lote_decals.py", sortie, "--avant-construction", code],
                                env=dict(os.environ, RL_TOOLS=BASE, RL_COOKED=RL, RL_MINIATURES=MINIA), timeout=1800)
                if st["etat"] == "?":                                     # construction Blender : en parallele
                    with VERROU_EXPORT: autres_ = exporter_racines(code); communs_shaders(code)   # textures prises dans un autre paquet (mode léger)
                    print("[etape] Construction : %s" % nom, flush=True)
                    mini = os.path.join(MINIA, "%s (%s).png" % (nom, code))
                    res = run([BLENDER, "-b", "--factory-startup", "--python", BASE + r"\scripts\construire_voiture.py", "--", ed, code, nom, dossier] + ([mini] if os.path.exists(mini) else []))
                    m = re.search(r"RAPPORT_JSON (.*)", res.stdout)
                    if m and os.path.exists(blend):
                        rp = json.loads(m.group(1)); st["etat"] = "ok"; st["materiaux"] = [x["type"] for x in rp["materiaux"]]
                        menage_export(ed, pk)
                        st["roues"] = len(rp.get("roues") or []); st["manquantes"] = len(rp["manquantes"])
                        sj = rp.get("shaders_jeu") or {}
                        if sj.get("gardes") or sj.get("erreur"): st["ancienne_methode"] = sj.get("gardes") or sj.get("erreur")      # matériaux restés à l'ancienne méthode, et pourquoi (2026-12-22)
                    else: st["etat"] = "blender echoue"; st["err"] = (res.stdout + res.stderr)[-300:]
                    menage_racines(autres_)
        if apercu and st["etat"] in ("ok", "deja fait") and os.path.exists(blend) and (force or not os.path.exists(os.path.join(dossier, "apercu.png"))):
            run([BLENDER, "-b", "--factory-startup", blend, "--python", BASE + r"\scripts\apercu_voiture.py", "--", os.path.join(dossier, "apercu.png")])
    except Exception as e:
        st["etat"] = "exception: %s" % e
    st["sec"] = round(time.time() - t0, 1)
    with VERROU_SORTIE:
        rap.write(json.dumps(st, ensure_ascii=False) + "\n"); rap.flush()
        print(label, "->", st["etat"], "(%ss)" % st["sec"], flush=True)

if WORKERS == 1:
    for r in rows: traiter(r)
else:
    with cf.ThreadPoolExecutor(WORKERS) as ex: list(ex.map(traiter, rows))
