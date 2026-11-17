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
EXCLU = re.compile(r"flipped|glow|flare|trail|attach|_fx|spinner|ring|_left|left_|_l$|hubcap_l|ghost", re.I)

# ---- noms officiels (items.json) : paquet -> (nom, qualite)
NOMS = {}
try:
    for it in json.load(open(os.environ.get("RL_TOOLS", "") + r"\telechargements\items.json", encoding="utf-8-sig"))["Items"]:
        if it.get("Slot") == os.environ.get("RL_SLOT", "Wheels") and it["AssetPackage"].lower() not in NOMS: NOMS[it["AssetPackage"].lower()] = (it["Product"], it.get("Quality", ""))
except Exception as e:
    print("items.json illisible", e)

# ---- index global des textures exportees (nom -> chemin)
INDEX = {}
for dp in os.listdir(EXPD):
    td = os.path.join(EXPD, dp, "Texture2D")
    if os.path.isdir(td):
        for f in os.listdir(td):
            if f.lower().endswith(".tga"): INDEX.setdefault(f[:-4].lower(), os.path.join(td, f))

def png(nom, dossier_tex, srgb):
    if not nom: return None
    src = INDEX.get(nom.lower())
    if not src or os.path.getsize(src) < 200: return None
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

def trouver_mic(pkgdir, nom):
    for sub in ("MaterialInstanceConstant", "Material3"):
        d = os.path.join(pkgdir, sub)
        if os.path.isdir(d):
            for f in os.listdir(d):
                if f.lower() == nom.lower() + ".props.txt":
                    return lire_mic(os.path.join(d, f)) if sub == "MaterialInstanceConstant" else {"parent": "", "tex": {}, "vec": {}, "sca": {}}
    return None

def tex_roles(mic, pdir=None):
    t = mic["tex"] if mic else {}
    def g(*ks):
        for k in ks:
            if k in t: return t[k].split(".")[-1]
    rim = (g("WheelDiffuse", "RimDiffuse", "Diffuse", "WheelDiffuse2"), g("WheelNormal", "RimNormal", "Normal"), g("WheelRGB", "RimEmmisive", "RimRGB", "Masks"))
    tire = (g("TireDiffuse"), g("TireNormal"), g("TireRGB"))
    if pdir and not rim[0] and not tire[0]:       # matiere parente non exportee : on devine d'apres les noms de textures du paquet
        td = os.path.join(pdir, "Texture2D")
        fs = [f[:-4] for f in os.listdir(td)] if os.path.isdir(td) else []
        fs = [f for f in fs if not re.search(r"thumb|blank|icon|matte|simple", f, re.I)]
        def pick(pat, pool): return next((f for f in pool if re.search(pat, f, re.I)), None)
        tp = [f for f in fs if re.search(r"tire|tread|tyre", f, re.I)]; rp = [f for f in fs if f not in tp]
        rim = (pick(r"diffuse|_d$|_d_|albedo|color|rim|wheel", rp), pick(r"normal|_n$|_nrm", rp), pick(r"_rgb|mask|_e$|emis", rp))
        tire = (pick(r"diffuse|_d$|_d_|albedo|color|tire|tread", tp), pick(r"normal|_n$|_nrm", tp), pick(r"_rgb|mask|_e$|emis", tp))
    return rim, tire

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

def groupe_roue(prefix, titre, D, N, M, c1, c2, metal=0.55, rug=0.35, pneu=False, lumiere=2.0, fam=None):
    ng, gi, go = _new_car_group(prefix + " | " + titre)
    pl = ng.interface.new_panel("Couleurs"); ps = ng.interface.new_panel("Surface"); pe = ng.interface.new_panel("Lumière")
    _sock(ng, "Couleur principale", "NodeSocketColor", c1, panel=pl); _sock(ng, "Couleur accent", "NodeSocketColor", c2, panel=pl)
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
        if base is not None:
            m1 = ng.nodes.new("ShaderNodeMix"); m1.data_type = "RGBA"; m1.blend_type = "MULTIPLY"; m1.location = (-300, 350)
            if pneu: m1.inputs["Factor"].default_value = 1.0
            else: ng.links.new(sp.outputs["Red"], m1.inputs["Factor"])
            ng.links.new(base, m1.inputs[6]); ng.links.new(gi.outputs["Couleur principale"], m1.inputs[7])
            m2 = ng.nodes.new("ShaderNodeMix"); m2.data_type = "RGBA"; m2.blend_type = "MULTIPLY"; m2.location = (-50, 350)
            ng.links.new(sp.outputs["Green"], m2.inputs["Factor"]); ng.links.new(m1.outputs[2], m2.inputs[6]); ng.links.new(gi.outputs["Couleur accent"], m2.inputs[7])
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
                    col = vc("ADD", vc("ADD", vc("SCALE", gi.outputs["Couleur principale"], sp.outputs["Red"]), vc("SCALE", plein_(gi.outputs["Couleur accent"]), sp.outputs["Green"])), vc("SCALE", tD.outputs["Color"] if D else (0.35, 0.35, 0.37), reste))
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
        ng.links.new(sp.outputs["Blue"], em.inputs[6]); ng.links.new(gi.outputs["Couleur accent"], em.inputs[7])
        ng.links.new(em.outputs[2], b.inputs["Emission Color"]); ng.links.new(gi.outputs["Force lumière"], b.inputs["Emission Strength"])
    if base is not None: ng.links.new(base, b.inputs["Base Color"])
    if N:
        tN = _tex(ng, uv, N, False, -1000, -150, "Normale")
        if normale_dxt5nm(N):
            gn = _group(ng, "RL | Normale DXT5nm", -650, -150)
            ng.links.new(tN.outputs["Color"], gn.inputs["Couleur"]); ng.links.new(tN.outputs["Alpha"], gn.inputs["Alpha"]); ng.links.new(gn.outputs["Normale"], b.inputs["Normal"])
        else:      # normale classique (RGB, alpha plein : ex. Tire_Falcon_T2_Normal) : décodée en DXT5nm, ses reliefs penchaient en sens inverse sur les 2 moitiés miroir du pneu -> coupure visible
            # convention Unreal = DirectX (vert vers le bas) : option du nœud Normal Map, sinon une ligne reste visible à la jonction des moitiés miroir
            nm = ng.nodes.new("ShaderNodeNormalMap"); nm.location = (-650, -150); nm.convention = "DIRECTX"
            ng.links.new(tN.outputs["Color"], nm.inputs["Color"])
            ng.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    ng.links.new(gi.outputs["Rugosité"], b.inputs["Roughness"])
    if METAL_JEU[0] is not None:       # métal = part de reflet voulue par le jeu x ton curseur « Métal » (0,85)
        ng.links.new(_math(ng, "MULTIPLY", METAL_JEU[0], gi.outputs["Métal"]), b.inputs["Metallic"]); METAL_JEU[0] = None
    else: ng.links.new(gi.outputs["Métal"], b.inputs["Metallic"])
    go.location = (900, 0); ng.links.new(b.outputs["BSDF"], go.inputs["BSDF"])
    return ng

def maillage_roue(nom, P, W, F, nmat, coupes):
    """coupes = ensemble d'indices de matiere a couper en jante/pneu. Renvoie (mesh, [(indice_matiere, role)])."""
    bm = bmesh.new(); vv = [bm.verts.new((x * ECH, -y * ECH, z * ECH)) for x, y, z in P]
    uvl = bm.loops.layers.uv.new("UVMap"); slots = []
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
    for w0, w1, w2, mi, aux, sg in F:
        ws = [W[w2], W[w1], W[w0]]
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
        for loop, w in zip(f.loops, ws): loop[uvl].uv = (w[2] - du, 1.0 - (w[3] - dv))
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
    nom, qual = NOMS.get(stem.lower() + ".upk", (re.sub(r"_SF$", "", re.sub(r"^wheel_", "", stem, flags=re.I), flags=re.I), ""))
    label = re.sub(r'[<>:"/\\|?*]', "", "%s (%s)" % (nom, stem)); dossier = os.path.join(SORTIE, label); os.makedirs(dossier, exist_ok=True)
    cible = os.path.join(dossier, label + ".blend")
    bpy.ops.wm.read_factory_settings(use_empty=True); build_groups()
    P, W, F, nmat, _ = lire_psk(mesh)
    if not P or not F: return {"code": stem, "etat": "mesh vide"}
    mm = noms_matt(mesh) or ["?"]
    mics = [trouver_mic(pdir, n) for n in mm]
    coupes = set()
    for i, mic in enumerate(mics):
        rim, tire = tex_roles(mic, pdir)
        # le pneu est une matiere a part des qu'il a UNE texture (diffuse, normale ou RGB) : beaucoup de roues n'ont que TireNormal + TireRGB, sans TireDiffuse
        if mic and any(rim) and any(tire) and rim != tire: coupes.add(i)
    me, slots = maillage_roue(nom, P, W, F, nmat, coupes)
    tdir = dossier + "\\textures"; nb_tex = 0
    for k, (mi, role) in enumerate(slots):
        mic = mics[mi] if mi < len(mics) else None; matnom = mm[mi] if mi < len(mm) else "?"
        v = mic["vec"] if mic else {}
        c1 = (v.get("CustomColor", (0.8, 0.8, 0.8, 1))[:3]) + (1,); c2 = (v.get("AccentColor", (1, 1, 1, 1))[:3]) + (1,)
        rim, tire = tex_roles(mic, pdir)
        if role == "pneu": d, n, m = tire; c1 = (v.get("TireCustomColor", v.get("TireColor", (0.12, 0.12, 0.12, 1)))[:3]) + (1,); c2 = (v.get("TireAccentColor", c2)[:3]) + (1,); titre = "Pneu"
        else: d, n, m = rim; titre = "Jante" if role == "jante" else matnom
        D, N, M = png(d, tdir, True), png(n, tdir, False), png(m, tdir, False)
        nb_tex += bool(D)
        if not D and mic is None: c1 = (0.35, 0.35, 0.37, 1)
        # lumière (canal bleu du masque) : seulement si le matériau du jeu déclare une émission ; sinon ce canal sert à autre chose
        # (Dieci : ~0,5 partout -> jante blanche lumineuse)
        cles = [k_.lower() for k_ in (list(mic["tex"]) + list(mic["vec"]) + list(mic["sca"]))] if mic else []
        lum = 2.0 if any(("emis" in k_ or "emmis" in k_ or "glow" in k_) for k_ in cles) else 0.0
        grp = groupe_roue("RL %s %d" % (stem, k), titre, D, N, M, c1, c2, 0.1 if role == "pneu" else 0.85, 0.9 if role == "pneu" else 0.25, role == "pneu", lum, famille_jante(mic) if role != "pneu" else None)   # jante 0,85 / 0,25 (ses réglages du 2026-11-17)
        me.materials.append(un_panneau("RL %s %d" % (stem, k), grp, "%s | %s" % (label, titre)))
    obj = bpy.data.objects.new(nom, me)
    coll = bpy.data.collections.new(label); bpy.context.scene.collection.children.link(coll); coll.objects.link(obj); coll.asset_mark()
    try: coll.asset_data.description = "Roue Rocket League : %s %s" % (nom, ("(" + qual + ")") if qual else ""); coll.asset_data.tags.new("Rocket League"); coll.asset_data.tags.new("Roue")
    except Exception: pass
    bpy.ops.wm.save_as_mainfile(filepath=cible)
    try: bpy.ops.file.make_paths_relative()
    except Exception: pass
    bpy.ops.wm.save_mainfile()
    return {"code": stem, "nom": nom, "qualite": qual, "etat": "ok", "label": label, "textures": nb_tex, "coupe": bool(coupes), "roles": [r for _, r in slots], "mesh": os.path.basename(mesh)}

liste = PAQUETS or sorted(d for d in os.listdir(EXPD) if os.path.isdir(os.path.join(EXPD, d)))
res = []
for p in liste:
    try: r = construire(p)
    except Exception as e: r = {"code": p, "etat": "erreur", "msg": str(e)[:160]}
    res.append(r); print("ROUE", json.dumps(r, ensure_ascii=False), flush=True)
print("RAPPORT_ROUES", len(res))
