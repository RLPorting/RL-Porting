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
sys.path.insert(0, os.path.join(BASE, "pylibs"))
BELOW = 0x00004000
RAW = "https://raw.githubusercontent.com/CrunchyRL/RLUPKTools/HEAD/"
SLOTS = {"Wheels": "roues", "Topper": "toppers", "Antenna": "antennes", "Player Banner": "bannieres", "Avatar Border": "bordures"}
PREFIXES = {"roues": "wheel", "toppers": "hat", "antennes": "antenna", "bannieres": "playerbanner", "bordures": "avatarborder"}   # memes paquets que export_categorie.py : <prefixe>_*_SF.upk
ITEMS = os.path.join(BASE, "telechargements", "items.json")
DEC, EXP = os.path.join(BASE, "decrypte_catalogue"), os.path.join(BASE, "export_catalogue")


def assainir(nom, code):
    """meme nom de dossier que l'application (label)"""
    return re.sub(r'[<>:"/\\|?*]', "", "%s (%s)" % (nom or "(sans nom) " + code, code)).replace("[", "(").replace("]", ")")


def etape1():
    print("[1/3] Liste des objets du jeu...", flush=True)
    if not os.path.isfile(ITEMS):
        os.makedirs(os.path.dirname(ITEMS), exist_ok=True)
        open(ITEMS, "wb").write(urllib.request.urlopen(RAW + "items.json", timeout=120).read())
    return json.load(open(ITEMS, encoding="utf-8"))["Items"]


def etape2(items):
    print("[2/3] Listes par categorie...", flush=True)
    paquets = {f.lower(): f for f in os.listdir(COOKED) if f.lower().endswith(".upk")}
    res = {c: [] for c in SLOTS.values()}
    vus = set()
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
    print("[3/3] Miniatures...", flush=True)
    paquets = {f.lower(): f for f in os.listdir(COOKED) if f.lower().endswith(".upk")}
    a_faire = []
    for cat, liste in res.items():
        for e in liste:
            stem = re.sub(r'[<>:"/\\|?*]', "", e["code"])
            jpg = os.path.join(APP, "Catalogue", cat, stem + ".jpg")
            f = vignette(e["code"], paquets)
            if f and not os.path.isfile(jpg):
                a_faire.append((jpg, f))
    uniques = sorted({f for _, f in a_faire})
    print("   %d miniatures a fabriquer" % len(a_faire), flush=True)
    os.makedirs(DEC, exist_ok=True)
    for i in range(0, len(uniques), 40):
        lot = [f for f in uniques[i:i + 40] if not os.path.isfile(os.path.join(DEC, f))]
        if lot:
            subprocess.run([sys.executable, "-I", os.path.join(BASE, "scripts", "unpack_rl.py")] + lot, env=dict(os.environ, RL_OUT=DEC, RL_COOKED=COOKED, RL_TOOLS=BASE),
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BELOW)
        print("   miniatures : lecture du jeu %d/%d" % (min(i + 40, len(uniques)), len(uniques)), flush=True)
    umodel = os.path.join(BASE, "umodel", "umodel_64.exe")
    for i, f in enumerate(uniques):
        nom = f[:-4]
        if not os.path.isdir(os.path.join(EXP, nom)):
            subprocess.run([umodel, "-game=rocketleague", "-path=" + DEC, "-out=" + EXP, "-export", nom], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BELOW)
        if i % 100 == 0:
            print("   miniatures : extraction des images %d/%d" % (i, len(uniques)), flush=True)
    ok = 0
    for jpg, f in a_faire:
        td = os.path.join(EXP, f[:-4], "Texture2D")
        if not os.path.isdir(td):
            continue
        tgas = [x for x in os.listdir(td) if x.lower().endswith(".tga")]
        th = next((x for x in tgas if "thumbnail" in x.lower()), tgas[0] if tgas else None)
        if not th:
            continue
        try:
            im = Image.open(os.path.join(td, th)).convert("RGBA")
            fond = Image.new("RGBA", im.size, (14, 16, 20, 255)); fond.alpha_composite(im)
            rgb = fond.convert("RGB").resize((160, 160))
            if "thumbnail" not in th.lower() and max(b - a for a, b in rgb.getextrema()) < 24:    # pas de vignette dans le paquet et texture quelconque (unie) : mieux vaut pas d'image qu'une image fausse
                continue
            tmp = jpg + ".tmp"; rgb.save(tmp, "JPEG", quality=85); os.replace(tmp, jpg); ok += 1    # écriture atomique : la page ne lit jamais un fichier à moitié écrit
        except Exception:
            pass
    print("   miniatures ecrites : %d/%d" % (ok, len(a_faire)), flush=True)


def main():
    items = etape1()
    res = etape2(items)
    if "--sans-miniatures" not in sys.argv:
        etape3(res)
    print("TERMINE", flush=True)


if __name__ == "__main__":
    main()
