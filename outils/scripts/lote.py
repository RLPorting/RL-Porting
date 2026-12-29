"""Pilote des voitures : ouvre le paquet du jeu -> l'exporte (UModel) -> construit le .blend (Blender).
    python -I lote.py <dossier_sortie> [--force] [--workers=N] [code1 code2 ...]      (sans codes : toutes les voitures de l'index)
Saute ce qui existe deja (sauf --force). Une ligne « Nom (code) -> etat (duree) » par voiture ; rapport : lote_rapport.jsonl dans le dossier d'outils.
L'ouverture des paquets et UModel restent UN A LA FOIS (fichiers partages) ; seules les constructions Blender tournent a plusieurs (--workers=N ou RL_WORKERS, defaut 1).
Rien ne reste sur le disque apres la construction, reussie ou non : ni paquet ouvert, ni export."""
import contextlib, csv, glob, json, os, re, subprocess, sys, threading, time, concurrent.futures as cf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chaine
try: import blender_tache          # Blender de travail gardés ouverts par l'appli (2026-12-05) ; absent : un Blender neuf par voiture
except ImportError: blender_tache = None
os.environ.setdefault("BLENDER_USER_EXTENSIONS", os.path.join(os.environ.get("LOCALAPPDATA", ""), "RL Porting", "blender_ext_vide")); os.makedirs(os.environ["BLENDER_USER_EXTENSIONS"], exist_ok=True)   # Blender « usine » : extensions à part (sinon il vide celles de l'utilisateur)
BASE = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RL = os.environ.get("RL_COOKED", r"C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole")
PY = sys.executable
BLENDER = os.environ.get("RL_BLENDER", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
MINIA = os.environ.get("RL_MINIATURES", os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "Miniatures"))
DEC, EXP = BASE + r"\decrypte_voitures", BASE + r"\export_voitures"
BELOW = 0x00004000
COMMUN = {"octane", "tritip", "genericmystery"}      # voitures qui utilisent des materiaux du paquet Startup.upk
MARQUEUR_COMMUN = BASE + r"\export_commun\Startup\MaterialInstanceConstant\MIC_Body_Octane.props.txt"

args = sys.argv[1:]; sortie = args.pop(0); force = "--force" in args
codes = [a for a in args if not a.startswith("--")]
WORKERS = max(1, int(next((a.split("=", 1)[1] for a in args if a.startswith("--workers=")), os.environ.get("RL_WORKERS", "1")) or 1))
os.makedirs(EXP, exist_ok=True); os.makedirs(sortie, exist_ok=True)

def run(cmd, env=None, timeout=900):
    if blender_tache is not None and cmd and cmd[0] == BLENDER: return blender_tache.run(cmd, env=env, timeout=timeout, creationflags=BELOW)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, creationflags=BELOW, encoding="utf-8", errors="replace")

dispo = {f.lower(): f for f in os.listdir(RL)}
with open(MINIA + r"\Index des voitures.csv", encoding="utf-8-sig") as _f: rows = list(csv.DictReader(_f))
if codes: rows = [r for r in rows if r["Code"] in codes]
for c in set(codes) - {r["Code"] for r in rows}: print("(%s) -> absente de la liste : mets le catalogue a jour (0s)" % c, flush=True)
chaine.lier_tfc(DEC)

# roue par défaut (OEM+) : construire_voiture.py pose ses 4 roues à partir de cet export ; sans lui, voiture SANS roues et donc sans rig
# (bêta 2026-11-17 : absent chez un nouvel utilisateur). Extrait une fois, avant tout le reste, et gardé.
ROUE_DEFAUT = os.path.join(EXP, "wheel_oemplus_SF")
if not os.path.isdir(os.path.join(ROUE_DEFAUT, "StaticMesh3")):
    if "wheel_oemplus_sf.upk" in dispo:
        print("roue par defaut (OEM+) : extraction", flush=True); rate = chaine.ouvrir(DEC, ["wheel_oemplus_SF.upk"])
        if rate: print("   %s" % list(rate.values())[0], flush=True)
        else: chaine.exporter_lots(DEC, EXP, ["wheel_oemplus_SF.upk"])
        chaine.effacer(os.path.join(DEC, "wheel_oemplus_SF.upk"))
    print("roue par defaut :", "ok" if os.path.isdir(os.path.join(ROUE_DEFAUT, "StaticMesh3")) else "ECHEC (voitures sans roues)", flush=True)

# roue OEM+ de la bibliothèque (roue de base de toutes les voitures, gardée en mode léger) : construite une fois si absente
ROUES_BIB = os.path.join(os.path.dirname(os.path.abspath(sortie)), "Roues")
if not glob.glob(os.path.join(glob.escape(ROUES_BIB), "*(wheel_oemplus_SF)", "*.blend")):
    print("[etape] Roue de base (OEM+)", flush=True)
    try: run([PY, "-I", BASE + r"\scripts\extraire_objet.py", "roues", ROUES_BIB, "wheel_oemplus_SF"], env=dict(os.environ, RL_TOOLS=BASE, RL_COOKED=RL), timeout=1800)
    except (subprocess.TimeoutExpired, OSError) as e: print("roue de base : %s" % e, flush=True)          # la voiture se construit quand même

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

def exporter_racines(code, faits):
    """mode léger : ces paquets ont été supprimés après usage -> ré-exportés pour la construction, et ajoutés à « faits » (effacés après par menage)"""
    for r in racines_recette(code):
        sorte, pq = r.split("/", 1)
        if not sorte.startswith("export_"): continue
        ex = os.path.join(BASE, sorte); de = os.path.join(BASE, "decrypte_" + sorte[len("export_"):])
        f = dispo.get(pq.lower() + ".upk"); d = os.path.join(ex, pq)
        if not f: continue
        if os.path.isdir(d):
            if USAGES.get(d.lower(), 0) > 0: prend(d); faits.append((d, os.path.join(de, f))); continue            # l'export d'une voiture du même lot : on le partage
            chaine.effacer(d)                                                                                      # reste d'une fabrication interrompue
        chaine.lier_tfc(de)                                                    # pleine résolution (2026-12-23 : la livrée de Lightning McQueen sortait floue)
        if chaine.ouvrir(de, [f]): continue
        prend(d); faits.append((d, os.path.join(de, f)))
        for _ in (1, 2):
            if chaine.umodel(de, ex, f, *chaine.IMAGES): break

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

def menage(faits):
    """mode léger (2026-11-24) : les exports bruts du jeu et les paquets ouverts ne servent qu'à la construction"""
    for ex, paquet in faits:
        if rend(ex): chaine.effacer(ex); chaine.effacer(paquet)

def erreur_de(res):
    """la ligne qui dit pourquoi Blender n'a pas fini"""
    L = [l.strip() for l in (res.stdout + "\n" + res.stderr).splitlines()]
    return next((l for l in reversed(L) if re.match(r"[\w.]*(Error|Exception)\b", l)), next((l for l in reversed(L) if l and l != "Blender quit"), "arret sans message"))[:200]

rap = open(BASE + r"\lote_rapport.jsonl", "a", encoding="utf-8"); REUSSIES = []
VERROU_EXPORT = threading.Lock(); VERROU_SORTIE = threading.Lock()

def fabriquer(code, nom, dossier, blend, pk, st, faits):
    """-> état ; « faits » reçoit ce qu'il faudra effacer après"""
    ed = os.path.join(EXP, os.path.splitext(pk)[0])
    with VERROU_EXPORT:                                       # une seule extraction a la fois
        if not USAGES.get(ed.lower()): chaine.effacer(ed); chaine.effacer(os.path.join(DEC, pk))          # restes d'une fabrication interrompue, peut-être à moitié écrits (2026-12-29)
        chaine.effacer(os.path.join(dossier, "textures"))
        prend(ed); faits.append((ed, os.path.join(DEC, pk)))
        print("[etape] Export du jeu : %s" % nom, flush=True)
        rate = chaine.ouvrir(DEC, [pk]).get(pk)
        if rate: return rate
        for _ in (1, 2):                                      # UModel s'arrête parfois en route ; « -nooverwrite » : une voiture du même lot lit peut-être déjà les images de celle-ci
            if chaine.umodel(DEC, EXP, pk, "-nooverwrite"): break
        if not os.path.isdir(os.path.join(ed, "SkeletalMesh3")): return "export sans mesh"
        if code.lower() in COMMUN and not os.path.exists(MARQUEUR_COMMUN):      # materiaux partages du paquet Startup.upk, prepares une fois
            run([PY, "-I", BASE + r"\scripts\preparer_commun.py"], env=dict(os.environ, RL_TOOLS=BASE, RL_COOKED=RL), timeout=1800)
        if not os.path.exists(os.path.join(dossier, "decals", "decals.json")):      # avant la construction : la voiture sort directement avec son menu de décals (bêta 2026-11-17)
            print("[etape] Liste des décalcomanies : %s" % nom, flush=True)          # seulement la liste et les vignettes ; le décal choisi est fait à l'envoi
            try: run([PY, "-I", BASE + r"\scripts\lote_decals.py", sortie, code], env=dict(os.environ, RL_TOOLS=BASE, RL_COOKED=RL, RL_MINIATURES=MINIA), timeout=1800)
            except subprocess.TimeoutExpired: print("   liste des décalcomanies : trop long, elle sera refaite", flush=True)          # la voiture se construit quand même
        exporter_racines(code, faits); communs_shaders(code)   # textures prises dans un autre paquet (mode léger)
    print("[etape] Construction : %s" % nom, flush=True)      # Blender : plusieurs voitures en parallele
    mini = os.path.join(MINIA, "%s (%s).png" % (nom, code))
    res = run([BLENDER, "-b", "--factory-startup", "--python", BASE + r"\scripts\construire_voiture.py", "--", ed, code, nom, dossier] + ([mini] if os.path.exists(mini) else []))
    m = re.search(r"RAPPORT_JSON (.*)", res.stdout)
    if not m or not os.path.exists(blend):
        st["err"] = (res.stdout + res.stderr)[-300:]; chaine.effacer(blend)          # à moitié faite : ne doit pas passer pour une voiture prête
        return "blender echoue : " + erreur_de(res)
    rp = json.loads(m.group(1)); st["materiaux"] = [x["type"] for x in rp["materiaux"]]; st["roues"] = len(rp.get("roues") or []); st["manquantes"] = len(rp["manquantes"])
    sj = rp.get("shaders_jeu") or {}
    if sj.get("gardes") or sj.get("erreur"): st["ancienne_methode"] = sj.get("gardes") or sj.get("erreur")      # matériaux restés à l'ancienne méthode, et pourquoi (2026-12-22)
    return "ok"

def traiter(r):
    code, nom = r["Code"], (r["Nom"] or "(sans nom) " + r["Code"])
    label = re.sub(r'[<>:"/\\|?*]', "", "%s (%s)" % (nom, code)).replace("[", "(").replace("]", ")")
    dossier = os.path.join(sortie, label); blend = os.path.join(dossier, label + ".blend"); pk = dispo.get("body_%s_sf.upk" % code.lower())
    st = {"code": code, "nom": nom, "etat": "?", "t": time.strftime("%H:%M:%S")}; t0 = time.time(); faits = []
    try:
        if os.path.exists(blend) and not force: st["etat"] = "deja fait"
        elif not pk: st["etat"] = "pas de package"
        else:                                                 # une recette qui emprunte un skin : pas en même temps que la fabrication de ce décal (tenue de Lightning McQueen, 2026-12-29)
            with chaine.Seul("decals") if any(x.startswith("export_decals/") for x in racines_recette(code)) else contextlib.nullcontext():
                try: st["etat"] = fabriquer(code, nom, dossier, blend, pk, st, faits)
                finally: menage(faits)
    except subprocess.TimeoutExpired: st["etat"] = "trop long"
    except Exception as e: st["etat"] = "exception: %s" % " ".join(str(e).split())
    st["sec"] = round(time.time() - t0, 1)
    with VERROU_SORTIE:
        if st["etat"] in ("ok", "deja fait"): REUSSIES.append(code)
        rap.write(json.dumps(st, ensure_ascii=False) + "\n"); rap.flush()
        print(label, "->", st["etat"], "(%ss)" % st["sec"], flush=True)

if WORKERS == 1:
    for r in rows: traiter(r)
else:
    with cf.ThreadPoolExecutor(WORKERS) as ex: list(ex.map(traiter, rows))
rap.close()
if codes and not REUSSIES: sys.exit(1)          # aucune des voitures demandées n'est prête
