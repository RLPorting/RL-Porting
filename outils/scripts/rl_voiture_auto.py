"""Constructeur automatique d'une voiture Rocket League dans Blender (a lancer avec blender -b).
    blender -b --factory-startup --python rl_voiture_auto.py -- <dossier_export> <code> <Nom> <dossier_sortie> [miniature.png]
Lit l'export UModel (PSK + props des MIC + textures TGA), classe les materiaux (chassis / carrosserie / garnitures / verre),
monte la carrosserie + 4 roues OEM+, branche les groupes « RL | ... » (UN panneau par materiau), range tout dans une
collection marquee comme asset avec la miniature en vignette, et enregistre « <Nom (code)>.blend ».
Les decalcomanies sont gerees a part (rl_decals_auto.py)."""
import bpy, bmesh, struct, os, re, sys, json, math, shutil
from mathutils import Vector

_TOOLS = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SC = _TOOLS + r"\scripts"
for f in ("rl_shader_groups.py", "rl_bmw_materials.py", "rl_bmw_panneaux.py"):
    exec(open(os.path.join(SC, f), encoding="utf-8").read())      # fonctions : _group, _tex, _uv, _sock, _new_car_group, build_groups...

WHEEL_EXPORT = _TOOLS + r"\export_voitures\wheel_oemplus_SF"
EXP_COMMUN = _TOOLS + r"\export_commun\Startup"          # materiaux/textures partages du paquet Startup.upk (Octane...) : voir preparer_commun.py
ECH = 0.01

# ------------------------------------------------------------------ lecture PSK / PSKX
def lire_psk(path):
    dd = open(path, "rb").read(); ps = 0; ch = {}
    while ps + 32 <= len(dd):
        nm = dd[ps:ps + 20].split(b"\0")[0].decode("ascii", "replace")
        fl, sz, ct = struct.unpack_from("<iii", dd, ps + 20); ps += 32; ch[nm] = (ps, sz, ct); ps += sz * ct
    p, s, c = ch["PNTS0000"]; P = [struct.unpack_from("<fff", dd, p + i * 12) for i in range(c)]
    p, s, c = ch["VTXW0000"]; W = [struct.unpack_from("<HHffB", dd, p + i * s) for i in range(c)]
    p, s, c = ch["FACE0000"]; F = [struct.unpack_from("<HHHBBI", dd, p + i * s) for i in range(c)]
    nmat = ch["MATT0000"][2] if "MATT0000" in ch else 1
    bones = []
    if "REFSKELT" in ch:
        p, s, c = ch["REFSKELT"]
        for i in range(c):
            o = p + i * s; nm = dd[o:o + 64].split(b"\0")[0].decode("ascii", "replace")
            par = struct.unpack_from("<i", dd, o + 72)[0]; qx, qy, qz, qw, px, py, pz = struct.unpack_from("<7f", dd, o + 76)
            bones.append((nm, par, (qx, qy, qz, qw), (px, py, pz)))
    return P, W, F, nmat, bones

def points_freins(path):
    """Indices des points du PSK ponderes (> 0.5) sur les os des disques et etriers de frein (*_Disc_jnt, *_Disc_geo_jnt, *_Brakepad_jnt).
    Le PSK porte ces poids (RAWWEIGHTS) mais Blender n'en garde rien : on les memorise en groupe de sommets « RL_Freins » pour que le rig les lie aux roues."""
    dd = open(path, "rb").read(); ps = 0; ch = {}
    while ps + 32 <= len(dd):
        nm = dd[ps:ps + 20].split(b"\0")[0].decode("ascii", "replace")
        fl, sz, ct = struct.unpack_from("<iii", dd, ps + 20); ps += 32; ch[nm] = (ps, sz, ct); ps += sz * ct
    if "REFSKELT" not in ch or "RAWWEIGHTS" not in ch: return set()
    p, s, c = ch["REFSKELT"]
    os_disque = {i for i in range(c) if re.match(r"(FL|FR|BL|BR)_(Disc|Brakepad)", dd[p + i * s:p + i * s + 64].split(b"\0")[0].decode("ascii", "replace"), re.I)}
    p, s, c = ch["RAWWEIGHTS"]
    return {pi for (w, pi, bi) in (struct.unpack_from("<fii", dd, p + i * s) for i in range(c)) if bi in os_disque and w > 0.5}

def marquer_freins(body, psk_path):
    """Cree le groupe de sommets « RL_Freins » sur `body` (sommets = points du PSK, meme ordre). Renvoie le nombre de sommets marques."""
    pts = points_freins(psk_path)
    pts = [i for i in pts if i < len(body.data.vertices)]
    if "RL_Freins" in body.vertex_groups: body.vertex_groups.remove(body.vertex_groups["RL_Freins"])
    if pts: body.vertex_groups.new(name="RL_Freins").add(pts, 1.0, "REPLACE")
    return len(pts)

def mesh_depuis_psk(nom, P, W, F, nmat, miroir=False):
    bm = bmesh.new()
    vv = [bm.verts.new((x * ECH, (y if miroir else -y) * ECH, z * ECH)) for x, y, z in P]
    uvl = bm.loops.layers.uv.new("UVMap")
    for w0, w1, w2, mi, aux, sg in F:
        ws = [W[w0], W[w1], W[w2]] if miroir else [W[w2], W[w1], W[w0]]
        try: f = bm.faces.new([vv[w[0]] for w in ws])
        except ValueError: continue
        f.material_index = min(mi, max(nmat - 1, 0))
        for loop, w in zip(f.loops, ws): loop[uvl].uv = (w[2], 1.0 - w[3])
    me = bpy.data.meshes.new(nom); bm.to_mesh(me); bm.free()
    for p in me.polygons: p.use_smooth = True
    return me

def positions_roues(bones):
    """position monde (cm UE) de chaque os *_WheelTranslation_jnt (le parent est root_jnt a l'origine)."""
    out = {}
    for nm, par, q, p in bones:
        m = re.match(r"(FL|FR|BL|BR)_WheelTranslation_jnt", nm)
        if m: out[m.group(1)] = p
    return out

# ------------------------------------------------------------------ props UModel
def props(path):
    return open(path, encoding="utf-8", errors="replace").read().splitlines() if os.path.exists(path) else []

def lire_mic(path):
    """-> {'parent': str, 'tex': {param: 'pkg.Nom'}, 'vec': {param: (r,g,b,a)}, 'sca': {param: float}}"""
    L = [l.strip() for l in props(path)]
    r = {"parent": "", "tex": {}, "vec": {}, "sca": {}}
    for i, l in enumerate(L):
        if l.startswith("Parent = "): r["parent"] = l[9:]
        if i + 1 < len(L) and L[i + 1].startswith("ParameterName = "):
            nom = L[i + 1][16:]
            if l.startswith("ParameterValue = Texture2D'"): r["tex"][nom] = l[len("ParameterValue = Texture2D'"):-1]
            elif l.startswith("ParameterValue = { R="):
                m = re.findall(r"[RGBA]=([-\d.eE]+)", l)
                if len(m) == 4: r["vec"][nom] = tuple(float(x) for x in m)
            elif re.match(r"ParameterValue = [-\d.eE]+$", l): r["sca"][nom] = float(l[len("ParameterValue = "):])
    return r

def materiaux_binaire(upk, nom_sk):
    """Liste COMPLETE des materiaux d'un mesh squelettique, lue dans le .upk decrypte : [(classe, 'Paquet.Nom'), ...] dans l'ordre des emplacements.
    UModel (props.txt) oublie les materiaux IMPORTES d'un autre paquet (Octane, Psyclops...) : ses emplacements restent vides."""
    import struct
    if SC not in sys.path: sys.path.insert(0, SC)
    from inspecter_upk import Pkg
    p = Pkg(upk)
    e = next(x for x in p.exports if x["classe"] == "SkeletalMesh" and x["nom"] == nom_sk)
    b = p.b; fin = e["offset"] + e["taille"]; q = None
    for deb in range(e["offset"], e["offset"] + 24, 4):          # fin du flux de proprietes etiquetees (« None »)
        r = deb
        try:
            while r + 8 <= fin:
                i = struct.unpack_from("<i", b, r)[0]
                if not (0 <= i < len(p.names)): raise ValueError
                if p.names[i] == "None": q = r + 8; break
                typ = p.fname(r + 8); size = struct.unpack_from("<i", b, r + 16)[0]; s_ = r + 24
                if typ in ("StructProperty", "ByteProperty"): s_ += 8
                elif typ == "BoolProperty": r = s_ + 1; continue
                r = s_ + size
        except Exception:
            q = None
        if q: break
    if not q: return []
    n = struct.unpack_from("<i", b, q + 28)[0]                    # apres les limites (28 octets) : tableau des materiaux
    if not (0 < n < 16): return []
    sortie = []
    for ref in struct.unpack_from("<%di" % n, b, q + 32):
        if ref < 0 and -ref - 1 < len(p.imports): o = p.imports[-ref - 1]; sortie.append((o["classe"], "Importe." + o["nom"]))
        elif 0 < ref <= len(p.exports): o = p.exports[ref - 1]; sortie.append((o["classe"], "Local." + o["nom"]))
        else: sortie.append(("", ""))
    return sortie

def materiaux_du_sk(sk_props_path):
    """liste ordonnee (classe, 'pkg.Nom') des Materials[] du mesh squelettique (premiere occurrence de chaque indice)."""
    mats = {}
    for l in props(sk_props_path):
        m = re.match(r"\s*Materials\[(\d+)\] = (\w+)'([^']*)'", l)
        if m and int(m.group(1)) not in mats: mats[int(m.group(1))] = (m.group(2), m.group(3))
    return [mats[i] for i in sorted(mats)]

_REGLES = []
def _condition(c, n, par, t, v):
    if "et" in c: return all(_condition(x, n, par, t, v) for x in c["et"])
    if "ou" in c: return any(_condition(x, n, par, t, v) for x in c["ou"])
    if "non" in c: return not _condition(c["non"], n, par, t, v)
    if "nom_contient" in c: return c["nom_contient"] in n
    if "parent_contient" in c: return c["parent_contient"] in par
    if "texture" in c: return c["texture"] in t
    if "textures" in c: return set(c["textures"]) <= set(t)
    if "vecteur" in c: return c["vecteur"] in v
    raise ValueError("condition inconnue : %r" % c)

def classer(nom, mic):
    """type de matériau d'après regles_materiaux_rl.json (règles en données, audit 2026-11-17) ; sans fichier valide : _classer_code()"""
    if not _REGLES:
        try:
            d = json.load(open(os.path.join(SC, "regles_materiaux_rl.json"), encoding="utf-8")); _REGLES.append((d["regles"], d.get("defaut", "autre")))
        except Exception:
            _REGLES.append(None)
    if _REGLES[0] is None: return _classer_code(nom, mic)
    n = nom.lower(); par = mic["parent"].lower() if mic else ""; t = mic["tex"] if mic else {}; v = mic["vec"] if mic else {}
    for r in _REGLES[0][0]:
        if _condition(r["si"], n, par, t, v): return r["type"]
    return _REGLES[0][1]

def _classer_code(nom, mic):
    """règles d'origine (référence ; utilisées si regles_materiaux_rl.json manque ou est invalide)"""
    n = nom.lower(); par = mic["parent"].lower() if mic else ""; t = mic["tex"] if mic else {}
    if ("BodyMasks" in t or ("Diffuse" in t and ("Skin" in t or "CurvaturePack" in t))) and "Masks" not in t:
        return "carrosserie"       # corps peint : meme si son materiau parent s'appelle « ...Windshield » (famille Body_Rye), ce n'est PAS le pare-brise
    if "windshield" in n or "windshield" in par: return "pare-brise"
    if "glass" in n or "glass" in par or "lens" in n: return "verre"
    if {"Masks", "Normal"} <= set(t) and "Diffuse" in t: return "chassis"
    if "chassis" in n and "Diffuse" in t: return "chassis"
    if "BodyMasks" in t or ("Diffuse" in t and ("Skin" in t or "CurvaturePack" in t)): return "carrosserie"
    if "DiffuseMap" in t and "body" in n: return "corps_texture"      # carrosserie a simple texture (Homer, Mystery Machine...) : pas de masques de peinture
    if "BodyTextures_Map" in t or "trim" in n or "plastic" in n or (mic and ("TrimColor" in mic["vec"] or "PlasticColor" in mic["vec"])): return "garnitures"
    return "autre"

# ------------------------------------------------------------------ images (TGA -> PNG dans le dossier de la voiture)
def image(export_dir, nom_tex, dossier_tex, srgb):
    """nom_tex = 'pkg.Nom' ou 'Nom' ; cherche Nom.tga dans l'export, le copie en PNG, renvoie l'image Blender (ou None)."""
    nom = nom_tex.split(".")[-1]
    src = None
    for root in (export_dir, WHEEL_EXPORT, EXP_COMMUN):
        c = os.path.join(root, "Texture2D", nom + ".tga")
        if os.path.exists(c): src = c; break
    if src is None or os.path.getsize(src) < 200: return None
    os.makedirs(dossier_tex, exist_ok=True)
    dst = os.path.join(dossier_tex, nom + ".png")
    if not os.path.exists(dst):
        hdr = open(src, "rb").read(18); w = int.from_bytes(hdr[12:14], "little"); h = int.from_bytes(hdr[14:16], "little")
        im = bpy.data.images.load(src); im.alpha_mode = "CHANNEL_PACKED"
        im.scale(w, h)                                  # force le chargement des pixels (identite)
        im.filepath_raw = dst; im.file_format = "PNG"; im.save(); bpy.data.images.remove(im)
    im = bpy.data.images.load(dst, check_existing=True)
    im.filepath = bpy.path.relpath(dst) if bpy.data.filepath else dst
    im.alpha_mode = "CHANNEL_PACKED"; im.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
    return im

# ------------------------------------------------------------------ groupes « un panneau » generiques
def forces_lumieres(M, seuil_phares=0.95, seuil_feux=0.30):
    """Force par defaut des phares (6) et feux arriere (3) ; 0 si le masque est trop « plein » pour etre des lumieres (sinon toute la voiture rougeoie)."""
    if M is None: return 6.0, 3.0
    try:
        import numpy as np
        w, h = M.size; a = np.empty(w * h * 4, dtype=np.float32); M.pixels.foreach_get(a); a = a.reshape(-1, 4)[::7]
        feux = float(np.mean((a[:, 0] - a[:, 2]) > 0.5)); phares = float(np.mean(a[:, 1] > 0.5))
        return (6.0 if phares < seuil_phares else 0.0), (3.0 if feux < seuil_feux else 0.0)
    except Exception:
        return 6.0, 3.0

def groupe_chassis(prefix, D, N, M, mic):
    ng, gi, go = _new_car_group(prefix + " | Châssis")
    pl = ng.interface.new_panel("Lumières"); ps = ng.interface.new_panel("Surface")
    v = mic["vec"] if mic else {}
    _sock(ng, "Couleur phares", "NodeSocketColor", v.get("HeadlightColor", (0.226548, 0.707292, 1.0, 1))[:3] + (1,), panel=pl)
    f_ph, f_ar = forces_lumieres(M)
    _sock(ng, "Force phares", "NodeSocketFloat", f_ph, 0, 50, pl)
    _sock(ng, "Couleur feux arrière", "NodeSocketColor", v.get("TailLightColor", (1, 0, 0, 1))[:3] + (1,), panel=pl)
    _sock(ng, "Force feux arrière", "NodeSocketFloat", f_ar, 0, 50, pl)
    _sock(ng, "Métal", "NodeSocketFloat", 0.8, 0, 1, ps, True); _sock(ng, "Rugosité", "NodeSocketFloat", 0.25, 0, 1, ps, True)   # 2026-11-17 : plus brillant (validé sur rendus)
    _sock(ng, "BSDF", "NodeSocketShader", out=True)
    uv = _uv(ng, -1300, 0)
    tD = _tex(ng, uv, D, True, -1000, 350, "Diffuse"); tN = _tex(ng, uv, N, False, -1000, -50, "Normale"); tM = _tex(ng, uv, M, False, -1000, -450, "Masques (lumières)")
    gn = _group(ng, "RL | Normale DXT5nm", -650, -50)
    if N: ng.links.new(tN.outputs["Color"], gn.inputs["Couleur"]); ng.links.new(tN.outputs["Alpha"], gn.inputs["Alpha"])
    g = _group(ng, "RL | Châssis", -250, 100, width=300)
    if D: ng.links.new(tD.outputs["Color"], g.inputs["Diffuse"])
    if M: ng.links.new(tM.outputs["Color"], g.inputs[1])
    ng.links.new(gn.outputs["Normale"], g.inputs["Normale"])
    for k in ("Couleur phares", "Force phares", "Couleur feux arrière", "Force feux arrière", "Métal", "Rugosité"): ng.links.new(gi.outputs[k], g.inputs[k])
    go.location = (250, 100); ng.links.new(g.outputs["BSDF"], go.inputs["BSDF"])
    return ng

DECAL_PALETTE = [(1.0, 0.45, 0.0, 1), (0.0, 0.35, 0.8, 1), (0.0, 0.535757, 1.0, 1), (0.0, 0.19, 0.4, 1)]

def groupe_carrosserie(prefix, D, M, mic, decals):
    """decals : liste de dict {'nom','kind':'alpha'|'image'|'image_masque','img','masque'} ; numerotes 1..n."""
    ng, gi, go = _new_car_group(prefix + " | Carrosserie")
    pd = ng.interface.new_panel("Décalcomanies"); pp = ng.interface.new_panel("Peinture")
    _sock(ng, "Décalcomanie (0 = aucune)", "NodeSocketInt", 0, 0, max(len(decals), 1), pd)
    alpha_ids = [i for i, d in enumerate(decals, 1) if d["kind"] == "alpha"]
    for i in alpha_ids: _sock(ng, "Couleur décal %d (%s)" % (i, decals[i - 1]["nom"][:24]), "NodeSocketColor", DECAL_PALETTE[(i - 1) % 4], panel=pd)
    paint = (0.30, 0.31, 0.33, 1)      # argent neutre (comme « Unpainted » en jeu) : la PaintColor du MIC est une couleur d'equipe
    _sock(ng, "Couleur peinture", "NodeSocketColor", paint, panel=pp)
    for n, d in (("Métal", 0.35), ("Vernis", 0.7), ("Rugosité vernis", 0.05), ("Rugosité peinture", 0.22), ("Rugosité hors peinture", 0.55)):
        _sock(ng, n, "NodeSocketFloat", d, 0, 1, pp, True)
    _sock(ng, "BSDF", "NodeSocketShader", out=True)
    uv = _uv(ng, -2100, 0)
    tD = _tex(ng, uv, D, True, -1800, 500, "Diffuse"); tM = _tex(ng, uv, M, False, -1800, 200, "Masques (R = zone peinte)")
    sg = _group(ng, "RL | Sélecteur décal", -1450, 1250, "Sélecteur", 280); ng.links.new(gi.outputs["Décalcomanie (0 = aucune)"], sg.inputs[0])
    gp = _group(ng, "RL | Peinture", -1000, 450)
    if D: ng.links.new(tD.outputs["Color"], gp.inputs["Diffuse"])
    if M: ng.links.new(tM.outputs["Color"], gp.inputs[1])
    else: gp.inputs[1].default_value = (1, 0, 0, 1)
    ng.links.new(gi.outputs["Couleur peinture"], gp.inputs["Peinture"])
    prev = gp.outputs["Couleur"]
    for k, d in enumerate(decals):
        i = k + 1; y = 1050 - k * 360
        gd = _group(ng, "RL | Décal", -500, y, "Décal %d" % i, 240)
        ng.links.new(prev, gd.inputs["Base"])
        if i <= 9: ng.links.new(sg.outputs["Décal %d" % i], gd.inputs["Actif"])
        else: gd.inputs["Actif"].default_value = 0.0
        if d["kind"] == "alpha":
            t = _tex(ng, uv, d["img"], False, -900, y, "Décal %d (forme = alpha)" % i)
            ng.links.new(gi.outputs["Couleur décal %d (%s)" % (i, d["nom"][:24])], gd.inputs["Couleur du décal"]); ng.links.new(t.outputs["Alpha"], gd.inputs["Forme"])
        elif d["kind"] == "image":
            t = _tex(ng, uv, d["img"], True, -900, y, "Décal %d (couleur + alpha)" % i)
            ng.links.new(t.outputs["Color"], gd.inputs["Couleur du décal"]); ng.links.new(t.outputs["Alpha"], gd.inputs["Forme"])
        else:
            t = _tex(ng, uv, d["img"], True, -900, y, "Décal %d (couleur)" % i); mk = _tex(ng, uv, d["masque"], False, -900, y - 250, "Décal %d (masque)" % i)
            sp = ng.nodes.new("ShaderNodeSeparateColor"); sp.location = (-650, y - 250); ng.links.new(mk.outputs["Color"], sp.inputs["Color"])
            ng.links.new(t.outputs["Color"], gd.inputs["Couleur du décal"]); ng.links.new(sp.outputs["Red"], gd.inputs["Forme"])
        prev = gd.outputs["Couleur"]
    gb = _group(ng, "RL | Carrosserie", 450, 450, width=300)
    ng.links.new(prev, gb.inputs["Couleur"])
    if M: ng.links.new(tM.outputs["Color"], gb.inputs[1])
    for n in ("Métal", "Vernis", "Rugosité vernis", "Rugosité peinture", "Rugosité hors peinture"): ng.links.new(gi.outputs[n], gb.inputs[n])
    go.location = (900, 450); ng.links.new(gb.outputs["BSDF"], go.inputs["BSDF"])
    return ng

def groupe_carrosserie_decal(prefix, D, M, mic):
    """Carrosserie avec UN emplacement de decalcomanie : le noeud image « Décal ». L'application RL Porting y place l'image choisie
    (via le pont Blender) et regle « Opacité du décal » (0 = aucune, 1 = visible). Pas de liste dans Blender."""
    ng, gi, go = _new_car_group(prefix + " | Carrosserie")
    pd = ng.interface.new_panel("Décalcomanie"); pp = ng.interface.new_panel("Peinture")
    _sock(ng, "Opacité du décal", "NodeSocketFloat", 0.0, 0, 1, pd, True)
    _sock(ng, "Teinte du décal", "NodeSocketColor", (1, 1, 1, 1), panel=pd)
    _sock(ng, "Couleur peinture", "NodeSocketColor", (0.30, 0.31, 0.33, 1), panel=pp)
    for n, dd in (("Métal", 0.35), ("Vernis", 0.7), ("Rugosité vernis", 0.05), ("Rugosité peinture", 0.22), ("Rugosité hors peinture", 0.55)):
        _sock(ng, n, "NodeSocketFloat", dd, 0, 1, pp, True)
    _sock(ng, "BSDF", "NodeSocketShader", out=True)
    uv = _uv(ng, -2100, 0)
    tD = _tex(ng, uv, D, True, -1800, 500, "Diffuse"); tM = _tex(ng, uv, M, False, -1800, 200, "Masques (R = zone peinte)")
    gp = _group(ng, "RL | Peinture", -1000, 450)
    if D: ng.links.new(tD.outputs["Color"], gp.inputs["Diffuse"])
    if M: ng.links.new(tM.outputs["Color"], gp.inputs[1])
    else: gp.inputs[1].default_value = (1, 0, 0, 1)
    ng.links.new(gi.outputs["Couleur peinture"], gp.inputs["Peinture"])
    vide = bpy.data.images.get("RL décal vide") or bpy.data.images.new("RL décal vide", 4, 4, alpha=True)
    try: vide.generated_color = (0, 0, 0, 0)
    except Exception: pass
    td = ng.nodes.new("ShaderNodeTexImage"); td.name = "Décal"; td.label = "Décalcomanie (choisie dans RL Porting)"; td.image = vide
    td.location = (-1500, 900); td.width = 260
    ng.links.new(uv.outputs["UV"], td.inputs["Vector"])
    mt = ng.nodes.new("ShaderNodeMix"); mt.data_type = "RGBA"; mt.blend_type = "MULTIPLY"; mt.label = "Teinte"; mt.location = (-1150, 900)
    mt.inputs["Factor"].default_value = 1.0
    ng.links.new(td.outputs["Color"], mt.inputs[6]); ng.links.new(gi.outputs["Teinte du décal"], mt.inputs[7])
    mo = ng.nodes.new("ShaderNodeMath"); mo.operation = "MULTIPLY"; mo.label = "Alpha x opacité"; mo.location = (-1150, 700)
    ng.links.new(td.outputs["Alpha"], mo.inputs[0]); ng.links.new(gi.outputs["Opacité du décal"], mo.inputs[1])
    gd = _group(ng, "RL | Décal", -650, 450, "Décal", 240)
    ng.links.new(gp.outputs["Couleur"], gd.inputs["Base"]); ng.links.new(mt.outputs[2], gd.inputs["Couleur du décal"])
    ng.links.new(mo.outputs[0], gd.inputs["Forme"]); gd.inputs["Actif"].default_value = 1.0
    gb = _group(ng, "RL | Carrosserie", -250, 450, width=300)
    ng.links.new(gd.outputs["Couleur"], gb.inputs["Couleur"])
    if M: ng.links.new(tM.outputs["Color"], gb.inputs[1])
    for n in ("Métal", "Vernis", "Rugosité vernis", "Rugosité peinture", "Rugosité hors peinture"): ng.links.new(gi.outputs[n], gb.inputs[n])
    go.location = (150, 450); ng.links.new(gb.outputs["BSDF"], go.inputs["BSDF"])
    return ng

def un_panneau(matname, group, label=None):
    m = bpy.data.materials.get(matname) or bpy.data.materials.new(matname)
    m.use_nodes = True; nt = m.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial"); out.location = (250, 0)
    g = nt.nodes.new("ShaderNodeGroup"); g.node_tree = group; g.name = "Panneau"; g.label = label or group.name
    g.location = (-200, 0); g.width = 340; g.use_custom_color = True; g.color = BLEU_GROUPE
    nt.links.new(g.outputs[0], out.inputs["Surface"]); return m

def materiau_simple(matname, groupe, reglages):
    m = bpy.data.materials.get(matname) or bpy.data.materials.new(matname)
    m.use_nodes = True; nt = m.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial"); out.location = (250, 0)
    g = nt.nodes.new("ShaderNodeGroup"); g.node_tree = bpy.data.node_groups[groupe]; g.location = (-100, 0); g.width = 260
    g.use_custom_color = True; g.color = BLEU_GROUPE
    for k, v in reglages.items():
        try: g.inputs[k].default_value = v
        except Exception: pass
    nt.links.new(g.outputs[0], out.inputs["Surface"]); return m
