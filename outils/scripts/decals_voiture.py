"""Convertit les decalcomanies (skins) d'une voiture en SEQUENCE d'images RGBA normalisees (decal_0001.png ...) + decals.json.
    python -I decals_voiture.py <code> <tier|0> <dossier_sortie> <export_skin_1> [<export_skin_2> ...] [--taille=1024] [--noms=items.json]
Types geres (d'apres les parametres du MIC de chaque package skin) :
  - « 1_Diffuse_Skin » (+ « 2_Diffuse_Skin_Mask » si ce n'est pas T_BlackAlpha) : image de couleur ; alpha = canal alpha de l'image, ou R du masque
    (parent Body_Paintable_Diffuse_Mat, 2026-12-06 : voir paintable() — dessin dans G+B du masque, ou livrée en couleurs)
  - « Skin » dont le dessin est dans l'alpha (…_RGB) : forme colorisee avec la couleur d'accent du MIC (PaintColor/CustomColor), sinon une palette
  - repeints (Skin = variante du masque de carrosserie, alpha plein ; 2026-12-06) : forme = canal R (zone peinte), couleur d'accent du MIC
  - refusés : skin identique à la voiture de base (alpha = masque des garnitures, couleur = celle des garnitures ; Valhalla « Reel Life »)
  - matières (2026-12-06, MIC sans « Skin » ni « 1_Diffuse_Skin ») :
      « 1_Esport_Diffuse » -> image complète ; « DiffuseAlphaMap » -> image avec son alpha (Gryffindor, Wolves) ;
      parent Body_Metallic_*_Mat / MAT_Body_Metallic_* (Solid Gold…) -> zone peinte dans la couleur du métal (TeamColor du MIC), en image
      (gardée en couleurs par le pont : l'or arrive doré) ; les MIC « classiques » restent prioritaires dans un même paquet
Tier : si tier = 1 ou 2, la texture « …T1… » du MIC est remplacee par « …T2… » quand elle existe (carrosseries RLE)."""
import sys, os, re, json, math
BASE = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, BASE + r"\pylibs")
from PIL import Image, ImageChops

PALETTE = [(1.0, 0.45, 0.0), (0.0, 0.35, 0.8), (0.0, 0.535757, 1.0), (0.0, 0.19, 0.4), (0.85, 0.1, 0.1), (0.1, 0.7, 0.3)]

def lire_mic(path):
    L = [l.strip() for l in open(path, encoding="utf-8", errors="replace").read().splitlines()]
    r = {"tex": {}, "vec": {}, "parent": ""}
    for i, l in enumerate(L):
        if not r["parent"] and l.startswith("Parent = ") and "'" in l: r["parent"] = l.split("'")[1].split(".")[-1]
        if i + 1 < len(L) and L[i + 1].startswith("ParameterName = "):
            nom = L[i + 1][16:]
            if l.startswith("ParameterValue = Texture2D'"): r["tex"][nom] = l[len("ParameterValue = Texture2D'"):-1].split(".")[-1]
            elif l.startswith("ParameterValue = { R="):
                m = re.findall(r"[RGBA]=([-\d.eE]+)", l)
                if len(m) == 4: r["vec"][nom] = tuple(float(x) for x in m)
    return r

def srgb(c):
    c = max(0.0, min(1.0, c)); return 255 * (12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1 / 2.4)) - 0.055)

def variante(nom, tier, tex_dir):
    if tier:
        cand = re.sub(r"(?i)t1", "T%d" % tier, nom, count=1)
        if cand != nom and os.path.exists(os.path.join(tex_dir, cand + ".tga")): return cand
        cand = re.sub(r"(?i)(tier_0?)\d", lambda m: m.group(1) + str(tier), nom, count=1)          # 2026-12-24 : Mudcat (« …_Tier_03_D » -> « …_Tier_01_D »)
        if cand != nom and os.path.exists(os.path.join(tex_dir, cand + ".tga")): return cand
    return nom

def charger(tex_dir, nom, taille):
    p = os.path.join(tex_dir, nom + ".tga")
    if not os.path.exists(p) or os.path.getsize(p) < 200: return None
    im = Image.open(p).convert("RGBA")
    if im.size == (taille, taille): return im
    # canal par canal : un redimensionnement RGBA direct « premultiplie » et ecrase la couleur quand l'alpha est a 0
    return Image.merge("RGBA", [b.resize((taille, taille), Image.LANCZOS) for b in im.split()])

QUALITE = {"Common": "Base", "Uncommon": "Sport", "Rare": "Premium", "VeryRare": "Luxury", "Limited": "Special", "Premium": "Deluxe",
           "Import": "Import", "Exotic": "Exotic", "BlackMarket": "Black Market", "Epic": "Epic"}

def icone_vers_mini(tga, dest, fond=(18, 20, 26)):
    """icone officielle du jeu (…_TThumbnail) -> vignette 160 px sur fond sombre."""
    im = Image.open(tga).convert("RGBA")
    f = Image.new("RGBA", im.size, fond + (255,)); f.alpha_composite(im)
    f.convert("RGB").resize((160, 160), Image.LANCZOS).save(dest)

def garnitures_de_base(a, v, trouve, tex_dir, tier, taille):
    """2026-12-06 : 007's Aston Martin Valhalla « Reel Life » = même texture que la blankskin de la voiture : l'alpha n'est pas un dessin
    mais le masque des garnitures (tout ce qui n'est pas peint dans la diffuse), et la couleur du skin est celle des garnitures (TrimColor).
    Dans le jeu il ne change rien ; posé comme forme, il repeignait le carbone (en blanc, couleur des décals par défaut) -> refusé."""
    tr = trouve["vec"].get("TrimColor"); dif = trouve["tex"].get("Diffuse")
    if not (v and tr and dif) or max(abs(x - y) for x, y in zip(v[:3], tr[:3])) > 0.05: return False
    D = charger(tex_dir, variante(dif, tier, tex_dir), taille)
    if D is None or D.size != a.size: return False
    hors_peinture = D.getchannel("R").point(lambda x: 0 if x > 222 else 255)          # zone peinte = blanc de la diffuse (> 0,87)
    h = ImageChops.difference(a.point(lambda x: 255 if x > 128 else 0), hors_peinture).histogram()
    return h[255] / float(sum(h)) < 0.05

METAL = re.compile(r"(?i)^(body_metallic_\w+_mat|mat_body_metallic_\w+)$")

def candidat(mic):
    """MIC utilisable pour un décal -> priorité (0 = classique « Skin » / « 1_Diffuse_Skin », 1 = matière), None sinon"""
    t = mic["tex"]
    if "1_Diffuse_Skin" in t or "Skin" in t: return 0
    if "1_Esport_Diffuse" in t or "DiffuseAlphaMap" in t or METAL.match(mic.get("parent", "")): return 1
    return None

def trier(cands, pkg):
    """classiques d'abord (ordre des noms gardé, tri stable) ; parmi les matières, le MIC qui porte le nom du skin d'abord
    (skin_numb02 contient aussi MIC_numb01_Draco, son parent Gryffindor : sans ça Slytherin sortait en Gryffindor)"""
    cle = re.sub(r"(?i)^skin_", "", pkg.lower().replace("_sf", ""))
    # 2026-12-06 : un MIC dont le « Skin » est la BlankSkin de la voiture = sa matière de base (Body_Backfire_MIC à côté de StreetRat_Flames_MIC,
    # MIC_Skin_GreyCar_A à côté de Livery02) : en dernier, sinon il passait pour un repeint (Flames = voiture entière) ou une forme
    # 2026-12-24 : même chose quand la matière de base a un autre nom (Komodo et Mudcat : « Melon_Blank_Skin… », Masamune : « NeoTokyo_Body_Mask ») :
    # c'est le parent du MIC du skin, et elle ne porte pas le nom du skin. Avant : « Stripes » repeignait toute la voiture
    parents = {c[1].get("parent", "").lower() for c in cands if cle in c[0].lower()}
    base = lambda c: "blankskin" in (c[1]["tex"].get("Skin") or "").lower() or (c[0].lower() in parents and cle not in c[0].lower())
    cands.sort(key=lambda c: (candidat(c[1]), base(c), candidat(c[1]) == 1 and cle not in c[0].lower()))
    return cands

def matiere(trouve, tex_dir, tier, taille):
    """2026-12-06 : skins qui changent la matière de la carrosserie au lieu d'avoir un « Skin » -> (image, type, None) ou (None, None, raison)"""
    t, v = trouve["tex"], trouve["vec"]
    if "1_Esport_Diffuse" in t:                                     # livery esport : la diffuse complète de la voiture (Corlay « Reebar »)
        D = charger(tex_dir, variante(t["1_Esport_Diffuse"], tier, tex_dir), taille)
        return (D, "image", None) if D is not None else (None, None, "texture diffuse absente")
    if "DiffuseAlphaMap" in t:                                      # dessin en couleurs + alpha (Valhalla « Gryffindor », Dingo « Wolves »)
        D = charger(tex_dir, variante(t["DiffuseAlphaMap"], tier, tex_dir), taille)
        if D is None: return None, None, "texture diffuse absente"
        if D.getchannel("A").getextrema()[1] < 10: return None, None, "dessin vide"
        return D, "image", None
    # métal (Solid Gold…) : le jeu remplace la peinture par un métal de la couleur TeamColor du MIC (reflets très forts, ENVBrightness 2)
    c = v.get("TeamColor")
    if not c or max(c[:3]) < 0.005: return None, None, "finition chrome de la couleur d'équipe"
    D = charger(tex_dir, variante(t.get("Diffuse", ""), tier, tex_dir), taille) if t.get("Diffuse") else None
    if D is None: return None, None, "texture diffuse absente"
    zone = D.getchannel("R").point(lambda x: 0 if x < 200 else (255 if x > 230 else int((x - 200) * 255 / 30)))   # zone peinte (blanc de la diffuse)
    m = max(c[:3]); lin = [0.9 * x / m for x in c[:3]]              # même teinte, ramenée à un vrai métal clair (la valeur du jeu est sombre : ses reflets l'éclairent)
    base = [srgb(x) for x in lin]
    C = charger(tex_dir, variante(t.get("CurvaturePack", ""), tier, tex_dir), taille) if t.get("CurvaturePack") else None
    # léger relief (courbure) + dégradé de 4 % : l'image n'est jamais d'une seule couleur, donc le pont la garde en couleurs (pas « forme blanche »)
    g = Image.linear_gradient("L").resize(D.size)
    ombre = g.point(lambda x: int(245 + x * 10 / 255))
    if C is not None: ombre = ImageChops.multiply(ombre, C.getchannel("R").point(lambda x: int(max(200, min(255, 200 + x * 0.43)))))
    out = Image.merge("RGB", [ombre.point(lambda x, b=b: int(b * x / 255)) for b in base]).convert("RGBA")
    out.putalpha(zone)
    if zone.getextrema()[1] < 10: return None, None, "pas de zone peinte"
    return out, "métal", None

def couleur_forme(trouve, n):
    v = trouve["vec"].get("PaintColor") or trouve["vec"].get("CustomColor")
    return tuple(int(srgb(c)) for c in (v[:3] if v and sum(v[:3]) > 0.05 else PALETTE[n % len(PALETTE)]))

def paintable(trouve, D, M, n):
    """2026-12-06 : parent Body_Paintable_Diffuse_Mat (les 20 skins « 1_Diffuse_Skin + masque » du jeu : Backfire, Beskar, Batmobile 1989…).
    Le masque n'est pas un alpha : R = zone à la couleur d'équipe, G = zone à la couleur d'accent, B = zone peinte (les variantes
    « _painted » y déplacent une partie du dessin). Avant : alpha = R -> Puppetmaster et Miku vides, Mechanix = carrosserie entière,
    Jokerized réduit à quelques taches.
      - diffuse unie (îlots blancs, ou diffuse de la voiture : Mechanix, Buzz-Cut, King Fang, Bat Fang, Flames du Defender) :
        le dessin est dans G + B -> forme ;
      - diffuse illustrée (livrées : Boba Fett, Jokerized, Miku, Puppetmaster…) : l'image en couleurs, transparente seulement là où le jeu
        pose la couleur d'équipe sur du blanc uni (zone R, hors G/B), pour que la peinture de la voiture y reste."""
    R, G, B = M.getchannel("R"), M.getchannel("G"), M.getchannel("B")
    zone = ImageChops.lighter(G, B)
    sat = sum(D.convert("RGB").convert("HSV").getchannel("S").getdata()) / float(D.size[0] * D.size[1])
    h = D.convert("L").histogram(); blanc = sum(h[201:]) / float(max(1, sum(h[41:])))
    if sat < 6 and blanc > 0.6:
        if zone.getextrema()[1] < 10: return None, None, "dessin vide"
        out = Image.new("RGBA", D.size, couleur_forme(trouve, n) + (255,)); out.putalpha(zone)
        return out, "forme", None
    r, g, b = D.convert("RGB").split()
    blanc_uni = ImageChops.darker(ImageChops.darker(r, g), b).point(lambda x: 0 if x < 200 else (255 if x > 230 else int((x - 200) * 255 / 30)))
    trou = ImageChops.multiply(ImageChops.multiply(R, blanc_uni), ImageChops.invert(zone))
    out = D.convert("RGB").convert("RGBA"); out.putalpha(ImageChops.invert(trou))
    return out, "image", None

def dessin(trouve, nom_mic, pkg, tex_dir, tier, taille, n):
    """-> (image RGBA, type, None) ou (None, None, raison)"""
    t = trouve["tex"]
    # 2026-12-06 : Hypercolor (DeLorean « Time Stream », Dominus « Hyper Color ») = teinte qui tourne, calculée par le jeu ; son « Skin »
    # n'est que le masque de carrosserie -> il sortait en repeint blanc de toute la voiture
    if trouve.get("parent", "").lower().startswith("mat_hypercolor"): return None, None, "effet Hypercolor calculé par le jeu (non reproductible)"
    if "Skin" not in t and "1_Diffuse_Skin" not in t:
        return matiere(trouve, tex_dir, tier, taille)
    if "1_Diffuse_Skin" in t:
        D = charger(tex_dir, variante(t["1_Diffuse_Skin"], tier, tex_dir), taille)
        if D is None: return None, None, "texture diffuse absente"
        masque = t.get("2_Diffuse_Skin_Mask", "")
        if trouve.get("parent", "").lower() == "body_paintable_diffuse_emissive_mat":
            # 2026-12-28 (Breakout « Thermal Split »), d'après le calcul du jeu : l'image en couleurs couvre toute la zone peinte de la carrosserie (R de BodyMasks) ;
            # le R du masque ne dit que ce qui brille en plus. Avant : seuls ces fins traits étaient gardés.
            Z = charger(tex_dir, variante(t["BodyMasks"], tier, tex_dir), taille) if t.get("BodyMasks") else None
            D.putalpha(Z.getchannel("R") if Z is not None and Z.getchannel("R").getextrema()[1] > 10 else 255)
            return D, "image", None
        if masque and "blackalpha" not in masque.lower():
            M = charger(tex_dir, variante(masque, tier, tex_dir), taille)
            if M is not None:
                if trouve.get("parent", "").lower() == "body_paintable_diffuse_mat": return paintable(trouve, D, M, n)
                return Image.merge("RGBA", D.split()[:3] + (M.getchannel("R"),)), "image+masque", None
        return D, "image", None
    S = charger(tex_dir, variante(t["Skin"], tier, tex_dir), taille)
    if S is None: return None, None, "texture skin absente"
    a = S.getchannel("A")
    # 2026-12-24 : livrée complète rangée dans « Diffuse » (NASCAR : FedEx, Bass Pro, NAPA…), le « Skin » n'étant que la BlankSkin de la voiture. Avant : voiture
    # d'une seule couleur, ou « apparence de base » et décal masqué. L'alpha de cette image est l'ombrage du jeu, pas un découpage -> opaque (sauf McQueen, inchangée)
    if "blankskin" in t["Skin"].lower() and t.get("Diffuse", "").lower().startswith("skin_"):
        D = charger(tex_dir, variante(t["Diffuse"], tier, tex_dir), taille)
        if D is not None:
            e, eD = a.getextrema(), D.getchannel("A").getextrema()
            if not (pkg.lower().replace("_sf", "") in nom_mic.lower() and e[1] - e[0] < 10 and eD[1] - eD[0] >= 10): D.putalpha(255)
            return D, "image", None
    if a.getextrema()[1] - a.getextrema()[0] < 10:          # alpha plein : repeint de carrosserie, pas un dessin...
        # ... sauf si c'est le MIC propre au skin et que son dessin est dans « Diffuse » (McQueen : Rust-eze, Cruisin, Dinoco)
        propre = pkg.lower().replace("_sf", "") in nom_mic.lower()
        if propre and "Diffuse" in t and "skin" in t["Diffuse"].lower():      # pas la diffuse de la carrosserie (repeints : Body_Rio_D, body_future_d…)
            D = charger(tex_dir, variante(t["Diffuse"], tier, tex_dir), taille)
            if D is not None:
                aD = D.getchannel("A")
                if aD.getextrema()[1] - aD.getextrema()[0] >= 10: return D, "image", None
        # 2026-12-06 : repeint = variante du masque de carrosserie : R = zone peinte (suit le blanc de la diffuse, gris compris), B = vitres.
        # Posé comme une forme : toute la zone R prend la couleur d'accent du skin, c'est le skin complet sur la carrosserie
        # (vérifié sur la DBS « Reel Life » et la DB5 de base / « Reel Life » ; avant : refusé, « repeint (alpha plein) »).
        a = S.getchannel("R")
        if a.getextrema()[1] < 10: return None, None, "repeint vide (aucune zone peinte)"
        kind = "repeint"
    else:
        kind = "forme"
    v = trouve["vec"].get("PaintColor") or trouve["vec"].get("CustomColor")
    # 2026-12-07 : couleur propre sous un autre nom (« Time Machine Grey » : GreyCarCustomColor 0,15) plutôt qu'une couleur de la palette (cyan)
    if not v: v = next((c for k, c in sorted(trouve["vec"].items()) if k.lower().endswith(("paintcolor", "customcolor"))), None)
    # 2026-12-06, DeLorean : skin dont le seul MIC est la BlankSkin de la voiture (« Back To The Future Time Machine », qualité Base) = la voiture
    # telle quelle, son alpha est la zone de carrosserie (avant : toute la carrosserie en blanc) -> rien à poser.
    # (« Time Machine Grey », repeint, reste : sa zone couvre aussi le bas des portes et des flancs, que l'alpha de la BlankSkin laisse de côté ;
    # masqué le 06/12, remis le 07/12 à sa demande : « y avait une decal qui changeait le bas »)
    if kind == "forme" and "blankskin" in t["Skin"].lower():
        return None, None, "apparence de base de la voiture (BlankSkin)"
    if kind == "forme" and garnitures_de_base(a, v, trouve, tex_dir, tier, taille):
        return None, None, "apparence de base de la voiture (masque des garnitures)"
    col = v[:3] if v and sum(v[:3]) > 0.05 else PALETTE[n % len(PALETTE)]
    if kind == "repeint":
        # 2026-12-07 (validé : « Oui, corrige ») : un repeint couvre la zone de la couleur d'équipe ; la couleur qu'il impose est TeamColor
        # (Reel Life : Batmobile 1989 / Tumbler / K.I.T.T. noirs, DB5 argent 0,88, Charger gris 0,4), pas l'accent (avant : vert, rouge foncé, cyan…).
        # Une couleur propre au skin sous un autre nom passe avant (DeLorean « Time Machine Grey » : GreyCarCustomColor 0,15, TeamColor rouge d'aperçu ;
        # Batmobile 2022 variante B : DefaultColor 0,1, TeamColor rouge pur d'aperçu).
        vv = trouve["vec"]
        propre = next((c for k, c in sorted(vv.items()) if k.lower().endswith(("paintcolor", "customcolor", "defaultcolor")) and k not in ("PaintColor", "CustomColor")
                       and not k.lower().startswith("finish")), None)
        if propre or vv.get("TeamColor"): col = (propre or vv["TeamColor"])[:3]        # noir compris (K.I.T.T. : 0, 0, 0)
    rgb = tuple(int(srgb(c)) for c in col)
    out = Image.new("RGBA", S.size, rgb + (255,)); out.putalpha(a)
    return out, kind, None

def fabriquer_un(tier, sortie, ed, n, taille=1024):
    """un seul décal (mode léger, 2026-11-24) : export `ed` d'UN paquet de skin -> sortie/decal_000n.png ; -> (type, None) ou (None, raison)"""
    pkg = os.path.basename(ed); tex_dir = os.path.join(ed, "Texture2D"); mic_dir = os.path.join(ed, "MaterialInstanceConstant")
    if not os.path.isdir(mic_dir): return None, "pas de MIC"
    cands = []
    for f in sorted(os.listdir(mic_dir)):
        if f.endswith(".props.txt"):
            mic = lire_mic(os.path.join(mic_dir, f))
            if candidat(mic) is not None: cands.append((f[:-len(".props.txt")], mic))
    trier(cands, pkg)
    if not cands: return None, "pas de parametre de skin"
    raison = None
    for nom_mic, trouve in cands:
        out, kind, raison = dessin(trouve, nom_mic, pkg, tex_dir, tier, taille, n)
        if out is not None:
            os.makedirs(sortie, exist_ok=True); out.save(os.path.join(sortie, "decal_%04d.png" % n)); return kind, None
    return None, raison

def fabriquer(code, tier, sortie, exports, taille=1024, noms=None, icones=None):
    """noms : {paquet_sans_sf : Product | {'nom':..,'qualite':..}} ; icones : {nom_paquet_export : chemin_tga_icone}."""
    os.makedirs(sortie, exist_ok=True)
    for f in os.listdir(sortie):
        if re.match(r"decal_\d+\.png$", f): os.remove(os.path.join(sortie, f))
    index, ignores, n = [], [], 0
    for ed in sorted(exports, key=lambda s: os.path.basename(s).lower()):
        pkg = os.path.basename(ed); tex_dir = os.path.join(ed, "Texture2D"); mic_dir = os.path.join(ed, "MaterialInstanceConstant")
        if not os.path.isdir(mic_dir): ignores.append((pkg, "pas de MIC")); continue
        cands = []
        for f in sorted(os.listdir(mic_dir)):
            if not f.endswith(".props.txt"): continue
            mic = lire_mic(os.path.join(mic_dir, f))
            if candidat(mic) is not None:
                cands.append((f[:-len(".props.txt")], mic))      # le MIC du skin porte le nom du skin ; essayés dans l'ordre jusqu'au premier qui donne un dessin
        trier(cands, pkg)
        if not cands: ignores.append((pkg, "pas de parametre de skin")); continue
        info_nom = (noms or {}).get(pkg.lower().replace("_sf", ""), pkg.replace("_SF", ""))
        nom_aff = info_nom["nom"] if isinstance(info_nom, dict) else info_nom
        qualite = QUALITE.get(info_nom.get("qualite", ""), info_nom.get("qualite", "")) if isinstance(info_nom, dict) else ""
        out = None; raison = None
        for nom_mic, trouve in cands:
            out, kind, raison = dessin(trouve, nom_mic, pkg, tex_dir, tier, taille, n)
            if out is not None: break
        if out is None: ignores.append((pkg, raison)); continue
        n += 1
        out.save(os.path.join(sortie, "decal_%04d.png" % n))
        mini = os.path.join(sortie, "mini"); os.makedirs(mini, exist_ok=True)          # vignette 160 px (selecteur de l'application)
        dest = os.path.join(mini, "decal_%04d.png" % n); ico = (icones or {}).get(pkg)
        if ico and os.path.exists(ico):                                                # icone officielle du jeu si on l'a
            try: icone_vers_mini(ico, dest); ico_ok = True
            except Exception: ico_ok = False
        else: ico_ok = False
        if not ico_ok:                                                                 # sinon : depliage de la texture sur fond sombre
            fond = Image.new("RGBA", out.size, (26, 29, 36, 255)); fond.alpha_composite(out)
            fond.convert("RGB").resize((160, 160), Image.LANCZOS).save(dest)
        index.append({"n": n, "nom": nom_aff, "qualite": qualite, "paquet": pkg, "type": kind, "icone": bool(ico_ok)})
    json.dump({"code": code, "tier": tier, "taille": taille, "decals": index, "ignores": ignores}, open(os.path.join(sortie, "decals.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return index, ignores

if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    opts = dict(x[2:].split("=", 1) for x in sys.argv[1:] if x.startswith("--") and "=" in x)
    code, tier, sortie, exports = a[0], int(a[1]), a[2], a[3:]
    noms = None
    if "noms" in opts:
        its = json.load(open(opts["noms"], encoding="utf-8"))["Items"]
        noms = {i["AssetPackage"].lower().replace("_sf.upk", ""): {"nom": i["Product"], "qualite": i.get("Quality", "")} for i in its if i.get("Slot") == "Decal"}
    index, ign = fabriquer(code, tier, sortie, exports, int(opts.get("taille", 1024)), noms)
    print("DECALS_OK", len(index), "ignores", len(ign))
    for r in ign: print("  ignore :", r)
