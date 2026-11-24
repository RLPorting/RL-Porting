"""Convertit les decalcomanies (skins) d'une voiture en SEQUENCE d'images RGBA normalisees (decal_0001.png ...) + decals.json.
    python -I decals_voiture.py <code> <tier|0> <dossier_sortie> <export_skin_1> [<export_skin_2> ...] [--taille=1024] [--noms=items.json]
Types geres (d'apres les parametres du MIC de chaque package skin) :
  - « 1_Diffuse_Skin » (+ « 2_Diffuse_Skin_Mask » si ce n'est pas T_BlackAlpha) : image de couleur ; alpha = canal alpha de l'image, ou R du masque
  - « Skin » dont le dessin est dans l'alpha (…_RGB) : forme colorisee avec la couleur d'accent du MIC (PaintColor/CustomColor), sinon une palette
Non gere : repeints (Skin = variante de masque de carrosserie, alpha plein) -> ignores et signales.
Tier : si tier = 1 ou 2, la texture « …T1… » du MIC est remplacee par « …T2… » quand elle existe (carrosseries RLE)."""
import sys, os, re, json, math
BASE = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, BASE + r"\pylibs")
from PIL import Image

PALETTE = [(1.0, 0.45, 0.0), (0.0, 0.35, 0.8), (0.0, 0.535757, 1.0), (0.0, 0.19, 0.4), (0.85, 0.1, 0.1), (0.1, 0.7, 0.3)]

def lire_mic(path):
    L = [l.strip() for l in open(path, encoding="utf-8", errors="replace").read().splitlines()]
    r = {"tex": {}, "vec": {}}
    for i, l in enumerate(L):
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

def dessin(trouve, nom_mic, pkg, tex_dir, tier, taille, n):
    """-> (image RGBA, type, None) ou (None, None, raison)"""
    t = trouve["tex"]
    if "1_Diffuse_Skin" in t:
        D = charger(tex_dir, variante(t["1_Diffuse_Skin"], tier, tex_dir), taille)
        if D is None: return None, None, "texture diffuse absente"
        masque = t.get("2_Diffuse_Skin_Mask", "")
        if masque and "blackalpha" not in masque.lower():
            M = charger(tex_dir, variante(masque, tier, tex_dir), taille)
            if M is not None:
                return Image.merge("RGBA", D.split()[:3] + (M.getchannel("R"),)), "image+masque", None
        return D, "image", None
    S = charger(tex_dir, variante(t["Skin"], tier, tex_dir), taille)
    if S is None: return None, None, "texture skin absente"
    a = S.getchannel("A")
    if a.getextrema()[1] - a.getextrema()[0] < 10:          # alpha plein : repeint de carrosserie, pas un dessin...
        # ... sauf si c'est le MIC propre au skin et que son dessin est dans « Diffuse » (McQueen : Rust-eze, Cruisin, Dinoco)
        propre = pkg.lower().replace("_sf", "") in nom_mic.lower()
        if propre and "Diffuse" in t and "skin" in t["Diffuse"].lower():      # pas la diffuse de la carrosserie (repeints : Body_Rio_D, body_future_d…)
            D = charger(tex_dir, variante(t["Diffuse"], tier, tex_dir), taille)
            if D is not None:
                aD = D.getchannel("A")
                if aD.getextrema()[1] - aD.getextrema()[0] >= 10: return D, "image", None
        return None, None, "repeint (alpha plein)"
    v = trouve["vec"].get("PaintColor") or trouve["vec"].get("CustomColor")
    col = v[:3] if v and sum(v[:3]) > 0.05 else PALETTE[n % len(PALETTE)]
    rgb = tuple(int(srgb(c)) for c in col)
    out = Image.new("RGBA", S.size, rgb + (255,)); out.putalpha(a)
    return out, "forme", None

def fabriquer_un(tier, sortie, ed, n, taille=1024):
    """un seul décal (mode léger, 2026-11-24) : export `ed` d'UN paquet de skin -> sortie/decal_000n.png ; -> (type, None) ou (None, raison)"""
    pkg = os.path.basename(ed); tex_dir = os.path.join(ed, "Texture2D"); mic_dir = os.path.join(ed, "MaterialInstanceConstant")
    if not os.path.isdir(mic_dir): return None, "pas de MIC"
    cands = []
    for f in sorted(os.listdir(mic_dir)):
        if f.endswith(".props.txt"):
            mic = lire_mic(os.path.join(mic_dir, f))
            if "1_Diffuse_Skin" in mic["tex"] or "Skin" in mic["tex"]: cands.append((f[:-len(".props.txt")], mic))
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
            if "1_Diffuse_Skin" in mic["tex"] or "Skin" in mic["tex"]:
                cands.append((f[:-len(".props.txt")], mic))      # le MIC du skin porte le nom du skin ; essayés dans l'ordre jusqu'au premier qui donne un dessin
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
