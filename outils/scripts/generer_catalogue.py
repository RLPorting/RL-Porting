"""Fabrique le catalogue de l'application (listes + miniatures) pour les categories Roues, Toppers, Antennes, Bannieres et Bordures,
a partir du jeu installe : rien n'est fourni avec l'application.
    python -I generer_catalogue.py [--sans-miniatures]
Etapes (une ligne « [n/3] ... » par etape, lue par l'interface) :
  1. telecharge la liste des objets du jeu (items.json, depot public CrunchyRL/RLUPKTools) si elle manque ;
  2. ecrit <app>\\Catalogue\\<categorie>\\index.json avec les objets dont le paquet existe dans TON jeu ;
  3. fabrique les miniatures (vignettes <objet>_T_SF.upk : decryptage + export UModel + conversion), ou les complete si elles manquent.
Variables : RL_TOOLS (outils), RL_COOKED (dossier CookedPCConsole), RL_APP (dossier de l'application, par defaut : au-dessus des outils)."""
import json, os, re, subprocess, sys, urllib.request

BASE = os.environ.get("RL_TOOLS") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COOKED = os.environ.get("RL_COOKED", r"C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole")
APP = os.environ.get("RL_APP") or os.path.dirname(BASE)
sys.path.insert(0, os.path.join(BASE, "pylibs")); sys.path.append(os.path.join(BASE, "scripts"))
BELOW = 0x00004000
RAW = "https://raw.githubusercontent.com/CrunchyRL/RLUPKTools/HEAD/"
SLOTS = {"Wheels": "roues", "Topper": "toppers", "Antenna": "antennes", "Player Banner": "bannieres", "Avatar Border": "bordures"}
PREFIXES = {"roues": "wheel", "toppers": "hat", "antennes": "antenna", "bannieres": "playerbanner", "bordures": "avatarborder"}   # memes paquets que export_categorie.py : <prefixe>_*_SF.upk
ITEMS = os.path.join(BASE, "telechargements", "items.json")
DEC, EXP = os.path.join(BASE, "decrypte_catalogue"), os.path.join(BASE, "export_catalogue")


def assainir(nom, code):
    """meme nom de dossier que l'application (label)"""
    return re.sub(r'[<>:"/\\|?*]', "", "%s (%s)" % (nom or "(sans nom) " + code, code)).replace("[", "(").replace("]", ")")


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

def etape1():
    print("[1/3] Liste des objets du jeu...", flush=True)
    if not os.path.isfile(ITEMS):
        os.makedirs(os.path.dirname(ITEMS), exist_ok=True)
        data = urllib.request.urlopen(RAW + "items.json", timeout=120).read(60000001)
        if not liste_valide("items.json", data): raise SystemExit("liste des objets recue mais refusee : contenu inattendu, reessaie plus tard")
        open(ITEMS + ".tmp", "wb").write(data); os.replace(ITEMS + ".tmp", ITEMS)
    import noms_ajoutes; noms_ajoutes.completer(BASE)                       # objets plus récents que la liste publique (2026-12-28)
    return json.load(open(ITEMS, encoding="utf-8"))["Items"]


def etape2(items):
    print("[2/3] Listes par categorie...", flush=True)
    paquets = {f.lower(): f for f in os.listdir(COOKED) if f.lower().endswith(".upk")}
    res = {c: [] for c in SLOTS.values()}
    import noms_ajoutes; vus = noms_ajoutes.attente()                       # objets pas encore bien reproduits : pas montrés
    for it in items:
        cat = SLOTS.get(it.get("Slot"))
        pkg = (it.get("AssetPackage") or "")
        if not cat or pkg.lower() not in paquets:
            continue
        code = paquets[pkg.lower()][:-4]
        bas = code.lower()
        if not (bas.startswith(PREFIXES[cat] + "_") and bas.endswith("_sf")) or "_t_sf" in bas:
            continue
        if code.lower() in vus:
            continue
        vus.add(code.lower())
        nom = (it.get("Product") or "").strip() or code
        res[cat].append({"code": code, "nom": nom, "dossier": assainir(nom, code)})
    for cat, pre in PREFIXES.items():        # paquets du jeu absents de la liste de noms : on les garde, avec leur code comme nom
        for bas, f in paquets.items():
            code = f[:-4]
            if bas.startswith(pre + "_") and bas.endswith("_sf.upk") and "_t_sf" not in bas and code.lower() not in vus:
                vus.add(code.lower()); res[cat].append({"code": code, "nom": code, "dossier": assainir(code, code)})
    for cat, liste in res.items():
        liste.sort(key=lambda e: e["dossier"].lower())
        d = os.path.join(APP, "Catalogue", cat)
        os.makedirs(d, exist_ok=True)
        json.dump(liste, open(os.path.join(d, "index.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("   %s : %d objets" % (cat, len(liste)), flush=True)
    return res


def vignette(code, paquets):
    base = re.sub(r"_sf$", "", code, flags=re.I)
    return paquets.get((base + "_T_SF.upk").lower())


def etape3(res):
    from PIL import Image
    import detourage
    def _vide(jpg):
        """miniature unie (vide) : faite par une ancienne version qui prenait « PaintedThumbnail » -> à refaire (2026-12-12)"""
        try:
            with Image.open(jpg) as im: return max(b - a for a, b in im.convert("RGB").getextrema()) < 24
        except Exception:
            return True
    print("[3/3] Miniatures...", flush=True)
    paquets = {f.lower(): f for f in os.listdir(COOKED) if f.lower().endswith(".upk")}
    a_faire = []
    for cat, liste in res.items():
        for e in liste:
            stem = re.sub(r'[<>:"/\\|?*]', "", e["code"])
            jpg = os.path.join(APP, "Catalogue", cat, stem + (".webp" if cat == "roues" else ".jpg"))      # roues : découpées dans l'image d'origine (2026-12-22)
            f = vignette(e["code"], paquets)
            if f and (not os.path.isfile(jpg) or _vide(jpg)):
                a_faire.append((jpg, f))
    uniques = sorted({f for _, f in a_faire})
    print("   %d miniatures a fabriquer" % len(a_faire), flush=True)
    os.makedirs(DEC, exist_ok=True)
    import concurrent.futures as cf, shutil, threading
    jeu = os.environ.get("RL_WORKERS") == "1"                                # mode jeu : un seul travail à la fois
    # déchiffrement : lots de 40 indépendants, plusieurs à la fois (2026-12-06)
    lots = [l for l in ([f for f in uniques[i:i + 40] if not os.path.isfile(os.path.join(DEC, f))] for i in range(0, len(uniques), 40)) if l]
    fait, verrou = [len(uniques) - sum(len(l) for l in lots)], threading.Lock()
    def dechiffrer(lot):
        subprocess.run([sys.executable, "-I", os.path.join(BASE, "scripts", "unpack_rl.py")] + lot, env=dict(os.environ, RL_OUT=DEC, RL_COOKED=COOKED, RL_TOOLS=BASE),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BELOW)
        with verrou:
            fait[0] += len(lot); print("   miniatures : lecture du jeu %d/%d" % (fait[0], len(uniques)), flush=True)
    with cf.ThreadPoolExecutor(1 if jeu else max(1, min(4, len(lots)))) as ex: list(ex.map(dechiffrer, lots))
    umodel = os.path.join(BASE, "umodel", "umodel_64.exe")
    # plusieurs paquets par lancement d'UModel (-pkg=, même export, 2026-12-06) ; si un lot plante, il est effacé et refait un par un juste après
    a_exp = [f[:-4] for f in uniques if os.path.isfile(os.path.join(DEC, f)) and not os.path.isdir(os.path.join(EXP, f[:-4]))]
    for i in range(0, len(a_exp), 100):
        lot = a_exp[i:i + 100]
        r_ = subprocess.run([umodel, "-game=rocketleague", "-path=" + DEC, "-out=" + EXP, "-export", lot[0]] + ["-pkg=" + x for x in lot[1:]],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BELOW)
        if r_.returncode != 0:
            for x in lot: shutil.rmtree(os.path.join(EXP, x), ignore_errors=True)
        print("   miniatures : extraction des images %d/%d" % (min(i + 100, len(a_exp)), len(a_exp)), flush=True)
    for f in uniques:                                                        # repli : un par un, comme avant, pour ce que les lots n'ont pas sorti
        nom = f[:-4]
        if os.path.isfile(os.path.join(DEC, f)) and not os.path.isdir(os.path.join(EXP, nom)):
            subprocess.run([umodel, "-game=rocketleague", "-path=" + DEC, "-out=" + EXP, "-export", nom], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BELOW)

    def convertir(e):
        jpg, f = e
        td = os.path.join(EXP, f[:-4], "Texture2D")
        if not os.path.isdir(td):
            return 0
        tgas = [x for x in os.listdir(td) if x.lower().endswith(".tga")]
        # 2026-12-12 : la vignette officielle est « <paquet>_Thumbnail » ; « PaintedThumbnail » (vide), « Product_Thumbnail_ColorMask » et
        # « ColorMaskBackground » sont des calques de peinture -> avant, l'ordre alphabétique prenait PaintedThumbnail (72 roues sans vraie minia)
        base_ = f[:-4].lower().replace("_t_sf", "")
        bons = [x for x in tgas if "thumbnail" in x.lower() and not any(k in x.lower() for k in ("painted", "colormask", "background"))]
        th = next((x for x in bons if x.lower().startswith(base_ + "_thumbnail")), bons[0] if bons else (tgas[0] if tgas else None))
        if not th:
            return 0
        try:
            im = Image.open(os.path.join(td, th)).convert("RGBA")
            if jpg.endswith(".webp") and "thumb" in th.lower() and detourage.fond_exact(im):     # taille d'origine, fond noir exact rendu transparent
                tmp = jpg + ".tmp"; detourage.detourer_exact(im).save(tmp, "WEBP", quality=82, method=4); os.replace(tmp, jpg); return 1
            fond = Image.new("RGBA", im.size, (14, 16, 20, 255)); fond.alpha_composite(im)
            rgb = fond.convert("RGB").resize((160, 160))
            if "thumbnail" not in th.lower() and max(b - a for a, b in rgb.getextrema()) < 24:    # pas de vignette dans le paquet et texture quelconque (unie) : mieux vaut pas d'image qu'une image fausse
                return 0
            tmp = jpg + ".tmp"; rgb.save(tmp, "WEBP" if jpg.endswith(".webp") else "JPEG", quality=85); os.replace(tmp, jpg); return 1    # écriture atomique : la page ne lit jamais un fichier à moitié écrit
        except Exception:
            return 0
    with cf.ThreadPoolExecutor(1 if jeu else 4) as ex:                       # conversions indépendantes (une miniature chacune) : plusieurs à la fois (2026-12-06)
        ok = sum(ex.map(convertir, a_faire))
    print("   miniatures ecrites : %d/%d" % (ok, len(a_faire)), flush=True)
    # mode léger (2026-12-06) : paquet déchiffré et export ne servent qu'à fabriquer la miniature (.jpg du catalogue) -> effacés (place disque)
    import shutil
    for f in uniques:
        shutil.rmtree(os.path.join(EXP, f[:-4]), ignore_errors=True)
        try: os.remove(os.path.join(DEC, f))
        except OSError: pass


def etape4(res):
    """objets que le jeu garde verrouillés (aucune clé connue n'ouvre leur paquet, et pas d'image) : retirés des listes au lieu d'échouer à l'envoi (2026-12-28).
    Rejugé à chaque mise à jour du catalogue : l'objet apparaît de lui-même le jour où il devient lisible."""
    import decals_sans_cle as dsc
    for cat, liste in res.items():
        def verrouille(e):
            if os.path.isfile(os.path.join(APP, "Catalogue", cat, re.sub(r'[<>:"/\\|?*]', "", e["code"]) + (".webp" if cat == "roues" else ".jpg"))): return False
            try: return dsc._cle(dsc._entete(os.path.join(COOKED, e["code"] + ".upk"))) is False
            except Exception: return False                                   # en-tête illisible : on ne sait pas, on garde
        garde = [e for e in liste if not verrouille(e)]
        if len(garde) == len(liste): continue
        f = os.path.join(APP, "Catalogue", cat, "index.json")
        with open(f + ".tmp", "w", encoding="utf-8") as g: json.dump(garde, g, ensure_ascii=False, indent=1)
        os.replace(f + ".tmp", f); print("   %s : %d objets verrouilles par le jeu, pas montres" % (cat, len(liste) - len(garde)), flush=True)


def main():
    items = etape1()
    res = etape2(items)
    if "--sans-miniatures" not in sys.argv:
        etape3(res); etape4(res)
    print("TERMINE", flush=True)


if __name__ == "__main__":
    main()
