"""python -I extraire_objet.py <categorie> <dossier_sortie_categorie> <code> [<code>...]
Fabrique a la demande un ou plusieurs elements du jeu : ouvre <code>.upk -> UModel -> « Nom (code)/Nom (code).blend ». Rien d'autre ne reste sur le disque.
Categories : roues toppers antennes boosts trainees explosions finitions bannieres bordures
Une ligne par element : « code -> ok (duree) », ou la raison de l'echec suivie de « (erreur) »."""
import concurrent.futures as cf, json, os, re, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chaine
try: import blender_tache
except ImportError: blender_tache = None
os.environ.setdefault("BLENDER_USER_EXTENSIONS", os.path.join(os.environ.get("LOCALAPPDATA", ""), "RL Porting", "blender_ext_vide")); os.makedirs(os.environ["BLENDER_USER_EXTENSIONS"], exist_ok=True)   # Blender « usine » : extensions à part (sinon il vide celles de l'utilisateur)
BASE = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
COOKED = os.environ.get("RL_COOKED", r"C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole")
BLENDER = os.environ.get("RL_BLENDER", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
SC = BASE + r"\scripts"
CATS = {"roues": ("construire_roues.py", "export_roues", "Wheels", "Roue"), "toppers": ("construire_objets.py", "export_toppers", "Topper", "Topper"),
        "antennes": ("construire_objets.py", "export_antennes", "Antenna", "Antenne"), "boosts": ("construire_objets.py", "export_boosts", "Rocket Boost", "Boost"),
        "trainees": ("construire_objets.py", "export_trainees", "Trail", "Traînée"), "explosions": ("construire_objets.py", "export_explosions", "Goal Explosion", "Explosion"),
        "finitions": ("construire_images.py", "export_finitions", "Paint Finish", "Finition"), "bannieres": ("construire_images.py", "export_bannieres", "Player Banner", "Bannière"),
        "bordures": ("construire_images.py", "export_bordures", "Avatar Border", "Bordure")}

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

def dossier_de(sortie, pkg):
    """dossier « Nom (pkg) » déjà là, ou None"""
    return next((os.path.join(sortie, d) for d in (os.listdir(sortie) if os.path.isdir(sortie) else []) if d.lower().endswith("(%s)" % pkg.lower())), None)

def erreur_de(r):
    """la ligne qui dit pourquoi Blender n'a pas fini"""
    L = [l.strip() for l in (r.stdout + "\n" + r.stderr).splitlines()]
    return next((l for l in reversed(L) if re.match(r"[\w.]*(Error|Exception)\b", l)), next((l for l in reversed(L) if l and l != "Blender quit"), "arret sans message"))[:200]

def main():
    cat, sortie, codes = sys.argv[1], sys.argv[2], list(dict.fromkeys(sys.argv[3:]))
    script, expd, slot, etiq = CATS[cat]
    dec = os.path.join(BASE, "decrypte_" + expd.replace("export_", "")); exp = os.path.join(BASE, expd); os.makedirs(exp, exist_ok=True)
    chaine.lier_tfc(dec); env = dict(os.environ, RL_OUT=dec, RL_COOKED=COOKED, RL_TOOLS=BASE, RL_SLOT=slot, RL_ETIQUETTE=etiq)
    dispo = {f.lower()[:-4]: f[:-4] for f in os.listdir(COOKED) if f.lower().endswith(".upk")}
    prets, verrou = [], threading.Lock()

    def dire(pkg, etat, t0=None):
        with verrou:
            if etat == "ok": prets.append(pkg)
            print("%s -> %s (%s)" % (pkg, etat, "%.1fs" % (time.time() - t0) if etat == "ok" else "erreur"), flush=True)

    def menage(pkg):
        """mode léger (2026-11-24) : l'export brut et le paquet ouvert ne servent qu'à la construction ; plus rien ne reste après un échec non plus (2026-12-29)"""
        chaine.effacer(os.path.join(exp, pkg)); chaine.effacer(os.path.join(dec, pkg + ".upk"))

    def exporter(pkg):
        """-> raison si c'est raté"""
        menage(pkg); d = dossier_de(sortie, pkg)                              # restes d'une fabrication interrompue : images à moitié écrites, reprises ensuite pour de bonnes
        if d and not os.path.isfile(os.path.join(d, os.path.basename(d) + ".blend")): chaine.effacer(os.path.join(d, "textures"))
        rate = chaine.ouvrir(dec, [pkg + ".upk"]).get(pkg + ".upk")
        if rate: return rate
        for _ in (1, 2):                                                      # UModel s'arrête parfois en route
            if chaine.umodel(dec, exp, pkg): break
        if not os.path.isdir(os.path.join(exp, pkg)): return "export impossible"
        if cat == "roues": communs_roue(pkg)

    def construire(pkg, t0):
        """Blender (le plus long) : plusieurs à la fois, chacun sur son propre export"""
        cmd = [BLENDER, "-b", "--factory-startup", "--python", SC + "\\" + script, "--", exp, sortie, pkg]
        try:
            if blender_tache is not None: r = blender_tache.run(cmd, env=env, timeout=900, creationflags=chaine.BAS)           # Blender de travail gardé ouvert par l'appli (2026-12-05)
            else: r = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900, creationflags=chaine.BAS)
            res = next((json.loads(l[5:]) for l in reversed(r.stdout.splitlines()) if l.startswith("ROUE {")), None)
            if res is None: etat = "construction ratee : " + erreur_de(r)
            elif res.get("etat") == "ok": etat = "ok"
            else: etat = "construction ratee : " + " ".join(("%s %s" % (res.get("etat"), res.get("msg") or "")).split())[-200:]
        except subprocess.TimeoutExpired: etat = "trop long"
        except Exception as e: etat = "construction ratee : %s" % " ".join(str(e).split())[:200]
        finally: menage(pkg)
        dire(pkg, etat, t0)

    # 2026-12-05 : ouverture des paquets et UModel restent un à la fois (fichiers partagés), les constructions Blender tournent à plusieurs (RL_WORKERS, défaut 3)
    with cf.ThreadPoolExecutor(max(1, int(os.environ.get("RL_WORKERS", "3") or 1))) as ex:
        for i, code in enumerate(codes, 1):
            pkg = dispo.get(code.lower()); t0 = time.time()
            if not pkg: dire(code, "introuvable dans le jeu"); continue
            print("[%d/%d] %s" % (i, len(codes), pkg), flush=True); print("[etape] Export du jeu : %s" % pkg, flush=True)
            try: rate = exporter(pkg)
            except Exception as e: rate = "export impossible : %s" % " ".join(str(e).split())[:200]
            if rate: menage(pkg); dire(pkg, rate); continue
            print("[etape] Construction : %s" % pkg, flush=True); ex.submit(construire, pkg, t0)
    print("TERMINE %d / %d" % (len(prets), len(codes)), flush=True)
    sys.exit(0 if prets else 1)

if __name__ == "__main__": main()
