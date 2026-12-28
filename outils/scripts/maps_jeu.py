"""python -I maps_jeu.py <dossier Maps> <code de la map> [...] : fabrique une map à partir du jeu installé sur ce PC, comme les voitures.
shaders_maps.zip donne les calculs, les réglages et la liste des objets à prendre (aucun fichier du jeu dedans).
Étapes : paquets du jeu ouverts -> images et modèles utiles seulement (UModel) -> montage dans Blender -> un seul .blend, textures comprises. Le dossier de travail est effacé à la fin."""
import base64, os, sys, json, shutil, subprocess, threading, time, zipfile
ICI = os.path.dirname(os.path.abspath(__file__)); BASE = os.environ.get("RL_TOOLS") or os.path.dirname(ICI)
JEU = os.environ.get("RL_COOKED", r"C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole"); BLENDER = os.environ.get("RL_BLENDER", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
ZIP = os.path.join(ICI, "shaders_maps.zip"); COMMUNS = ("Startup", "TAGame", "Engine"); BAS = 0x40 if os.environ.get("RL_CALME") else 0x4000
sys.path[:0] = [ICI, os.path.join(BASE, "pylibs")]


try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")                    # accents de la progression
except Exception: pass


class Souci(Exception): pass


def etape(t): print("[etape] " + t, flush=True)


def lier(a, b):
    """fichiers de textures du jeu : lien (aucune place prise), sinon copie si le jeu est sur un autre disque"""
    if os.path.exists(b):
        if os.path.samefile(a, b) or (os.path.getsize(a) == os.path.getsize(b) and os.path.getmtime(b) >= os.path.getmtime(a) - 2): return      # le même, ou une copie plus récente que le jeu (faite aussi par les voitures)
        os.remove(b)                                                              # le jeu a été mis à jour depuis
    for f in (os.link, os.symlink):
        try: f(a, b); return
        except OSError: pass
    if shutil.disk_usage(os.path.dirname(b)).free < os.path.getsize(a) + (2 << 30): raise Souci("pas assez de place sur le disque pour les textures du jeu")
    print("copie de %s (%d Mo), une seule fois : le jeu est sur un autre disque" % (os.path.basename(a), os.path.getsize(a) >> 20), flush=True); shutil.copy2(a, b + ".part"); os.replace(b + ".part", b)


def ouvrir(dec, noms):
    """paquets du jeu -> copies lisibles ; ceux déjà ouverts et à jour sont gardés"""
    os.makedirs(dec, exist_ok=True); la = {f.lower(): f for f in os.listdir(JEU)}; faire = []
    for n in noms:
        f = la.get(n.lower() + ".upk")
        if not f: raise Souci("%s.upk est introuvable dans le jeu : lance une mise à jour de Rocket League" % n)
        a, b = os.path.join(JEU, f), os.path.join(dec, n + ".upk")
        if not os.path.isfile(b) or os.path.getmtime(b) < os.path.getmtime(a): faire.append((f, b))
    for f, b in faire:
        r = subprocess.run([sys.executable, "-I", os.path.join(BASE, "scripts", "unpack_rl.py"), f], env=dict(os.environ, RL_OUT=dec, RL_COOKED=JEU, RL_TOOLS=BASE), capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=BAS)
        if not os.path.isfile(b): raise Souci("%s n'a pas pu être ouvert (%s)" % (f, (r.stdout + r.stderr).strip().split("\n")[-1][:160]))
    for f in la.values():
        if f.lower().startswith("textures") and f.lower().endswith(".tfc"): lier(os.path.join(JEU, f), os.path.join(dec, f))


def separer(dec, paquets):
    """modèles différents portant exactement le même nom dans un paquet (pelouse de Champions Field Nike FC, toits de The Block) : UModel n'en sort qu'un.
    On donne un numéro à chacun, dans la copie ouverte seulement ; toujours le même numéro pour le même paquet, donc sans effet la deuxième fois"""
    import struct
    for n in paquets:
        f = os.path.join(dec, n + ".upk"); b = bytearray(open(f, "rb").read()); u = lambda o: struct.unpack_from("<i", b, o)[0]; o = 16 + u(12) + 4; nc, no, ec, eo, ic, io = [u(o + 4 * i) for i in range(6)]; noms = []; p = no
        for _ in range(nc):
            k = u(p); p += 4; s = bytes(b[p:p + k]).split(b"\0")[0].decode("latin1") if k >= 0 else bytes(b[p:p - 2 * k]).decode("utf-16le").rstrip("\0"); p += (k if k >= 0 else -2 * k) + 8; noms.append(s)
        imp = [struct.unpack_from("<iiiiiii", b, io + 28 * k) for k in range(ic)]; G = {}; p = eo; k = 900; change = False
        for i in range(ec):
            ci, si, ou, nm, nn, ar = struct.unpack_from("<iiiiii", b, p); t = u(p + 32); d = struct.unpack_from("<q", b, p + 36)[0]
            if ci < 0 and noms[imp[-ci - 1][5]] == "StaticMesh": G.setdefault((nm, nn), []).append((p, d, t))
            p += 48 + 4 + 4 * u(p + 48) + 16 + 4
        for L in G.values():
            if len({bytes(b[d + 8:d + t]) for _, d, t in L}) < 2: continue            # copies identiques : sans importance
            for q, _, _ in L[1:]: k += 1; struct.pack_into("<i", b, q + 16, k + 1); change = True
        if change:
            with open(f + ".neuf", "wb") as h: h.write(b)
            os.replace(f + ".neuf", f)


def umodel(dec, exp, paquet, noms, *options):
    """ces objets-là d'un paquet, par lots (une ligne de commande Windows est limitée) -> True si UModel est allé au bout"""
    bien = True
    for i in range(0, max(1, len(noms)), 300):                                        # liste vide = tout le paquet
        try: bien &= subprocess.run([os.path.join(BASE, "umodel", "umodel_64.exe"), "-game=rocketleague", "-path=" + dec, "-out=" + exp, "-export", "-noanim", *options, *["-obj=" + n for n in noms[i:i + 300]], paquet + ".upk"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BAS, timeout=900).returncode == 0
        except subprocess.TimeoutExpired: bien = False
    return bien


def extraire(dec, exp, src):
    """images (.tga) et modèles (.pskx) de la liste, puis la lumière cuite de chaque morceau -> objets que le jeu n'a plus"""
    P = {}; A = src.get("animaux") or []; figes = {a["nom"] for a in A}
    for k, g, x in (("textures", "Texture2D", ".tga"), ("maillages", "StaticMesh3", ".pskx")):
        for n, (p, o) in src[k].items():
            if n not in figes: P.setdefault(p, {}).setdefault(o, []).append((n, g, x))
    chemin = lambda p, g, o, x: os.path.join(exp, p, g, o + x); faits = threading.Semaphore(3)
    def un(p):
        with faits:
            absents = lambda: [o for o, L in P.get(p, {}).items() for _, g, x in L if not os.path.isfile(chemin(p, g, o, x))]
            for _ in (1, 2) if p in P else ():                                    # UModel s'arrête parfois en route : la même demande d'abord, car deux images d'un paquet peuvent porter le même nom, et c'est la demande qui décide laquelle sort
                if umodel(dec, exp, p, [] if p in src.get("complets", ()) else sorted(P[p])) and not absents(): break
            for o in absents(): umodel(dec, exp, p, [o])                          # il s'arrête toujours sur un nom : un par un
            if any(a["paquet"] == p for a in A):                                      # animaux : modèle à squelette et sa nage
                m = sorted({a["modele"] for a in A}); umodel(dec, exp, p, m); subprocess.run([os.path.join(BASE, "umodel", "umodel_64.exe"), "-game=rocketleague", "-path=" + dec, "-out=" + exp, "-export", *["-obj=%s_Anims" % n for n in m], p + ".upk"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BAS, timeout=300)
            if p in src["lumieres"]:
                umodel(dec, exp, p, src["lumieres"][p], "-notgacomp") or umodel(dec, exp, p, src["lumieres"][p], "-notgacomp")
                for n in src["lumieres"][p]:
                    if not os.path.isfile(chemin(p, "LightMapTexture2D", n, ".tga")): umodel(dec, exp, p, [n], "-notgacomp")
    T = [threading.Thread(target=un, args=(p,)) for p in sorted(set(P) | set(src["lumieres"]))]; [t.start() for t in T]; [t.join() for t in T]; manque = []
    for p, D in P.items():                                                        # deux objets différents du même nom dans deux morceaux : le second porte « ~morceau »
        for o, L in D.items():
            for n, g, x in L:
                a = chemin(p, g, o, x)
                if not os.path.isfile(a): manque.append(o)
                elif n != o and not os.path.isfile(chemin(p, g, n, x)): shutil.copyfile(a, chemin(p, g, n, x))
    return sorted(set(manque))


def images_png(exp, src, sortie):
    """TGA du jeu -> PNG sans perte, ce qui sera rangé dans le .blend"""
    from concurrent.futures import ThreadPoolExecutor
    from PIL import Image
    os.makedirs(sortie, exist_ok=True)
    def une(a):
        n, (p, _) = a; f = os.path.join(exp, p, "Texture2D", n + ".tga")
        if os.path.isfile(f): Image.open(f).save(os.path.join(sortie, n + ".png"), compress_level=6)
    with ThreadPoolExecutor(2 if BAS == 0x40 else max(2, min(8, (os.cpu_count() or 4) - 2))) as X: list(X.map(une, sorted(src["textures"].items())))
    open(os.path.join(sortie, "fini"), "w").close()


def preparer(code, W, dec):
    """tout ce qui se fait sans Blender, dans le dossier de travail W"""
    with zipfile.ZipFile(ZIP) as z:
        if "maps/%s.json" % code not in z.namelist(): raise Souci("cette map n'est pas dans l'appli")
        F = json.loads(z.read("maps/%s.json" % code).decode("utf-8")); os.makedirs(W, exist_ok=True)
        for n, h in F["moteur"].items():
            with open(os.path.join(W, n), "wb") as g: g.write(z.read("moteur/" + h))
        for n, t in F["fichiers"].items():
            with open(os.path.join(W, n), "w", encoding="utf-8", newline="\n") as g: g.write(t)
        for n, t in F.get("binaires", {}).items():
            with open(os.path.join(W, n), "wb") as g: g.write(base64.b64decode(t))
        with open(os.path.join(W, "reflets.bin"), "wb") as g: g.write(z.read("reflets/%s.bin" % code))
    src = F["sources"]; json.dump(src, open(os.path.join(W, "sources.json"), "w", encoding="utf-8")); etape("%s : ouverture des fichiers du jeu" % F["nom"]); ouvrir(dec, [*src["morceaux"], *[p for p in COMMUNS if p not in src["morceaux"]]]); separer(dec, src.get("jumeaux") or ())
    etape("%s : images et modèles du jeu" % F["nom"]); exp = os.path.join(W, "exp"); manque = extraire(dec, exp, src); return F, src, manque


def images_officielles(dossier):
    """image officielle de chaque map connue, lue dans le jeu -> <dossier>\\<code>.jpg ; celles qui y sont déjà sont gardées"""
    import struct
    from PIL import Image
    with zipfile.ZipFile(ZIP) as z: L = [a["code"] for g in json.loads(z.read("index.json").decode("utf-8")) for a in g["ambiances"]]
    os.makedirs(dossier, exist_ok=True); la = {f.lower(): f for f in os.listdir(JEU)}; L = [(c, la[c.lower() + "_mapimage_sf.upk"]) for c in L if not os.path.isfile(os.path.join(dossier, c + ".jpg")) and c.lower() + "_mapimage_sf.upk" in la]; T = os.path.join(BASE, "decrypte_maps", "images"); n = 0
    if not L: return 0
    try:
        subprocess.run([sys.executable, "-I", os.path.join(BASE, "scripts", "unpack_rl.py"), *[f for _, f in L]], env=dict(os.environ, RL_OUT=T, RL_COOKED=JEU, RL_TOOLS=BASE), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BAS)
        for c, f in L:
            try:
                b = open(os.path.join(T, f), "rb").read()
                bc = 3 if b"PF_DXT5" in b else 0 if b"PF_A8R8G8B8" in b else 1                                    # trois formats d'image dans le jeu
                for w, h in ((2048, 1024), (1024, 512), (1024, 1024), (512, 512), (512, 256)):
                    k = w * h * 4 if bc == 0 else w * h if bc == 3 else w * h // 2; o = b.find(struct.pack("<2i", k, k))
                    if o >= 0 and o + 8 + k <= len(b): Image.frombytes("RGBA", (w, h), b[o + 8:o + 8 + k], *(("bcn", bc) if bc else ("raw", "BGRA"))).convert("RGB").resize((1024, 512), Image.LANCZOS).save(os.path.join(dossier, c + ".jpg"), quality=90); n += 1; break
            except Exception as e: print("image de %s : %s" % (c, e), flush=True)
    finally: shutil.rmtree(T, ignore_errors=True)
    print("images officielles des maps : %d" % n, flush=True); return n


def pret():
    """ce qu'il faut avant de commencer, dit clairement"""
    for f, t in ((os.path.join(BASE, "umodel", "umodel_64.exe"), "UModel n'est pas installé : voir Réglages"), (BLENDER, "Blender est introuvable : voir Réglages"), (os.path.join(JEU, "Startup.upk"), "Rocket League est introuvable : voir Réglages")):
        if not os.path.isfile(f): raise Souci(t)
    lieu = os.path.realpath(os.path.join(BASE, "decrypte_maps"))                     # peut être posé sur le disque du jeu (voir app.py)
    if shutil.disk_usage(lieu if os.path.isdir(lieu) else BASE).free < 4 << 30: raise Souci("il faut 4 Go libres sur le disque %s le temps de la fabrication" % os.path.splitdrive(lieu)[0])


def menage(dec, travail):
    """rien ne reste sur le disque, même après une tâche arrêtée en cours de route ; Startup est gardé : les voitures s'en servent aussi. À appeler sous le verrou."""
    shutil.rmtree(travail, ignore_errors=True)
    for f in os.listdir(dec):
        if f.lower().endswith(".upk") and f.lower() != "startup.upk":
            try: os.remove(os.path.join(dec, f))
            except OSError: pass


def fabriquer(maps, code):
    t0 = time.time(); dec = os.path.join(BASE, "decrypte_commun"); boite = os.path.join(BASE, "decrypte_maps"); travail = os.path.join(boite, "travail"); W = os.path.join(travail, code); so = os.path.join(boite, code + ".blend")
    from preparer_commun import Seul
    try:
        pret()
        with Seul():                                                              # les voitures ouvrent les mêmes paquets : chacun son tour
            menage(dec, travail)
            try:
                F, src, manque = preparer(code, W, dec)
                if manque: print("objets que le jeu n'a plus : %d %s" % (len(manque), manque[:6]), flush=True)
                etape("%s : montage dans Blender" % F["nom"]); png = os.path.join(W, "tex_png"); L = []
                for essai in (1, 2):                                              # un Blender qui s'arrête ou une image abîmée : la fabrication recommence une fois
                    shutil.rmtree(png, ignore_errors=True); os.path.isfile(so) and os.remove(so); fil = threading.Thread(target=images_png, args=(os.path.join(W, "exp"), src, png)); fil.start()
                    r = subprocess.run([BLENDER, "-b", "--factory-startup", "--python", os.path.join(ICI, "maps_montage.py"), "--", W, dec, so], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800, creationflags=BAS); fil.join(); L = (r.stdout + "\n" + r.stderr).split("\n")
                    if os.path.isfile(so) and "MONTAGE FINI" in r.stdout: L = []; break
                    L = [l[8:] for l in L if l.startswith("[souci] ")] or [l for l in L if "Error" in l or "OK MANQUE" in l] or ["Blender s'est arrêté pendant le montage"]; print("montage interrompu : %s" % L[-1][:200], flush=True)
                    if "Blender 5" in L[-1]: break
            finally:
                if not os.environ.get("RL_GARDE"): menage(dec, travail)
        if L: raise Souci(L[-1][:200])
        fin = os.path.join(maps, *F["blend"].split("/")); os.makedirs(os.path.dirname(fin), exist_ok=True)
        try: os.replace(so, fin)
        except OSError: shutil.copyfile(so, fin)                                  # dossier Maps sur un autre disque
        print("%s -> ok (%d s, %d Mo)" % (code, time.time() - t0, os.path.getsize(fin) >> 20), flush=True); return True
    except Exception as e: print("%s -> echec (%s)" % (code, e if isinstance(e, Souci) else repr(e)), flush=True); return False
    finally:
        if os.path.isfile(so): os.remove(so)


def ranger():
    """après une tâche arrêtée ou ratée : plus rien des maps dans les dossiers de travail"""
    from preparer_commun import Seul
    boite = os.path.join(BASE, "decrypte_maps")
    with Seul(): menage(os.path.join(BASE, "decrypte_commun"), os.path.join(boite, "travail"))
    for f in os.listdir(boite) if os.path.isdir(boite) else ():
        if f.lower().endswith((".blend", ".blend@")): os.remove(os.path.join(boite, f))


if __name__ == "__main__" and sys.argv[1] == "--menage": ranger()
elif __name__ == "__main__" and sys.argv[1] == "--images": images_officielles(sys.argv[2])
elif __name__ == "__main__": sys.exit(0 if all([fabriquer(sys.argv[1], c) for c in sys.argv[2:]]) else 1)
