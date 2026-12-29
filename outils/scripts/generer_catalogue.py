"""Fabrique le catalogue de l'application (listes + miniatures) pour les categories Roues, Toppers, Antennes, Bannieres et Bordures,
a partir du jeu installe : rien n'est fourni avec l'application.
    python -I generer_catalogue.py [--sans-miniatures]
Etapes (une ligne « [n/3] ... » par etape, lue par l'interface) :
  1. telecharge la liste des objets du jeu (items.json, depot public CrunchyRL/RLUPKTools) si elle manque ;
  2. ecrit <app>\\Catalogue\\<categorie>\\index.json avec les objets dont le paquet existe dans TON jeu ;
  3. fabrique les miniatures (vignettes <objet>_T_SF.upk : decryptage + export UModel + conversion), ou les complete si elles manquent.
Variables : RL_TOOLS (outils), RL_COOKED (dossier CookedPCConsole), RL_APP (dossier de l'application, par defaut : au-dessus des outils)."""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chaine
APP = os.environ.get("RL_APP") or os.path.dirname(chaine.BASE)
sys.path.insert(1, os.path.join(chaine.BASE, "pylibs"))
SLOTS = {"Wheels": "roues", "Topper": "toppers", "Antenna": "antennes", "Player Banner": "bannieres", "Avatar Border": "bordures"}
PREFIXES = {"roues": "wheel", "toppers": "hat", "antennes": "antenna", "bannieres": "playerbanner", "bordures": "avatarborder"}   # paquets du jeu : <prefixe>_*_SF.upk
ITEMS = os.path.join(chaine.BASE, "telechargements", "items.json")
DEC, EXP = os.path.join(chaine.BASE, "decrypte_catalogue"), os.path.join(chaine.BASE, "export_catalogue")


def assainir(nom, code):
    """meme nom de dossier que l'application (label)"""
    return re.sub(r'[<>:"/\\|?*]', "", "%s (%s)" % (nom or "(sans nom) " + code, code)).replace("[", "(").replace("]", ")")


def etape1():
    print("[1/3] Liste des objets du jeu...", flush=True)
    if not os.path.isfile(ITEMS) and not chaine.telecharger("items.json"): raise SystemExit("liste des objets introuvable : verifie ta connexion internet, puis reessaie")
    import noms_ajoutes; noms_ajoutes.completer(chaine.BASE)                 # objets plus récents que la liste publique (2026-12-28)
    with open(ITEMS, encoding="utf-8-sig") as g: return json.load(g)["Items"]


def etape2(items):
    print("[2/3] Listes par categorie...", flush=True)
    paquets = {f.lower(): f for f in os.listdir(chaine.JEU) if f.lower().endswith(".upk")}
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
        chaine.ecrire_json(os.path.join(d, "index.json"), liste)
        print("   %s : %d objets" % (cat, len(liste)), flush=True)
    return res


def vignette(code, paquets):
    base = re.sub(r"_sf$", "", code, flags=re.I)
    return paquets.get((base + "_T_SF.upk").lower())


def etape3(res):
    from PIL import Image
    def _vide(jpg):
        """miniature unie (vide) : faite par une ancienne version qui prenait « PaintedThumbnail » -> à refaire (2026-12-12)"""
        try:
            with Image.open(jpg) as im: return max(b - a for a, b in im.convert("RGB").getextrema()) < 24
        except Exception:
            return True
    print("[3/3] Miniatures...", flush=True)
    paquets = {f.lower(): f for f in os.listdir(chaine.JEU) if f.lower().endswith(".upk")}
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
    jeu = os.environ.get("RL_WORKERS") == "1"                                # mode jeu : un seul travail à la fois
    try:
        rates = chaine.ouvrir_lots(DEC, uniques, avancement=lambda a, b: print("   miniatures : lecture du jeu %d/%d" % (a, b), flush=True))
        chaine.exporter_lots(DEC, EXP, [f for f in uniques if f not in rates], avancement=lambda a, b: print("   miniatures : extraction des images %d/%d" % (a, b), flush=True))
        ecrire_images(a_faire, jeu)
    finally:                                                                 # mode léger (2026-12-06) : paquet ouvert et export ne servent qu'à fabriquer la miniature (place disque)
        for f in uniques: chaine.effacer(os.path.join(EXP, f[:-4])); chaine.effacer(os.path.join(DEC, f))


def ecrire_images(a_faire, jeu):
    import concurrent.futures as cf, detourage
    from PIL import Image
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


def etape4(res):
    """objets que le jeu garde verrouillés (aucune clé connue n'ouvre leur paquet, et pas d'image) : retirés des listes au lieu d'échouer à l'envoi (2026-12-28).
    Rejugé à chaque mise à jour du catalogue : l'objet apparaît de lui-même le jour où il devient lisible."""
    import decals_sans_cle as dsc
    for cat, liste in res.items():
        def verrouille(e):
            if os.path.isfile(os.path.join(APP, "Catalogue", cat, re.sub(r'[<>:"/\\|?*]', "", e["code"]) + (".webp" if cat == "roues" else ".jpg"))): return False
            try: return dsc._cle(dsc._entete(os.path.join(chaine.JEU, e["code"] + ".upk"))) is False
            except Exception: return False                                   # en-tête illisible : on ne sait pas, on garde
        garde = [e for e in liste if not verrouille(e)]
        if len(garde) == len(liste): continue
        chaine.ecrire_json(os.path.join(APP, "Catalogue", cat, "index.json"), garde); print("   %s : %d objets verrouilles par le jeu, pas montres" % (cat, len(liste) - len(garde)), flush=True)


def main():
    items = etape1()
    res = etape2(items)
    if "--sans-miniatures" not in sys.argv:
        etape3(res); etape4(res)
    print("TERMINE", flush=True)


if __name__ == "__main__":
    main()
