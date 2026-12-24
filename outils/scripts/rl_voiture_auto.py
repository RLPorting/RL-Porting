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

# ------------------------------------------------------------------ calcul rapide (numpy, au bit près) : voir rl_calcul.py
def _rapide():
    """module rl_calcul si le script appelant a mis RL_RAPIDE = True (construire_voiture.py) et que numpy est là ; sinon None = boucles d'origine"""
    if not globals().get("RL_RAPIDE"): return None
    try:
        if SC not in sys.path: sys.path.insert(0, SC)
        import rl_calcul
        return rl_calcul
    except Exception as e:
        print("calcul rapide indisponible :", e); return None

# ------------------------------------------------------------------ lecture PSK / PSKX
def lire_psk(path):
    dd = open(path, "rb").read(); ps = 0; ch = {}
    while ps + 32 <= len(dd):
        nm = dd[ps:ps + 20].split(b"\0")[0].decode("ascii", "replace")
        fl, sz, ct = struct.unpack_from("<iii", dd, ps + 20); ps += 32; ch[nm] = (ps, sz, ct); ps += sz * ct
    rc = _rapide()
    if rc is not None:
        P = rc.tableau(dd, ch["PNTS0000"], ("<f4", "<f4", "<f4"), (0, 4, 8), 12)
        W = rc.tableau(dd, ch["VTXW0000"], ("<u2", "<u2", "<f4", "<f4", "u1"), (0, 2, 4, 8, 12))
        F = rc.tableau(dd, ch["FACE0000"], ("<u2", "<u2", "<u2", "u1", "u1", "<u4"), (0, 2, 4, 6, 7, 8))
    else:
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
    rc = _rapide()
    if rc is not None:
        w, pi, bi = rc.poids_bruts(dd, ch["RAWWEIGHTS"])
        return set(pi[rc.np.isin(bi, list(os_disque)) & (w > 0.5)].tolist())
    p, s, c = ch["RAWWEIGHTS"]
    return {pi for (w, pi, bi) in (struct.unpack_from("<fii", dd, p + i * s) for i in range(c)) if bi in os_disque and w > 0.5}

_FREINS = {}        # maillage du corps (as_pointer) -> (nb de sommets, indices triés du groupe RL_Freins posé par marquer_freins) : evite de relire les poids un à un

def marquer_freins(body, psk_path):
    """Cree le groupe de sommets « RL_Freins » sur `body` (sommets = points du PSK, meme ordre). Renvoie le nombre de sommets marques."""
    pts = points_freins(psk_path)
    pts = [i for i in pts if i < len(body.data.vertices)]
    if "RL_Freins" in body.vertex_groups: body.vertex_groups.remove(body.vertex_groups["RL_Freins"])
    if pts: body.vertex_groups.new(name="RL_Freins").add(pts, 1.0, "REPLACE")
    _FREINS[body.data.as_pointer()] = (len(body.data.vertices), sorted(pts))
    return len(pts)

def mesh_depuis_psk(nom, P, W, F, nmat, miroir=False, mat_faces=None):
    """mat_faces = liste (indice de face du PSK -> matériau) à la place de min(mi, nmat - 1) (roues)"""
    rc = _rapide()
    bm = bmesh.new()
    vv = [bm.verts.new((x * ECH, (y if miroir else -y) * ECH, z * ECH)) for x, y, z in P]
    uvl = bm.loops.layers.uv.new("UVMap")
    if rc is None:
        for i, (w0, w1, w2, mi, aux, sg) in enumerate(F):
            ws = [W[w0], W[w1], W[w2]] if miroir else [W[w2], W[w1], W[w0]]
            try: f = bm.faces.new([vv[w[0]] for w in ws])
            except ValueError: continue
            f.material_index = mat_faces[i] if mat_faces is not None else min(mi, max(nmat - 1, 0))
            for loop, w in zip(f.loops, ws): loop[uvl].uv = (w[2], 1.0 - w[3])
        me = bpy.data.meshes.new(nom); bm.to_mesh(me); bm.free()
        for p in me.polygons: p.use_smooth = True
        return me
    # même maillage, mêmes faces refusées par bmesh (sommet répété, face déjà là), UV écrites d'un coup après
    np = rc.np; nouv = bm.faces.new; mmax = max(nmat - 1, 0); garde = []
    for i, (w0, w1, w2, mi, aux, sg) in enumerate(F):
        a, b, c = (W[w0][0], W[w1][0], W[w2][0]) if miroir else (W[w2][0], W[w1][0], W[w0][0])
        try: f = nouv([vv[a], vv[b], vv[c]])
        except ValueError: continue
        f.material_index = mat_faces[i] if mat_faces is not None else min(mi, mmax); garde.append(i)
    me = bpy.data.meshes.new(nom); bm.to_mesh(me); bm.free()
    if garde:
        Fa = np.array([f_[:3] for f_ in F], np.int64)[garde]
        if not miroir: Fa = Fa[:, ::-1]
        U = np.fromiter((w[2] for w in W), np.float32, len(W)); V = np.fromiter((w[3] for w in W), np.float64, len(W))
        wd = Fa.ravel(); uv = np.empty((len(wd), 2), np.float32)
        uv[:, 0] = U[wd]; uv[:, 1] = (1.0 - V[wd]).astype(np.float32)
        me.uv_layers["UVMap"].data.foreach_set("uv", uv.ravel())
    me.polygons.foreach_set("use_smooth", np.ones(len(me.polygons), bool))
    return me

def positions_roues(bones, ancienne=False):
    """position monde (cm UE) de l'attache de chaque roue, parents compris : root_jnt n'est pas toujours a l'origine
    (2026-12-23 : NASCAR Toyota Camry, roues 21 cm trop en avant ; Thrice et Keanu, quelques cm trop bas).
    Attache = os *_Disc_jnt, comme le jeu (valeur d'usine de ProductAsset_Body_TA : LeftWheel / RightWheel). Corrigé le 2026-12-24 : c'était
    *_WheelTranslation_jnt, 1 à 14 cm du jeu trop à l'intérieur (213 voitures comparées à leur miniature officielle : écart restant nul, à un pixel près)."""
    from mathutils import Matrix, Quaternion
    out, monde = {}, []
    for k, (nm, par, q, p) in enumerate(bones):
        r = Quaternion((q[3], q[0], q[1], q[2]))
        loc = Matrix.Translation(p) @ (r if k == 0 else r.conjugated()).to_matrix().to_4x4()          # convention PSK : rotations des os enfants inversees
        monde.append(loc if k == 0 else monde[par] @ loc)
        m = re.match(r"(FL|FR|BL|BR)_(Disc|WheelTranslation)_jnt$", nm)
        if m and (m.group(2) == "WheelTranslation" if ancienne else m.group(2) == "Disc" or m.group(1) not in out):      # sans os de disque : l'ancienne attache
            t = tuple(monde[k].translation)
            out[m.group(1)] = p if max(abs(u - v) for u, v in zip(t, p)) < 0.02 else t               # deja bon : la valeur du jeu, au bit pres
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

def sections_binaire(upk, nom_sk, nb):
    """Emplacement de matériau de chaque section du modèle, lu dans le .upk : [0, 2, 3…] quand le jeu saute un matériau inutilisé (Breakout X, 2026-12-22).
    UModel renumérote les sections 0, 1, 2… : sans cette table, toutes les matières se décalent d'un cran. None si rien de sûr n'est lu."""
    import struct
    if SC not in sys.path: sys.path.insert(0, SC)
    from inspecter_upk import Pkg
    p = Pkg(upk); e = next(x for x in p.exports if x["classe"] == "SkeletalMesh" and x["nom"] == nom_sk); b = p.b; fin = e["offset"] + e["taille"]
    for o in range(e["offset"], min(fin - 40, e["offset"] + 400000)):          # nombre de sections, puis (matériau, bloc, 1er indice, triangles, tri) à la suite
        if b[o] != nb or b[o + 1:o + 4] != b"\0\0\0" or b[o + 8:o + 12] != b"\0\0\0\0": continue
        L, base, x = [], 0, o + 4
        for _ in range(nb):
            m, c, bi, nt, ts = struct.unpack_from("<HHiiB", b, x); x += 13
            if bi != base or not 0 < nt < 400000 or m >= 24 or c > 64 or ts > 8: L = None; break
            L.append(m); base += nt * 3
        if L and base > 600: return L
    return None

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
_PRE = {}       # chemin TGA -> tâche (octets du PNG) lancée par precharger_textures() ; tout reste en mémoire, rien de plus sur disque

def _cle(p):
    return os.path.normcase(os.path.abspath(p))

def _source_tga(export_dir, nom):
    for root in (export_dir, WHEEL_EXPORT, EXP_COMMUN):
        c = os.path.join(root, "Texture2D", nom + ".tga")
        if os.path.exists(c): return c if os.path.getsize(c) >= 200 else None
    return None

def _png_module():
    try:
        if SC not in sys.path: sys.path.insert(0, SC)
        import png_rapide
        return png_rapide
    except Exception as e:
        print("png_rapide indisponible (%s) : enregistrement par Blender" % e)
        return None

def precharger_textures(export_dir):
    """2026-12-05 : lance tout de suite, sur les autres cœurs, la conversion des textures que la voiture va demander (citées par ses
    matériaux, biseaux du paquet, jante OEM+) pendant que Blender monte le maillage : image() n'a plus qu'à écrire le PNG.
    Une texture non prévue passe par le chemin normal ; une prévue pour rien est oubliée (oublier_prechargement)."""
    pr = _png_module()
    if pr is None: return 0
    try: import OpenImageIO
    except Exception: return 0
    noms = {"wheel_rl204_D"}
    md = os.path.join(export_dir, "MaterialInstanceConstant")
    if os.path.isdir(md):
        for f in os.listdir(md):
            if f.endswith(".props.txt"):
                for l in props(os.path.join(md, f)):
                    m = re.search(r"Texture2D'([^']*)'", l)
                    if m: noms.add(m.group(1).split(".")[-1])
    td = os.path.join(export_dir, "Texture2D")
    if os.path.isdir(td):
        noms |= {x[:-4] for x in os.listdir(td) if re.search(r"(bevel_rgb|fx_?masks?(_tier_?\d+)?)\.tga$", x, re.I)}
    srcs = sorted({s for s in (_source_tga(export_dir, n) for n in noms) if s}, key=os.path.getsize, reverse=True)   # les plus grosses d'abord
    for s in srcs:
        k = _cle(s)
        if k not in _PRE: _PRE[k] = pr.pool_lecture().submit(pr.tga_en_png, s)
    return len(srcs)

def oublier_prechargement():
    for t in _PRE.values(): t.cancel()
    _PRE.clear()

def _png_pret(src):
    """octets du PNG préparés pour src (attend la tâche ; la fait ici si elle n'a pas encore démarré), ou None"""
    t = _PRE.pop(_cle(src), None)
    if t is None: return None
    try:
        r = _png_module().tga_en_png(src) if t.cancel() else t.result()
        return r[0] if r else None
    except Exception as e:
        print("texture préparée inutilisable (%s) : %s" % (os.path.basename(src), e))
        return None

def _png_rapide(im, dst, w, h):
    """écrit le PNG avec png_rapide.py (mêmes pixels que im.save(), 2x plus vite sur plusieurs cœurs, 2026-12-05).
    False = cas non couvert (image flottante, profondeur inhabituelle, module absent) : l'appelant garde im.save()."""
    try:
        if im.is_float or im.depth not in (24, 32) or tuple(im.size) != (w, h): return False
        pr = _png_module()
        if pr is None: return False
        import numpy as np
        a = np.empty(w * h * 4, np.float32); im.pixels.foreach_get(a)
        pr.ecrire(dst, a, w, h, 4 if im.depth == 32 else 3)
        return True
    except Exception as e:
        print("png_rapide en échec (%s) : enregistrement par Blender" % e)
        try:
            if os.path.exists(dst): os.remove(dst)
        except OSError: pass
        return False

def image(export_dir, nom_tex, dossier_tex, srgb):
    """nom_tex = 'pkg.Nom' ou 'Nom' ; cherche Nom.tga dans l'export, le copie en PNG, renvoie l'image Blender (ou None)."""
    nom = nom_tex.split(".")[-1]
    src = _source_tga(export_dir, nom)
    if src is None: return None
    os.makedirs(dossier_tex, exist_ok=True)
    dst = os.path.join(dossier_tex, nom + ".png")
    if not os.path.exists(dst):
        data = _png_pret(src)
        if data is not None:
            _png_module().ecrire_octets(dst, data)
        else:
            hdr = open(src, "rb").read(18); w = int.from_bytes(hdr[12:14], "little"); h = int.from_bytes(hdr[14:16], "little")
            im = bpy.data.images.load(src); im.alpha_mode = "CHANNEL_PACKED"
            im.scale(w, h)                                  # force le chargement des pixels (identite)
            if not _png_rapide(im, dst, w, h):
                im.filepath_raw = dst; im.file_format = "PNG"; im.save()
            bpy.data.images.remove(im)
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

# ------------------------------------------------------------------ modèles simplifiés (validés sur l'Octane le 2026-11-21)
# « Groupes RL simplifiés.blend » contient tes deux groupes tels que tu les as montés (disposition et chemins compris) :
#   « RL Octane | Carrosserie (paillettes) » : nœuds image Diffuse / Courbure / Biseaux / Décal
#   « RL Octane | Châssis (brossé) »          : nœuds image Diffuse / Masques / Normale / Brossé
# Pour chaque voiture de la même base, on copie le groupe et on remplace seulement les images.
MODELES = os.path.join(SC, "Groupes RL simplifiés.blend")
MODELE_CARROSSERIE = "RL Octane | Carrosserie (paillettes)"
MODELE_CHASSIS = "RL Octane | Châssis (brossé)"
_NEUTRES = {"Diffuse": (1, 1, 1, 1), "Courbure": (0.5, 0.0, 0.5, 1), "Biseaux": (1, 1, 1, 1), "Masques": (0, 0, 0, 1), "Normale": (1, 0.5, 1, 0.5),
            "Lumières": (0, 0, 0, 1), "Lumières en plus": (0, 0, 0, 1), "Tressage": (0.5, 0.5, 1, 1), "Zones": (0, 0, 0, 1)}
# familles faites le 2026-11-22 (DB5, Valhalla) : mêmes principes, un modèle par base
MODELE_CARROSSERIE_CHROME = "RL DB5 | Carrosserie (paillettes + chrome)"   # carrosserie avec BodyMasks : zone 0,74 = chrome
MODELE_CHASSIS_RGB = "RL DB5 | Châssis (RGB_Masks)"                         # châssis RGB_Masks + RGB_Emissives (R phares, G feux arrière, B boost)
MODELE_CHASSIS_LUM = "RL Valhalla | Châssis (lumières en plus)"            # châssis Diffuse/Masks/Normal + AdditionalEmissiveMap
MODELE_GARNITURES = "RL Valhalla | Garnitures"                              # garnitures avec BodyTextures_Map (R courbure, G AO) + TrimColor
MODELE_CARBONE = "RL Valhalla | Carbone"                                    # matériau « …CarbonFiber » : normale de carbone du jeu en motif
MODELE_LOGOS = "RL Valhalla | Logos"                                        # matériau « …decal » du modèle (logos découpés par l'alpha)
MODELE_VERRE = "RL | Verre"                                                 # verre : Mode Cycles (verre fin) / EEVEE / Opaque
MODELE_CARROSSERIE_BB = "RL Battle Bus | Carrosserie (paillettes + usure)"  # Battle Bus (2026-11-23) : Skin R = peinture, G = usure ; le reste = couleur secondaire
MODELE_CYBER_CARROSSERIE = "RL Cybertruck | Carrosserie (inox brossé)"      # Tesla Cybertruck (2026-11-23) : inox brossé, teinte du décal limitée au dessin
MODELE_CYBER_BENNE = "RL Cybertruck | Couvre-benne (inox brossé)"
MODELE_CYBER_PLASTIQUE = "RL Cybertruck | Plastique (caoutchouc)"           # caoutchouc procédural : cadres, rétros, passages de roue, pare-chocs, grille, montants
CYBER_ROLES = {"mic_trim_future": "plastique", "mic_future_b-c_pillars": "plastique", "mic_trim_future_cover": "couvre-benne"}

def modeles_disponibles():
    return os.path.isfile(MODELES)

def image_unie(nom, couleur):
    """image 4x4 d'une couleur, en remplacement d'une texture absente (courbure neutre, biseaux blancs, normale plate…)"""
    im = bpy.data.images.get(nom)
    if im is None:
        im = bpy.data.images.new(nom, 4, 4, alpha=True); im.generated_color = couleur
        im.colorspace_settings.name = "Non-Color"
    return im

_GRIS = {}         # (fichier, taille, seuil) -> réponse de diffuse_en_gris (la même image est testée deux fois par voiture)

def diffuse_en_gris(im, seuil=0.02):
    """la diffuse de carrosserie est-elle un masque en niveaux de gris (base Octane : blanc = peinture, ~0,24 = garniture, 0,08 = vitres) ?"""
    if im is None: return False
    cle = (bpy.path.abspath(im.filepath), tuple(im.size), seuil) if im.source == "FILE" and im.filepath and not im.is_dirty else None
    if cle is not None and cle in _GRIS: return _GRIS[cle]
    r = _diffuse_en_gris(im, seuil)
    if cle is not None: _GRIS[cle] = r
    return r

def _diffuse_en_gris(im, seuil):
    try:
        import numpy as np
        w, h = im.size; a = np.empty(w * h * 4, np.float32); im.pixels.foreach_get(a); a = a.reshape(-1, 4)[::17]
        return float((a[:, :3].max(1) - a[:, :3].min(1)).mean()) < seuil and float((a[:, 0] > 0.9).mean()) > 0.1
    except Exception:
        return False

def groupe_modele(nom_modele, nouveau_nom, images, reglages=None):
    """copie du groupe modèle (sa disposition), renommée ; images = {nom du nœud image : image Blender ou None (-> neutre)} ;
    reglages = {nom d'entrée : valeur par défaut}"""
    avant = set(bpy.data.node_groups.keys()) ; img_avant = set(bpy.data.images.keys())
    with bpy.data.libraries.load(MODELES, link=False) as (src, dst):
        dst.node_groups = [nom_modele]
    g = dst.node_groups[0]; g.name = nouveau_nom
    # sous-groupes déjà présents dans le fichier (« RL | Normale DXT5nm ») : on réutilise l'existant au lieu d'un doublon .001
    for n in g.nodes:
        if n.type == "GROUP" and n.node_tree and n.node_tree.name not in avant:
            base = re.sub(r"\.\d{3}$", "", n.node_tree.name)
            if base in avant and base != n.node_tree.name:
                dbl = n.node_tree; n.node_tree = bpy.data.node_groups[base]
                if dbl.users == 0: bpy.data.node_groups.remove(dbl)
    for nom, im in images.items():
        n = g.nodes.get(nom)
        if n is None or n.type != "TEX_IMAGE": continue
        if im is None and nom in _NEUTRES: im = image_unie("RL neutre (%s)" % nom, _NEUTRES[nom])
        espace = n.image.colorspace_settings.name if n.image else n.get("espace", "")       # modèle nettoyé (dépôt GitHub) : pas d'image, espace gardé dans le nœud
        if im is not None and nom != "Décal": im.colorspace_settings.name = "sRGB" if (nom in ("Diffuse", "Diffuse (A = AO)") and espace == "sRGB") else "Non-Color"
        n.image = im
    for k, v in (reglages or {}).items():
        it = next((i for i in g.interface.items_tree if i.item_type == "SOCKET" and i.in_out == "INPUT" and i.name == k), None)
        if it is not None:
            try: it.default_value = v
            except Exception: pass
    for nom in set(bpy.data.images.keys()) - img_avant:          # images du modèle (Octane) qui ne servent plus
        im = bpy.data.images.get(nom)
        if im is not None and im.users == 0: bpy.data.images.remove(im)
    return g

def decal_vide():
    vide = bpy.data.images.get("RL décal vide") or bpy.data.images.new("RL décal vide", 4, 4, alpha=True)
    try: vide.generated_color = (0, 0, 0, 0)
    except Exception: pass
    return vide

def biseaux_du_paquet(export_dir, dossier_tex):
    """texture « …_Bevel_RGB » du paquet de la voiture (masques des biseaux, alpha = AO), sinon None"""
    td = os.path.join(export_dir, "Texture2D")
    if not os.path.isdir(td): return None
    f = next((x[:-4] for x in sorted(os.listdir(td)) if re.search(r"(bevel_rgb|fx_?masks?(_tier_?\d+)?)\.tga$", x, re.I)), None)      # DB5 : « Amber_Body_FXMasks » = même rôle que Bevel_RGB
    return image(export_dir, f, dossier_tex, False) if f else None

def chassis_base_octane(mic):
    """Diffuse + Masks (+ Normal : Backfire n'en a pas) ; AOMap en plus accepté (voir masque_avec_ao)"""
    t = mic["tex"] if mic else {}
    return set(t) - {"AOMap"} in ({"Diffuse", "Masks", "Normal"}, {"Diffuse", "Masks"}) and not re.search(r"pbr", t.get("Masks", ""), re.I)

def _ecrire_png(nom, w, h, px, dossier_tex, srgb):
    """écrit une image calculée (canaux bruts, alpha séparé) dans le dossier de la voiture et la recharge comme les autres textures"""
    os.makedirs(dossier_tex, exist_ok=True); dst = os.path.join(dossier_tex, nom + ".png")
    im = bpy.data.images.new("_tmp_" + nom, w, h, alpha=True); im.alpha_mode = "CHANNEL_PACKED"; im.colorspace_settings.name = "Non-Color"
    im.pixels.foreach_set(px); im.filepath_raw = dst; im.file_format = "PNG"; im.save(); bpy.data.images.remove(im)
    r = bpy.data.images.load(dst, check_existing=True); r.reload()
    r.filepath = bpy.path.relpath(dst) if bpy.data.filepath else dst
    r.alpha_mode = "CHANNEL_PACKED"; r.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
    return r

def _pixels(im, w=None, h=None):
    import numpy as np
    src = im
    if w and tuple(im.size) != (w, h):
        src = im.copy(); src.scale(w, h)
    a = np.empty(src.size[0] * src.size[1] * 4, np.float32); src.pixels.foreach_get(a)
    if src is not im: bpy.data.images.remove(src)
    return a.reshape(-1, 4)

def masque_avec_ao(M, mic, export_dir, dossier_tex):
    """AOMap distincte de la diffuse (Mudpie, Rivian) : multipliée dans l'alpha du masque, là où le groupe de châssis lit l'AO.
    Quand AOMap = la diffuse (Corvette ZR1, NeoBike), le paramètre ne sert à rien : masque inchangé."""
    t = mic["tex"] if mic else {}
    if M is None or "AOMap" not in t or t["AOMap"] == t.get("Diffuse"): return M
    ao = image(export_dir, t["AOMap"], dossier_tex, False)
    if ao is None: return M
    w, h = M.size; m = _pixels(M).copy(); m[:, 3] *= _pixels(ao, w, h)[:, 0]
    return _ecrire_png(os.path.splitext(M.name)[0] + "_avecAO", w, h, m.ravel(), dossier_tex, False)

def image_decoupee(export_dir, nom_rgb, nom_masque, dossier_tex):
    """logos dont la découpe est dans une texture _Mask (Edison, Manual, Mudpie) : couleur + alpha = rouge du masque"""
    c = image(export_dir, nom_rgb, dossier_tex, True); k = image(export_dir, nom_masque, dossier_tex, False)
    if c is None or k is None: return c
    w, h = c.size; p = _pixels(c).copy(); p[:, 3] = _pixels(k, w, h)[:, 0]
    return _ecrire_png(nom_rgb + "_decoupe", w, h, p.ravel(), dossier_tex, True)

def carrosserie_base_octane(mic, D):
    """même base que l'Octane : diffuse = masque gris (peinture / garniture / vitres, alpha = AO) + courbure.
    Un BodyMasks en plus ne change rien (DB5 : son rouge = la même zone peinte que la diffuse) -> accepté depuis le 2026-11-21."""
    t = mic["tex"] if mic else {}
    return "Masks" not in t and "CurvaturePack" in t and diffuse_en_gris(D)

def groupe_carrosserie_modele(prefix, D, courbure, biseaux):
    return groupe_modele(MODELE_CARROSSERIE, prefix + " | Carrosserie (paillettes)",
                         {"Diffuse": D, "Courbure": courbure, "Biseaux": biseaux, "Décal": decal_vide()}, {"Décal (0/1)": 0})

def groupe_chassis_modele(prefix, D, N, M, mic, dossier_tex=None):
    v = mic["vec"] if mic else {}
    reg = {}
    if "HeadlightColor" in v: reg["Couleur phares"] = tuple(v["HeadlightColor"][:3]) + (1,)
    if "TailLightColor" in v: reg["Couleur feux arrière"] = tuple(v["TailLightColor"][:3]) + (1,)
    if chassis_battle_bus(mic): reg = lumieres_du_jeu(mic)          # validé sur le Battle Bus ; les autres châssis de cette base gardent leurs valeurs
    imgs = {"Diffuse": D, "Masques": M, "Normale": N}
    if dossier_tex:          # brossé copié dans le dossier de la voiture (chemin court et portable, comme les autres textures)
        br = image(EXP_COMMUN, "BrushedMetal_Normal", dossier_tex, False)
        if br is not None: imgs["Brossé"] = br
    return groupe_modele(MODELE_CHASSIS, prefix + " | Châssis (brossé)", imgs, reg)

# ------------------------------------------------------------------ familles DB5 / Valhalla (2026-11-22)
def _couleur_jeu(v, *cles):
    """couleur du MIC ramenée à 1 (une couleur Unreal peut valoir 3) -> ((r,g,b,1), facteur retiré) ; None si absente"""
    for k in cles:
        c = v.get(k)
        if c:
            m = max(c[:3])
            if m > 1: return tuple(x / m for x in c[:3]) + (1,), m
            return tuple(c[:3]) + (1,), 1.0
    return None, 1.0

def carrosserie_avec_chrome(mic):
    return bool(mic) and "BodyMasks" in mic["tex"]

def groupe_carrosserie_chrome(prefix, D, courbure, biseaux, mic=None, carbone=None):
    """2026-12-06 : « Couleur garniture » = TrimColor du MIC quand il en a un (Valhalla 007 : 0,074, presque noir ; la DB5 n'en a pas,
    elle garde le gris du modèle) ; `carbone` = normale de fibre de carbone du paquet -> tressage + vernis sur la zone garniture"""
    reg = {"Décal (0/1)": 0}
    c, _k = _couleur_jeu(mic["vec"], "TrimColor") if mic else (None, 1.0)
    if c: reg["Couleur garniture"] = c
    if carbone is not None: reg["Rugosité hors peinture"] = 0.3          # comme le groupe « RL Valhalla | Carbone » validé
    g = groupe_modele(MODELE_CARROSSERIE_CHROME, prefix + " | Carrosserie (paillettes + chrome)",
                      {"Diffuse": D, "Courbure": courbure, "Biseaux": biseaux, "Décal": decal_vide()}, reg)
    if carbone is not None:
        try: carbone_sur_garniture(g, carbone)
        except Exception as e: print("carbone non ajouté (%s)" % e)
    return g

def carbone_du_paquet(export_dir, dossier_tex):
    """normale de fibre de carbone livrée avec la carrosserie (Valhalla 007 : « CarbonFiber_Heaven_Flipped_N »), sinon None"""
    td = os.path.join(export_dir, "Texture2D")
    if not os.path.isdir(td): return None
    f = next((x[:-4] for x in sorted(os.listdir(td)) if re.search(r"carbon\w*_n\.tga$", x, re.I)), None)
    return image(export_dir, f, dossier_tex, False) if f else None

def carbone_sur_garniture(g, img):
    """dans la COPIE du groupe DB5 de cette voiture (le modèle ne change pas) : zone garniture = 1 - peinture - chrome - vitres ;
    tressage (normale du jeu, coordonnées objet x 4 comme « RL Valhalla | Carbone ») mélangé aux paillettes par ce masque,
    vernis de la peinture étendu à cette zone, entrée « Force du tressage »"""
    nt = g; bs = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    sk = lambda socks, ident: next(x for x in socks if x.identifier == ident)      # « A », « B »… existent en plusieurs types : par identifiant
    gi_sock = {it.name: it.identifier for it in nt.interface.items_tree if it.item_type == "SOCKET" and it.in_out == "INPUT"}
    def facteur_du_mix(nom_entree):           # Mix couleur dont B vient de l'entrée `nom_entree` -> source de son facteur
        for n in nt.nodes:
            if n.type == "MIX" and sk(n.inputs, "B_Color").is_linked:
                l = sk(n.inputs, "B_Color").links[0]
                if l.from_node.type == "GROUP_INPUT" and l.from_socket.identifier == gi_sock.get(nom_entree):
                    return sk(n.inputs, "Factor_Float").links[0].from_socket
        raise RuntimeError("zone « %s » introuvable" % nom_entree)
    zc, zv = facteur_du_mix("Couleur chrome"), facteur_du_mix("Couleur vitres")
    coat = bs.inputs["Coat Weight"].links[0].from_node                     # P x Vernis
    zp = coat.inputs[0].links[0].from_socket
    nm_paillettes = bs.inputs["Normal"].links[0].from_socket
    x0, y0 = bs.location.x - 900, bs.location.y - 700
    def math(op, a, b, x, y, lab):
        m = nt.nodes.new("ShaderNodeMath"); m.operation = op; m.location = (x, y); m.label = lab
        for i, v in enumerate((a, b)):
            if isinstance(v, (int, float)): m.inputs[i].default_value = v
            else: nt.links.new(v, m.inputs[i])
        return m.outputs[0]
    s1 = math("ADD", zp, zc, x0, y0, "peinture + chrome"); s2 = math("ADD", s1, zv, x0, y0 - 160, "+ vitres")
    zg = math("SUBTRACT", 1.0, s2, x0 + 180, y0 - 80, "zone garniture (carbone)"); zg.node.use_clamp = True
    it = nt.interface.new_socket("Force du tressage", in_out="INPUT", socket_type="NodeSocketFloat")
    it.default_value, it.min_value, it.max_value = 1.0, 0.0, 3.0
    it.description = "relief du tressage de carbone sur la zone garniture (normale du jeu)"
    pan = next((p for p in nt.interface.items_tree if p.item_type == "PANEL" and p.name == "Réglages"), None)
    if pan is not None:
        try: nt.interface.move_to_parent(it, pan, len(pan.interface_items))
        except Exception: pass
    gi = nt.nodes.new("NodeGroupInput"); gi.location = (x0 + 180, y0 - 300); gi.label = "Force du tressage"
    for o in gi.outputs: o.hide = o.name != "Force du tressage"
    tc = nt.nodes.new("ShaderNodeTexCoord"); tc.location = (x0 - 400, y0 - 450)
    mp = nt.nodes.new("ShaderNodeMapping"); mp.location = (x0 - 200, y0 - 450); mp.inputs["Scale"].default_value = (4.0, 4.0, 4.0)
    tx = nt.nodes.new("ShaderNodeTexImage"); tx.name = "Tressage"; tx.label = "Tressage carbone (normale du jeu)"; tx.location = (x0, y0 - 450)
    img.colorspace_settings.name = "Non-Color"; tx.image = img
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"]); nt.links.new(mp.outputs["Vector"], tx.inputs["Vector"])
    nm = nt.nodes.new("ShaderNodeNormalMap"); nm.location = (x0 + 400, y0 - 450); nm.label = "Normale carbone"
    nt.links.new(tx.outputs["Color"], nm.inputs["Color"])
    nt.links.new(math("MULTIPLY", zg, gi.outputs["Force du tressage"], x0 + 400, y0 - 250, "force x zone"), nm.inputs["Strength"])
    mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "VECTOR"; mx.location = (x0 + 620, y0 - 300); mx.label = "Paillettes / carbone"
    nt.links.new(zg, sk(mx.inputs, "Factor_Float")); nt.links.new(nm_paillettes, sk(mx.inputs, "A_Vector")); nt.links.new(nm.outputs["Normal"], sk(mx.inputs, "B_Vector"))
    nt.links.new(sk(mx.outputs, "Result_Vector"), bs.inputs["Normal"])
    nt.links.new(math("ADD", zp, zg, coat.location.x - 200, coat.location.y - 120, "peinture + carbone"), coat.inputs[0])

def carrosserie_battle_bus(mic):
    t = mic["tex"] if mic else {}
    return (t.get("Diffuse") or "").endswith("BB_Body_D") and "Skin" in t and "CurvaturePack" in t

def groupe_carrosserie_bb(prefix, D, courbure, zones):
    return groupe_modele(MODELE_CARROSSERIE_BB, prefix + " | Carrosserie (paillettes + usure)",
                         {"Diffuse": D, "Courbure": courbure, "Zones": zones, "Décal": decal_vide()}, {"Décal (0/1)": 0})

def role_cybertruck(code, nom_mat, typ):
    """rôle d'un matériau du Tesla Cybertruck (paquet Future) ; None pour les autres voitures et pour ses châssis / vitres"""
    if code.lower() != "future": return None
    if typ == "carrosserie": return "carrosserie"
    return CYBER_ROLES.get(nom_mat.lower())

def groupe_cyber_carrosserie(prefix, D, courbure, fx, brosse):
    return groupe_modele(MODELE_CYBER_CARROSSERIE, prefix + " | Carrosserie (inox brossé)",
                         {"Diffuse (A = AO)": D, "Courbure (R)": courbure, "FXMasks (A = AO)": fx, "Brossé": brosse, "Décal": decal_vide()}, {"Décal (0/1)": 0})

def groupe_cyber_benne(prefix, brosse):
    return groupe_modele(MODELE_CYBER_BENNE, prefix + " | Couvre-benne (inox brossé)", {"Brossé": brosse})

def groupe_cyber_plastique(prefix, coa):
    return groupe_modele(MODELE_CYBER_PLASTIQUE, prefix + " | Plastique (caoutchouc)", {"Courbure (R) / AO (G)": coa})

def chassis_battle_bus(mic):
    return bool(mic) and (mic["tex"].get("Diffuse") or "").endswith("BB_Chassis_D")

def lumieres_du_jeu(mic):
    """valeurs du MIC : couleur ramenée à 1, force = luminosité / 10 × facteur ; boost = luminosité × intensité × facteur"""
    v, s = mic["vec"], mic["sca"]; reg = {}
    for nom, cle_c, cle_f in (("phares", "HeadlightColor", "HeadlightBrightness"), ("feux arrière", "TailLightColor", "TailLightBrightness")):
        c, k = _couleur_jeu(v, cle_c)
        if c: reg["Couleur " + nom] = c
        if c and cle_f in s: reg["Force " + nom] = s[cle_f] / 10.0 * k
    c, k = _couleur_jeu(v, "BoostGlowColor")
    if c: reg["Couleur boost"] = c
    if c and "BoostGlowBrightness" in s and s.get("BoostGlowIntensity", 0) > 0: reg["Force boost"] = s["BoostGlowBrightness"] * s["BoostGlowIntensity"] * k
    return reg

def chassis_base_rgb(mic):
    return bool(mic) and {"RGB_Masks", "RGB_Emissives"} <= set(mic["tex"])

def chassis_base_lumieres(mic):
    t = mic["tex"] if mic else {}
    return set(t) - {"AOMap"} == {"AdditionalEmissiveMap", "Diffuse", "Masks", "Normal"} and not re.search(r"pbr", t.get("Masks", ""), re.I)

def groupe_chassis_rgb(prefix, D, N, M, L, mic):
    """valeurs du jeu comme sur la DB5 : force = intensité / 10 ; boost = luminosité × intensité × facteur de couleur"""
    v = mic["vec"] if mic else {}; s = mic["sca"] if mic else {}; reg = {}
    for nom, cles, cle_f in (("phares", ("Headlight_Color", "HeadlightColor"), ("Headlight_Intensity", "HeadlightBrightness")),
                             ("feux arrière", ("Brake_Light_Color", "TailLightColor"), ("Brake_Light_Intensity", "TailLightBrightness"))):
        c, k = _couleur_jeu(v, *cles)
        if c: reg["Couleur " + nom] = c
        f = next((s[x] for x in cle_f if x in s), None)
        if f is not None: reg["Force " + nom] = f / 10.0 * k
    c, k = _couleur_jeu(v, "BoostGlowColor")
    if c: reg["Couleur boost"] = c
    if "BoostGlowBrightness" in s and s.get("BoostGlowIntensity", 0) > 0: reg["Force boost"] = s["BoostGlowBrightness"] * s["BoostGlowIntensity"] * k
    return groupe_modele(MODELE_CHASSIS_RGB, prefix + " | Châssis (RGB_Masks)", {"Diffuse": D, "Normale": N, "Masques": M, "Lumières": L}, reg)

def groupe_chassis_lumieres(prefix, D, N, M, E, mic):
    """valeurs du jeu comme sur la Valhalla : force = luminosité / 10 × facteur de couleur"""
    v = mic["vec"] if mic else {}; s = mic["sca"] if mic else {}; reg = {}
    for nom, cle_c, cle_f in (("phares", "HeadlightColor", "HeadlightBrightness"), ("feux arrière", "TailLightColor", "TailLightBrightness"),
                              ("boost", "BoostGlowColor", "BoostGlowBrightness")):
        c, k = _couleur_jeu(v, cle_c)
        if c: reg["Couleur " + nom] = c
        if cle_f in s and c: reg["Force " + nom] = s[cle_f] / 10.0 * k
    parts = s.get("Chassis_EmissiveBrightness_Parts", 1.0)
    for nom, cle in (("feux latéraux / central", "Emissive Color (RedMask)"), ("clignotants", "Emissive Color (GreenMask)")):
        c, k = _couleur_jeu(v, cle)
        if c: reg["Couleur " + nom] = c; reg["Force " + nom] = parts / 10.0 * k
    return groupe_modele(MODELE_CHASSIS_LUM, prefix + " | Châssis (lumières en plus)", {"Diffuse": D, "Normale": N, "Masques": M, "Lumières en plus": E}, reg)

def groupe_garnitures_modele(prefix, C, mic):
    reg = {}
    c = (mic["vec"].get("TrimColor") or mic["vec"].get("PlasticColor")) if mic else None
    if c: reg["Couleur garniture (TrimColor)"] = tuple(c[:3]) + (1,)
    return groupe_modele(MODELE_GARNITURES, prefix + " | Garnitures", {"Courbure": C}, reg)

def groupe_carbone_modele(prefix, dossier_tex):
    return groupe_modele(MODELE_CARBONE, prefix + " | Carbone", {"Tressage": image(EXP_COMMUN, "CarbonFiber_Flipped_N", dossier_tex, False)})

def groupe_logos_modele(prefix, D, N):
    return groupe_modele(MODELE_LOGOS, prefix + " | Logos", {"Diffuse": D, "Normale": N})

def textures_material3(export_dir, nom):
    """textures référencées par un Material3 du paquet (matériau sans paramètres, ex. MAT_Numb_decal) -> [noms]"""
    return re.findall(r"Texture2D'[^.']*\.([^']+)'", "\n".join(l for l in props(os.path.join(export_dir, "Material3", nom + ".props.txt")) if "ReferencedTextures[" in l))

def verre_modele():
    """remplace le « RL | Verre » de build_groups() par le modèle à 3 modes"""
    if not modeles_disponibles(): return False
    old = bpy.data.node_groups.get(MODELE_VERRE)
    if old is not None: bpy.data.node_groups.remove(old)
    groupe_modele(MODELE_VERRE, MODELE_VERRE, {}); return True

def mic_commun(code):
    """MIC de carrosserie rangé dans le paquet commun (Octane : MIC_Body_Octane dans Startup)"""
    for nom in ("MIC_Body_%s" % code, "MIC_Body_%s_Paintable" % code):
        p = os.path.join(EXP_COMMUN, "MaterialInstanceConstant", nom + ".props.txt")
        if os.path.exists(p): return lire_mic(p)
    return None

# ------------------------------------------------------------------ voitures validées une à une (2026-11-23)
# recettes_voitures.json : pour chaque emplacement, le groupe de « Groupes RL simplifiés.blend », la texture de chaque nœud et les valeurs du panneau.
_RECETTES = {}

_FAMILLES = {}

def recette_slot(code, slot, nom_mat):
    """recette de cet emplacement ; None si la voiture n'a pas été validée ou si le matériau du jeu a changé.
    familles_voitures.json (ou RL_FAMILLES, pour un essai) : autres voitures d'une famille, groupe de la voiture modèle avec leurs propres textures."""
    if not _RECETTES:
        try: _RECETTES.update(json.load(open(os.path.join(SC, "recettes_voitures.json"), encoding="utf-8"))["voitures"])
        except Exception: _RECETTES["_"] = {}
        try: _FAMILLES.update(json.load(open(os.environ.get("RL_FAMILLES") or os.path.join(SC, "familles_voitures.json"), encoding="utf-8"))["voitures"])
        except Exception: _FAMILLES["_"] = {}
    if not modeles_disponibles(): return None
    for src in (_RECETTES, _FAMILLES):
        r = (src.get(code.lower()) or {}).get("slots", {}).get(str(slot))
        if r and r["mic"].lower() == nom_mat.lower(): return r
    return None

def materiau_recette(r, export_dir, dossier_tex, manquantes):
    """monte le matériau d'une recette : un seul groupe par voiture quand deux emplacements partagent le même"""
    if r["groupe"] == MODELE_VERRE:
        return materiau_simple(r["materiau"], MODELE_VERRE, r["valeurs"])
    g = bpy.data.node_groups.get(r["groupe"])
    if g is None:
        imgs, espaces = {}, {}
        for noeud, t in r["images"].items():
            if t is None:
                imgs[noeud] = decal_vide() if noeud == "Décal" else None; continue
            if "unie" in t:                                       # texture unie du jeu : remplacée par sa couleur
                imgs[noeud] = image_unie("RL unie (%s)" % ", ".join("%.3f" % c for c in t["unie"]), tuple(t["unie"])); continue
            racine = os.path.join(_TOOLS, *t["racine"].split("/")) if t.get("racine") else export_dir
            im = image(racine, t["tex"], dossier_tex, t["espace"] == "sRGB")
            if im is None: manquantes.append(t["tex"])
            imgs[noeud] = im; espaces[noeud] = t["espace"]
        g = groupe_modele(r.get("modele_groupe", r["groupe"]), r["groupe"], imgs)
        for noeud, esp in espaces.items():
            n = g.nodes.get(noeud)
            if n is not None and n.image is not None: n.image.colorspace_settings.name = esp
    m = un_panneau(r["materiau"], g, r["label"])
    pa = m.node_tree.nodes["Panneau"]
    for k, v in r["valeurs"].items():
        if k in pa.inputs:
            try: pa.inputs[k].default_value = v
            except Exception: pass
    return m

# ------------------------------------------------------------------ couleur de base des voitures (2026-11-24)
BLEU_OCTANE = (0.0, 0.0, 0.2138, 1.0)        # « Couleur peinture » de son Octane validé (Octane - base shaders.blend)

_LICENCES = []

def voiture_sous_licence(code):
    """items.json : carrosserie marquée IsLicensed (Batmobile, Ecto-1, K.I.T.T.…) -> elle garde ses couleurs. Pas le champ DLC : il contient aussi Dominus, Takumi…"""
    if not _LICENCES:
        try:
            its = json.load(open(os.path.join(_TOOLS, "telechargements", "items.json"), encoding="utf-8"))["Items"]
            _LICENCES.append({i["AssetPackage"].lower() for i in its if i.get("Slot") == "Body" and any(x.get("Key") == "IsLicensed" for x in i.get("Attributes") or [])})
        except Exception:
            _LICENCES.append(set())
    return ("body_%s_sf.upk" % code.lower()) in _LICENCES[0]

def bleu_octane_par_defaut(me, code=""):
    """« Couleur peinture » grise (non blanche) -> bleu de l'Octane, seulement sur les carrosseries à masque gris (base Octane).
    Gardent leurs couleurs : voitures sous licence, carrosseries dont la diffuse est en couleur (le look est dans la texture :
    McQueen, Turtle Van, Ecto-1…), blanc (couleur portée par la texture) et couleurs relevées (Battle Bus, Patty Wagon, Jeep…). -> matériaux changés"""
    if code and voiture_sous_licence(code): return []
    fait = []
    for m in me.materials:
        if m is None or m.node_tree is None: continue
        for n in m.node_tree.nodes:
            if n.type != "GROUP" or "Couleur peinture" not in n.inputs: continue
            c = n.inputs["Couleur peinture"].default_value
            if not (max(c[:3]) - min(c[:3]) < 0.05 and max(c[:3]) < 0.99): continue
            d = next((x for x in n.node_tree.nodes if x.type == "TEX_IMAGE" and x.name in ("Diffuse", "Diffuse (A = AO)") and x.image is not None), None) if n.node_tree else None
            if d is not None and d.image.size[0] > 4 and not diffuse_en_gris(d.image): continue
            n.inputs["Couleur peinture"].default_value = BLEU_OCTANE; fait.append(m.name)
    return fait

# ------------------------------------------------------------------ roue de base = la roue OEM+ validée de la bibliothèque (2026-11-24)
def roue_de_base(sortie):
    """.blend de la roue OEM+ de la bibliothèque : dossier « Roues » à côté de « Voitures » (sinon RL_LIB_ROUES) ; None si absente"""
    import glob
    for d in (os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(sortie))), "Roues"), os.environ.get("RL_LIB_ROUES", "")):
        if d and os.path.isdir(d):
            f = glob.glob(os.path.join(glob.escape(d), "*(wheel_oemplus_SF)", "*.blend"))
            if f: return f[0]
    return None

def poser_roue_validee(roues, blend, dossier_tex):
    """remplace le maillage et les matériaux des roues par ceux de la roue validée (même taille que wheel_rl204 : placement et échelle gardés),
    retournée pour les roues de l'autre côté ; ses textures sont copiées dans le dossier de la voiture"""
    import bmesh
    avant_img = set(bpy.data.images.keys()); avant_grp = set(bpy.data.node_groups.keys())
    with bpy.data.libraries.load(blend, link=False) as (src, dst):
        dst.objects = [src.objects[0]]
    modele = dst.objects[0]
    os.makedirs(dossier_tex, exist_ok=True)
    for k in set(bpy.data.images.keys()) - avant_img:
        im = bpy.data.images[k]
        if im.source != "FILE": continue
        f = im.filepath
        src_ = os.path.normpath(os.path.join(os.path.dirname(blend), f[2:])) if f.startswith("//") else f
        if os.path.isfile(src_):
            dst_ = os.path.join(dossier_tex, os.path.basename(src_))
            if not os.path.exists(dst_): shutil.copy2(src_, dst_)
            im.filepath = dst_; im.reload()
    for k in set(bpy.data.node_groups.keys()) - avant_grp:          # « RL | Normale DXT5nm.001 »… : on garde ceux déjà dans le fichier
        base = re.sub(r"\.\d{3}$", "", k)
        if base != k and base in avant_grp:
            g = bpy.data.node_groups[k]; g.user_remap(bpy.data.node_groups[base]); bpy.data.node_groups.remove(g)
    me0 = modele.data
    def centre_jante(me):
        """y moyen des sommets de la jante (matériau 0, comme l'ancienne roue : jante 0 / pneu 1)"""
        rc = _rapide()
        if rc is not None: ys = rc.co(me)[rc.sommets_des_coins(me)[rc.coins_des_faces(me, rc.materiaux_des_faces(me) == 0)], 1].tolist()
        else: ys = [me.vertices[v].co.y for pl in me.polygons if pl.material_index == 0 for v in pl.vertices]
        return sum(ys) / len(ys) if ys else 0.0
    c_neuf = centre_jante(me0)
    for o in roues:
        neuf = me0.copy(); neuf.name = o.name
        if (centre_jante(o.data) >= 0) != (c_neuf >= 0):             # même orientation que l'ancienne roue à cette place (juste des deux côtés)
            bm = bmesh.new(); bm.from_mesh(neuf)
            for v in bm.verts: v.co.y = -v.co.y
            bmesh.ops.reverse_faces(bm, faces=bm.faces); bm.to_mesh(neuf); bm.free()
        ancien = o.data; o.data = neuf
        if ancien.users == 0: bpy.data.meshes.remove(ancien)
    bpy.data.objects.remove(modele, do_unlink=True)
    if me0.users == 0: bpy.data.meshes.remove(me0)
    for n in ("RL Jante", "RL Pneu"):
        m = bpy.data.materials.get(n)
        if m is not None and m.users == 0: bpy.data.materials.remove(m)
    return os.path.basename(blend)

# ------------------------------------------------------------------ roues dégagées des freins (2026-11-24)
def degager_freins(body, roues, marge=0.005):
    """Depuis le 2026-12-24, ne place plus les roues (la vraie attache, l'os du disque, laisse d'elle-même la place au frein) : retrouve seulement leur ancienne
    place, dont le rig tire le braquage maximal de chaque voiture (construire_voiture : « rl_recul »).
    Le décalage latéral du jeu (WheelMeshOffsetSide) manque dans le paquet de certaines voitures (Breakout, Ripper, Takumi, Esper, Defender…) :
    la roue, centrée sur l'os d'essieu, rentre dans le disque de frein. Si le disque (groupe RL_Freins) dépasse du moyeu de la roue,
    la roue est poussée vers l'extérieur juste assez (marge 0,5 cm du jeu). Les voitures déjà bonnes ne bougent pas. -> {roue : cm du jeu}"""
    depart = {o.name: o.location.y for o in roues}
    out = _degager_freins(body, roues, marge)
    try: egaliser_roues(body, roues, depart, out)
    except Exception as e_: print("roues d'un même essieu non égalisées :", e_)
    return out

def egaliser_roues(body, roues, depart, out, ecart=0.003, marge=0.0):
    """Même place à gauche et à droite (2026-12-23, Lamborghini STO : roue arrière droite 5,6 cm trop rentrée à l'écran). Le jeu range parfois l'étrier d'un seul côté
    sur un autre os (BR_WheelTranslation_jnt au lieu de BR_Brakepad_jnt) : ce côté était moins écarté du frein. Essieu symétrique au départ, places différentes à l'arrivée :
    les deux roues prennent la place la plus dégagée, sans que le pneu dépasse le bord de l'aile. Les autres essieux ne bougent pas (213 voitures contrôlées :
    STO à l'arrière, Batmobile 2022 à l'avant, Golf GTI aux deux)."""
    par = {re.sub(r"^Roue_|\..*$", "", o.name): o for o in roues}
    for g, d in (("FL", "FR"), ("BL", "BR")):
        if g not in par or d not in par: continue
        a, b = par[g], par[d]; y = sorted((abs(a.location.y), abs(b.location.y)))
        if y[1] - y[0] <= ecart or abs(abs(depart[a.name]) - abs(depart[b.name])) > ecart or depart[a.name] * depart[b.name] >= 0: continue
        limite = []
        for o in (a, b):
            s = 1 if o.location.y > 0 else -1; m = o.matrix_basis; Q = [m @ v.co for v in o.data.vertices]; cx, cz = o.location.x, o.location.z
            R = max(math.hypot(p.x - cx, p.z - cz) for p in Q); demi = max(s * p.y for p in Q) - abs(o.location.y)
            aile = [s * p.y for p in (body.matrix_basis @ v.co for v in body.data.vertices) if s * p.y > 0.5 * y[0] and p.z > cz + 0.35 * R and 0.98 * R < math.hypot(p.x - cx, p.z - cz) < 1.25 * R]
            if aile: limite.append(max(aile) - marge - demi)
        cible = max(y[0], min([y[1]] + limite))
        for o in (a, b):
            o.location.y = math.copysign(cible, o.location.y); out[o.name] = round((cible - abs(depart[o.name])) * 100, 1)

def _degager_freins(body, roues, marge):
    from mathutils import Vector
    vg = body.vertex_groups.get("RL_Freins")
    if vg is None: return {}
    bpy.context.view_layer.update()                            # positions des roues tout juste posées (sinon matrix_world = origine)
    mw = body.matrix_world; me = body.data
    rc = _rapide(); cache = _FREINS.get(me.as_pointer())
    if rc is not None and cache is not None and cache[0] == len(me.vertices):
        return _degager_freins_np(rc, body, roues, marge, cache[1])
    fr = [mw @ v.co for v in me.vertices if any(g.group == vg.index and g.weight > .5 for g in v.groups)]
    out = {}
    for o in roues:
        m2 = o.data; ow = o.matrix_world
        pts = [ow @ v.co for v in m2.vertices]
        if not pts: continue
        c = sum(pts, Vector()) / len(pts); s = 1 if c.y > 0 else -1
        R = max((Vector((p.x, 0, p.z)) - Vector((c.x, 0, c.z))).length for p in pts)
        jante = [ow @ m2.vertices[i].co for pl in m2.polygons if pl.material_index == 0 for i in pl.vertices]
        moyeu = [s * p.y for p in jante if (Vector((p.x, 0, p.z)) - Vector((c.x, 0, c.z))).length < 0.15 * R]
        disque = [s * p.y for p in fr if s * p.y > 0 and (Vector((p.x, 0, p.z)) - Vector((c.x, 0, c.z))).length < 0.95 * R]
        if not moyeu or not disque: continue
        d = max(disque) + marge - max(moyeu)
        if d > 0:
            o.location.y += s * d; out[o.name] = round(d * 100, 1)
    return out

def _degager_freins_np(rc, body, roues, marge, idx):
    """degager_freins en numpy, mêmes nombres au bit près (rl_calcul) ; idx = sommets du groupe RL_Freins (marquer_freins)"""
    np = rc.np
    fr = rc.mul_mv(body.matrix_world, rc.co(body.data)[np.array(idx, np.int64)]) if idx else np.zeros((0, 3), np.float32)
    out = {}
    for o in roues:
        m2 = o.data; ow = o.matrix_world
        if not len(m2.vertices): continue
        pts = rc.mul_mv(ow, rc.co(m2))
        cx, cy, cz = (float(v) for v in rc.centre(pts)); s = 1 if cy > 0 else -1
        R = float(rc.dist_xz(pts, cx, cz).max())
        jante = pts[rc.sommets_des_coins(m2)[rc.coins_des_faces(m2, rc.materiaux_des_faces(m2) == 0)]]
        moyeu = (s * jante[:, 1].astype(np.float64))[rc.dist_xz(jante, cx, cz) < 0.15 * R]
        yf = s * fr[:, 1].astype(np.float64)
        disque = yf[(yf > 0) & (rc.dist_xz(fr, cx, cz) < 0.95 * R)]
        if not len(moyeu) or not len(disque): continue
        d = float(disque.max()) + marge - float(moyeu.max())
        if d > 0:
            o.location.y += s * d; out[o.name] = round(d * 100, 1)
    return out

# ------------------------------------------------------------------ volets de boost (2026-11-21)
# Certaines voitures ont une plaque mobile devant le boost (os « boost_flap », « boostdoor », « booster »…) : fermée dans le modèle, elle cache
# la lueur du boost (Valhalla, Azura, Firebird, Mystery Machine…). On range ses sommets dans le groupe « RL_Volet_boost » et un modificateur
# Mask « Cacher le volet de boost » la cache (le désactiver pour la revoir). Plaque = îlot plat à l'arrière, pondéré sur un os de boost, non lumineux.
def volets_boost(body, psk_path):
    import bmesh, numpy as np
    dd = open(psk_path, "rb").read(); ps = 0; ch = {}
    while ps + 32 <= len(dd):
        nm = dd[ps:ps + 20].split(b"\0")[0].decode("ascii", "replace"); fl, sz, ct = struct.unpack_from("<iii", dd, ps + 20); ps += 32; ch[nm] = (ps, sz, ct); ps += sz * ct
    if "REFSKELT" not in ch or "RAWWEIGHTS" not in ch: return 0
    q, s, c = ch["REFSKELT"]; bones = [dd[q + i * s:q + i * s + 64].split(b"\0")[0].decode("ascii", "replace") for i in range(c)]
    OS = {i for i, b in enumerate(bones) if re.search(r"flap|boost|booster|door", b, re.I)}
    if not OS: return 0
    rc = _rapide()
    if rc is not None:                                     # mêmes points, ajoutés dans le même ordre
        w_, p_, b_ = rc.poids_bruts(dd, ch["RAWWEIGHTS"]); pts = set()
        for pi in p_[np.isin(b_, list(OS)) & (w_ > 0.5)].tolist(): pts.add(pi)
    else:
        q, s, c = ch["RAWWEIGHTS"]; pts = set()
        for i in range(c):
            w, pi, bi = struct.unpack_from("<fii", dd, q + i * s)
            if bi in OS and w > 0.5: pts.add(pi)
    me = body.data; mw = body.matrix_world; nv = len(me.vertices); pts = {p for p in pts if p < nv}
    if not pts: return 0
    xs = rc.mul_mv(mw, rc.co(me), (0,))[:, 0].tolist() if rc is not None else [(mw @ v.co).x for v in me.vertices]
    xmin, xmax = min(xs), max(xs); Lg = xmax - xmin
    bm = bmesh.new(); bm.from_mesh(me); bm.verts.ensure_lookup_table()
    vu = set(); plaques = []
    for v0 in pts:
        if v0 in vu: continue
        pile = [v0]; il = []; vu.add(v0)
        while pile:
            v = pile.pop(); il.append(v)
            for e in bm.verts[v].link_edges:
                w = e.other_vert(bm.verts[v]).index
                if w in pts and w not in vu: vu.add(w); pile.append(w)
        co = [mw @ me.vertices[i].co for i in il]
        mn = Vector([min(cc[k] for cc in co) for k in range(3)]); mx = Vector([max(cc[k] for cc in co) for k in range(3)]); dim = sorted(mx - mn)
        if not (dim[0] < 0.08 * dim[2] and dim[2] > 0.06 * Lg and (mn.x + mx.x) / 2 < xmin + 0.2 * Lg): continue
        lum = 0.0
        try:
            sil = set(il); f_ = [p for p in me.polygons if p.vertices[0] in sil]
            mat_ = body.material_slots[f_[0].material_index].material if f_ else None
            g_ = next((n.node_tree for n in mat_.node_tree.nodes if n.type == "GROUP"), None) if mat_ and mat_.node_tree else None
            tm = next((n for n in g_.nodes if n.type == "TEX_IMAGE" and n.image and (n.name == "Masques" or "masque" in (n.label or "").lower())), None) if g_ else None
            if tm is not None:
                im = tm.image; W_, H_ = im.size; px = np.empty(W_ * H_ * 4, np.float32); im.pixels.foreach_get(px); px = px.reshape(H_, W_, 4)
                uv = np.array([me.uv_layers[0].data[li].uv[:] for p in f_ for li in p.loop_indices]); uv -= np.floor(uv)
                lum = float(px[(uv[:, 1] * (H_ - 1)).astype(int), (uv[:, 0] * (W_ - 1)).astype(int), :3].max(1).mean())
        except Exception:
            pass
        if lum < 0.2: plaques += il          # une plaque lumineuse EST le boost (Ace) : on la garde
    bm.free()
    if not plaques: return 0
    vg = body.vertex_groups.get("RL_Volet_boost") or body.vertex_groups.new(name="RL_Volet_boost"); vg.add(plaques, 1.0, "REPLACE")
    md = body.modifiers.get("Cacher le volet de boost") or body.modifiers.new("Cacher le volet de boost", "MASK")
    md.show_viewport = False; md.show_render = False                  # désactivé de base (performances, et le volet s'anime par son os du squelette du jeu)
    md.vertex_group = vg.name; md.invert_vertex_group = True
    return len(plaques)
