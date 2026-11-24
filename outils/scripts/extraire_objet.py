"""python -I extraire_objet.py <categorie> <dossier_sortie_categorie> <code> [<code>...]
Extrait un ou plusieurs elements du jeu a la demande : decrypte <code>.upk -> UModel -> .blend (« Nom (code)/Nom (code).blend »).
categories : roues toppers antennes boosts trainees explosions finitions bannieres bordures | maps : <groupe> <Ambiance> <paquet_P> (voir plus bas)"""
import os, sys, re, subprocess, json
os.environ.setdefault("BLENDER_USER_EXTENSIONS", os.path.join(os.environ.get("LOCALAPPDATA", ""), "RL Porting", "blender_ext_vide")); os.makedirs(os.environ["BLENDER_USER_EXTENSIONS"], exist_ok=True)   # Blender « usine » : extensions à part (sinon il vide celles de l'utilisateur)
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
            if os.path.exists(t) and not os.path.samefile(t, os.path.join(COOKED, f)):  # recréé si le jeu a été mis à jour (sinon lien vers l'ancienne version)
                try: os.remove(t)
                except OSError: pass
            if not os.path.exists(t):
                _lier_tfc(os.path.join(COOKED, f), t)

def trouver(code):
    for f in os.listdir(COOKED):
        if f.lower() == code.lower() + ".upk": return f[:-4]
    return None

def main():
    cat, sortie, codes = sys.argv[1], sys.argv[2], sys.argv[3:]
    script, expd, slot, etiq = CATS[cat]
    dec = os.path.join(BASE, "decrypte_" + expd.replace("export_", "")); exp = os.path.join(BASE, expd); os.makedirs(dec, exist_ok=True); os.makedirs(exp, exist_ok=True)
    lier_tfc(dec); env = dict(os.environ, RL_OUT=dec, RL_COOKED=COOKED, RL_TOOLS=BASE, RL_SLOT=slot, RL_ETIQUETTE=etiq)
    ok = 0
    for i, code in enumerate(codes, 1):
        pkg = trouver(code)
        if not pkg: print("%s -> introuvable dans le jeu (erreur)" % code, flush=True); continue
        print("[%d/%d] %s" % (i, len(codes), pkg), flush=True)
        print("[etape] Export du jeu : %s" % pkg, flush=True)
        if not os.path.isfile(os.path.join(dec, pkg + ".upk")):
            subprocess.run([sys.executable, "-I", SC + r"\unpack_rl.py", pkg + ".upk"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not os.path.isfile(os.path.join(dec, pkg + ".upk")): print("%s -> illisible (cle manquante) (erreur)" % pkg, flush=True); continue
        subprocess.run([BASE + r"\umodel\umodel_64.exe", "-game=rocketleague", "-path=" + dec, "-out=" + exp, "-export", pkg], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print("[etape] Construction : %s" % pkg, flush=True)
        r = subprocess.run([BLENDER, "-b", "--factory-startup", "--python", SC + "\\" + script, "--", exp, sortie, pkg], env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        import shutil as _shutil                                           # mode léger (2026-11-24) : l'export brut et le paquet déchiffré ne servent qu'à la construction
        for d_ in os.listdir(exp):
            if d_.lower() == pkg.lower(): _shutil.rmtree(os.path.join(exp, d_), ignore_errors=True)
        try: os.remove(os.path.join(dec, pkg + ".upk"))
        except OSError: pass
        res = [l for l in r.stdout.splitlines() if l.startswith("ROUE")]
        print("%s -> %s (construit)" % (pkg, res[-1][:120] if res else "aucun resultat"), flush=True); ok += 1
    print("TERMINE %d / %d" % (ok, len(codes)), flush=True)
    sys.exit(0 if ok else 1)

main()
