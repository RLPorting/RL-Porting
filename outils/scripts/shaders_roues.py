"""Matériaux du jeu pour les roues (2026-12-23) : même méthode que les voitures (shaders_jeu.py), un groupe réglable et UN Principled BSDF par matériau.
Appelé par construire_roues.py : construire(...) rend le maillage et ses matériaux, ou lève une erreur -> la roue ENTIÈRE garde l'ancienne méthode.
Recettes : shaders_roues.zip (calculs, noms de textures et réglages ; aucune texture ni fichier du jeu), refaites par « Mes outils\\Shaders RL ».
Le maillage suit la fiche du jeu : bon modèle, pièces attachées à leur place. Jante et pneu sont un seul matériau, le shader fait la différence lui-même."""
import os, re, json, math, struct, zipfile
import bpy, numpy as np
import shaders_jeu as J
ICI = os.path.dirname(os.path.abspath(__file__)); ZIP = os.path.join(ICI, "shaders_roues.zip")
PLUS = {"wheel_rl68_booster_sf": ["Wheel_RL68_boost_SK"]}            # pièce posée par un effet du jeu, absente de la fiche
ARRIERE = {"wheel_controller_sf"}                                 # la miniature montre la roue arrière (ABXY : boutons de couleur)
ANCIENNES = {"wheel_oemplus_sf", "wheel_compression_sf"}                                  # roue de base des voitures, validée le 2026-11-24
J.TETE = ["Couleur principale", "Couleur jante", "Couleur accent", "Couleur peinture", "Couleur équipe", "Couleur 2", "Couleur 3", "Couleur 4", "Teinte", "Opacité", "Couleur pneu", "Couleur pneu principale", "Couleur pneu accent", "Couleur pneu 2"]
J.LUM = ["Force lumières", "Couleur lumière", "Couleur lumière 2", "Couleur lumière 3"]
PNEU = [n for n in J.TETE if "pneu" in n]
REFLET, MAT_GARDE, ASSOMBRIT = 0.5, 0.7, 0.3


def convertir():
    """comme shaders_jeu.convertir (voitures), réglé sur 70 roues contre leurs miniatures (2026-12-23) : reflet négatif = matière assombrie, couleur jamais délavée quand le reflet déborde, blanc qui reste mat"""
    nom = "RL | Jeu vers Principled (roues)"; g = bpy.data.node_groups.get(nom)
    if g: return g
    g = bpy.data.node_groups.new(nom, "ShaderNodeTree"); CO, FL = J.CO, J.FL; [J.prise(g, n, t) for n, t in (("Couleur", CO), ("Éclat", CO), ("Rugosité éclat", FL), ("Reflet", CO), ("Rugosité reflet", FL))]; [J.prise(g, n, FL, v, mini=x, maxi=y) for n, v, x, y, _ in J.MAT[:4]]; [J.prise(g, n, t, sortie=True) for n, t in (("Couleur", CO), ("Métal", FL), ("Rugosité", FL), ("Spéculaire", FL), ("Teinte spéculaire", CO), ("Vernis", FL), ("Rugosité vernis", FL))]
    E = J.Emet(g, None, {}); i = E.new("NodeGroupInput").outputs; o = E.new("NodeGroupOutput").inputs; M, V = E.M, E.V; haut = lambda c: M("MAXIMUM", M("MAXIMUM", *E.sep(c)[:2]), E.sep(c)[2])
    d, Rb = i["Couleur"], i["Reflet"]
    d = V("MAXIMUM", V("ADD", d, V("SCALE", V("MINIMUM", Rb, (0.0,) * 3), k=ASSOMBRIT)), (0.0,) * 3); Rb = V("MAXIMUM", Rb, (0.0,) * 3)
    H = V("SCALE", i["Éclat"], k=i["Reflets (×)"]); R = V("SCALE", Rb, k=M("MULTIPLY", i["Reflets (×)"], REFLET)); h, e0 = haut(H), haut(R)
    net = M("SUBTRACT", 1.0, M("DIVIDE", M("SUBTRACT", i["Rugosité reflet"], 0.15), 0.25, sat=True), sat=True); cw = M("MULTIPLY", M("DIVIDE", e0, J.VERNIS, sat=True), net); pris = M("DIVIDE", M("MULTIPLY", cw, J.VERNIS), M("MAXIMUM", e0, 1e-4), sat=True); R2 = V("SCALE", R, k=M("SUBTRACT", 1.0, pris)); e = haut(R2)
    S_ = V("ADD", H, R2); s = haut(S_); f = M("MINIMUM", s, J.SOCLE); reste = V("SCALE", S_, k=M("SUBTRACT", 1.0, M("DIVIDE", f, M("MAXIMUM", s, 1e-4)))); q = haut(reste)
    m = M("DIVIDE", q, M("ADD", M("ADD", q, haut(d)), 1e-4))
    m = M("MULTIPLY", m, M("SUBTRACT", 1.0, M("MULTIPLY", haut(d), MAT_GARDE, sat=True)))
    m = M("ADD", m, i["Métal (+/-)"], sat=True); c = V("ADD", d, reste)
    E.lie(o["Couleur"], V("SCALE", c, k=M("DIVIDE", 1.0, M("MAXIMUM", haut(c), 1.0)))); E.lie(o["Métal"], m)
    E.lie(o["Rugosité"], M("MULTIPLY", M("DIVIDE", M("ADD", M("ADD", M("MULTIPLY", h, i["Rugosité éclat"]), M("MULTIPLY", e, i["Rugosité reflet"])), 5e-5), M("ADD", M("ADD", h, e), 1e-4)), i["Rugosité (×)"], sat=True))
    E.lie(o["Spéculaire"], M("DIVIDE", f, 2 * J.SOCLE_F0)); E.lie(o["Teinte spéculaire"], V("SCALE", S_, k=M("DIVIDE", 1.0, M("MAXIMUM", s, 1e-4)))); E.lie(o["Vernis"], M("ADD", cw, i["Vernis (+/-)"], sat=True)); E.lie(o["Rugosité vernis"], M("MULTIPLY", i["Rugosité reflet"], i["Rugosité (×)"], sat=True))
    for n in g.nodes: n.hide = n.type in ("MATH", "VECT_MATH", "SEPXYZ", "COMBXYZ")
    J.ranger(g); return g


J.convertir = convertir


def recettes(pkg):
    """{matériau du jeu en minuscules: recette} de cette roue ; {} = ancienne méthode"""
    c = pkg.lower()
    if os.environ.get("RL_SHADERS_JEU", "1") == "0" or c in ANCIENNES or not os.path.isfile(ZIP): return {}
    with zipfile.ZipFile(ZIP) as z:
        if c + ".json" not in z.namelist(): return {}
        return json.loads(z.read(c + ".json").decode("utf-8"))


def _table(nom):
    """petites tables rangées dans le zip : cotes.json (côté extérieur), produits.json (paquets qui contiennent plusieurs roues : celle de la miniature)"""
    with zipfile.ZipFile(ZIP) as z: return json.loads(z.read(nom).decode("utf-8")) if nom in z.namelist() else {}


def dos(pkg):
    """roue dont le modèle regarde de l'autre côté : à tourner d'un demi-tour"""
    return pkg.lower() in _table("cotes.json")


def communs(pkg):
    """textures de cette roue rangées dans le paquet commun du jeu (Startup.upk)"""
    return sorted({t["nom"] for r in recettes(pkg).values() for _, t in r.get("textures", []) if t.get("ou") == "commun" and "unie" not in t})


def couleurs(upk, nom, n):
    """couleurs de sommets d'un maillage fixe, lues dans le .upk (B, G, R, A) : UModel en oublie beaucoup. n = nombre de sommets du premier niveau de détail"""
    if not os.path.isfile(upk): return None
    base = re.sub(r"_\d+$", "", nom.lower()); p = _ouvre(upk)            # UModel numérote les noms en double (« Allspark_2 »)
    for e in sorted((x for x in p.exports if x["classe"] in ("StaticMesh", "FracturedStaticMesh") and x["nom"].lower() in (nom.lower(), base)), key=lambda x: x["nom"].lower() != nom.lower()):
        b, fin, o = p.b, e["offset"] + e["taille"], e["offset"]
        while True:                                                # flux : taille 4, nombre, taille 4, nombre, données
            o = b.find(b"\x04\0\0\0", o, fin)
            if o < 0 or o + 16 > fin: break
            s, c, s2, c2 = struct.unpack_from("<4i", b, o)
            if s2 == 4 and c == c2 == n and c > 2 and o + 16 + 4 * c <= fin: d = b[o + 16:o + 16 + 4 * c]; return [(d[i + 2], d[i + 1], d[i], d[i + 3]) for i in range(0, len(d), 4)]
            o += 1
    return None


def valeurs(p, q, fin):
    """propriétés d'un objet, références gardées en numéros, tableaux ouverts -> ({nom: valeur}, position)"""
    b, P = p.b, {}
    while q + 8 <= fin:
        i = struct.unpack_from("<i", b, q)[0]
        if not 0 <= i < len(p.names): return None, q
        nom = p.names[i]; q += 8
        if nom == "None": return P, q
        if q + 16 > fin: return None, q
        typ = p.fname(q); size, ix = struct.unpack_from("<ii", b, q + 8); q += 16; ex = ""
        if typ in ("StructProperty", "ByteProperty"): ex = p.fname(q); q += 8
        if typ == "BoolProperty": P[nom] = bool(b[q]); q += 1; continue
        f = q + size
        if size < 0 or f > fin: return None, q
        if typ == "ObjectProperty" and size == 4: v = struct.unpack_from("<i", b, q)[0]
        elif typ == "StructProperty" and ex in ("Vector", "Rotator") and size == 12: v = struct.unpack_from("<3f" if ex == "Vector" else "<3i", b, q)
        elif typ == "StructProperty": v = valeurs(p, q, f)[0]
        elif typ == "ArrayProperty":
            n = struct.unpack_from("<i", b, q)[0]; v = None
            if n == 0: v = []
            elif 0 < n < 200 and size == 4 + 4 * n: v = list(struct.unpack_from("<%di" % n, b, q + 4))
            elif 0 < n < 200:
                a, v = q + 4, []
                for _ in range(n):
                    x, a = valeurs(p, a, f)
                    if x is None: v = None; break
                    v.append(x)
        elif typ in ("NameProperty", "ByteProperty") and size == 8: v = p.fname(q)
        elif typ == "FloatProperty": v = struct.unpack_from("<f", b, q)[0]
        elif typ == "IntProperty": v = struct.unpack_from("<i", b, q)[0]
        else: v = "<%s %d>" % (typ, size)
        P[nom] = v; q = f
    return None, q
def lire(p, i):
    if not 0 < (i or 0) <= len(p.exports): return {}
    e = p.exports[i - 1]; fin = e["offset"] + e["taille"]; L = [v for v, _ in (valeurs(p, d, fin) for d in range(e["offset"], e["offset"] + 24, 4)) if v]
    return max(L, key=lambda v: sum(not (isinstance(x, str) and x.startswith("<")) for x in v.values())) if L else {}      # l'en-tête varie : la lecture la plus complète est la bonne
def _ouvre(upk):
    """paquet déchiffré, avec les noms COMPLETS (numéro compris, comme UModel) : deux matières ou deux modèles d'un même paquet peuvent porter le même nom"""
    from inspecter_upk import Pkg
    p = Pkg(upk); b = p.b; q = p.exp_off; u = lambda o: struct.unpack_from("<i", b, o)[0]
    for e in p.exports:
        n = u(q + 16); q += 24 + 8 + 4 + 8 + 4; q += 4 + 4 * u(q) + 16 + 4
        if n > 0: e["nom"] += "_%d" % (n - 1)
    for k, m in enumerate(p.imports):
        n = u(p.imp_off + 28 * k + 24)
        if n > 0: m["nom"] += "_%d" % (n - 1)
    return p


def _nom(p, i): return p.exports[i - 1]["nom"] if 0 < (i or 0) <= len(p.exports) else p.imports[-i - 1]["nom"] if (i or 0) < 0 else None


def _matrice(d):
    """Translation, Rotation et échelle du jeu (repère du jeu) -> matrice dans le repère des .psk (Y inversé), points en colonnes"""
    P, Y, R = [a * math.pi / 32768 for a in (d.get("Rotation") or (0, 0, 0))]; sp, cp, sy, cy, sr, cr = math.sin(P), math.cos(P), math.sin(Y), math.cos(Y), math.sin(R), math.cos(R)
    M = np.array([[cp * cy, cp * sy, sp], [sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp], [-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp]]).T
    e = d.get("Scale") if isinstance(d.get("Scale"), float) else 1.0; M = M @ np.diag([a * e for a in (d.get("Scale3D") or (1, 1, 1))]); y = np.diag([1.0, -1.0, 1.0]); A = np.eye(4); A[:3, :3] = y @ M @ y; A[:3, 3] = y @ np.array(d.get("Translation") or (0, 0, 0), float); return A


def _recette(R_, nom):
    """nom de matière donné par UModel (avec, parfois, un numéro en plus) -> nom de la recette, ou None"""
    n = nom.lower()
    if n in R_: return n
    n = re.sub(r"_\d+$", "", n); return n if n in R_ else None


def _emplacements(p, i):
    """matières d'un SkeletalMesh dans l'ordre des emplacements, lues dans le paquet (UModel écrit « material_0 » quand elles viennent d'ailleurs)"""
    e = p.exports[i - 1]; fin = e["offset"] + e["taille"]; q = next((v[1] for v in (valeurs(p, d, fin) for d in range(e["offset"], e["offset"] + 24, 4)) if v[0]), None)
    if q is None: return []
    n = struct.unpack_from("<i", p.b, q + 28)[0]; return [_nom(p, a) for a in struct.unpack_from("<%di" % n, p.b, q + 32)] if 0 < n < 24 else []


def _fichier(pdir, f):
    """chemin du modèle exporté ; « Nom_2.pskx » accepté pour « Nom »"""
    c = os.path.join(pdir, f)
    if os.path.isfile(c): return c
    d, (n, x) = os.path.dirname(c), os.path.splitext(os.path.basename(c)); L = sorted(y for y in (os.listdir(d) if os.path.isdir(d) else []) if re.fullmatch(re.escape(n) + r"_\d+" + re.escape(x), y, re.I))
    return os.path.join(d, L[0]) if L else c


def _blocs(f):
    q = open(f, "rb").read(); a = 0; C = {}
    while a < len(q) - 31: n, _, s, c = struct.unpack_from("<20siii", q, a); C[n.split(b"\0")[0].decode("latin1")] = (a + 32, s, c); a += 32 + s * c
    return q, C


def _os(L):
    """[(parent, quaternion, position)] -> matrices dans le repère du modèle (rotations conjuguées, sauf la racine : vérifié sur le hamster)"""
    G = []
    for i, (pa, (x, y, k, w), t) in enumerate(L):
        if i: x, y, k = -x, -y, -k
        A = np.eye(4); A[:3, :3] = [[1 - 2 * (y * y + k * k), 2 * (x * y - k * w), 2 * (x * k + y * w)], [2 * (x * y + k * w), 1 - 2 * (x * x + k * k), 2 * (y * k - x * w)], [2 * (x * k - y * w), 2 * (y * k + x * w), 1 - 2 * (x * x + y * y)]]; A[:3, 3] = t; G.append(G[pa] @ A if i and 0 <= pa < len(G) else A)
    return G


def _psk(f):
    q, C = _blocs(f); t = lambda k, dt, col, d0=0: np.frombuffer(q, np.uint8, C[k][1] * C[k][2], C[k][0]).reshape(C[k][2], C[k][1])[:, d0:d0 + np.dtype(dt).itemsize * col].copy().view(dt).reshape(C[k][2], col) if k in C and C[k][2] else None
    W = t("VTXW0000", "<i4", 1).ravel() & 0xffffff; r = {"P": t("PNTS0000", "<f4", 3).astype(float), "W": W, "UV": t("VTXW0000", "<f4", 2, 4), "F": t("FACE0000", "<u2", 3).astype(np.int64), "M": t("FACE0000", "u1", 1, 6).ravel().astype(int), "UV2": t("EXTRAUVS0", "<f4", 2), "VC": t("VERTEXCOLOR", "u1", 4), "os": {}}
    nom = lambda z: q[z:z + 64].split(b"\0")[0].decode("ascii", "replace").strip()
    o, s, c = C["MATT0000"]; r["mats"] = [nom(o + i * s) for i in range(c)]
    o, s, c = C.get("REFSKELT", (0, 0, 0)); v = [struct.unpack_from("<i7f", q, o + i * s + 72) for i in range(c)]; r["repos"] = [(x[0], x[1:5], x[5:8]) for x in v]; r["noms_os"] = [nom(o + i * s).lower() for i in range(c)]
    r["os"] = dict(zip(r["noms_os"], _os(r["repos"]))); o, s, c = C.get("RAWWEIGHTS", (0, 0, 0)); r["poids"] = [struct.unpack_from("<fii", q, o + i * s) for i in range(c)]; return r


def _pose(r, f, seq, temps):
    """pièce animée dans le jeu (hamster qui court, serpent, visage) : place ses points comme à cet instant de l'animation"""
    if not os.path.isfile(f) or not r["poids"]: return
    q, C = _blocs(f); nom = lambda z: q[z:z + 64].split(b"\0")[0].decode("ascii", "replace").strip().lower(); o, s, c = C["ANIMINFO"]; i = next((i for i in range(c) if nom(o + i * s) == seq.lower()), 0); nb, _, _, _, _, _, rate, _, ff, nf = struct.unpack_from("<4i3f3i", q, o + i * s + 128)
    if nf < 1 or nb < 1: return
    k = ff + min(int(temps * rate), nf - 1); os_ = [nom(C["BONENAMES"][0] + C["BONENAMES"][1] * b) for b in range(nb)]; K = {n: struct.unpack_from("<7f", q, C["ANIMKEYS"][0] + 32 * (k * nb + b)) for b, n in enumerate(os_)}
    G0 = _os(r["repos"]); G1 = _os([(pa, K[n][3:7], K[n][:3]) if n in K else (pa, a, t) for n, (pa, a, t) in zip(r["noms_os"], r["repos"])]); M = np.array([b @ np.linalg.inv(a) for a, b in zip(G0, G1)]); w = np.array([x[0] for x in r["poids"]]); pt = np.array([x[1] for x in r["poids"]]); b = np.array([x[2] for x in r["poids"]])
    H = np.c_[r["P"], np.ones(len(r["P"]))]; X = np.einsum("nij,nj->ni", M[b], H[pt])[:, :3] * w[:, None]; S = np.zeros_like(r["P"]); T = np.zeros(len(S)); np.add.at(S, pt, X); np.add.at(T, pt, w); ok = T > 1e-6; r["P"][ok] = S[ok] / T[ok][:, None]


def _valeur(p, d, vec, defaut):
    """valeur d'une distribution de particules (table précalculée : minimum, maximum, puis la valeur au début de la vie)"""
    if not isinstance(d, dict): return defaut
    L = d.get("LookupTable") or []; F = [struct.unpack("<f", struct.pack("<i", v))[0] for v in L] if L and all(isinstance(v, int) for v in L) else []
    if len(F) >= (5 if vec else 3): return F[2:5] if vec else F[2]
    c = lire(p, d.get("Distribution")).get("Constant"); return list(c) if vec and isinstance(c, tuple) else c if isinstance(c, float) and not vec else defaut


def logos(p, i):
    """images fixes d'un système de particules (logo au centre des roues de saison, GRIMES…) : une seule particule, à plat face à l'essieu. Fumées, étincelles et éclairs laissés de côté."""
    R = []; cl = lambda a: p.exports[a - 1]["classe"] if 0 < (a or 0) <= len(p.exports) else ""
    for em in lire(p, i).get("Emitters") or []:
        lo = lire(p, (lire(p, em).get("LODLevels") or [0])[0]); q = lire(p, lo.get("RequiredModule")); M = [(cl(m), lire(p, m)) for m in (lo.get("Modules") or []) + [lo.get("SpawnModule")] if m]; g = lambda n: next((m for c, m in M if c == "ParticleModule" + n and m.get("bEnabled", True)), {})
        ax = str(g("OrientationAxisLock").get("LockAxisFlags", "")); sp = g("Spawn"); t = _valeur(p, g("Size").get("StartSize"), True, [1, 1, 1]); t = [abs(t[0]), abs(t[1]) or abs(t[0])] if "Rectangle" in str(q.get("ScreenAlignment")) else [abs(t[0])] * 2
        if cl(em) != "ParticleSpriteEmitter" or not lo.get("bEnabled", True) or not ax.endswith("_Y") or not sp.get("BurstList") or _valeur(p, sp.get("Rate"), False, 0) or abs(t[0]) < 3 or not q.get("Material"): continue
        R.append({"mat": _nom(p, q["Material"]), "taille": t, "lieu": _valeur(p, g("Location").get("StartLocation"), True, [0, 0, 0]), "tour": _valeur(p, g("Rotation").get("StartRotation"), False, 0.0), "couleur": _valeur(p, g("Color").get("StartColor"), True, [1, 1, 1]) + [_valeur(p, g("Color").get("StartAlpha"), False, 1.0)], "neg": "NEGATIVE" in ax, "cases": (q.get("SubImages_Horizontal") or 1, q.get("SubImages_Vertical") or 1)})
    return R


def _carre(d):
    """la particule comme un petit modèle carré (repère des .psk)"""
    a = 2 * math.pi * d["tour"]; c, s = math.cos(a), math.sin(a); g = -1 if d["neg"] else 1; h, v_ = d["cases"]; k = h * v_ // 2; P, U = [], []      # axes du jeu, particule verrouillée sur Y : droite = -Z, haut = X (-X si « négatif ») ; vérifié sur Pelé, League et Reticle
    for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
        x, y = (u - 0.5) * d["taille"][0], (0.5 - v) * d["taille"][1]; l = d["lieu"]; P.append((l[0] + g * (c * y - s * x), -l[1], l[2] - c * x - s * y)); U.append(((k % h + u) / h, (k // h + v) / v_))      # planche d'images animée : celle du milieu (la première est souvent vide)
    k = [min(255, max(0, round(255 * v))) for v in d["couleur"]]
    return {"P": np.array(P, float), "W": np.arange(4), "UV": np.array(U), "F": np.array([[0, 1, 2], [0, 2, 3]]), "M": np.zeros(2, int), "UV2": None, "VC": np.array([k] * 4), "os": {}, "mats": [d["mat"]]}


def pieces(pkg, upk, produit):
    """([(fichier du modèle, matrice, os d'accroche, matières)], tournée à gauche ?) de la roue avant DROITE, d'après sa fiche dans le jeu ; ([], False) si illisible"""
    p = _ouvre(upk); L = [e for e in p.exports if e["classe"] == "ProductAsset_Wheel_TA"]; produit = os.environ.get("RL_PRODUIT") or _table("produits.json").get(pkg.lower()) or produit; c = [(produit or "").split(".")[-1].lower(), re.sub(r"_sf$", "", pkg.lower())]
    e = next((e for n in c for e in L if n and e["nom"].lower() == n), None) or (L[0] if len(L) == 1 else None)
    if e is None: return [], False, None
    d_ = lire(p, e["i"] + 1); cotes = [float(d_.get("MeshRadius") or 16.0), float(d_.get("MeshWidth") or 15.0)]      # 16 / 15 : valeurs d'usine du jeu (Default__ProductAsset_Wheel_TA)
    g = lire(p, lire(p, e["i"] + 1).get("Generator")); s = next((lire(p, g[k]) for k in (("BackRight", "FrontRight") if pkg.lower() in ARRIERE else ("FrontRight", "BackRight")) if g.get(k)), {})
    def modele(d): i = d.get("SkeletalMesh") or d.get("StaticMesh"); return (i, ("SkeletalMesh3", ".psk") if d.get("SkeletalMesh") else ("StaticMesh3", ".pskx")) if isinstance(i, int) and i > 0 else (None, None)
    i, sorte = modele(s)
    if not i: return [], False, cotes
    G = lire(p, (g.get("Wheels") or [g.get("FrontLeft")])[0]); tourne = bool(G.get("Rotation") and abs(G["Rotation"][1]) == 32768 and min(G.get("Scale3D") or (1,)) > 0)      # côté gauche : le jeu tourne environ 140 roues d'un demi-tour (texte lisible), et met les autres en miroir
    # échelle négative dans la fiche = roue mise en miroir : on garde le modèle tel qu'il est dessiné, comme sur la miniature (157 roues vérifiées des deux côtés) . cotes.json : celles à tourner d'un demi-tour
    r_ = s.get("Rotation") or (0, 0, 0); s = dict(s, Scale3D=[abs(a) for a in s.get("Scale3D") or (1, 1, 1)], Rotation=(r_[0], 32768 if dos(pkg) else 0, r_[2]))
    f = lambda i, k: os.path.join(k[0], _nom(p, i) + k[1]); base = _matrice(s); R = [(f(i, sorte), base, None, (_emplacements(p, i) if sorte[1] == ".psk" else [], []), None)]
    for x in s.get("Attachments") or []:
        k = next((v for v in x.values() if isinstance(v, int) and 0 < v <= len(p.exports) and ("Component" in p.exports[v - 1]["classe"] or p.exports[v - 1]["classe"] == "WheelSkelMeshMAT_TA")), None) if isinstance(x, dict) else None
        if not k: continue
        d = lire(p, k); j, so = modele(d); LG = logos(p, d["Template"]) if "Particle" in p.exports[k - 1]["classe"] and isinstance(d.get("Template"), int) and d["Template"] > 0 else []
        if not j and not LG: continue
        n = str(x.get("Socket", "")).lower(); sk = next((q for q in (lire(p, z["i"] + 1) for z in p.exports if z["classe"] == "SkeletalMeshSocket" and z["outer"] == i) if str(q.get("SocketName", "")).lower() == n), None)
        loc = _matrice(d)
        if sk: loc = _matrice({"Translation": sk.get("RelativeLocation"), "Rotation": sk.get("RelativeRotation"), "Scale3D": sk.get("RelativeScale")}) @ loc; n = str(sk.get("BoneName", "")).lower()
        if LG: R += [(a, (base, loc), n, ([], []), None) for a in LG]; continue
        an = lire(p, d["Animations"]) if isinstance(d.get("Animations"), int) else {}; anim = (os.path.join("AnimSet", _nom(p, d["AnimSets"][0]) + ".psa"), str(an.get("AnimSeqName", "")), float(an.get("CurrentTime") or 0.0)) if d.get("AnimSets") else None
        m = d.get("Materials"); R.append((f(j, so), (base, loc), n, (_emplacements(p, j) if so[1] == ".psk" else [], [_nom(p, a) if isinstance(a, int) else None for a in m] if isinstance(m, list) else []), anim))
    for n in PLUS.get(pkg.lower(), ()):
        j = next((e["i"] + 1 for e in p.exports if e["classe"] == "SkeletalMesh" and e["nom"] == n), None)
        if j: R.append((f(j, ("SkeletalMesh3", ".psk")), (base, np.eye(4)), "", (_emplacements(p, j), []), None))
    return R, tourne, cotes


def assembler(nom, pdir, upk, L, connues, ech):
    """un seul maillage avec toutes les pièces -> (mesh, [matière du jeu de chaque emplacement], UV2 ?, couleurs ?, pièces laissées). Une pièce attachée sans matière lisible est laissée de côté."""
    V, FA, UV, U2, CO, MI, noms, laisse = [], [], [], [], [], [], [], []; n0 = 0; os_, a2, ac = {}, False, False
    for r, (f, M, os_nom, mats, anim) in enumerate(L):
        logo = isinstance(f, dict); c = f["mat"] if logo else _fichier(pdir, f)
        if not logo and not os.path.isfile(c):
            if r == 0: raise LookupError("modèle absent : " + f)
            laisse.append(f); continue
        q = _carre(f) if logo else _psk(c); f = c if logo else f
        if anim:
            try: _pose(q, os.path.join(pdir, anim[0]), *anim[1:])
            except Exception: pass                                   # au pire, la pose de repos
        if r == 0: os_ = q["os"]
        else: M = M[0] @ os_.get(os_nom, np.eye(4)) @ M[1]
        nm = [mats[0][i] if re.fullmatch(r"material_\d+|none", m, re.I) and i < len(mats[0]) and mats[0][i] else m for i, m in enumerate(q["mats"])]
        for i, m in enumerate(mats[1]):                              # matière imposée par la fiche : par nom pour un modèle à squelette (UModel change parfois l'ordre), par rang sinon
            if m: nm = [m if (x.lower() == mats[0][i].lower() if i < len(mats[0]) and mats[0][i] else k == i) else x for k, x in enumerate(nm)]
        pris = sorted(set(q["M"].tolist())); nm = [_recette(connues, x) or x for x in nm]
        manque = [nm[i] if i < len(nm) else "?" for i in pris if i >= len(nm) or connues.get(nm[i], {}).get("etat") != "ok"]
        if manque:
            if r == 0: raise LookupError("%s : %s" % (manque[0], connues.get(manque[0], {}).get("etat", "pas de recette")))
            laisse.append(f); continue
        perdu = {i for i in pris if connues[nm[i]]["melange"] in ("BLEND_Translucent", "BLEND_Additive") and (any(t["nom"] != "TYPES" and not t.get("ou") and "unie" not in t for _, t in connues[nm[i]]["textures"]) or connues[nm[i]]["modele"] == "MAT_FX_SE_Unstable" and not any(t["nom"] != "TYPES" for _, t in connues[nm[i]]["textures"]))}      # flammes et fumées dont une texture est dans un paquet que l'appli n'ouvre pas, ou sans aucun dessin (plaques jaunes sur Tank Flare) : faces retirées
        if perdu and len(perdu) < len(pris): k = ~np.isin(q["M"], list(perdu)); q["F"], q["M"] = q["F"][k], q["M"][k]; pris = [i for i in pris if i not in perdu]
        elif perdu and r: laisse.append(f); continue
        w0 = (q["P"][q["W"][q["F"][0]]] @ M[:3, :3].T) if logo else None
        t3 = q["P"][q["W"][q["F"]]]; k = np.linalg.norm(np.cross(t3[:, 1] - t3[:, 0], t3[:, 2] - t3[:, 0]), axis=1) > 1e-7; q["F"], q["M"] = q["F"][k], q["M"][k]      # faces vides (Dueling Dragons : l'une d'elles part à 93 unités)
        F = (q["F"] if np.cross(w0[1] - w0[0], w0[2] - w0[0])[1] < 0 else q["F"][:, ::-1]) if logo else q["F"][:, ::-1] if np.linalg.det(M[:3, :3]) > 0 else q["F"]                       # les .psk ont leurs faces vers l'intérieur
        P = q["P"] @ M[:3, :3].T + M[:3, 3]
        if r == 0: P0 = P[np.unique(q["W"][q["F"]])]
        elif logo:                                                 # juste devant ce qui est dessous ; jamais plus loin que la face de la roue (Turntable MC : placé à 25 cm devant dans la fiche)
            z = P0[np.hypot(P0[:, 0] - P[:, 0].mean(), P0[:, 2] - P[:, 2].mean()) < np.ptp(P[:, 0]) / 2]; f0 = z[:, 1].min() if len(z) else P0[:, 1].min(); P[:, 1] += f0 - P[:, 1].min() if P[:, 1].min() < P0[:, 1].min() - 3 else 0; P[:, 1] -= 0.05
        w = F.ravel(); V.append(P * ech); FA.append(q["W"][F] + n0); n0 += len(P); uv = q["UV"][w].astype(float); uv[:, 1] = 1 - uv[:, 1]; UV.append(uv)
        if q["UV2"] is not None and len(q["UV2"]) == len(q["W"]): b = q["UV2"][w].astype(float); b[:, 1] = 1 - b[:, 1]; U2.append(b); a2 = True
        else: U2.append(uv)
        k = couleurs(upk, os.path.splitext(os.path.basename(c))[0], len(q["W"])) if f.endswith(".pskx") else None; k = k if k is not None else q["VC"] if q["VC"] is not None and len(q["VC"]) == len(q["W"]) else None
        if k is not None: CO.append(np.asarray(k, float)[w][:, [2, 1, 0, 3]] / 255); ac = True
        else: CO.append(np.ones((len(w), 4)))
        for i in pris: nm[i] in noms or noms.append(nm[i])
        t = np.array([noms.index(x) if x in noms else 0 for x in nm]); MI.append(t[q["M"]])
    V, FA = np.concatenate(V), np.concatenate(FA); ut, FA = np.unique(FA, return_inverse=True); V = V[ut]; FA = FA.reshape(-1, 3)      # sans les points perdus (Dueling Dragons : un point à 93 unités)
    me = bpy.data.meshes.new(nom); me.vertices.add(len(V)); me.vertices.foreach_set("co", V.astype(np.float32).ravel()); me.loops.add(FA.size); me.loops.foreach_set("vertex_index", FA.astype(np.int32).ravel()); me.polygons.add(len(FA)); me.polygons.foreach_set("loop_start", np.arange(0, FA.size, 3, dtype=np.int32)); me.polygons.foreach_set("material_index", np.concatenate(MI).astype(np.int32)); me.update(calc_edges=True)
    a = me.uv_layers.new(name="UVMap"); a.data.foreach_set("uv", np.concatenate(UV).astype(np.float32).ravel())
    if a2: a = me.uv_layers.new(name="UV2"); a.data.foreach_set("uv", np.concatenate(U2).astype(np.float32).ravel())
    if ac: a = me.attributes.new("Couleurs jeu", "FLOAT_COLOR", "CORNER"); a.data.foreach_set("color", np.concatenate(CO).astype(np.float32).ravel())
    me.uv_layers.active_index = 0; me.validate(clean_customdata=False); me.shade_smooth()
    rr = np.hypot(P0[:, 0], P0[:, 2]); rt = np.sort(rr)[int(0.98 * (len(rr) - 1))]; z = P0[(rr >= 0.8 * rt) & (rr <= 1.05 * rt), 1]
    if len(z): me["rl_bord"] = float(-z.min() * ech)                # bord extérieur du pneu (sans les pièces attachées, flammes, pointes) : lu par l'addon pour caler la roue dans l'aile
    return me, noms, a2, ac, laisse


class Textures(J.Textures):
    """UModel ajoute un numéro aux noms en double (« Universal_Noise_Normal_31 ») : accepté si le nom exact manque"""
    def fichier(s, nom):
        f = super().fichier(nom)
        if f: return f
        for r in (s.exp, s.commun):
            d = os.path.join(r, "Texture2D"); L = sorted(x for x in (os.listdir(d) if os.path.isdir(d) else []) if re.fullmatch(re.escape(nom) + r"_\d+\.tga", x, re.I))
            if L: return os.path.join(d, L[0])
    def _image(s, t):
        f = s.fichier(t["nom"]) if t["nom"] else None; n = f and os.path.basename(f)[:-4]
        im = super()._image(dict(t, nom=n) if n and n != t["nom"] else t)
        if im is not None: im["rl_jeu"] = t["nom"]
        return im


def neutre(nom):
    """texture rangée dans un paquet que l'appli n'ouvre pas (une vingtaine de roues) : valeur neutre"""
    return (0.5, 0.5, 1.0, 0.5) if re.search(r"_n$|normal", nom or "", re.I) else (0.5, 0.5, 0.5, 0.5) if re.search(r"flow|noise|coord", nom or "", re.I) else (0.0, 0.0, 0.0, 0.0)


def panneau_pneu(g):
    """les couleurs du pneu dans leur propre panneau, sous celles de la jante"""
    L = [i for i in g.interface.items_tree if i.item_type == "SOCKET" and i.in_out == "INPUT" and i.name in PNEU]
    autres = [i for i in g.interface.items_tree if i.item_type == "SOCKET" and i.in_out == "INPUT" and i.name in J.TETE and i.name not in PNEU]
    if not L or not autres: return
    p = g.interface.new_panel("Pneu"); g.interface.move(p, next((i for i, x in enumerate(g.interface.items_tree) if x.item_type == "PANEL"), 0))
    for k, i in enumerate(L): g.interface.move_to_parent(i, p, k)


def construire(pkg, nom, pdir, upk, produit, commun, dossier_tex, image, ech, secours=None):
    """-> (maillage avec ses matériaux, compte rendu). Lève une erreur au premier matériau impossible : la roue entière garde alors l'ancienne méthode.
    secours : modèle choisi par l'ancienne méthode (chemin complet), si la fiche du jeu est illisible"""
    R_ = recettes(pkg)
    if not R_: raise LookupError("pas de recette")
    types = None
    with zipfile.ZipFile(ZIP) as z:
        if "types.json" in z.namelist(): types = json.loads(z.read("types.json").decode("utf-8"))
    L, tourne, cotes = pieces(pkg, upk, produit); fiche = bool(L)
    if not L or not os.path.isfile(_fichier(pdir, L[0][0])): L = [(os.path.relpath(secours, pdir), np.eye(4), None, ([], []), None)]; fiche = False
    me, noms, uv2, vc, laisse = assembler(nom, pdir, upk, L, R_, ech)
    if tourne: me["rl_tourne"] = 1
    if cotes: me["rl_cotes"] = cotes                               # MeshRadius, MeshWidth : l'addon en tire la taille de la roue sur chaque voiture (2026-12-24)
    T = Textures(pdir, dossier_tex, image, commun, types)
    for k, nj in enumerate(noms):
        r = R_[nj]; IM = {s: T.lire(t if t.get("ou") or "unie" in t or t["nom"] == "TYPES" else dict(t, unie=neutre(t["nom"]))) for s, t in r["textures"]}; sans = [t["nom"] for s, t in r["textures"] if IM[s] is None]
        if sans: raise LookupError("textures introuvables : " + ", ".join(map(str, sans)))
        tr = {"D": J.Dag([tuple(x) for x in r["D"]]), "sorties": r["sorties"], "zone": None}; df = {a: tuple(v) if isinstance(v, list) else v for a, v in r["defauts"].items()}
        nm = "RL %s %d" % (pkg, k)
        m, E, gn = J.matiere(nm, nm + " | Roue" + (" %d" % (k + 1) if k else ""), tr, IM, {s: t.get("param", "") for s, t in r["textures"]}, uv2=uv2, couleurs=vc, alpha=r["alpha"], defauts=df, peinture=None, inutiles=r.get("inutiles", ()))
        if E.manque: raise LookupError("entrées inconnues : " + ", ".join(sorted(map(str, E.manque))))
        m.use_backface_culling = not r["deux"] and r["melange"] in ("BLEND_Translucent", "BLEND_Additive"); m["rl_mat"] = nj      # visible des deux côtés, comme les voitures (2026-12-24)
        if r["melange"] in ("BLEND_Translucent", "BLEND_Additive"): m.surface_render_method = "BLENDED"
        panneau_pneu(gn.node_tree); me.materials.append(m)
    for x in bpy.data.images:
        if x.get("rl_jeu") and x.source == "FILE" and not x.packed_file: x.name = x["rl_jeu"] + ".png"
    return me, {"faits": noms, "modele": os.path.basename(L[0][0]), "pieces": len(L) - len(laisse), **({} if fiche else {"fiche": "illisible"}), **({"laisse": laisse} if laisse else {})}
