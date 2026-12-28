"""python -I extraire_objet.py <categorie> <dossier_sortie_categorie> <code> [<code>...]
Extrait un ou plusieurs elements du jeu a la demande : decrypte <code>.upk -> UModel -> .blend (« Nom (code)/Nom (code).blend »).
categories : roues toppers antennes boosts trainees explosions finitions bannieres bordures | maps : <groupe> <Ambiance> <paquet_P> (voir plus bas)"""
import os, sys, re, subprocess, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try: import blender_tache
except ImportError: blender_tache = None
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
COOKED = os.environ.get("RL_COOKED", r"C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole")
BLENDER = os.environ.get("RL_BLENDER", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
SC = BASE + r"\scripts"
CATS = {"roues": ("construire_roues.py", "export_roues", "Wheels", "Roue"), "toppers": ("construire_objets.py", "export_toppers", "Topper", "Topper"),
        "antennes": ("construire_objets.py", "export_antennes", "Antenna", "Antenne"), "boosts": ("construire_objets.py", "export_boosts", "Rocket Boost", "Boost"),
        "trainees": ("construire_objets.py", "export_trainees", "Trail", "Traînée"), "explosions": ("construire_objets.py", "export_explosions", "Goal Explosion", "Explosion"),
        "finitions": ("construire_images.py", "export_finitions", "Paint Finish", "Finition"), "bannieres": ("construire_images.py", "export_bannieres", "Player Banner", "Bannière"),
        "bordures": ("construire_images.py", "export_bordures", "Avatar Border", "Bordure")}

def lier_tfc(dec):
    for f in os.listdir(COOKED):
        if f.lower().endswith(".tfc") and f.lower().startswith("textures"):
            t = os.path.join(dec, f)
            if os.path.exists(t) and not (os.path.samefile(t, os.path.join(COOKED, f)) or (os.path.getsize(t) == os.path.getsize(os.path.join(COOKED, f)) and os.path.getmtime(t) >= os.path.getmtime(os.path.join(COOKED, f)))):  # recréé si le jeu a été mis à jour (sinon lien vers l'ancienne version)
                try: os.remove(t)
                except OSError: pass
            if not os.path.exists(t):
                _lier_tfc(os.path.join(COOKED, f), t)

def trouver(code):
    for f in os.listdir(COOKED):
        if f.lower() == code.lower() + ".upk": return f[:-4]
    return None

def communs_roue(pkg):
    """textures partagées (Startup.upk) demandées par les matériaux du jeu de cette roue (shaders_roues.py, 2026-12-23) : exportées une seule fois"""
    f = os.path.join(SC, "shaders_roues.zip")
    if not os.path.isfile(f) or os.environ.get("RL_SHADERS_JEU", "1") == "0": return
    try:
        import zipfile
        with zipfile.ZipFile(f) as z:
            if pkg.lower() + ".json" not in z.namelist(): return
            noms = sorted({t["nom"] for r in json.loads(z.read(pkg.lower() + ".json").decode("utf-8")).values() for _, t in r.get("textures", []) if t.get("ou") == "commun" and "unie" not in t})
        import preparer_commun
        if preparer_commun.manquantes(noms):
            print("[etape] Textures communes du jeu (une seule fois)", flush=True); preparer_commun.textures(noms)
    except Exception as e: print("textures communes : %s (la roue gardera l'ancienne methode)" % e, flush=True)

def main():
    cat, sortie, codes = sys.argv[1], sys.argv[2], sys.argv[3:]
    script, expd, slot, etiq = CATS[cat]
    dec = os.path.join(BASE, "decrypte_" + expd.replace("export_", "")); exp = os.path.join(BASE, expd); os.makedirs(dec, exist_ok=True); os.makedirs(exp, exist_ok=True)
    lier_tfc(dec); env = dict(os.environ, RL_OUT=dec, RL_COOKED=COOKED, RL_TOOLS=BASE, RL_SLOT=slot, RL_ETIQUETTE=etiq)
    import shutil as _shutil, threading, concurrent.futures as cf
    dispo = {f.lower()[:-4]: f[:-4] for f in os.listdir(COOKED) if f.lower().endswith(".upk")}      # une seule lecture du dossier du jeu (avant : une par élément)
    ok = [0]; verrou = threading.Lock()

    def construire(pkg):
        """Blender (le plus long : 2,5 s rien qu'à démarrer) : plusieurs à la fois, chacun sur son propre export"""
        cmd = [BLENDER, "-b", "--factory-startup", "--python", SC + "\\" + script, "--", exp, sortie, pkg]
        if blender_tache is not None: r = blender_tache.run(cmd, env=env)           # Blender de travail gardé ouvert par l'appli (2026-12-05)
        else: r = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        for d_ in os.listdir(exp):                                        # mode léger (2026-11-24) : l'export brut et le paquet déchiffré ne servent qu'à la construction
            if d_.lower() == pkg.lower(): _shutil.rmtree(os.path.join(exp, d_), ignore_errors=True)
        try: os.remove(os.path.join(dec, pkg + ".upk"))
        except OSError: pass
        res = [l for l in r.stdout.splitlines() if l.startswith("ROUE")]
        with verrou:
            print("%s -> %s (construit)" % (pkg, res[-1][:120] if res else "aucun resultat"), flush=True); ok[0] += 1

    def construire_sur(pkg):
        try: construire(pkg)
        except Exception as e_:
            with verrou: print("%s -> erreur de construction : %s (erreur)" % (pkg, e_), flush=True)

    # 2026-12-05 : déchiffrement + UModel restent un à la fois (fichiers partagés), les constructions Blender tournent à plusieurs (RL_WORKERS, défaut 3)
    n = max(1, int(os.environ.get("RL_WORKERS", "3") or 1))
    with cf.ThreadPoolExecutor(n) as ex:
        for i, code in enumerate(codes, 1):
            pkg = dispo.get(code.lower())
            if not pkg: print("%s -> introuvable dans le jeu (erreur)" % code, flush=True); continue
            print("[%d/%d] %s" % (i, len(codes), pkg), flush=True)
            print("[etape] Export du jeu : %s" % pkg, flush=True)
            if not os.path.isfile(os.path.join(dec, pkg + ".upk")):
                subprocess.run([sys.executable, "-I", SC + r"\unpack_rl.py", pkg + ".upk"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if not os.path.isfile(os.path.join(dec, pkg + ".upk")): print("%s -> illisible (cle manquante) (erreur)" % pkg, flush=True); continue
            subprocess.run([BASE + r"\umodel\umodel_64.exe", "-game=rocketleague", "-path=" + dec, "-out=" + exp, "-export", pkg], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if cat == "roues": communs_roue(pkg)
            print("[etape] Construction : %s" % pkg, flush=True)
            ex.submit(construire_sur, pkg)
    print("TERMINE %d / %d" % (ok[0], len(codes)), flush=True)
    sys.exit(0 if ok[0] else 1)

main()
