"""blender -b --factory-startup --python construire_roues.py -- <dossier_export_roues> <dossier_sortie> [paquet1 paquet2 ... | --tout]
Un .blend par roue (collection asset, matieres « un panneau » : textures cachees dedans, reglages dehors).
Le maillage principal de chaque paquet wheel_*_SF est lu (psk/pskx), les matieres sont retrouvees par nom dans les MIC exportes ;
une matiere qui contient a la fois WheelDiffuse et TireDiffuse est coupee en Jante / Pneu d'apres la partie entiere des UV."""
import bpy, os, sys, json, re, math
SC = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))) + r"\scripts"
exec(open(os.path.join(SC, "rl_voiture_auto.py"), encoding="utf-8").read())

args = sys.argv[sys.argv.index("--") + 1:]
EXPD, SORTIE = args[0], args[1]; PAQUETS = [a for a in args[2:] if not a.startswith("--") and not a.startswith("@")]
for _a in args[2:]:
    if _a.startswith("@"): PAQUETS += [l.strip() for l in open(_a[1:], encoding="utf-8") if l.strip()]
# jante / pneu : dans les maillages du jeu le pneu est decale de 1 (ou plus) en U dans la grille d'UV (mesure sur membrane, aftershock : les faces a u != 0 sont les plus eloignees
# de l'axe). Les roues sans aucun decalage (AlphaRim, Stello...) sont separees d'apres le rayon : le pneu est la partie la plus eloignee de l'axe (la roue tourne autour de Y).
RAYON_PNEU = 0.78
_fci = os.path.join(SC, "roues_cotes_inverses.txt")      # roues dont la règle géométrique se trompe de face (vérifié contre les miniatures le 2026-11-19)
COTES_INV = {l.strip() for l in open(_fci, encoding="utf-8")} if os.path.isfile(_fci) else set()
SANS_COUPE = {"wheel_chaingaing_sf"}      # roues vérifiées contre la miniature : pas de pneu séparé (8th Gear, 2026-11-20)
SANS_COUPE_ROUE = [False]
_fco = os.path.join(SC, "roues_corr.json")
CORR = json.load(open(_fco, encoding="utf-8")) if os.path.isfile(_fco) else {}
CANAL_C1 = ["Red"]; REMPL_ROUE = [None]
MIROIR_FORCE = {"wheel_gray_sf"}      # maillage exporté en miroir : texte du pneu « DIAVOLI » à l'envers (vérifié le 2026-11-19)
MAILLAGE_FORCE = {"wheel_controller_sf": "rear"}      # vérifié contre la miniature le 2026-11-19
EXCLU = re.compile(r"mirror|flipped|glow|flare|trail|attach|_fx|spinner|ring|_left|left_|_l$|hubcap_l|ghost", re.I)

# ---- noms officiels (items.json) : paquet -> (nom, qualite)
NOMS = {}; PRODUIT = {}      # PRODUIT : fiche du jeu de l'objet (un paquet peut en contenir plusieurs)
try:
    for it in json.load(open(os.environ.get("RL_TOOLS", "") + r"\telechargements\items.json", encoding="utf-8-sig"))["Items"]:
        if it.get("Slot") == os.environ.get("RL_SLOT", "Wheels") and it["AssetPackage"].lower() not in NOMS: NOMS[it["AssetPackage"].lower()] = (it["Product"], it.get("Quality", "")); PRODUIT[it["AssetPackage"].lower()] = it.get("AssetPath") or ""
except Exception as e:
    print("items.json illisible", e)

# ---- index global des textures exportees (nom -> chemin)
INDEX = {}
for dp in sorted(os.listdir(EXPD), key=lambda d: d.lower() not in {p.lower() for p in PAQUETS}):      # 2026-12-28 : ses propres images d'abord ; celles d'un objet fabriqué en même temps sont effacées dès qu'il est fini
    td = os.path.join(EXPD, dp, "Texture2D")
    try: fs_ = os.listdir(td)
    except OSError: continue
    for f in fs_:
        if f.lower().endswith(".tga"): INDEX.setdefault(f[:-4].lower(), os.path.join(td, f))

def png(nom, dossier_tex, srgb):
    if not nom: return None
    src = INDEX.get(nom.lower())
    if not src or not os.path.isfile(src) or os.path.getsize(src) < 200: return None
    os.makedirs(dossier_tex, exist_ok=True); dst = os.path.join(dossier_tex, os.path.basename(src)[:-4] + ".png")
    if not os.path.exists(dst):
        hdr = open(src, "rb").read(18); w = int.from_bytes(hdr[12:14], "little"); h = int.from_bytes(hdr[14:16], "little")
        if w < 2 or h < 2: return None
        im = bpy.data.images.load(src); im.alpha_mode = "CHANNEL_PACKED"; im.scale(w, h)
        im.filepath_raw = dst; im.file_format = "PNG"; im.save(); bpy.data.images.remove(im)
    im = bpy.data.images.load(dst, check_existing=True); im.alpha_mode = "CHANNEL_PACKED"
    im.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
    return im

def noms_matt(path):
    d = open(path, "rb").read(); ps = 0; out = []
    while ps + 32 <= len(d):
        nm = d[ps:ps + 20].split(b"\0")[0].decode("ascii", "replace"); fl, sz, ct = struct.unpack_from("<iii", d, ps + 20); ps += 32
        if nm == "MATT0000": out = [d[ps + i * sz:ps + i * sz + 64].split(b"\0")[0].decode("ascii", "replace") for i in range(ct)]
        ps += sz * ct
    return out

def trouver_mic(pkgdir, nom, prof=0):
    for sub in ("MaterialInstanceConstant", "Material3"):
        d = os.path.join(pkgdir, sub)
        if os.path.isdir(d):
            for f in os.listdir(d):
                if f.lower() == nom.lower() + ".props.txt":
                    if sub != "MaterialInstanceConstant": return {"parent": "", "tex": {}, "vec": {}, "sca": {}}
                    m = lire_mic(os.path.join(d, f))
                    # parent = un autre MIC du paquet (Air Jordan « _Mirrored » : seules les textures du pneu y sont, le reste vient du MIC parent)
                    pn = re.sub(r"'$", "", m.get("parent") or "").split(".")[-1]
                    if pn and prof < 4 and os.path.isfile(os.path.join(d, pn + ".props.txt")):
                        p = trouver_mic(pkgdir, pn, prof + 1)
                        if p:
                            for k in ("tex", "vec", "sca"): m[k] = {**p.get(k, {}), **{a: b for a, b in m.get(k, {}).items() if b is not None}}
                            m["parent"] = p.get("parent", "")
                    return m
    return None

def tex_roles(mic, pdir=None, inv=False):
    """inv : roue Inverted / Blackout (masques en plus : clés RGB / TireEmmisive, suffixe _M ; textures d'effet communes écartées). Réservé à elles : ailleurs ces règles faisaient empirer Starcade, Block Beat, Masamune (mesuré le 2026-11-18)."""
    t = mic["tex"] if mic else {}
    def g(*ks):
        for k in ks:
            if k in t: return t[k].split(".")[-1]
    rim = (g("WheelDiffuse", "RimDiffuse", "Diffuse", "WheelDiffuse2"), g("WheelNormal", "RimNormal", "Normal"), g(*(("WheelRGB", "RimEmmisive", "RimRGB", "Masks") + (("RGB",) if inv else ()))))
    tire = (g("TireDiffuse"), g("TireNormal"), g(*(("TireRGB", "TireEmmisive") if inv else ("TireRGB",))))
    if pdir and not rim[0] and not tire[0]:       # matiere parente non exportee : on devine d'apres les noms de textures du paquet
        td = os.path.join(pdir, "Texture2D")
        fs = [f[:-4] for f in os.listdir(td)] if os.path.isdir(td) else []
        fs = [f for f in fs if not re.search(r"thumb|blank|icon|matte|simple|logo|esport" + (r"|gradient|noise|distort|curv|fresnel" if inv else ""), f, re.I)]      # logos e-sport (ARMR : FCB_Diffuse pris pour la jante)
        fs.sort(key=lambda f: (not re.match(r"(rim|wheel|tire|tread|tyre)", f, re.I), f.lower()))      # noms « Rim_… / Wheel_… » d'abord   # textures d'effet communes (Universal_Noise, Gradient_D…) : jamais la couleur ni le masque
        def pick(pat, pool): return next((f for f in pool if re.search(pat, f, re.I)), None)
        tp = [f for f in fs if re.search(r"tire|tread|tyre", f, re.I)]; rp = [f for f in fs if f not in tp]
        # couleur : jamais une normale / un masque (Barbershop : « rim_barbershop_N » pris comme couleur -> roue rose, 82 roues le 2026-11-18)
        pasD = re.compile(r"normal|_n$|_n_|_nrm|_rgb|rgb$|mask|_e$|emis|_ao$|rough|spec|alpha", re.I)
        rD = [f for f in rp if not pasD.search(f)]; tD_ = [f for f in tp if not pasD.search(f)]
        rim = (rim[0] or pick(r"diffuse|_d$|_d_|albedo|color|rim|wheel", rD), rim[1] or pick(r"normal|_n$|_nrm", rp), rim[2] or (pick(r"_lines?$", rp) if inv else None) or pick(MASQ_INV if inv else r"_rgb|rgb_|mask", rp) or pick(r"_e$|emis", rp))      # masque RGB avant l'émissive (ARMR : Rim_Emissive pris à la place de Rim_RGB_Paintable)      # Inverted : « …_rgb_lines » = contours (A-Lister)
        tire = (tire[0] or pick(r"diffuse|_d$|_d_|albedo|color|tire|tread", tD_), tire[1] or pick(r"normal|_n$|_nrm", tp), tire[2] or pick(MASQ_INV if inv else r"_rgb|rgb_|mask", tp) or pick(r"_e$|emis", tp))
    return rim, tire

MASQ_INV = r"_rgb|rgb\d*$|mask|_m$|_e$|emis"
_DXT = {}
def normale_dxt5nm(img):
    """DXT5nm (format du jeu) : X dans l'alpha, R et B ~ 1. Une normale classique a l'alpha plein et B ~ 1 avec R ~ 0,5."""
    if img.name in _DXT: return _DXT[img.name]
    try:
        import numpy as np
        a = np.empty(len(img.pixels), dtype=np.float32); img.pixels.foreach_get(a); a = a.reshape(-1, 4)[::13]
        r = bool(a[:, 3].min() < 0.95 and a[:, 0].mean() > 0.8)
    except Exception:
        r = True
    _DXT[img.name] = r; return r

METAL_JEU = [None]
# zones peintes : couleur x texture du jeu x PEINT (essai x2 le 2026-11-18 : pas mieux en moyenne sur les 1 213 miniatures, blanchissait des étoiles -> x1)
PEINT = float(os.environ.get("RL_PEINT", "1.0"))
def _math(ng, op, a, b=None, clamp=False):
    n = ng.nodes.new("ShaderNodeMath"); n.operation = op; n.use_clamp = clamp
    for k, v in enumerate((a, b)):
        if v is None: continue
        if isinstance(v, (int, float)): n.inputs[k].default_value = float(v)
        else: ng.links.new(v, n.inputs[k])
    return n.outputs[0]
def _vmath(ng, op, a, b):
    n = ng.nodes.new("ShaderNodeVectorMath"); n.operation = op
    if isinstance(a, tuple): n.inputs[0].default_value = a
    else: ng.links.new(a, n.inputs[0])
    if op == "SCALE":
        if isinstance(b, (int, float)): n.inputs[3].default_value = b
        else: ng.links.new(b, n.inputs[3])
    else:
        if isinstance(b, tuple): n.inputs[1].default_value = b
        else: ng.links.new(b, n.inputs[1])
    return n.outputs[0]

# ---- familles de matériaux de roues du jeu (seuls les PARAMÈTRES sont cuits dans les paquets, pas les formules) :
# on reproduit leur logique d'après les noms et les valeurs par défaut lues dans les matériaux parents (2026-11-17).
# Masque RGB : R = couleur principale (CustomColor), G = accent (AccentColor), reste = texture du jeu.
# Reflet (= part de métal) : 1WheelReflectionBrightness x (R*2…CustomColor + G*3…Accent + reste*4…Diffuse).
DEFAUTS_FAM = {
    "MAT_Wheel_2Color_Simple": {"r1": 0.36, "c2": 1.0, "c3": 0.5, "c4": 0.75},
    "MAT_Wheel_Parent":        {"r1": 1.0,  "c2": 1.0, "c3": 0.5, "c4": 0.75},
    "MAT_Wheel_2Color":        {"r1": 0.36, "c2": 1.0, "c3": 0.5, "c4": 0.75},
    "MAT_Wheel_2Color_Advanced": {"r1": 0.36, "c2": 1.0, "c3": 0.5, "c4": 0.75},
}
def teinte_or(v):
    """RimColor x CustomColor quand les deux existent (Dieci-Oro : or pâle x or = vrai or), sinon l'une ou l'autre"""
    a, b = v.get("RimColor"), v.get("CustomColor")
    if a and b: return tuple(a[i] * b[i] for i in range(3))
    return tuple((a or b or (0.75, 0.75, 0.75, 1))[:3])

def fam_par(mic):
    return re.sub(r"'$", "", mic.get("parent", "") or "").split(".")[-1] if mic else ""

def famille_jante(mic):
    if not mic: return None
    par = re.sub(r"'$", "", mic.get("parent", "")).split(".")[-1] if mic.get("parent") not in ("", "None") else "None"
    sc_ = mic.get("sca", {})
    if par in DEFAUTS_FAM:
        d = dict(DEFAUTS_FAM[par])
        for k, n in (("r1", "1WheelReflectionBrightness"), ("c2", "2WheelCustomColorReflectionAmount"), ("c3", "3WheelAccentColorReflectionAmount"), ("c4", "4WheelDiffuseReflectionAmount")):
            if n in sc_: d[k] = sc_[n]
        d["mode"] = "2couleurs"; return d
    if par == "None" and "RimDiffuse" in mic.get("tex", {}):
        # roues « autonomes » (Dieci…) : vert du masque = zone chromée, teinte = CustomColor (ou RimColor), dose = ReflectionBrightness
        return {"mode": "chrome_vert", "r1": sc_.get("ReflectionBrightness", 0.75),
                "teinte": teinte_or(mic["vec"])}
    return None

def couverture(me, k, img):
    """part des coins de faces du matériau k où chaque canal R, G, B, A de img dépasse 0,5 (sur l'UV1)"""
    try:
        import numpy as np
        w, h = img.size; px = np.empty(w * h * 4, np.float32); img.pixels.foreach_get(px); px = px.reshape(h, w, 4)
        li = np.array([l for p in me.polygons if p.material_index == k for l in p.loop_indices])
        if not len(li): return None
        uv = np.empty(len(me.loops) * 2, np.float32); me.uv_layers["UVMap"].data.foreach_get("uv", uv); uv = uv.reshape(-1, 2)[li]; uv -= np.floor(uv)
        v = px[(uv[:, 1] * (h - 1)).astype(int), (uv[:, 0] * (w - 1)).astype(int)]
        return [float(x) for x in (v > 0.5).mean(0)]
    except Exception:
        return None

def canal_masque(img, couv=None):
    """canal qui porte les TRAITS lumineux : parmi R, G, B, A, celui qui a du dessin (écart-type) mais le moins de surface allumée
    (A-Lister Inverted : traits dans le vert, R vide ; Accelerace : contours dans le bleu). Sinon max(R,G,B)."""
    try:
        import numpy as np
        w, h = img.size; a = np.empty(w * h * 4, dtype=np.float32); img.pixels.foreach_get(a); a = a.reshape(h, w, 4)
        # « traits » = beaucoup de bords pour peu de surface : (|dx| + |dy|) / surface allumée (A-Lister : R = contours, G = fond plein)
        def trait(k):
            x = a[..., k]; m = float(x.mean())
            if not (0.01 < m < 0.6) or float(x.std()) < 0.08 or (couv is not None and couv[k] <= 0.03): return None      # couv : le canal doit toucher le maillage
            return float((np.abs(np.diff(x, axis=0)).mean() + np.abs(np.diff(x, axis=1)).mean()) / m)
        c = [(t, k) for k in range(4) for t in [trait(k)] if t is not None]
        return "RGBA"[max(c)[1]] if c else "MAX"
    except Exception:
        return "MAX"

def groupe_inverse(prefix, titre, M, N, coul, lumiere, poids_masque=1.0, couv=None):
    """roues « Inverted » / « Blackout » du jeu : corps noir, dessins du masque qui brillent dans UNE couleur (CustomColor, PaintColor…).
    Leur matériau parent n'est pas exporté : seule cette logique est reproduite (miniatures : roue noire, traits lumineux colorés)."""
    ng, gi, go = _new_car_group(prefix + " | " + titre)
    pl = ng.interface.new_panel("Couleurs"); ps = ng.interface.new_panel("Surface"); pe = ng.interface.new_panel("Lumière")
    _sock(ng, "Couleur lumière", "NodeSocketColor", coul, panel=pl); _sock(ng, "Couleur corps", "NodeSocketColor", (0.004, 0.004, 0.0045, 1), panel=pl)
    _sock(ng, "Force lumière", "NodeSocketFloat", lumiere, 0, 50, pe)
    _sock(ng, "Métal", "NodeSocketFloat", 0.0, 0, 1, ps, True); _sock(ng, "Rugosité", "NodeSocketFloat", 0.5, 0, 1, ps, True)
    _sock(ng, "BSDF", "NodeSocketShader", out=True)
    uv = _uv(ng, -1300, 0)
    b = ng.nodes.new("ShaderNodeBsdfPrincipled"); b.location = (500, 0); b.name = "Roue"
    ng.links.new(gi.outputs["Couleur corps"], b.inputs["Base Color"])
    b.inputs["Specular IOR Level"].default_value = 0.05     # corps noir mat comme sur les miniatures (sinon reflet gris du ciel)
    if M:
        tM = _tex(ng, uv, M, False, -1000, -700, "Masque lumière")
        ck = canal_masque(M, couv)
        if ck == "A": v = tM.outputs["Alpha"]
        else:
            sp = ng.nodes.new("ShaderNodeSeparateColor"); sp.location = (-700, -700); ng.links.new(tM.outputs["Color"], sp.inputs["Color"])
            v = sp.outputs["RGB".index(ck)] if ck in "RGB" else _math(ng, "MAXIMUM", _math(ng, "MAXIMUM", sp.outputs[0], sp.outputs[1]), sp.outputs[2])
            if ck in "RGB" and (REMPL_ROUE[0] if REMPL_ROUE[0] is not None else REMPL_INV) > 0:      # formes pleines des autres canaux en lueur faible (intérieur rouge sombre d'Accelerace Inverted)
                autres = [sp.outputs[k] for k in range(3) if "RGB"[k] != ck]
                v = _math(ng, "ADD", v, _math(ng, "MULTIPLY", _math(ng, "MAXIMUM", autres[0], autres[1]), REMPL_ROUE[0] if REMPL_ROUE[0] is not None else REMPL_INV), True)
        if poids_masque != 1.0: v = _math(ng, "MULTIPLY", v, poids_masque)
    else: v = None
    # bords lumineux (« EdgeEmissive », Fresnel du jeu) : contour des rayons qui brille comme sur les miniatures (A-Lister, Agasaya Inverted)
    lw = ng.nodes.new("ShaderNodeLayerWeight"); lw.location = (-700, -400); lw.inputs["Blend"].default_value = 0.5
    _sock(ng, "Bords lumineux", "NodeSocketFloat", BORD_INV, 0, 5, pe)
    bord = _math(ng, "MULTIPLY", _math(ng, "POWER", lw.outputs["Facing"], 4.0), gi.outputs["Bords lumineux"])
    v = bord if v is None else _math(ng, "ADD", v, bord, True)
    ng.links.new(_vmath(ng, "SCALE", gi.outputs["Couleur lumière"], v), b.inputs["Emission Color"])
    ng.links.new(gi.outputs["Force lumière"], b.inputs["Emission Strength"])
    if N:
        tN = _tex(ng, uv, N, False, -1000, -150, "Normale")
        if normale_dxt5nm(N):
            gn = _group(ng, "RL | Normale DXT5nm", -650, -150)
            ng.links.new(tN.outputs["Color"], gn.inputs["Couleur"]); ng.links.new(tN.outputs["Alpha"], gn.inputs["Alpha"]); ng.links.new(gn.outputs["Normale"], b.inputs["Normal"])
        else:
            nm = ng.nodes.new("ShaderNodeNormalMap"); nm.location = (-650, -150); nm.convention = os.environ.get("RL_CONV", "DIRECTX")
            ng.links.new(tN.outputs["Color"], nm.inputs["Color"]); ng.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    ng.links.new(gi.outputs["Rugosité"], b.inputs["Roughness"]); ng.links.new(gi.outputs["Métal"], b.inputs["Metallic"])
    go.location = (900, 0); ng.links.new(b.outputs["BSDF"], go.inputs["BSDF"])
    return ng

def teinte_miniature(chemin, zone=None):
    """teinte dominante des pixels vifs de la miniature officielle (roue Inverted dont le matériau ne donne pas sa couleur : elle est dans le parent, non exporté)"""
    if not os.path.isfile(chemin): return None
    try:
        import numpy as np
        im = bpy.data.images.load(chemin); a = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(a); bpy.data.images.remove(im)
        n = int(round(len(a) ** 0.5 / 2)); a = a.reshape(-1, 4); rgb = a[:, :3] * a[:, 3:4]; mx = rgb.max(1); sat = (mx - rgb.min(1)) / np.maximum(mx, 1e-4)
        w = np.where((sat > 0.35) & (mx > 0.25), sat * mx, 0)
        if zone:      # jante = centre de la miniature, pneu = couronne extérieure (la roue remplit l'image)
            side = int(round(len(a) ** 0.5)); yy, xx = np.mgrid[0:side, 0:side]; rr = (np.hypot(xx - side / 2, yy - side / 2) / (side / 2)).ravel()
            zm = (rr < 0.66) if zone == "jante" else ((rr > 0.78) & (rr < 0.97))
            if (w * zm).sum() >= 30: w = w * zm
        if zone:
            br = (mx > 0.45) & (zm if zone else True)
            if br.sum() > 200 and ((sat > 0.35) & br).sum() < 0.3 * br.sum(): return (1.0, 1.0, 1.0)      # zone surtout blanche (pneu d'Accelerace Inverted)
        if w.sum() < 50: return None
        c = (rgb * w[:, None]).sum(0) / w.sum(); c = c / max(c.max(), 1e-4)
        c = c ** 2.2      # pixels d'un PNG = sRGB ; la couleur d'émission est linéaire (sans ça, traits bleus d'A-Lister Inverted pâles)
        return tuple(float(x) for x in c / max(c.max(), 1e-4))
    except Exception:
        return None
LIB_ROUES = os.environ.get("RL_LIB_ROUES", os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "Roues"))

def groupe_fx(prefix, titre, D, N, M, peinture, peint, lum):
    """famille « Paintable » du jeu (FXlMaster, GoogieMaster, Membrane_SE, Petacio… : 51 roues) : masque Rim_Paint_RGB / Tire_Paint_RGB.
    Vert = zone peinte (PaintColor x Paint), bleu = zone lumineuse (PaintColor x Rim_Emissive / Tire_Emissive). Lu sur ANDR01D (lumières rouges)."""
    ng, gi, go = _new_car_group(prefix + " | " + titre)
    pl = ng.interface.new_panel("Couleurs"); ps = ng.interface.new_panel("Surface"); pe = ng.interface.new_panel("Lumière")
    _sock(ng, "Couleur peinture", "NodeSocketColor", peinture, panel=pl); _sock(ng, "Peinture", "NodeSocketFloat", peint, 0, 1, pl, True)
    _sock(ng, "Force lumière", "NodeSocketFloat", lum, 0, 50, pe)
    _sock(ng, "Métal", "NodeSocketFloat", 0.5, 0, 1, ps, True); _sock(ng, "Rugosité", "NodeSocketFloat", 0.3, 0, 1, ps, True)
    _sock(ng, "BSDF", "NodeSocketShader", out=True)
    uv = _uv(ng, -1300, 0)
    b = ng.nodes.new("ShaderNodeBsdfPrincipled"); b.location = (500, 0); b.name = "Roue"
    base = _tex(ng, uv, D, True, -1000, 300, "Diffuse").outputs["Color"] if D else None
    if base is None:
        rg = ng.nodes.new("ShaderNodeRGB"); rg.outputs[0].default_value = (0.35, 0.35, 0.37, 1); base = rg.outputs[0]
    if M:
        tM = _tex(ng, uv, M, False, -1000, -700, "Masque peinture")
        sp = ng.nodes.new("ShaderNodeSeparateColor"); sp.location = (-700, -700); ng.links.new(tM.outputs["Color"], sp.inputs["Color"])
        mx = ng.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.location = (-300, 300)
        ng.links.new(_math(ng, "MULTIPLY", sp.outputs["Green"], gi.outputs["Peinture"]), mx.inputs["Factor"])
        ng.links.new(base, mx.inputs[6]); ng.links.new(gi.outputs["Couleur peinture"], mx.inputs[7]); base = mx.outputs[2]
        ng.links.new(_vmath(ng, "SCALE", gi.outputs["Couleur peinture"], sp.outputs["Blue"]), b.inputs["Emission Color"])
        ng.links.new(gi.outputs["Force lumière"], b.inputs["Emission Strength"])
    ng.links.new(base, b.inputs["Base Color"])
    if N:
        tN = _tex(ng, uv, N, False, -1000, -150, "Normale")
        if normale_dxt5nm(N):
            gn = _group(ng, "RL | Normale DXT5nm", -650, -150)
            ng.links.new(tN.outputs["Color"], gn.inputs["Couleur"]); ng.links.new(tN.outputs["Alpha"], gn.inputs["Alpha"]); ng.links.new(gn.outputs["Normale"], b.inputs["Normal"])
        else:
            nm = ng.nodes.new("ShaderNodeNormalMap"); nm.location = (-650, -150); nm.convention = os.environ.get("RL_CONV", "DIRECTX")
            ng.links.new(tN.outputs["Color"], nm.inputs["Color"]); ng.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    ng.links.new(gi.outputs["Rugosité"], b.inputs["Roughness"]); ng.links.new(gi.outputs["Métal"], b.inputs["Metallic"])
    go.location = (900, 0); ng.links.new(b.outputs["BSDF"], go.inputs["BSDF"])
    return ng
def lumiere_fx(ng, M, coul, force, canal="Blue"):
    """ajoute au matériau la lumière de la famille Paintable : bleu du masque Rim_Paint_RGB x PaintColor (lumières rouges d'ANDR01D, anneau cyan de 3-Lobe Infinite)"""
    b = ng.nodes["Roue"]; gi = [n for n in ng.nodes if n.type == "GROUP_INPUT"][0]
    pe = next((it for it in ng.interface.items_tree if it.item_type == "PANEL" and it.name == "Lumière"), None)
    _sock(ng, "Couleur lumière FX", "NodeSocketColor", coul, panel=pe); _sock(ng, "Force lumière FX", "NodeSocketFloat", force, 0, 50, pe)
    gi = [n for n in ng.nodes if n.type == "GROUP_INPUT"][0]
    uv = next((n for n in ng.nodes if n.type == "UVMAP"), None) or _uv(ng, -1300, -1000)
    t = _tex(ng, uv, M, False, -1000, -1000, "Masque lumière FX")
    sp = ng.nodes.new("ShaderNodeSeparateColor"); sp.location = (-700, -1000); ng.links.new(t.outputs["Color"], sp.inputs["Color"])
    em = _vmath(ng, "SCALE", gi.outputs["Couleur lumière FX"], _math(ng, "MULTIPLY", sp.outputs[canal], gi.outputs["Force lumière FX"]))
    old = next((l.from_socket for l in ng.links if l.to_socket == b.inputs["Emission Color"]), None)
    if old is not None:      # lumière déjà présente : on ajoute (force existante appliquée à l'ancienne)
        olds = next((l.from_socket for l in ng.links if l.to_socket == b.inputs["Emission Strength"]), None)
        prev = _vmath(ng, "SCALE", old, olds) if olds is not None else old
        em = _vmath(ng, "ADD", prev, em)
    ng.links.new(em, b.inputs["Emission Color"]); b.inputs["Emission Strength"].default_value = 1.0
    for l in list(ng.links):
        if l.to_socket == b.inputs["Emission Strength"]: ng.links.remove(l)
PNEU_ADD = float(os.environ.get("RL_PNEU_ADD", "0.5")); PNEU_ADD_MAX = float(os.environ.get("RL_PNEU_ADD_MAX", "0.1")); PNEU_TC_DEF = float(os.environ.get("RL_PNEU_TC_DEF", "0.02")); PNEU_TCB_DEF = float(os.environ.get("RL_PNEU_TCB_DEF", "2"))
SANS_COUPE_RAYON = os.environ.get("RL_SANS_COUPE_RAYON", "0") == "1"      # essai global non concluant (20 mieux / 23 pire sur 85 roues)
PNEU_DM = float(os.environ.get("RL_PNEU_DM", "1.6")); PNEU_D = float(os.environ.get("RL_PNEU_D", "1.2")); PNEU_M = float(os.environ.get("RL_PNEU_M", "1.55"))
E_LUM = float(os.environ.get("RL_E_LUM", "2.0"))
# effets animés du jeu absents des paquets, reproduits d'après la miniature : (texture du paquet, canal, rayon min, rayon max, répétitions)
EFFETS = {"wheel_proto10_sf": ("HexProto_RGB_03_T", "Green", 0.10, 0.45, 9.0)}      # ARA-51 : grille hexagonale cyan au centre
def effet_projete(ng, img, canal, coul, r0, r1, rep_, rayon, force=2.0):
    """grille projetée de face (coordonnées objet X/Z) sur l'anneau r0..r1 du rayon de la roue, en lumière"""
    b = ng.nodes["Roue"]
    tc = ng.nodes.new("ShaderNodeTexCoord"); sx = ng.nodes.new("ShaderNodeSeparateXYZ"); ng.links.new(tc.outputs["Object"], sx.inputs[0])
    cx = ng.nodes.new("ShaderNodeCombineXYZ"); ng.links.new(sx.outputs["X"], cx.inputs[0]); ng.links.new(sx.outputs["Z"], cx.inputs[1])
    uv = _vmath(ng, "SCALE", cx.outputs[0], rep_ / max(rayon, 1e-4))
    t = ng.nodes.new("ShaderNodeTexImage"); t.image = img; t.extension = "REPEAT"; img.colorspace_settings.name = "Non-Color"; ng.links.new(uv, t.inputs["Vector"])
    sp = ng.nodes.new("ShaderNodeSeparateColor"); ng.links.new(t.outputs["Color"], sp.inputs[0])
    r = _math(ng, "DIVIDE", _vmath_len(ng, cx.outputs[0]), rayon)
    m = _math(ng, "MULTIPLY", _math(ng, "GREATER_THAN", r, r0), _math(ng, "LESS_THAN", r, r1))
    em = _vmath(ng, "SCALE", tuple(coul[:3]), _math(ng, "MULTIPLY", _math(ng, "MULTIPLY", sp.outputs[canal], m), force))
    old = next((l.from_socket for l in ng.links if l.to_socket == b.inputs["Emission Color"]), None)
    if old is not None:
        olds = next((l.from_socket for l in ng.links if l.to_socket == b.inputs["Emission Strength"]), None)
        em = _vmath(ng, "ADD", _vmath(ng, "SCALE", old, olds) if olds is not None else old, em)
        for l in list(ng.links):
            if l.to_socket == b.inputs["Emission Strength"]: ng.links.remove(l)
    ng.links.new(em, b.inputs["Emission Color"]); b.inputs["Emission Strength"].default_value = 1.0
def uv_ilots(me, k):
    """UV « Ilots » : pour les faces du matériau k, position relative au centre de leur îlot (plan X/Z, rayon de l'îlot = 1)"""
    import bmesh
    nom = "Ilots"
    if nom not in me.uv_layers: me.uv_layers.new(name=nom)
    bm = bmesh.new(); bm.from_mesh(me); lay = bm.loops.layers.uv[nom]
    faces = [f for f in bm.faces if f.material_index == k]; vu = set()
    for f0 in faces:
        if f0.index in vu: continue
        pile = [f0]; ilot = []
        vu.add(f0.index)
        while pile:
            f = pile.pop(); ilot.append(f)
            for e in f.edges:
                for g in e.link_faces:
                    if g.material_index == k and g.index not in vu: vu.add(g.index); pile.append(g)
        vs = {v for f in ilot for v in f.verts}
        cx = sum(v.co.x for v in vs) / len(vs); cz = sum(v.co.z for v in vs) / len(vs)
        R = max(((v.co.x - cx) ** 2 + (v.co.z - cz) ** 2) ** 0.5 for v in vs) or 1.0
        for f in ilot:
            for l in f.loops: l[lay].uv = ((l.vert.co.x - cx) / R, (l.vert.co.z - cz) / R)
    bm.to_mesh(me); bm.free(); return nom
def _vmath_len(ng, v):
    n = ng.nodes.new("ShaderNodeVectorMath"); n.operation = "LENGTH"; ng.links.new(v, n.inputs[0]); return n.outputs["Value"]
FX_LUM = float(os.environ.get("RL_FX_LUM", "0.7")); FX_PEINT = float(os.environ.get("RL_FX_PEINT", "0.0")); FX_METAL = float(os.environ.get("RL_FX_METAL", "0.5"))

INVERSE = re.compile(r"invert|blackout|hatch|blade_effect", re.I)
DEC_ROUES = os.path.join(os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "decrypte_roues")      # paquets déchiffrés (couleurs de sommets)
NOM_ROUE = [""]      # nom de la roue en cours (« … Inverted » : tous ses matériaux sans diffuse déclarée passent en lumière)
COUL_INV = ("CustomColor", "PaintColor", "MainColor", "Color", "GreyscaleColor", "OutlineColor", "FadeColor", "SecondaryColor")
def est_inverse(mic, matnom):
    # Inverted / Blackout : le matériau ne déclare aucune diffuse -> une « couleur » devinée dans le paquet est en fait un masque de lumière (Wheel_Maxis_D1 de Glaive)
    if mic is None: return False
    if NOM_ROUE[0]: return True      # roue « … Inverted » : toute la roue en lumière (Agasaya Inverted : diffuse Tondi déclarée mais miniature noire et bleue)
    return bool(INVERSE.search(fam_par(mic) + " " + matnom)) and not diffuse_declaree(mic)
def rim_decl(mic):
    return any(k_ in mic["tex"] for k_ in ("WheelRGB", "RimRGB", "Masks", "RimEmmisive"))
def diffuse_declaree(mic):
    return any(k_ in mic["tex"] for k_ in ("WheelDiffuse", "RimDiffuse", "Diffuse", "TireDiffuse", "WheelDiffuse2"))
BORD_INV = float(os.environ.get("RL_BORD_INV", "0.0")); REMPL_INV = float(os.environ.get("RL_REMPL_INV", "0.0"))
LUM_INV = float(os.environ.get("RL_LUM_INV", "1.0")); CANAL_INV = os.environ.get("RL_CANAL_INV", "R")

def groupe_roue(prefix, titre, D, N, M, c1, c2, metal=0.55, rug=0.35, pneu=False, lumiere=2.0, fam=None, gain=1.0, reste=None, pale=False, ajout=None):
    ng, gi, go = _new_car_group(prefix + " | " + titre)
    pl = ng.interface.new_panel("Couleurs"); ps = ng.interface.new_panel("Surface"); pe = ng.interface.new_panel("Lumière")
    _sock(ng, "Couleur principale", "NodeSocketColor", c1, panel=pl); _sock(ng, "Couleur accent", "NodeSocketColor", c2, panel=pl)
    _sock(ng, "Couleur lumière", "NodeSocketColor", (1, 1, 1, 1), panel=pe)      # teinte des LED (multiplie les couleurs de la texture du jeu)
    _sock(ng, "Force lumière", "NodeSocketFloat", lumiere, 0, 50, pe)
    _sock(ng, "Métal", "NodeSocketFloat", metal, 0, 1, ps, True); _sock(ng, "Rugosité", "NodeSocketFloat", rug, 0, 1, ps, True)
    _sock(ng, "BSDF", "NodeSocketShader", out=True)
    uv = _uv(ng, -1300, 0)
    b = ng.nodes.new("ShaderNodeBsdfPrincipled"); b.location = (500, 0); b.name = "Roue"
    if pneu: b.inputs["IOR"].default_value = 1.0          # pneu : avec l'IOR 1,5 il ressortait gris (reflet) ; réglé sur ses tests le 2026-11-17
    tD = _tex(ng, uv, D, True, -1000, 300, "Diffuse")
    base = tD.outputs["Color"] if D else None
    if not D:
        b.inputs["Base Color"].default_value = (0.35, 0.35, 0.37, 1)
        if pneu: ng.links.new(gi.outputs["Couleur principale"], b.inputs["Base Color"])      # pneu sans diffuse : sa couleur (TireColor) reste reglable
    if M:
        tM = _tex(ng, uv, M, False, -1000, -700, "Masque RGB")
        sp = ng.nodes.new("ShaderNodeSeparateColor"); sp.location = (-700, -700); ng.links.new(tM.outputs["Color"], sp.inputs["Color"])
        if base is None and not pneu:      # jante sans texture couleur : gris neutre, pour que la peinture du masque s'applique quand même (pales rouges de Cephalopod)
            rg = ng.nodes.new("ShaderNodeRGB"); rg.location = (-1000, 300); rg.outputs[0].default_value = (0.5, 0.5, 0.5, 1); rg.label = "Gris neutre"; base = rg.outputs[0]
        base_tex = base
        if base is not None:
            m1 = ng.nodes.new("ShaderNodeMix"); m1.data_type = "RGBA"; m1.blend_type = "MULTIPLY"; m1.location = (-300, 350)
            if pneu: m1.inputs["Factor"].default_value = 1.0
            elif CANAL_C1[0].startswith("VC"):      # zone peinte portée par les couleurs de sommets du maillage (Aether : étoile rouge = bleu des sommets)
                va = ng.nodes.new("ShaderNodeVertexColor"); va.layer_name = "Couleurs jeu"; spv = ng.nodes.new("ShaderNodeSeparateColor"); ng.links.new(va.outputs["Color"], spv.inputs[0])
                ng.links.new(spv.outputs[{"R": "Red", "G": "Green", "B": "Blue"}[CANAL_C1[0][-1]]], m1.inputs["Factor"])
            else: ng.links.new(sp.outputs[CANAL_C1[0]], m1.inputs["Factor"])
            ng.links.new(base, m1.inputs[6])
            if pneu and reste is not None:     # pneu 2 couleurs (8th Gear) : zone rouge = TireCustomColor, reste = teinte du pneu
                _sock(ng, "Couleur pneu", "NodeSocketColor", reste, panel=pl)
                m0 = ng.nodes.new("ShaderNodeMix"); m0.data_type = "RGBA"; m0.location = (-550, 450)
                ng.links.new(sp.outputs["Red"], m0.inputs["Factor"]); ng.links.new(gi.outputs["Couleur pneu"], m0.inputs[6]); ng.links.new(gi.outputs["Couleur principale"], m0.inputs[7])
                ng.links.new(m0.outputs[2], m1.inputs[7])
            else: ng.links.new(_vmath(ng, "SCALE", gi.outputs["Couleur principale"], PEINT) if not pneu else gi.outputs["Couleur principale"], m1.inputs[7])
            m2 = ng.nodes.new("ShaderNodeMix"); m2.data_type = "RGBA"; m2.blend_type = "MULTIPLY"; m2.location = (-50, 350)
            ng.links.new(sp.outputs["Green"], m2.inputs["Factor"]); ng.links.new(m1.outputs[2], m2.inputs[6]); ng.links.new(_vmath(ng, "SCALE", gi.outputs["Couleur accent"], PEINT) if not pneu else gi.outputs["Couleur accent"], m2.inputs[7])
            base = m2.outputs[2]
            if not pneu and fam:
                M_ = lambda op, a=None, b=None, clamp=False: _math(ng, op, a, b, clamp)
                if fam["mode"] == "2couleurs":
                    reste = M_("SUBTRACT", M_("SUBTRACT", 1.0, sp.outputs["Red"]), sp.outputs["Green"], True)
                    amt = M_("MULTIPLY", fam["r1"], M_("ADD", M_("ADD", M_("MULTIPLY", sp.outputs["Red"], fam["c2"]), M_("MULTIPLY", sp.outputs["Green"], fam["c3"])), M_("MULTIPLY", reste, fam["c4"])), True)
                    # couleur du métal : principale / accent / texture selon les zones
                    vc = lambda op, a, b: _vmath(ng, op, a, b)
                    # zone ACCENT : reflet à pleine luminosité de sa teinte (accent gris 0,07 x reflet 2 = chrome argent sur OEM+) ;
                    # couleur principale et texture du jeu telles quelles (face noire de la 8-Ball = couleur principale 0,055)
                    def plein_(sock):
                        spc = ng.nodes.new("ShaderNodeSeparateColor"); ng.links.new(sock, spc.inputs[0])
                        mxc = M_("MAXIMUM", M_("MAXIMUM", spc.outputs[0], spc.outputs[1]), spc.outputs[2])
                        return vc("SCALE", sock, M_("DIVIDE", 0.9, M_("MAXIMUM", mxc, 0.05)))
                    col = vc("ADD", vc("ADD", vc("SCALE", gi.outputs["Couleur principale"], sp.outputs["Red"]), vc("SCALE", plein_(gi.outputs["Couleur accent"]), sp.outputs["Green"])), vc("SCALE", base_tex, reste))
                else:
                    amt = M_("MULTIPLY", sp.outputs["Green"], max(0.0, min(1.0, fam["r1"] / 0.75)), True)
                    col = None; tcol = tuple(fam["teinte"]) + (1,)
                mx3 = ng.nodes.new("ShaderNodeMix"); mx3.data_type = "RGBA"; mx3.location = (250, 350); mx3.label = "Métal du jeu (reflet)"
                ng.links.new(amt, mx3.inputs["Factor"]); ng.links.new(base, mx3.inputs[6])
                if col is not None: ng.links.new(col, mx3.inputs[7])
                else: mx3.inputs[7].default_value = tcol
                base = mx3.outputs[2]
                METAL_JEU[0] = amt
        em = ng.nodes.new("ShaderNodeMix"); em.data_type = "RGBA"; em.blend_type = "MULTIPLY"; em.location = (-100, -700); em.inputs["Factor"].default_value = 1.0
        # lumière : zone bleue du masque x couleurs de la texture du jeu (anneau cyan de 8th Gear…) x « Couleur lumière » (réglable)
        if pneu:      # pneu : lumière teintée par l'accent là où le vert du masque recouvre le bleu (dents cyan de 8th Gear, blanches avant)
            ea = ng.nodes.new("ShaderNodeMix"); ea.data_type = "RGBA"; ea.location = (-300, -850); ea.inputs[6].default_value = (1, 1, 1, 1)
            ng.links.new(sp.outputs["Green"], ea.inputs["Factor"]); ng.links.new(gi.outputs["Couleur accent"], ea.inputs[7])
            eb = ng.nodes.new("ShaderNodeVectorMath"); eb.operation = "SCALE"; ng.links.new(ea.outputs[2], eb.inputs[0]); ng.links.new(sp.outputs["Blue"], eb.inputs[3])
            ng.links.new(eb.outputs[0], em.inputs[6])
        else: ng.links.new(sp.outputs["Blue"], em.inputs[6])
        if D:
            em2 = ng.nodes.new("ShaderNodeMix"); em2.data_type = "RGBA"; em2.blend_type = "MULTIPLY"; em2.location = (100, -700); em2.inputs["Factor"].default_value = 1.0
            ng.links.new(base_tex if M else tD.outputs["Color"], em2.inputs[6]); ng.links.new(gi.outputs["Couleur lumière"], em2.inputs[7])
            ng.links.new(em2.outputs[2], em.inputs[7])
        else: ng.links.new(gi.outputs["Couleur lumière"], em.inputs[7])
        ng.links.new(em.outputs[2], b.inputs["Emission Color"]); ng.links.new(gi.outputs["Force lumière"], b.inputs["Emission Strength"])
    if base is not None and gain != 1.0: base = _vmath(ng, "SCALE", base, gain)
    if base is not None and ajout is not None:      # pneu : TireColor x TireColorBrightness AJOUTÉ (10-Senz : texture noire + 0,02 x 9 = gris 0,18 de la miniature)
        _sock(ng, "Gris du pneu", "NodeSocketColor", ajout, panel=pl)
        base = _vmath(ng, "ADD", base, gi.outputs["Gris du pneu"])
    if base is not None: ng.links.new(base, b.inputs["Base Color"])
    if N:
        tN = _tex(ng, uv, N, False, -1000, -150, "Normale")
        if normale_dxt5nm(N):
            gn = _group(ng, "RL | Normale DXT5nm", -650, -150)
            ng.links.new(tN.outputs["Color"], gn.inputs["Couleur"]); ng.links.new(tN.outputs["Alpha"], gn.inputs["Alpha"]); ng.links.new(gn.outputs["Normale"], b.inputs["Normal"])
        else:      # normale classique (RGB, alpha plein : ex. Tire_Falcon_T2_Normal) : décodée en DXT5nm, ses reliefs penchaient en sens inverse sur les 2 moitiés miroir du pneu -> coupure visible
            # convention Unreal = DirectX (vert vers le bas) : option du nœud Normal Map, sinon une ligne reste visible à la jonction des moitiés miroir
            nm = ng.nodes.new("ShaderNodeNormalMap"); nm.location = (-650, -150); nm.convention = os.environ.get("RL_CONV", "DIRECTX")
            ng.links.new(tN.outputs["Color"], nm.inputs["Color"])
            ng.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    ng.links.new(gi.outputs["Rugosité"], b.inputs["Roughness"])
    if METAL_JEU[0] is not None:       # métal = part de reflet voulue par le jeu x ton curseur « Métal » (0,85)
        ng.links.new(_math(ng, "MULTIPLY", METAL_JEU[0], gi.outputs["Métal"]), b.inputs["Metallic"]); METAL_JEU[0] = None
    else: ng.links.new(gi.outputs["Métal"], b.inputs["Metallic"])
    go.location = (900, 0); ng.links.new(b.outputs["BSDF"], go.inputs["BSDF"])
    return ng

def extras_psk(path):
    """2e jeu d'UV (EXTRAUVS0) et couleurs de sommets (VERTEXCOLOR) du psk, par sommet VTXW. 179 roues ont un UV2, 448 des couleurs
    (A-Lister Inverted : contours des rayons sur l'UV2). Avant le 2026-11-19 l'import les ignorait."""
    dd = open(path, "rb").read(); ps = 0; ch = {}
    while ps + 32 <= len(dd):
        nm = dd[ps:ps + 20].split(b"\0")[0].decode("ascii", "replace"); fl, sz, ct = struct.unpack_from("<iii", dd, ps + 20); ps += 32; ch[nm] = (ps, sz, ct); ps += sz * ct
    uv2 = vc = None
    if "EXTRAUVS0" in ch and ch["EXTRAUVS0"][2]:
        p, sz, c = ch["EXTRAUVS0"]; uv2 = [struct.unpack_from("<ff", dd, p + i * sz) for i in range(c)]
    if "VERTEXCOLOR" in ch and ch["VERTEXCOLOR"][2]:
        p, sz, c = ch["VERTEXCOLOR"]; vc = [struct.unpack_from("<4B", dd, p + i * sz) for i in range(c)]
    return uv2, vc

def maillage_roue(nom, P, W, F, nmat, coupes, deja_droitier=False, uv2=None, vc=None):
    """coupes = ensemble d'indices de matiere a couper en jante/pneu. Renvoie (mesh, [(indice_matiere, role)]).
    deja_droitier : les .pskx (maillages statiques) d'UModel sont DÉJÀ dans le repère de Blender ; les retourner en Y donnait une roue
    en miroir (« 10 » lu « 01 » sur 10th Birthday, et le relief inversé). Seuls les .psk (squelettiques) sont à retourner."""
    sy = 1.0 if deja_droitier else -1.0
    bm = bmesh.new(); vv = [bm.verts.new((x * ECH, sy * y * ECH, z * ECH)) for x, y, z in P]
    uvl = bm.loops.layers.uv.new("UVMap"); slots = []
    uvl2 = bm.loops.layers.uv.new("UV2") if uv2 else None
    vcl = bm.loops.layers.color.new("Couleurs jeu") if vc else None
    rmax = max((math.hypot(x, z) for x, y, z in P), default=1.0) or 1.0
    decale = any(math.floor(sum(W[k][2] for k in (w0, w1, w2)) / 3) != 0 for w0, w1, w2, mi, aux, sg in F if mi in coupes)
    # Sans décalage d'UV : le pneu est en général un ÎLOT de géométrie à part (Dieci : îlot de 71 % à 100 % du rayon, toutes les
    # pièces de jante s'arrêtent à 71 %). On classe donc îlot par îlot ; trier face par face au rayon donnait une coupure en dents de scie.
    ilot_pneu = None
    if coupes:      # îlots d'abord, même quand les UV sont décalées (OEM+, Dieci-Oro, Fulltime : le décalage sert aussi à répéter des pièces de jante)
        par = list(range(len(P)))
        def fd(x):
            while par[x] != x: par[x] = par[par[x]]; x = par[x]
            return x
        for w0, w1, w2, mi, aux, sg in F:
            r0 = fd(W[w0][0]); par[fd(W[w1][0])] = r0; par[fd(W[w2][0])] = r0
        ext = {}
        for i, (x, y, z) in enumerate(P):
            r = math.hypot(x, z) / rmax; k = fd(i); lo, hi = ext.get(k, (9.0, 0.0)); ext[k] = (min(lo, r), max(hi, r))
        nf_ = {}
        for w0, w1, w2, mi, aux, sg in F: k_ = fd(W[w0][0]); nf_[k_] = nf_.get(k_, 0) + 1
        seuil_ = 0.05 * len(F)          # les petites pièces (pointes de Scorpion Kombat…) restent de la jante
        pneus = {k for k, (lo, hi) in ext.items() if hi >= 0.9 and lo >= 0.5 and nf_.get(k, 0) >= seuil_}
        if pneus and len(pneus) < len(ext): ilot_pneu = lambda w0: fd(W[w0][0]) in pneus
    # ni UV décalées ni îlot de pneu au bord : pas de vrai pneu séparé, la roue entière reste en matériau de jante
    # (8th Gear : blocs extérieurs = jante, CustomColor brun ; le découpage au rayon les peignait en accent cyan du pneu)
    if coupes and not decale and ilot_pneu is None and (SANS_COUPE_RAYON or SANS_COUPE_ROUE[0]): coupes = set()
    for w0, w1, w2, mi, aux, sg in F:
        ws = [W[w2], W[w1], W[w0]] if deja_droitier else [W[w0], W[w1], W[w2]]          # faces tournées vers l'extérieur (2026-12-24 : OEM+, Revenant et Ball-Life Holographic étaient à l'envers)
        try: f = bm.faces.new([vv[w[0]] for w in ws])
        except ValueError: continue
        mi = min(mi, max(nmat - 1, 0)); role = "plein"; du = dv = 0.0
        if mi in coupes:
            cu = sum(w[2] for w in ws) / 3; cv = sum(w[3] for w in ws) / 3
            du, dv = math.floor(cu), math.floor(cv)
            if ilot_pneu is not None: role = "pneu" if ilot_pneu(w0) else "jante"
            elif decale: role = "pneu" if du != 0 else "jante"
            else: role = "pneu" if sum(math.hypot(P[w[0]][0], P[w[0]][2]) for w in ws) / 3 >= RAYON_PNEU * rmax else "jante"
        key = (mi, role)
        if key not in slots: slots.append(key)
        f.material_index = slots.index(key)
        wi = [w2, w1, w0] if deja_droitier else [w0, w1, w2]
        for loop, w, k_ in zip(f.loops, ws, wi):
            loop[uvl].uv = (w[2] - du, 1.0 - (w[3] - dv))
            if uvl2 is not None and k_ < len(uv2): loop[uvl2].uv = (uv2[k_][0], 1.0 - uv2[k_][1])
            if vcl is not None and k_ < len(vc): b_, g_, r_, a_ = vc[k_]; loop[vcl] = (r_ / 255, g_ / 255, b_ / 255, a_ / 255)
    me = bpy.data.meshes.new(nom); bm.to_mesh(me); bm.free()
    for p in me.polygons: p.use_smooth = True
    return me, slots

def construire(pkg):
    stem = pkg; pdir = os.path.join(EXPD, stem)
    cand = []
    for sub in ("SkeletalMesh3", "StaticMesh3"):
        d = os.path.join(pdir, sub)
        if os.path.isdir(d): cand += [os.path.join(d, f) for f in os.listdir(d) if f.lower().endswith((".psk", ".pskx"))]
    if not cand: return {"code": stem, "etat": "pas de mesh"}
    bons = [c for c in cand if not EXCLU.search(os.path.basename(c))] or cand
    mesh = max(bons, key=os.path.getsize)
    # maillage montré par la miniature quand le paquet en a deux (ABXY : boutons colorés sur « rear », croix directionnelle sur l'autre)
    f_ = MAILLAGE_FORCE.get(stem.lower()) or os.environ.get("RL_MAILLAGE_" + stem.lower())
    if f_: mesh = next((c for c in cand if f_.lower() in os.path.basename(c).lower()), mesh)
    nom, qual = NOMS.get(stem.lower() + ".upk", (re.sub(r"_SF$", "", re.sub(r"^wheel_", "", stem, flags=re.I), flags=re.I), ""))
    label = re.sub(r'[<>:"/\\|?*]', "", "%s (%s)" % (nom, stem)); dossier = os.path.join(SORTIE, label); os.makedirs(dossier, exist_ok=True)
    cible = os.path.join(dossier, label + ".blend")
    bpy.ops.wm.read_factory_settings(use_empty=True); build_groups()
    AVANT_JEU = {d_: {x.name for x in getattr(bpy.data, d_)} for d_ in ("materials", "meshes", "node_groups", "images")}
    P, W, F, nmat, _ = lire_psk(mesh)
    if not P or not F: return {"code": stem, "etat": "mesh vide"}
    mm = noms_matt(mesh) or ["?"]; NOM_ROUE[0] = nom if re.search(r"invert", nom, re.I) else ""
    mics = [trouver_mic(pdir, n) for n in mm]
    coupes = set()
    for i, mic in enumerate(mics):
        rim, tire = tex_roles(mic, pdir, inv=est_inverse(mic, mm[i]))
        # le pneu est une matiere a part des qu'il a UNE texture (diffuse, normale ou RGB) : beaucoup de roues n'ont que TireNormal + TireRGB, sans TireDiffuse
        if mic and any(rim) and any(tire) and rim != tire: coupes.add(i)
    uv2, vc = extras_psk(mesh); SANS_COUPE_ROUE[0] = stem.lower() in SANS_COUPE
    rmax_m = max((math.hypot(x, z) for x, y, z in P), default=1.0) * ECH      # rayon de la roue dans le repère de l'objet
    droit = not (os.environ.get("RL_MIROIR_" + stem.lower()) or stem.lower() in MIROIR_FORCE)
    tdir = dossier + "\\textures"; nb_tex = 0; jeu = {}
    # matériaux du jeu (2026-12-23) : les vrais calculs de Rocket League ; au premier souci, toute la roue repart sur l'ancienne méthode ci-dessous. RL_SHADERS_JEU=0 : tout à l'ancienne.
    try:
        if SC not in sys.path: sys.path.insert(0, SC)
        import shaders_roues
        if not shaders_roues.recettes(stem): raise LookupError("pas de recette")
        me, jeu = shaders_roues.construire(stem, nom, pdir, os.path.join(DEC_ROUES, stem + ".upk"), PRODUIT.get(stem.lower() + ".upk"), EXP_COMMUN, tdir, image, ECH, secours=mesh)
        slots = [(k_, "jeu") for k_ in range(len(jeu["faits"]))]; nb_tex = len([x for x in bpy.data.images if x.get("rl_jeu")])
    except Exception as e_:
        jeu = {"ancienne_methode": ("%s" % e_)[:200]}
        for d_ in ("materials", "meshes", "node_groups", "images"):      # ce qui a été commencé (jamais les groupes communs)
            for n_ in [x.name for x in getattr(bpy.data, d_)]:
                if n_ not in AVANT_JEU[d_]: x = getattr(bpy.data, d_); x.remove(x[n_])
    if "faits" not in jeu: me, slots = maillage_roue(nom, P, W, F, nmat, coupes, deja_droitier=droit, uv2=uv2, vc=vc)   # psk ET pskx : déjà dans le repère de Blender (« 10 » lisible sur 10th Birthday)
    for k, (mi, role) in enumerate(slots if "faits" not in jeu else []):
        mic = mics[mi] if mi < len(mics) else None; matnom = mm[mi] if mi < len(mm) else "?"
        v = mic["vec"] if mic else {}
        c1 = (v.get("CustomColor", (0.8, 0.8, 0.8, 1))[:3]) + (1,); c2 = (v.get("AccentColor", (1, 1, 1, 1))[:3]) + (1,)
        rim, tire = tex_roles(mic, pdir)
        # masque « …Paintable » deviné (pas déclaré) : le rouge = zone peinte à la couleur de peinture du jeu (ARMR : face de jante rose = PaintColor)
        if role != "pneu" and "CustomColor" not in v and "PaintColor" in v and rim[2] and re.search("paint", rim[2], re.I) and not rim_decl(mic): c1 = tuple(v["PaintColor"][:3]) + (1,)
        if role == "pneu": d, n, m = tire; c1 = (v.get("TireCustomColor", v.get("TireColor", (0.12, 0.12, 0.12, 1)))[:3]) + (1,); c2 = (v.get("TireAccentColor", c2)[:3]) + (1,); titre = "Pneu"
        else: d, n, m = rim; titre = "Jante" if role == "jante" else matnom
        # surcharges vérifiées à l'œil contre la miniature (roues_corr.json → "slots" → indice du matériau)
        so = CORR.get(label, {}).get("slots", {}).get(str(k), {})
        if "tex" in so: d, n, m = [x or None for x in so["tex"]]
        cn_ = so.get("canal", "R"); CANAL_C1[0] = cn_ if cn_.startswith("VC") else {"R": "Red", "G": "Green", "B": "Blue"}[cn_]
        D, N, M = png(d, tdir, True), png(n, tdir, False), png(m, tdir, False)
        nb_tex += bool(D)
        if not D and mic is None: c1 = (0.35, 0.35, 0.37, 1)
        # lumière (canal bleu du masque) : seulement si le matériau du jeu déclare une émission ; sinon ce canal sert à autre chose
        # (Dieci : ~0,5 partout -> jante blanche lumineuse)
        # La VALEUR du jeu quand elle existe (WheelEmissiveBrightness / TireEmissiveBrightness : souvent 0 = éteint ; 3,5 sur 8th Gear),
        # sinon 2 seulement si le matériau déclare une émission (texture / couleur « emissive », « glow »).
        sca_ = mic["sca"] if mic else {}
        cle_lum = "TireEmissiveBrightness" if role == "pneu" else "WheelEmissiveBrightness"
        if cle_lum in sca_: lum = max(0.0, float(sca_[cle_lum]))
        else:
            cles = [k_.lower() for k_ in (list(mic["tex"]) + list(mic["vec"]))] if mic else []
            lum = 2.0 if any(("emis" in k_ or "emmis" in k_ or "glow" in k_) for k_ in cles) else 0.0
        if role == "pneu" and not tire[0] and "TireDiffuseColor" in v: c1 = v["TireDiffuseColor"][:3] + (1,)    # pneu sans texture couleur (ABXY)
        gain = 1.0; reste = None; pale = False
        if role != "pneu" and D and fam_par(mic) in DEFAUTS_FAM:
            if "CustomColor" not in v and "AccentColor" not in v: c1 = c2 = (1, 1, 1, 1)     # le matériau ne peint rien : la texture du jeu telle quelle (ABXY)
        if role == "pneu":
            # teinte du pneu calée sur les 1 213 miniatures officielles (2026-11-18, mesure zone par zone) :
            # diffuse + masque : diffuse x teinte ; sans TireColor la teinte vaut ~0,27 (0,5 quand TireColorBrightness = 0) — l'ancien 0,12 donnait des pneus noirs (8-Ball)
            # TireColor du jeu : à lire en racine carrée (0,05 -> 0,2) ; pneu sans texture couleur : couleur x 0,45 (DB5, ABXY trop clairs)
            # diffuse seule (sans masque) : x 1,4
            tb = sca_.get("TireColorBrightness")
            if tire[0]:
                if tire[2]:
                    # x PNEU_DM : recalé le 2026-11-19 sur les 1 213 miniatures recadrées sous éclairage « forest » (pneus 1,7x trop sombres)
                    if "TireColor" in v: teinte = tuple(max(0.0, x) ** 0.5 * 1.3 * PNEU_DM for x in v["TireColor"][:3]) + (1,)
                    else: teinte = tuple(x * PNEU_DM for x in ((0.75,) * 3 if tb == 0 else (0.6,) * 3 if tb is None else (0.4,) * 3)) + (1,)
                    if "TireCustomColor" in v: reste = teinte
                    else: c1 = teinte
                elif not tire[2] and fam_par(mic) not in ("MAT_Wheel_Paintable",): gain = 2.0 * PNEU_D
            else:
                c1 = tuple(x * 0.45 * PNEU_M for x in c1[:3]) + (1,)
        # Inverted / Blackout : le matériau ne déclare aucune diffuse -> une « couleur » devinée dans le paquet est en fait un masque de lumière (Wheel_Maxis_D1 de Glaive)
        inv = est_inverse(mic, matnom)
        if inv:
            pref = ("CustomTreadColor",) if role == "pneu" else ("CustomRimColor",)
            cv = next((v[k_] for k_ in pref + COUL_INV if k_ in v), None)
            # couleur : celle de la miniature officielle, zone par zone (le défaut du jeu est dans le parent non exporté ; PaintColor = variante peinte :
            # Accelerace Inverted orange dans le MIC mais rouge en jeu). Le paramètre du MIC ne sert que sans miniature.
            zn = "pneu" if role == "pneu" else "jante"
            tm = teinte_miniature(os.path.join(dossier, "miniature.png"), zn) or teinte_miniature(os.path.join(LIB_ROUES, label, "miniature.png"), zn)
            cv = tm or cv or (1, 1, 1)
            rim_i, tire_i = tex_roles(mic, pdir, inv=True)
            d, n, m = tire_i if role == "pneu" else rim_i
            if "tex" in so: d, n, m = [x or None for x in so["tex"]]      # surcharge vérifiée à l'œil (Agasaya Inverted : traits = alpha de Tondi_Diffuse)
            poids = float(so.get("poids", 1.0))
            if diffuse_declaree(mic) and d and not m and "tex" not in so: M = png(d, tdir, False); poids = 0.3      # vraie diffuse (Agasaya Inverted) : lueur faible
            else:
                if d and not m: m = d      # « diffuse » devinée = masque de lumière (Glaive)
                M = png(m, tdir, False)
            N = png(n, tdir, False)
            REMPL_ROUE[0] = so.get("rempl")      # formes pleines en lueur (intérieur rouge d'Accelerace Inverted)
            cfi = CORR.get(label, {}).get("pneu" if role == "pneu" else "jante", 1.0)      # correction mesurée : force de la lumière
            grp = groupe_inverse("RL %s %d" % (stem, k), titre, M, N, tuple(cv[:3]) + (1,), LUM_INV * cfi, poids, couverture(me, k, M) if M else None)
            me.materials.append(un_panneau("RL %s %d" % (stem, k), grp, "%s | %s" % (label, titre))); continue
        if mic is not None and ("Rim_Paint_RGB" in mic["tex"] or "Tire_Paint_RGB" in mic["tex"]):
            kk = "Tire" if role == "pneu" else "Rim"
            mn = mic["tex"].get(kk + "_Paint_RGB", "").split(".")[-1]
            Mx = None if mn.lower() in ("", "black", "blankskin") else png(mn, tdir, False)
            pc = tuple(v.get("PaintColor", (1, 1, 1, 1))[:3]) + (1,)
            fx_lum = (Mx, pc, float(sca_.get(kk + "_Emissive", 0.0)) * FX_LUM)
        else: fx_lum = None
        # texture lumineuse « X_E » rangée à côté de la diffuse « X_D » mais non déclarée par le MIC (série Proto : ARA-51, Kalos… : 12 roues)
        if fx_lum is None and mic is not None and d and not any(re.search("emis|emmis|rgb|mask", k_, re.I) for k_, b_ in mic["tex"].items() if b_):
            base_e = re.sub(r"(_d|_diffuse)$", "", d, flags=re.I)
            ne = next((f[:-4] for f in os.listdir(os.path.join(pdir, "Texture2D")) if f[:-4].lower() in (base_e.lower() + "_e", base_e.lower() + "_emissive")), None) if os.path.isdir(os.path.join(pdir, "Texture2D")) else None
            if ne:
                Ex = png(ne, tdir, False)
                if Ex is not None: fx_lum = (Ex, tuple(v.get("CustomColor", v.get("PaintColor", (1, 1, 1, 1)))[:3]) + (1,), E_LUM, "Red")
        ajout = None
        if role == "pneu" and tire[0] and PNEU_ADD > 0:
            tcv = v.get("TireColor", (PNEU_TC_DEF,) * 3); tcb_ = sca_.get("TireColorBrightness", PNEU_TCB_DEF)
            ajout = tuple(min(PNEU_ADD_MAX, max(0.0, x) * tcb_ * PNEU_ADD) for x in tcv[:3]) + (1,)      # plafond : 8-Ball (x16) devenait gris clair
        # correction mesurée contre la miniature officielle (roues_corr.json, rempli par la comparaison roue par roue) : luminosité du pneu
        ca = CORR.get(label, {}).get("accent_" + ("pneu" if role == "pneu" else "jante"))      # couleur d'accent vue sur la miniature (moyeu argent de 8th Gear)
        if ca: c2 = tuple(ca[:3]) + (1,)
        fam_s = famille_jante(mic) if role != "pneu" else None
        if so.get("sans_chrome"): fam_s = None      # pas de reflet métal du jeu sur ce matériau (Aether : l'étoile rouge restait couverte)
        if "lum" in so: lum = float(so["lum"])      # force de lumière vue sur la miniature
        if fam_s and "teinte" in so: fam_s["teinte"] = tuple(so["teinte"][:3])      # teinte du chrome vue sur la miniature (Aether : argent, pas rouge)
        if "c1" in so: c1 = tuple(so["c1"][:3]) + (1,); reste = None      # surcharge appliquée en dernier (après les règles de teinte du pneu)
        if "c2" in so: c2 = tuple(so["c2"][:3]) + (1,)
        cf = so.get("gain") or CORR.get(label, {}).get("pneu" if role == "pneu" else "jante")
        if cf:
            gain *= cf
            if not D: c1 = tuple(min(1.0, x * cf) for x in c1[:3]) + (1,)      # sans texture couleur, la teinte va directement au BSDF (ABXY)
            if ajout is not None: ajout = tuple(x * cf for x in ajout[:3]) + (1,)
        grp = groupe_roue("RL %s %d" % (stem, k), titre, D, N, M, c1, c2, 0.1 if role == "pneu" else 0.85, 0.9 if role == "pneu" else 0.25, role == "pneu", lum, fam_s, gain, reste, pale, ajout)   # jante 0,85 / 0,25 (ses réglages du 2026-11-17)
        if fx_lum and ("fx_canal" in so or "fx_force" in so):      # lumière FX vue sur la miniature (centre cyan de 3-Lobe Infinite)
            fx_lum = (fx_lum[0], fx_lum[1], float(so.get("fx_force", fx_lum[2])), {"R": "Red", "G": "Green", "B": "Blue"}[so.get("fx_canal", "B")])
        Mem = png(so["tex_emis"], tdir, False) if "tex_emis" in so else M
        if "emis_canal" in so and Mem is not None:      # lueur dans une zone du masque, vue sur la miniature (face rose vif d'ARMR)
            fx_lum = (Mem, tuple(so.get("emis_coul", c1)[:3]) + (1,), float(so.get("emis_force", 0.5)), {"R": "Red", "G": "Green", "B": "Blue"}[so["emis_canal"]])
        if fx_lum and fx_lum[0] is not None and fx_lum[2] > 0: lumiere_fx(grp, *fx_lum)      # (masque, couleur, force[, canal])
        cm = CORR.get(label, {}).get("metal_" + ("pneu" if role == "pneu" else "jante"))      # vérifié à l'œil contre la miniature : [métal, rugosité]
        if cm:
            bb = grp.nodes["Roue"]
            for l in list(grp.links):
                if l.to_socket == bb.inputs["Metallic"]: grp.links.remove(l)
            bb.inputs["Metallic"].default_value = cm[0]
            grp.interface.items_tree["Rugosité"].default_value = cm[1]
        if "emis" in so:      # lumière unie vue sur la miniature (effet « infinity » de 3-Lobe Infinite, rose d'ARMR)
            bb = grp.nodes["Roue"]
            for l in list(grp.links):
                if l.to_socket in (bb.inputs["Emission Color"], bb.inputs["Emission Strength"]): grp.links.remove(l)
            bb.inputs["Emission Color"].default_value = tuple(so["emis"][:3]) + (1,); bb.inputs["Emission Strength"].default_value = float(so.get("emis_f", 1.0))
            if "emis_anneaux" in so:      # tunnel lumineux (« infinity » du jeu) : anneaux concentriques de face, de plus en plus serrés vers le centre
                tc = grp.nodes.new("ShaderNodeTexCoord"); sx = grp.nodes.new("ShaderNodeSeparateXYZ"); grp.links.new(tc.outputs["Object"], sx.inputs[0])
                cx = grp.nodes.new("ShaderNodeCombineXYZ"); grp.links.new(sx.outputs["X"], cx.inputs[0]); grp.links.new(sx.outputs["Z"], cx.inputs[1])
                r = _math(grp, "DIVIDE", _vmath_len(grp, cx.outputs[0]), rmax_m)
                onde = _math(grp, "SINE", _math(grp, "MULTIPLY", _math(grp, "POWER", r, 0.5), float(so["emis_anneaux"]) * 6.2832))
                trait = _math(grp, "POWER", _math(grp, "MAXIMUM", onde, 0.0), 6.0)
                grp.links.new(_vmath(grp, "SCALE", tuple(so["emis"][:3]), trait), bb.inputs["Emission Color"])
        if "metal" in so:
            bb = grp.nodes["Roue"]
            for l in list(grp.links):
                if l.to_socket == bb.inputs["Metallic"]: grp.links.remove(l)
            bb.inputs["Metallic"].default_value = so["metal"][0]; grp.interface.items_tree["Rugosité"].default_value = so["metal"][1]
        if "anneaux" in so:      # anneaux autour du centre de CHAQUE îlot du matériau (capsules de 3x3) : [[r0, r1, [r,g,b], force], ...]
            uvn = uv_ilots(me, k)
            un = grp.nodes.new("ShaderNodeUVMap"); un.uv_map = uvn
            r = _vmath_len(grp, un.outputs["UV"])
            bb = grp.nodes["Roue"]; em = None
            for r0, r1, col, f in so["anneaux"]:
                m = _math(grp, "MULTIPLY", _math(grp, "GREATER_THAN", r, r0), _math(grp, "LESS_THAN", r, r1))
                e = _vmath(grp, "SCALE", tuple(col[:3]), _math(grp, "MULTIPLY", m, f))
                em = e if em is None else _vmath(grp, "ADD", em, e)
            for l in list(grp.links):
                if l.to_socket in (bb.inputs["Emission Color"], bb.inputs["Emission Strength"]): grp.links.remove(l)
            grp.links.new(em, bb.inputs["Emission Color"]); bb.inputs["Emission Strength"].default_value = 1.0
        ef = EFFETS.get(stem.lower())
        if ef and role != "pneu":
            ie = png(ef[0], tdir, False)
            if ie is not None: effet_projete(grp, ie, ef[1], tuple(v.get("CustomColor", (1, 1, 1, 1))[:3]) + (1,), ef[2], ef[3], ef[4], rmax_m)
        me.materials.append(un_panneau("RL %s %d" % (stem, k), grp, "%s | %s" % (label, titre)))
    obj = bpy.data.objects.new(nom, me)
    if label in COTES_INV and "faits" not in jeu: obj["rl_cote_inverse"] = 1      # la miniature montre l'autre face (aperçus, monde debug : retourner la vue)
    coll = bpy.data.collections.new(label); bpy.context.scene.collection.children.link(coll); coll.objects.link(obj); coll.asset_mark()
    try: coll.asset_data.description = "Roue Rocket League : %s %s" % (nom, ("(" + qual + ")") if qual else ""); coll.asset_data.tags.new("Rocket League"); coll.asset_data.tags.new("Roue")
    except Exception: pass
    bpy.ops.wm.save_as_mainfile(filepath=cible)
    try: bpy.ops.file.make_paths_relative()
    except Exception: pass
    bpy.ops.wm.save_mainfile()
    return {"code": stem, "nom": nom, "qualite": qual, "etat": "ok", "label": label, "textures": nb_tex, "coupe": bool(coupes), "roles": [r for _, r in slots], "mesh": os.path.basename(mesh), **({"shaders_jeu": jeu.pop("faits"), **jeu} if "faits" in jeu else jeu)}

liste = PAQUETS or sorted(d for d in os.listdir(EXPD) if os.path.isdir(os.path.join(EXPD, d)))
res = []
for p in liste:
    try: r = construire(p)
    except Exception as e: r = {"code": p, "etat": "erreur", "msg": str(e)[:160]}
    res.append(r); print("ROUE", json.dumps(r, ensure_ascii=False), flush=True)
print("RAPPORT_ROUES", len(res))
