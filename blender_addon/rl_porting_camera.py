"""Panneau N > Voiture > Replay (2026-12-29) : un fichier de cinématique Rocket League devient une caméra Blender animée, avec la balle et les voitures.
Deux sortes de fichiers, reconnues toutes seules :
- chemin de caméra BakkesMod / DollyCam (JSON) : quelques points, reliés par les courbes du fichier ;
- replay de match (.replay) : tout le match ou un but, ballon, voitures et caméra d'un joueur refaite avec ses réglages (rl_porting_match.py) ;
- enregistrement Cinematics Buddy (.txt) : la caméra, la balle et les voitures à chaque instant, une clé par image de la scène.
Plusieurs fichiers se posent à la suite dans la même scène : chacun est un « plan » (RLC_Plan) avec ses images, sa caméra et son repère ; la balle et les voitures servent à tous.
Même échelle et même origine que les maps de l'appli (0,03, Y inversé). Rien d'existant n'est modifié, sauf la fin de la timeline si elle est trop courte."""
import bpy, json, math, os, re
from mathutils import Euler, Matrix, Quaternion, Vector
from rl_porting_langue import TRAD

ECH, COUPE = .03, 25000.0                          # échelle des maps ; au-delà de cette vitesse (unités du jeu par seconde) la caméra a été téléportée : coupe nette


AVANT_BUT, APRES_BUT = 6.0, 2.0                    # secondes gardées autour d'un but
RAYON_BALLE, SOL, REPOS, PEND = 91.25, 17.0, -1.96, 12.0      # rayon de la balle ; hauteur d'une voiture posée ; suspension notée par le plugin : voiture posée, roues pendantes
MODELES = {22: "Breakout", 23: "Octane", 403: "Dominus", 4284: "Fennec"}


class Souci(Exception): pass


def _pos(x, y, z): return Vector((x * ECH, -y * ECH, z * ECH))
def _focale(fov): return 18 / math.tan(math.radians(min(max(fov, 1.0), 170.0)) / 2)        # champ horizontal du jeu, capteur de 36 mm


def _matrice(avant, droite, haut):
    """axes du jeu (main gauche) -> rotation d'une caméra Blender"""
    a, d, h = (Vector((v[0], -v[1], v[2])) for v in (avant, droite, haut)); return Matrix((d, h, -a)).transposed()


def _angles(pitch, yaw, roll):
    p, y, r = (v * 2 * math.pi / 65536 for v in (pitch, yaw, roll)); cp, sp, cy, sy, cr, sr = math.cos(p), math.sin(p), math.cos(y), math.sin(y), math.cos(r), math.sin(r)
    return _matrice((cp * cy, cp * sy, sp), (sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp), (-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp))


def _axes(w, x, y, z):
    n = math.sqrt(w * w + x * x + y * y + z * z)
    if n < 1e-6: raise Souci("fichier abîmé")
    w, x, y, z = w / n, x / n, y / n, z / n
    return (1 - 2 * (y * y + z * z), 2 * (x * y + w * z), 2 * (x * z - w * y)), (2 * (x * y - w * z), 1 - 2 * (x * x + z * z), 2 * (y * z + w * x)), (2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y))


def _quat(*q): return _matrice(*_axes(*q))


def _corps(*q):
    """rotation d'un objet : avant = X, gauche = Y, haut = Z"""
    a, d, h = (Vector((v[0], -v[1], v[2])) for v in _axes(*q)); return Matrix((a, -d, h)).transposed().to_quaternion()


_MATCH = [None, None]          # dernier replay de match lu


def lire_match(f):
    import rl_porting_match as M
    c = (f, os.path.getmtime(f)) if os.path.isfile(f) else None
    if c is None: raise Souci("Choisis d'abord un fichier")
    if _MATCH[0] != c:
        try: _MATCH[1] = M.match(f)
        except Exception as e: print("Replay de match illisible :", repr(e)); raise Souci("Ce replay de match n'est pas lisible")
        _MATCH[1]["nom_map"] = M.NOMS_MAPS.get(_MATCH[1]["map"], _MATCH[1]["map"]); _MATCH[0] = c
    return _MATCH[1]


def _au_sol(p, q):
    """roues posées : sol, murs ou plafond d'un terrain normal"""
    x, y, z, w = q; h = (2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y))
    return any(n > .85 and d < 26 for n, d in ((h[2], p[2]), (-h[2], 2044 - p[2]), (-h[0], 4096 - p[0]), (h[0], 4096 + p[0]), (-h[1], 5120 - p[1]), (h[1], 5120 + p[1])))


def depuis_match(m, debut=0.0, fin=None):
    """match (ou un moment) -> mêmes listes que l'enregistrement Cinematics Buddy : durée, balle, voitures"""
    import rl_porting_match as M
    fin = m["duree"] if fin is None else min(fin, m["duree"]); debut = max(0.0, debut)
    def points(P, T, voiture, avance=()):
        L, sol = [], 0.0
        for t, p, a, b, k in M.lisse(P, T, m["duree"], avance=avance):
            if t < debut - 1e-6 or t > fin + 1e-6: continue
            qa, qb = (_corps(x["q"][3], *x["q"][:3]) for x in (a, b)); o = {"t": t - debut, "rf": int((t - debut) * 30), "pos": _pos(*p), "q": qa.slerp(qb, k)}
            if voiture:
                x = [_axes(y["q"][3], *y["q"][:3])[0] for y in (a, b)]; v = [sum(i * j for i, j in zip(y["v"], z)) for y, z in zip((a, b), x)]; v = v[0] + (v[1] - v[0]) * k
                sol += ((0.0 if _au_sol(p, a["q"]) else 1.0) - sol) * (.35 if L else 1.0); sd = REPOS + (PEND - REPOS) * sol
                o.update(boost=a["boost"], volant=a["volant"] + (b["volant"] - a["volant"]) * k, sa=[0.0] * 4, sd=[sd] * 4, ss=[v / c for c in (M.RAYONS[0], M.RAYONS[0], M.RAYONS[1], M.RAYONS[1])])
            L.append(o)
        return L
    V = {k: {"corps": j["corps"], "nom": j["nom"], "equipe": j["equipe"], "pts": points(j["pts"], j["trous"], True, j["avance"])} for k, j in enumerate(m["joueurs"])}
    return fin - debut, points(m["ballon"], m["ballon_trous"], False), {k: v for k, v in V.items() if v["pts"]}


def vue_match(m, k, debut, duree, fps):
    """caméra du joueur k, une valeur par image, dans les unités de la scène"""
    import rl_porting_match as M
    C, L, i = M.camera(m, m["joueurs"][k], _au_sol), [], 0; mir = lambda v: Vector((v[0], -v[1], v[2]))
    if not C: return []
    def un(c): a, h = mir(c["avant"]), mir(c["haut"]); d = a.cross(h); return Matrix((d, h, -a)).transposed().to_quaternion()
    for n in range(int(duree * fps + 1e-6) + 1):
        t = debut + n / fps
        while i < len(C) - 1 and C[i + 1]["t"] <= t + 1e-6: i += 1
        a, b = C[i], C[min(i + 1, len(C) - 1)]; d = b["t"] - a["t"]; x = 0.0 if b["saut"] or d < 1e-6 else min(max((t - a["t"]) / d, 0.0), 1.0)
        if L and any(c["saut"] for c in C[avant + 1:i + 1]): L[-1]["coupe"] = True
        avant = i; L.append({"t": n / fps, "pos": _pos(*a["p"]).lerp(_pos(*b["p"]), x), "rot": un(a).slerp(un(b), x), "focale": _focale(a["fov"])})
    return L


def _corps_notes(t): return {int(i): int(b) for i, b in re.findall(r"\n\t(\d+):\{[^}]*?Body:(\d+)", t.replace("\r", ""))}


def lire(f):
    """-> (genre, caméra, balle, voitures) ; listes de points dans l'ordre du temps, premier point à 0 s"""
    if not f or not os.path.isfile(f): raise Souci("Choisis d'abord un fichier")
    if os.path.getsize(f) > 300 << 20: raise Souci("Ce fichier n'est pas une caméra de replay")
    with open(f, encoding="utf-8", errors="replace") as g: t = g.read()
    B, V = [], {}; n = lambda x: list(map(float, x.split(",")))
    try:
        if t.lstrip()[:1] == "{":
            genre = "chemin"; L = [{"t": float(k["timestamp"]), "pos": _pos(*(k["location"][c] for c in "xyz")), "rot": _angles(*(k["rotation"][c] for c in ("pitch", "yaw", "roll"))), "focale": _focale(k["FOV"]),
                                    **({"avant": _pos(*(k["v3_bz_ctrl_in"][c] for c in "xyz")), "apres": _pos(*(k["v3_bz_ctrl_out"][c] for c in "xyz"))} if k.get("v3_bz_has_custom") else {})} for k in json.loads(t).values()]
        elif "BEGIN ANIMATION" in t:
            genre = "enregistrement"; L = []; corps = _corps_notes(t[:t.index("BEGIN ANIMATION")])
            for b in re.split(r"\n(?=\d+:\{)", t[t.index("BEGIN ANIMATION"):].replace("\r", ""))[1:]:
                c = re.search(r"\n\tCM:\{(.*?)\n\t\}", b, re.S); h = re.search(r"\n\tT:\{.*?\n\t\tT:([-\d.eE]+)", b, re.S)
                if not c or not h: continue                                   # dernière image coupée si l'enregistrement s'est arrêté brutalement
                v = dict(re.findall(r"\n\t\t([FLR]):(\S+)", c.group(1)))
                if len(v) != 3: continue
                T = float(h.group(1)); L.append({"t": T, "pos": _pos(*n(v["L"])), "rot": _quat(*n(v["R"])), "focale": _focale(float(v["F"]))})
                x = re.search(r"\n\tB:\{\s*L:(\S+)\s*R:(\S+)", b); rf = re.search(r"\n\t\tRF:(\d+)", b); rf = int(rf.group(1)) if rf else 0
                if x: B.append({"t": T, "rf": rf, "pos": _pos(*n(x.group(1))), "q": _corps(*n(x.group(2)))})
                x = re.search(r"\n\tCR:\{(.*?)\n\t\}", b, re.S)
                for y in re.split(r"\n\t\t(?=\d+:\{)", x.group(1))[1:] if x else ():
                    k = int(y.split(":")[0]); p, q, bo = (re.search(r"\n\t\t\t%s:(\S+)" % c, y) for c in "LRB"); g = lambda c: [float(z) for z in re.findall(r"\t%s:(\S+)" % c, y)]
                    if not p or not q: continue
                    V.setdefault(k, {"corps": corps.get(k, 0), "pts": []})["pts"].append({"t": T, "rf": rf, "pos": _pos(*n(p.group(1))), "q": _corps(*n(q.group(1))), "boost": float(bo.group(1)) if bo else 0.0, "sa": (g("SA") + [0.0] * 4)[:4], "sd": (g("SD") + [REPOS] * 4)[:4], "ss": (g("SS") + [0.0] * 4)[:4]})
        else: raise Souci("Ce fichier n'est pas une caméra de replay")
    except (KeyError, ValueError, TypeError, AttributeError): raise Souci("Ce fichier n'est pas une caméra de replay")
    L.sort(key=lambda p: p["t"])
    if not L: raise Souci("Pas de caméra dans ce fichier")
    t0 = L[0]["t"]
    for M in (L, B, *(v["pts"] for v in V.values())):
        M.sort(key=lambda p: p["t"])
        for p in M: p["t"] -= t0
    return genre, L, B, V


def _entre(L, fps, duree, C=()):
    """enregistrement (120 points par seconde environ) -> pour chaque image : point d'avant, point d'après, dosage, « une coupe suit cette image », présent"""
    S, j = [], 0; C = sorted({*C, *(b["t"] for a, b in zip(L, L[1:]) if _saut(a, b))})
    for i in range(int(duree * fps + 1e-6) + 1):
        t = i / fps
        while j < len(L) - 2 and L[j + 1]["t"] <= t: j += 1
        a, b = L[j], L[min(j + 1, len(L) - 1)]; d = b["t"] - a["t"]; k = min(max((t - a["t"]) / d, 0), 1) if d > 1e-9 else 0
        if any(a["t"] < c <= b["t"] for c in C): k = float(k >= 1)
        S.append((a, b, k, any(t < c <= t + 1 / fps for c in C), min(abs(t - a["t"]), abs(t - b["t"])) < .1))
    return S


def lisser(P):
    """au ralenti, le jeu recale balle et voitures d'un coup à chaque image du replay (30 par seconde de jeu) : saccades. Chaque recalage est étalé sur
    l'intervalle qui le précède : mouvement continu, qui retombe sur la position du jeu à chaque image du replay."""
    n, i0 = len(P), 0
    for i in range(1, n):
        a, b = P[i - 1], P[i]
        if b["rf"] == a["rf"]: continue
        if b["rf"] < a["rf"] or _saut(a, b) or i < 3 or i > n - 3: i0 = i; continue                 # vraie téléportation : laissée telle quelle
        d = b["t"] - a["t"]; e = a["t"] - P[i - 2]["t"]; pas = (a["pos"] - P[i - 2]["pos"]) * (d / e if e > 1e-6 else 0); ecart = b["pos"] - a["pos"] - pas
        tourne = b["q"] @ a["q"].inverted(); t0, t1 = P[i0]["t"], a["t"]
        if t1 - t0 > 1e-6:
            un = Quaternion(); tourne = tourne if tourne.w >= 0 else -tourne
            for j in range(i0, i): k = (P[j]["t"] - t0) / (t1 - t0); P[j]["pos"] = P[j]["pos"] + ecart * k; P[j]["q"] = un.slerp(tourne, k) @ P[j]["q"]
        i0 = i


def retours(V):
    """instants où le replay a été ramené en arrière pendant l'enregistrement : tout saute, on coupe net"""
    P = max((v["pts"] for v in V.values()), key=len, default=[]); return [b["t"] for a, b in zip(P, P[1:]) if b["rf"] < a["rf"]]


def par_image(L, fps, C=()):
    return [{"t": i / fps, "pos": a["pos"].lerp(b["pos"], k), "rot": a["rot"].to_quaternion().slerp(b["rot"].to_quaternion(), k).to_matrix(), "focale": a["focale"] + (b["focale"] - a["focale"]) * k, "coupe": c} for i, (a, b, k, c, _) in enumerate(_entre(L, fps, L[-1]["t"], C))]


def _saut(a, b): return (b["pos"] - a["pos"]).length / ECH > max(150.0, COUPE * (b["t"] - a["t"]))


def _courbes(d):
    """courbes d'animation, avec les actions en couches de Blender 5 comme avec les anciennes"""
    a = d.animation_data; x = a.action
    if hasattr(x, "layers") and len(x.layers): return [c for l in x.layers for s in l.strips for b in [s.channelbag(a.action_slot)] if b for c in b.fcurves]
    return list(x.fcurves)


def _coupes(ob, S, debut):
    F = [debut + i for i, x in enumerate(S) if x[3]]
    for c in _courbes(ob) if F else ():
        for q in c.keyframe_points:
            if round(q.co.x) in F: q.interpolation = "CONSTANT"


def poser_balle(scene, B, fps, debut, duree, C=()):
    """la balle choisie dans la scène (panneau Conduite), sinon une balle simple"""
    import rl_porting_rig as rig
    o = getattr(scene, "voiture_balle", None)
    if o is None or o.name not in scene.objects: bpy.ops.voiture.ajouter_balle(); o = scene.voiture_balle
    pts = [Vector(c) for c in o.bound_box]; dims = sorted(max(q[i] for q in pts) - min(q[i] for q in pts) for i in range(3)); base = o.parent.matrix_world.to_scale().x if o.parent else 1.0
    o.scale = (RAYON_BALLE * ECH / max(dims[1] / 2, 1e-6) / base,) * 3; o.rotation_mode = "XYZ"; P = (o.parent.matrix_world @ o.matrix_parent_inverse).inverted() if o.parent else Matrix(); S = _entre(B, fps, duree, C); V, e = [], None
    for a, b, k, *_ in S:
        M = P @ Matrix.LocRotScale(a["pos"].lerp(b["pos"], k), a["q"].slerp(b["q"], k), None); q = M.to_quaternion(); e = q.to_euler("XYZ", e) if e else q.to_euler("XYZ"); V.append([*M.translation, *e])
    _ecrire(rig, o, [("location", i) for i in range(3)] + [("rotation_euler", i) for i in range(3)], debut, V); _coupes(o, S, debut); return o, _trous(S, debut)


def _marque(scene, k, nom, v):
    """repère à la taille d'une voiture, en attendant une vraie : caisse et nez"""
    me = bpy.data.meshes.new(nom); L, l, h, b = 59 * ECH, 42 * ECH, 19 * ECH, -14 * ECH; x = 14 * ECH
    me.from_pydata([(x - L, -l, b), (x + L, -l, b), (x + L, l, b), (x - L, l, b), (x - L, -l, h), (x, -l * .8, h), (x + L, -l, b + .2), (x + L, l, b + .2), (x, l * .8, h), (x - L, l, h)], [], [(0, 3, 2, 1), (0, 1, 6, 5, 4), (3, 9, 8, 7, 2), (4, 5, 8, 9), (5, 6, 7, 8), (1, 2, 7, 6), (0, 4, 9, 3)])
    m = bpy.data.materials.new(nom); c = ((.03, .16, .8, 1), (.9, .25, .02, 1), (.1, .6, .2, 1), (.6, .1, .6, 1))[k % 4]; m.diffuse_color = c; m.use_nodes = True
    n = next((x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED"), None)
    if n: n.inputs["Base Color"].default_value = c
    me.materials.append(m); o = bpy.data.objects.new(nom, me); scene.collection.objects.link(o); o.rotation_mode = "XYZ"; return o


def _nom_rig(a): return " ".join([a.name] + [c.name for c in a.users_collection] + [o.name for o in a.children]).lower()


def _ecrire(rig, o, canaux, debut, V):
    """une clé par image, sans toucher aux autres plans"""
    if "prise_conduite" in o: del o["prise_conduite"]
    rig.ecrire_prise(o, canaux, debut, V)


def _trous(S, debut):
    """passages où l'objet n'est pas là (détruit, ballon après un but) : [[première image, dernière image]]"""
    T = []
    for i, x in enumerate(S):
        if x[4]: continue
        if T and T[-1][1] == debut + i - 1: T[-1][1] = debut + i
        else: T.append([debut + i, debut + i])
    return T


def _absences(o, cle=None, T=None):
    """trous de l'objet, plan par plan ; avec une clé : écrit ceux de ce plan (None : oublie ce plan)"""
    d = json.loads(o.get("rl_replay_abs", "{}"))
    if cle is not None:
        d.pop(cle, None)
        if T is not None: d[cle] = T
        if d: o["rl_replay_abs"] = json.dumps(d)
        elif "rl_replay_abs" in o: del o["rl_replay_abs"]
    return d


def _la(scene, o): return o is not None and scene.objects.get(o.name) == o


def _du_plan(scene, p): return [x for x in scene.rl_replay_choix if x.fichier == p.cle]


def _poses(scene, p): return [x.posee for x in _du_plan(scene, p) if _la(scene, x.posee)]


def poser_voitures(scene, V, p, fps, duree, C=()):
    """chaque voiture du replay va sur une voiture de la scène (même modèle d'abord), ou sur un repère -> (vraies voitures, repères)"""
    import rl_porting_rig as rig
    choix = _lignes(scene, p.cle, {k: v["corps"] for k, v in V.items()}, {k: (v["nom"], v["equipe"]) for k, v in V.items() if "nom" in v}); pris = {k: choix[k].posee for k in V if _la(scene, choix[k].posee)}; rigs = {}
    def met(k, a):
        if k not in rigs and a is not None and _la(scene, a) and _est_voiture(None, a) and a not in rigs.values(): rigs[k] = a
    for k in V: met(k, choix[k].voiture)                                             # 1. ce qui est choisi dans le panneau
    for k in V: met(k, pris.get(k))                                                  # 2. ce qui était déjà en place
    for k, v in V.items():                                                           # 3. la voiture que ce joueur a dans un autre plan
        for x in reversed(scene.rl_replay_choix):
            if v.get("nom") and x.nom == v["nom"] and x.corps == v["corps"] and x.fichier != p.cle and x.posee: met(k, x.posee)
    libres = [a for a in scene.objects if _est_voiture(None, a) and a not in rigs.values()]
    def mot(a, m): return m and re.search(r"\b%s\b(?! (?:zsr|gt|neon|zr))" % m.lower(), _nom_rig(a))
    for sur in (True, False):                                                        # 4. le reste : même modèle d'abord
        for k, v in V.items():
            if k in rigs: continue
            a = next((a for a in libres if (mot(a, MODELES.get(v["corps"])) if sur else True)), None)
            if a is not None: rigs[k] = a; libres.remove(a)
    for k, a in pris.items():
        if a in rigs.values(): continue
        if a.type == "ARMATURE": choix[k].posee = None; _retirer(scene, a, p)        # remplacée : elle rend sa place
        elif k in rigs: bpy.data.objects.remove(a)                                   # le repère laisse sa place à la vraie voiture
    marques = 0
    for k, v in V.items():
        S = _entre(v["pts"], fps, duree, C); o = rigs.get(k)
        if o is not None: _animer_rig(rig, o, v["pts"], S, fps, p.debut)
        else:
            marques += 1; o = pris.get(k); W, e = [], None
            if o is None or o.type == "ARMATURE": o = _marque(scene, v.get("equipe", k), "Voiture " + _titre(k, v["corps"], v.get("nom", "")), v)
            for a, b, d, *_ in S: q = a["q"].slerp(b["q"], d); e = q.to_euler("XYZ", e) if e else q.to_euler("XYZ"); W.append([*a["pos"].lerp(b["pos"], d), *e])
            _ecrire(rig, o, [("location", i) for i in range(3)] + [("rotation_euler", i) for i in range(3)], p.debut, W)
        _coupes(o, S, p.debut); _absences(o, p.cle, _trous(S, p.debut)); choix[k].posee = o
    _GARDE[0] = True
    try:
        for k in V: choix[k].voiture = rigs.get(k)
    finally: _GARDE[0] = False
    return len(rigs), marques


def _titre(k, corps, nom=""): return "%s · %s" % (nom or k + 1, MODELES.get(corps, "n° %d" % corps))


def _lignes(scene, cle, corps, noms={}):
    """une ligne par voiture du replay dans la scène (gardée avec le .blend) -> {numéro: ligne}"""
    L = {x.numero: x for x in scene.rl_replay_choix if x.fichier == cle}
    for k, c in sorted(corps.items()):
        if k not in L: x = scene.rl_replay_choix.add(); x.fichier, x.numero, x.corps = cle, k, c; x.nom, x.equipe = noms.get(k, ("", -1))
    return {x.numero: x for x in scene.rl_replay_choix if x.fichier == cle}


def _est_voiture(_, o): return o.type == "ARMATURE" and "C_Racine" in o.pose.bones


def _retirer(scene, o, p):
    """objet enlevé d'un plan : son mouvement sur ces images est effacé, les autres plans restent. S'il ne sert plus à aucun, la voiture revient à sa place de départ"""
    rig_ = o.type == "ARMATURE"
    for c in _courbes(o) if o.animation_data and o.animation_data.action else ():
        if ('bones["C_Racine"]' not in c.data_path) if rig_ else (c.data_path not in ("location", "rotation_euler")): continue
        for i in range(len(c.keyframe_points) - 1, -1, -1):
            if p.debut - .5 <= c.keyframe_points[i].co.x <= p.fin + .5: c.keyframe_points.remove(c.keyframe_points[i], fast=True)
        c.update()
    _absences(o, p.cle)
    if any(q.cle != p.cle and (q.ballon == o or o in _poses(scene, q)) for q in scene.rl_replay_plans): return
    for k in ("prise_conduite", "rl_replay_voiture"):
        if k in o: del o[k]
    if rig_:
        import rl_porting_rig as rig
        r = o.pose.bones["C_Racine"]; r.location = r.rotation_euler = (0, 0, 0)
        for k in rig.CLES:
            if k in r.keys(): r[k] = 0.0
    _montrer(_pieces(scene, o)); o.update_tag()


def _pieces(scene, o): return [x for x in scene.objects if x.type == "MESH" and _a_elle(x, o)] if o.type == "ARMATURE" else [o]


def _montrer(obs):
    """enlève les apparitions / disparitions posées par un replay précédent"""
    for o in obs:
        if not o.get("rl_replay_cache"): continue
        for k in ("hide_render", "hide_viewport"):
            c = next((c for c in _courbes(o) if c.data_path == k), None) if o.animation_data and o.animation_data.action else None
            while c is not None and len(c.keyframe_points): c.keyframe_points.remove(c.keyframe_points[0], fast=True)
            setattr(o, k, False)
        del o["rl_replay_cache"]


def _a_elle(o, a):
    while o is not None and o != a: o = o.parent
    return o is not None


def _finir(scene):
    """après chaque ajout, reprise ou retrait : qui est visible dans quel plan, sauts nets d'un plan à l'autre, repères des caméras"""
    P = sorted(scene.rl_replay_plans, key=lambda p: p.debut); balles, autres = [], []
    for p in P:
        if _la(scene, p.ballon) and p.ballon not in balles: balles.append(p.ballon)
        autres += [o for o in _poses(scene, p) if o not in autres]
    for o in balles + autres:
        E, d = [], _absences(o)
        for p in P:
            la = _poses(scene, p) if o in autres else [p.ballon] if _la(scene, p.ballon) else []
            if o in la:
                E.append((p.debut, True))
                for a, b in d.get(p.cle, ()): E.append((a, False)); E += [(b + 1, True)] if b < p.fin else []
            else: E.append((p.debut, not la and (o in balles or o.type == "ARMATURE")))       # plan sans voitures (chemin de caméra) : elles restent visibles
        for c in _courbes(o) if o.animation_data and o.animation_data.action else ():
            if c.data_path.startswith("hide_"): continue
            for q in c.keyframe_points:
                if any(abs(q.co.x - p.fin) < .5 for p in P): q.interpolation = "CONSTANT"
        obs = _pieces(scene, o); _montrer(obs)
        if all(v for _, v in E): continue
        for x in obs:
            if x.hide_render: continue
            x["rl_replay_cache"] = True; vu = None
            for f, v in sorted({f: v for f, v in E}.items()):
                if v == vu: continue
                x.hide_render = x.hide_viewport = not v; vu = v; x.keyframe_insert("hide_render", frame=f); x.keyframe_insert("hide_viewport", frame=f)
    for p in P:
        if _la(scene, p.camera) and not p.marque: scene.timeline_markers.new(p.nom, frame=p.debut).camera = p.camera; p.marque = True
    scene.frame_set(scene.frame_current)


def _braquage(pts, bvis=1.0):
    """le plugin note l'angle des roues avant sans dire de quel côté : le côté vient du virage de la voiture (à l'envers en marche arrière).
    Il ne change que quand les roues repassent tout droit. -> angle de chaque point, + = droite"""
    if "volant" in pts[0]: return [p["volant"] * bvis for p in pts]                       # replay de match : le volant est noté, avec son côté
    n = len(pts); A = [(p["sa"][0] + p["sa"][1]) / 2 for p in pts]; vote, i0, sortie = 0.0, 0, [0.0] * n
    for i in range(n):
        a, b = pts[i], pts[min(i + 12, n - 1)]; dt = b["t"] - a["t"]
        if dt > 1e-6 and b["rf"] >= a["rf"]:
            q = a["q"].inverted(); v = q @ (b["pos"] - a["pos"]) / dt; d = q @ b["q"]; w = -2 * d.z * (1 if d.w >= 0 else -1) / dt          # + = tourne à droite
            sol = max(a["sd"]) < 1.0; roule = sol and abs(v.x) > .6 and abs(v.y) < .35 * abs(v.x); vote += A[i] * w * (math.copysign(1.0, v.x) if roule else .1)
        if A[i] < .015 or i == n - 1:
            for j in range(i0, i + 1): sortie[j] = A[j] if vote >= 0 else -A[j]
            i0, vote = i + 1, 0.0
    return sortie


def _animer_rig(rig, a, pts, S, fps, debut):
    """mêmes réglages que la conduite « Rocket League » du rig : tout passe par C_Racine"""
    r = a.pose.bones["C_Racine"]; rig.poser_reglages(r); K = r.get("Échelle", 1.0); tete = a.data.bones["C_Racine"].head_local.copy(); bvis = math.radians(max(5.0, r["Angle braquage"])); mi = (a.matrix_world if a.parent or len(a.constraints) else a.matrix_basis).inverted(); qi = mi.to_quaternion()
    siens = [o for o in bpy.data.objects if o.type == "MESH" and _a_elle(o, a)]
    try: rig.separer_feux(a, siens); rig.feux_legers(a, siens)
    except Exception as e: print("Replay : feux non séparés :", e)
    for m in {x.material for o in siens for x in o.material_slots if x.material and x.material.node_tree}:
        for n in m.node_tree.nodes:
            e = n.inputs.get("Lumières automatiques (rig)") if n.type == "GROUP" else None
            if e is not None: e.default_value = True
    # rotation des roues : vitesse du jeu x ralenti du replay (images du replay écoulées, 30 par seconde de jeu)
    T, tours, av, ar, j0, j1 = [p["t"] for p in pts], [(0.0, 0.0)], 0.0, 0.0, 0, 0
    for i in range(1, len(pts)):
        while T[i] - T[j0] > .4: j0 += 1
        while j1 < len(pts) - 1 and T[j1] - T[i] < .4: j1 += 1
        dt = T[i] - T[i - 1]; ral = min(max((pts[j1]["rf"] - pts[j0]["rf"]) / 30 / max(T[j1] - T[j0], 1e-6), 0.0), 2.0); s = pts[i]["ss"]; av += (s[0] + s[1]) / 2 * dt * ral; ar += (s[2] + s[3]) / 2 * dt * ral; tours.append((av, ar))
    rang = {id(p): i for i, p in enumerate(pts)}; cles = [k for k in rig.CLES if k in r.keys()]; W, e = [], None; r.rotation_mode = "XYZ"
    for p, x in zip(pts, _braquage(pts, bvis)): p["dir"] = (x,)
    os_ = [a.data.bones.get("wheel_disc_" + c) for c in ("fr_l", "fr_r", "bk_l", "bk_r")]; pose = [(SOL * ECH - (float(a.get("rayon_%s_r" % c, r["Rayon roue"] * K)) - b.head_local.z)) if b else 0.0 for b, c in zip(os_, ("fr", "fr", "bk", "bk"))]
    pose = [max(-.1 * K, min(.1 * K, -x)) for x in pose]                                       # ce qu'il faut remonter chaque roue pour que le pneu touche le sol, voiture posée
    def susp(sd, am):
        if sd > REPOS: return -.08 * K * am * min(1.0, (sd - REPOS) / (PEND - REPOS))          # roue qui pend
        return min((REPOS - sd) * ECH, rig.SUSP_MAX * K * am)
    for p, q, d, *_ in S:
        m = lambda c, i: p[c][i] + (q[c][i] - p[c][i]) * d; R = qi @ p["q"].slerp(q["q"], d); loc = mi @ p["pos"].lerp(q["pos"], d) + R @ tete - tete; e = R.to_euler("XYZ", e) if e else R.to_euler("XYZ")
        x, y = tours[rang[id(p)]], tours[rang[id(q)]]; aa, ab = float(r.get(rig.AMPLI_AV, 1.0)), float(r.get(rig.AMPLI_AR, 1.0)); su = [susp(m("sd", i), aa if i < 2 else ab) for i in range(4)]
        val = {"Direction": max(-1.0, min(1.0, m("dir", 0) / bvis)), "Rotation roues": x[0] + (y[0] - x[0]) * d, "Rotation roues AR": x[1] + (y[1] - x[1]) * d, "En l'air": 1.0, "Suspension saut": sum(su) / 4, "Boost": p["boost"],
               "Sol susp AVG": su[0] + pose[0], "Sol susp AVD": su[1] + pose[1], "Sol susp ARG": su[2] + pose[2], "Sol susp ARD": su[3] + pose[3]}
        W.append([*loc, *e] + [float(val.get(k, 0.0)) for k in cles])
    _ecrire(rig, a, [('pose.bones["C_Racine"].location', i) for i in range(3)] + [('pose.bones["C_Racine"].rotation_euler', i) for i in range(3)] + [('pose.bones["C_Racine"]["%s"]' % k, 0) for k in cles], debut, W)


def suivante(scene): return max((p.fin + 1 for p in scene.rl_replay_plans), default=scene.frame_start)


def creer(scene, f, cam=True, balle=True, voitures=True, moment="TOUT", vue=0, plan=None):
    """ajoute un plan à la suite des autres, ou refait `plan` à la même place -> (plan, vraies voitures, repères)"""
    if plan is not None: cam, balle, voitures, moment, vue = plan.cam, plan.balle, plan.voitures, plan.moment, plan.vue
    adopter(scene) if plan is None else None; nom = os.path.splitext(os.path.basename(f))[0]
    if f.lower().endswith(".replay"):
        m = lire_match(f); genre = "match"; b = m["buts"][int(moment)]["t"] if moment != "TOUT" and int(moment) < len(m["buts"]) else None
        t, B, V = depuis_match(m) if b is None else depuis_match(m, b - AVANT_BUT, b + APRES_BUT); L, R = [{"t": t}], (); vue = min(vue, len(m["joueurs"]) - 1); nom = m["joueurs"][vue]["nom"] + (" - But %d" % (int(moment) + 1) if b is not None else "")
    else:
        genre, L, B, V = lire(f); R = retours(V)
        for P in (B, *(v["pts"] for v in V.values())): lisser(P)
    fps = scene.render.fps / scene.render.fps_base; duree = L[-1]["t"]; n = int(duree * fps + 1e-6) if genre != "chemin" else math.ceil(duree * fps - 1e-4)
    if plan is not None and n != plan.fin - plan.debut: raise Souci("Ce plan n'a plus la même durée : enlève-le, puis ajoute-le à la suite")
    if plan is None:
        debut = suivante(scene); num = scene.rl_replay_compte + 1; scene.rl_replay_compte = num; p = scene.rl_replay_plans.add(); p.cle = "P%d|" % num; p.nom, p.fichier, p.genre, p.moment, p.vue, p.cam, p.balle, p.voitures, p.debut, p.fin = nom, f, genre, moment, vue, cam or genre == "chemin", balle, voitures, debut, debut + n
        for x in scene.rl_replay_choix:                                              # les voitures choisies avant d'ajouter
            if x.fichier == os.path.basename(f) + "|": x.fichier = p.cle
    else: p = plan
    if p.cam and not _la(scene, p.camera):                                           # déjà posée : gardée telle quelle, avec tes retouches
        if genre == "match": L = vue_match(m, vue, max(0.0, b - AVANT_BUT) if b is not None else 0.0, duree, fps)
        if L: p.camera = _camera(scene, f, genre, L, fps, p.debut, p.fin, p.cle, R, " - " + nom if genre == "match" else ""); p.marque = False
    if p.balle and B:
        vieux = p.ballon; p.ballon, T = poser_balle(scene, B, fps, p.debut, duree, R); _absences(p.ballon, p.cle, T)
        if _la(scene, vieux) and vieux != p.ballon: _retirer(scene, vieux, p)
    q = poser_voitures(scene, V, p, fps, duree, R) if p.voitures and V else (0, 0)
    if scene.frame_end < p.fin or (genre == "match" and len(scene.rl_replay_plans) == 1): scene.frame_end = p.fin
    _finir(scene); return p, *q


def enlever(scene, i):
    """enlève un plan : sa caméra, son repère, ses mouvements ; les autres ne bougent pas"""
    p = scene.rl_replay_plans[i]; O = [o for o in _poses(scene, p) + [p.ballon] if _la(scene, o)]; cle, fin, cam = p.cle, p.fin, p.camera
    for o in O:
        if o.type == "ARMATURE" or o == p.ballon: _retirer(scene, o, p)
        else: d = o.data; bpy.data.objects.remove(o); d.users or bpy.data.meshes.remove(d)
    if _la(scene, cam):
        for k in [k for k in scene.timeline_markers if k.camera == cam]: scene.timeline_markers.remove(k)
        d, active = cam.data, scene.camera == cam; bpy.data.objects.remove(cam); d.users or bpy.data.cameras.remove(d)
        if active: scene.camera = next((q.camera for q in scene.rl_replay_plans if _la(scene, q.camera)), None) or next((o for o in scene.objects if o.type == "CAMERA"), None)
    for j in range(len(scene.rl_replay_choix) - 1, -1, -1):
        if scene.rl_replay_choix[j].fichier == cle: scene.rl_replay_choix.remove(j)
    scene.rl_replay_plans.remove(i); reste = max((q.fin for q in scene.rl_replay_plans), default=None)
    if reste and scene.frame_end == fin: scene.frame_end = max(reste, scene.frame_start)
    scene.rl_replay_actif = max(0, min(scene.rl_replay_actif, len(scene.rl_replay_plans) - 1)); _finir(scene)


def _retrouver(nom):
    """chemin complet d'un fichier dont l'ancienne version n'avait gardé que le nom"""
    f = bpy.path.abspath(getattr(bpy.context.window_manager, "rl_camera_fichier", "") or "")
    if os.path.basename(f) == nom: return f
    d = os.path.join(os.path.expanduser("~"), "Documents", "My Games", "Rocket League", "TAGame")
    return next((os.path.join(d, x, nom) for x in ("DemosEpic", "Demos") if os.path.isfile(os.path.join(d, x, nom))), nom)


def adopter(scene):
    """scène faite avant les plans : le replay déjà posé devient le plan 1, rien n'est refait"""
    if len(scene.rl_replay_plans): return
    A = {str(o["rl_replay_voiture"]): o for o in scene.objects if "|" in str(o.get("rl_replay_voiture", ""))}; K = [o for o in scene.objects if o.type == "CAMERA" and "rl_replay" in o and "|" in str(o.get("rl_replay_fichier", ""))]
    o = next((o for o in reversed(K) if any(k.split("|")[0] == o["rl_replay_fichier"].split("|")[0] for k in A)), K[-1] if K else None)
    if o is None: return
    nom, *x = o["rl_replay_fichier"].split("|"); scene.rl_replay_compte = 1; p = scene.rl_replay_plans.add(); p.cle = "P1|"; p.fichier = _retrouver(nom); p.camera = o; p.debut, p.fin = o["rl_replay"][:2]; p.nom = o.name.replace("Replay - ", "", 1); p.cam = True
    if len(x) > 1 and x[0]: p.genre = "match"; p.moment, p.vue = x[0], int(x[1])
    else: p.genre = "enregistrement" if any(k.startswith(nom + "|") for k in A) else "chemin"
    def trous(o):
        c = next((c for c in _courbes(o) if c.data_path == "hide_render"), None) if o.get("rl_replay_cache") and o.animation_data and o.animation_data.action else None
        return _trous([(0, 0, 0, 0, c.evaluate(f) < .5) for f in range(p.debut, p.fin + 1)], p.debut) if c else []
    L = _lignes(scene, nom + "|", {})
    for k, a in A.items():
        if not k.startswith(nom + "|"): continue
        n = int(k.split("|")[1]); y = L.get(n) or _lignes(scene, nom + "|", {n: 0})[n]; y.posee = a; _absences(a, p.cle, next((t for t in map(trous, _pieces(scene, a)) if t), []))
    for y in scene.rl_replay_choix:
        if y.fichier == nom + "|": y.fichier = p.cle
    b = getattr(scene, "voiture_balle", None); p.voitures = p.genre != "chemin"; p.balle = p.genre != "chemin"
    if p.balle and _la(scene, b) and b.animation_data and b.animation_data.action and any(c.data_path == "location" and len(c.keyframe_points) > 1 for c in _courbes(b)): p.ballon = b; _absences(b, p.cle, trous(b))


@bpy.app.handlers.persistent
def _au_chargement(*_):
    for s in bpy.data.scenes:
        try: adopter(s)
        except Exception as e: print("Replay : ancienne scène non reprise :", e)


def _camera(scene, f, genre, L, fps, debut, fin, cle, R=(), suite=""):
    if genre == "enregistrement": L = par_image(L, fps, R)
    nom = "Replay - " + os.path.splitext(os.path.basename(f))[0] if not suite else "Replay" + suite; c = bpy.data.cameras.new(nom); o = bpy.data.objects.new(nom, c)
    k = next((x for x in scene.collection.children if x.name.split(".")[0] == "Caméras de replay"), None)
    if k is None: k = bpy.data.collections.new("Caméras de replay"); scene.collection.children.link(k)
    autres = [x.data.clip_end for x in scene.objects if x.type == "CAMERA"]; k.objects.link(o); o.rotation_mode = "XYZ"
    c.sensor_fit = "HORIZONTAL"; c.sensor_width = 36; c.clip_start = .05; c.clip_end = max([10000.0, *autres]); c.show_passepartout = True; c.passepartout_alpha = 1.0
    T = [debut + p["t"] * fps for p in L]; e = None
    for t, p in zip(T, L):
        e = p["rot"].to_euler("XYZ", e) if e else p["rot"].to_euler("XYZ"); o.location = p["pos"]; o.rotation_euler = e; c.lens = p["focale"]
        o.keyframe_insert("location", frame=t); o.keyframe_insert("rotation_euler", frame=t); c.keyframe_insert("lens", frame=t)
    for x in _courbes(o) + _courbes(c):
        n = len(x.keyframe_points)
        for i, q in enumerate(x.keyframe_points):
            if genre != "chemin": q.interpolation = "CONSTANT" if L[i].get("coupe") else "LINEAR"; continue
            q.interpolation = "BEZIER"; q.handle_left_type = q.handle_right_type = "AUTO_CLAMPED"
            if x.data_path == "location" and "avant" in L[i] and n > 1:           # courbes de BakkesMod : poignées au tiers du temps
                a = T[i] - T[i - 1] if i else T[1] - T[0]; b = T[i + 1] - T[i] if i < n - 1 else a; q.handle_left_type = q.handle_right_type = "FREE"
                q.handle_left = (T[i] - a / 3, q.co.y + L[i]["avant"][x.array_index]); q.handle_right = (T[i] + b / 3, q.co.y + L[i]["apres"][x.array_index])
        x.update()
    o["rl_replay"] = [debut, fin]; o["rl_replay_fichier"] = cle; return o


_ITEMS, _VUES = [], []


def _vues(m, context):
    """liste du menu « Caméra de »"""
    L = [(str(i), j["nom"], "") for i, j in enumerate(_MATCH[1]["joueurs"])] if _GENRE[0] == "match" and _MATCH[1] else [("0", "-", "")]
    if L != _VUES: _VUES[:] = L
    return _VUES



def _moments(m, context):
    """liste du menu « Moment » ; gardée dans _ITEMS, Blender ne garde pas les textes"""
    L = [("TOUT", TRAD("Match entier"), "")]
    if _GENRE[0] == "match" and _MATCH[1]: L += [(str(i), "%s %d · %s · %d:%02d" % (TRAD("But"), i + 1, b["nom"], b["t"] // 60, b["t"] % 60), "") for i, b in enumerate(_MATCH[1]["buts"])]
    if L != _ITEMS: _ITEMS[:] = L
    return _ITEMS


_BILAN, _GENRE, _GARDE = [], [""], [False]          # _GARDE : écriture par le programme


def _cle(m): return os.path.basename(bpy.path.abspath(m.rl_camera_fichier)) + "|"


def _choix_change(x, context):
    """une voiture ne peut être qu'à un seul endroit : la choisir ici la retire de l'autre ligne (les deux s'échangent)"""
    if _GARDE[0]: return
    _GARDE[0] = True
    try:
        for y in x.id_data.rl_replay_choix:
            if x.voiture is not None and y != x and y.fichier == x.fichier and y.voiture == x.voiture:
                a = x.posee if x.posee is not None and _est_voiture(None, x.posee) else None; y.voiture = a if a != x.voiture and all(z.voiture != a for z in x.id_data.rl_replay_choix if z.fichier == x.fichier) else None
    finally: _GARDE[0] = False


class RLC_Choix(bpy.types.PropertyGroup):
    fichier: bpy.props.StringProperty()
    numero: bpy.props.IntProperty()
    corps: bpy.props.IntProperty()
    nom: bpy.props.StringProperty()
    equipe: bpy.props.IntProperty(default=-1)
    voiture: TRAD.props.PointerProperty(name="Voiture", description="Voiture de la scène à mettre à cet endroit (vide : choisie toute seule)", type=bpy.types.Object, poll=_est_voiture, update=_choix_change)
    posee: bpy.props.PointerProperty(type=bpy.types.Object)                          # la voiture (ou le repère) qui joue vraiment ce passage


class RLC_Plan(bpy.types.PropertyGroup):
    cle: bpy.props.StringProperty()
    nom: bpy.props.StringProperty()
    fichier: TRAD.props.StringProperty(name="Fichier", subtype="FILE_PATH")
    genre: bpy.props.StringProperty()
    moment: bpy.props.StringProperty(default="TOUT")
    vue: bpy.props.IntProperty()
    debut: bpy.props.IntProperty()
    fin: bpy.props.IntProperty()
    cam: bpy.props.BoolProperty()
    balle: bpy.props.BoolProperty()
    voitures: bpy.props.BoolProperty()
    marque: bpy.props.BoolProperty()
    camera: bpy.props.PointerProperty(type=bpy.types.Object)
    ballon: bpy.props.PointerProperty(type=bpy.types.Object)


class RLC_OT_ici(bpy.types.Operator):
    """Met ici la voiture sélectionnée dans la vue"""
    bl_idname = "rl_camera.ici"
    bl_label = "Mettre ici la voiture sélectionnée"
    bl_options = {"REGISTER", "UNDO"}
    numero: bpy.props.IntProperty(options={"HIDDEN"})
    cle: bpy.props.StringProperty(options={"HIDDEN"})

    def execute(self, context):
        o = context.object
        while o is not None and not _est_voiture(None, o): o = o.parent
        x = _lignes(context.scene, self.cle, {}).get(self.numero)
        if o is None or x is None: self.report({"WARNING"}, TRAD("Clique d'abord sur une voiture")); return {"CANCELLED"}
        x.voiture = o; return {"FINISHED"}


class RLC_OT_ou(bpy.types.Operator):
    """Montre où est cette voiture dans la scène"""
    bl_idname = "rl_camera.ou"
    bl_label = "Où est-elle ?"
    bl_options = {"REGISTER", "UNDO"}
    numero: bpy.props.IntProperty(options={"HIDDEN"})
    cle: bpy.props.StringProperty(options={"HIDDEN"})

    def execute(self, context):
        x = _lignes(context.scene, self.cle, {}).get(self.numero); o = x and (x.posee or x.voiture)
        if not o or not _la(context.scene, o): self.report({"WARNING"}, TRAD("Ajoute d'abord ce fichier à la suite")); return {"CANCELLED"}
        if context.mode != "OBJECT": self.report({"WARNING"}, TRAD("Repasse d'abord en mode Objet")); return {"CANCELLED"}
        for x in context.selected_objects: x.select_set(False)
        o.select_set(True); context.view_layer.objects.active = o; v = context.region_data
        if v is not None:
            q = o.matrix_world @ (o.pose.bones["C_Racine"].matrix.translation if o.type == "ARMATURE" else Vector())
            if v.view_perspective == "CAMERA": v.view_perspective = "PERSP"; v.view_rotation = Euler((math.radians(62), 0, math.radians(35))).to_quaternion()
            v.view_location = q; v.view_distance = 14.0
        return {"FINISHED"}


def _choisi(m, context):
    """le fichier vient d'être choisi : on regarde seulement son début"""
    _BILAN.clear(); _GENRE[0] = ""; f = bpy.path.abspath(m.rl_camera_fichier)
    if f.lower().endswith(".replay"):
        try: d = lire_match(f)
        except Souci: _GENRE[0] = "illisible"; return
        _GENRE[0] = "match"; m.rl_replay_moment = "TOUT"; m.rl_replay_vue = str(next((k for k, j in enumerate(d["joueurs"]) if j["nom"] == d["joueur"]), 0)); _lignes(context.scene, _cle(m), {k: j["corps"] for k, j in enumerate(d["joueurs"])}, {k: (j["nom"], j["equipe"]) for k, j in enumerate(d["joueurs"])}); return
    try:
        with open(bpy.path.abspath(m.rl_camera_fichier), encoding="utf-8", errors="replace") as g: t = g.read(20000)
        _GENRE[0] = "chemin" if t.lstrip()[:1] == "{" else "enregistrement" if "RECORDING METADATA" in t else "?"
        if _GENRE[0] == "enregistrement": _lignes(context.scene, _cle(m), _corps_notes(t.split("EXAMPLE FRAME")[0]))
    except OSError: pass


def _poser(op, context, f, plan=None):
    """ajout ou reprise d'un plan, depuis un bouton"""
    S, m = context.scene, context.window_manager
    if context.mode != "OBJECT": op.report({"WARNING"}, TRAD("Repasse d'abord en mode Objet")); return {"CANCELLED"}
    try: p, vraies, marques = creer(S, f, m.rl_replay_camera, m.rl_replay_balle, m.rl_replay_voitures, (m.rl_replay_moment or "TOUT") if _GENRE[0] == "match" else "TOUT", int(m.rl_replay_vue or 0) if _GENRE[0] == "match" else 0, plan)
    except Souci as e: op.report({"WARNING"}, TRAD(str(e))); return {"CANCELLED"}
    except OSError: op.report({"WARNING"}, TRAD("Fichier illisible")); return {"CANCELLED"}
    for x in context.selected_objects: x.select_set(False)
    if _la(S, p.camera) and p.camera.name in context.view_layer.objects: p.camera.select_set(True); context.view_layer.objects.active = p.camera
    S.rl_replay_actif = next(i for i, q in enumerate(S.rl_replay_plans) if q.cle == p.cle)
    if not p.debut <= S.frame_current <= p.fin: S.frame_set(p.debut)
    if plan is None: m.rl_camera_fichier = ""
    _BILAN[:] = [x for x in ("Images %d à %d" % (p.debut, p.fin), "Voitures animées : %d" % vraies if vraies else "", "Repères sans voiture : %d" % marques if marques else "") if x]
    op.report({"INFO"}, TRAD("Replay posé : images %d à %d" % (p.debut, p.fin))); return {"FINISHED"}


class RLC_OT_creer(bpy.types.Operator):
    """Pose ce fichier après le dernier plan : sa caméra, et la balle et les voitures s'il en contient"""
    bl_idname = "rl_camera.creer"
    bl_label = "Ajouter à la suite"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context): return _poser(self, context, bpy.path.abspath(context.window_manager.rl_camera_fichier))


class RLC_OT_refaire(bpy.types.Operator):
    """Repose ce plan à la même place, avec les voitures choisies ; ta caméra est gardée avec tes retouches"""
    bl_idname = "rl_camera.refaire"
    bl_label = "Refaire ce plan"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        P, i = context.scene.rl_replay_plans, context.scene.rl_replay_actif
        return _poser(self, context, bpy.path.abspath(P[i].fichier), P[i]) if i < len(P) else {"CANCELLED"}


class RLC_OT_plan(bpy.types.Operator):
    """Va au début de ce plan"""
    bl_idname = "rl_camera.plan"
    bl_label = "Aller à ce plan"
    bl_options = {"REGISTER", "UNDO"}
    numero: bpy.props.IntProperty(options={"HIDDEN"})

    def execute(self, context):
        S = context.scene
        if self.numero >= len(S.rl_replay_plans): return {"CANCELLED"}
        _BILAN.clear(); S.rl_replay_actif = self.numero; S.frame_set(S.rl_replay_plans[self.numero].debut); return {"FINISHED"}


class RLC_OT_enlever(bpy.types.Operator):
    """Enlève ce plan : sa caméra et ses mouvements. Les autres plans ne bougent pas"""
    bl_idname = "rl_camera.enlever"
    bl_label = "Enlever ce plan"
    bl_options = {"REGISTER", "UNDO"}
    numero: bpy.props.IntProperty(options={"HIDDEN"})

    def execute(self, context):
        if context.mode != "OBJECT": self.report({"WARNING"}, TRAD("Repasse d'abord en mode Objet")); return {"CANCELLED"}
        if self.numero >= len(context.scene.rl_replay_plans): return {"CANCELLED"}
        _BILAN.clear(); enlever(context.scene, self.numero); return {"FINISHED"}


class RLC_OT_voir(bpy.types.Operator):
    """Regarde la scène par cette caméra (elle devient la caméra active)"""
    bl_idname = "rl_camera.voir"
    bl_label = "Voir par cette caméra"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        o = context.object
        if o is None or "rl_replay" not in o: return {"CANCELLED"}
        context.scene.camera = o
        if context.area and context.area.type == "VIEW_3D" and context.region_data: context.region_data.view_perspective = "CAMERA"
        return {"FINISHED"}


def _choix_voitures(l, scene, cle):
    for x in (x for x in scene.rl_replay_choix if x.fichier == cle):
        b = l.box().column(align=True); g = b.row(align=True); g.label(text=_titre(x.numero, x.corps, x.nom), icon="COLLECTION_COLOR_0%d" % (5, 2, 4, 6)[(x.numero if x.equipe < 0 else x.equipe) % 4])
        for op, i in (("rl_camera.ici", "RESTRICT_SELECT_OFF"), ("rl_camera.ou", "ZOOM_SELECTED")): o = g.operator(op, text="", icon=i); o.numero = x.numero; o.cle = cle
        b.prop(x, "voiture", text="")


class RLC_PT_camera(bpy.types.Panel):
    bl_idname = "RLC_PT_camera"
    bl_label = "Replay"
    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "Voiture"

    def draw(self, context):
        l, m = TRAD.ui(self.layout), context.window_manager
        l.label(text="Fichier de ta cinématique"); l.prop(m, "rl_camera_fichier", text="")
        if _GENRE[0] == "match" and _MATCH[1]: l.label(text="Map : %s" % _MATCH[1]["nom_map"]); l.prop(m, "rl_replay_moment", text="")
        if _GENRE[0] in ("enregistrement", "match"):
            g = l.row(align=True)
            for k in ("camera", "balle", "voitures"): g.prop(m, "rl_replay_" + k, toggle=True)
            if _GENRE[0] == "match" and m.rl_replay_camera: g = l.row(align=True); g.label(text="Caméra de"); g.prop(m, "rl_replay_vue", text="")
            if m.rl_replay_voitures:
                _choix_voitures(l, context.scene, _cle(m))
        elif _GENRE[0] == "illisible": l.label(text="Ce replay de match n'est pas lisible", icon="ERROR")
        elif _GENRE[0] == "?": l.label(text="Ce fichier n'est pas une caméra de replay", icon="ERROR")
        g = l.row(); g.scale_y = 1.4; g.enabled = _GENRE[0] in ("chemin", "enregistrement", "match"); g.operator("rl_camera.creer", icon="ADD")
        S = context.scene; P = S.rl_replay_plans
        if g.enabled: l.label(text="Ira à partir de l'image %d" % suivante(S))
        if len(P):
            l.label(text="Plans de la scène"); c = l.column(align=True)
            for i, p in enumerate(P): g = c.row(align=True); g.operator("rl_camera.plan", text="%s · %d à %d" % (p.nom, p.debut, p.fin), depress=i == S.rl_replay_actif).numero = i; g.operator("rl_camera.enlever", text="", icon="X").numero = i
            p = P[min(S.rl_replay_actif, len(P) - 1)]
            if p.voitures and p.genre != "chemin": _choix_voitures(l, S, p.cle)
            if any(x.voiture is not None and x.voiture != x.posee for x in _du_plan(S, p)): l.label(text="Clique sur Refaire ce plan pour appliquer", icon="INFO")
            if not os.path.dirname(p.fichier): l.label(text="Retrouve le fichier de ce plan"); l.prop(p, "fichier", text="")
            l.operator("rl_camera.refaire", icon="FILE_REFRESH")
        for t in _BILAN: l.label(text=t)
        if any("sans voiture" in t for t in _BILAN): l.label(text="Envoie des voitures, puis Refaire ce plan", icon="INFO")
        o = context.object
        if o is not None and "rl_replay" in o: l.operator("rl_camera.voir", icon="VIEW_CAMERA")


# ------------------------------------------------------------------ coup d'envoi (2026-12-30) : balle au centre, voitures aux places de départ
# Places lues dans les maps du jeu (PlayerStart_TA), côté bleu : (x, y, angle, hauteur du sol) en unités du jeu ; l'équipe orange a les mêmes, tournées d'un demi-tour.
def _p(dx, dy, a, ex=256, ey=3840, by=4608, hd=0): return ((-dx, -dy, a, hd), (dx, -dy, 180 - a, hd)), ((-ex, -ey, 90, 0), (ex, -ey, 90, 0)), ((0, -by, 90, 0),)
PLACES = {"": _p(2048, 2560, 45), "NeoTokyo_P": _p(1440, 2464, 68, by=4772), "ShatterShot_P": _p(1867, 2379, 45, ey=3576, by=4088), "Labs_Corridor_P": _p(1152, 3584, 73, ey=4864, by=5632),
          "Labs_CirclePillars_P": _p(1024, 1920, 56, ey=3328, by=3968), "Labs_DoubleGoal_V2_P": _p(1952, 1952, 45, ey=3072)[:2] + ((),),
          "Labs_Octagon_Vent_P": (((-3000, -1000, 0, 0), (3000, -1000, 180, 0)), ((-1000, -4000, 90, 0), (940, -4000, 90, 0)), ((0, -4500, 90, 0),)),
          "Labs_Cosmic_V4_P": (((-2080, -3360, 45, 171), (2080, -3360, 135, 171)), ((0, -3968, 90, 319),), ((0, -4736, 90, 319),)),
          "Labs_Utopia_P": (((-1625, -2724, 129, 0), (2352, -1320, 184, 0)), ((-33, -3489, 124, 0), (548, -1764, 180, 0)), ((1612, -3386, 158, 0),))}
for _c in ("Wasteland_P", "Wasteland_Night_P"): PLACES[_c] = _p(1952, 2464, 45, hd=37)
for _c in ("HoopsStadium_P", "HoopsStreet_P"): PLACES[_c] = _p(1536, 3072, 90, ey=2816, by=3200)
for _c in ("ThrowbackHockey_P", "ARC_P", "Labs_Underpass_P", "Labs_Galleon_P", "Labs_Galleon_Mast_P", "Labs_Octagon_02_P", "Labs_Octagon_B2B_02_P", "Labs_PillarHeat_P", "Labs_PillarGlass_P", "Labs_PillarWings_P"): PLACES[_c] = _p(1952, 2464, 45)
for _c in ("Labs_Holyfield_P", "Labs_Holyfield_Space_P"): PLACES[_c] = ((-1569, -1677, 45, 0), (1569, -1677, 135, 0)), ((-1568, -3373, 90, 0), (1568, -3373, 90, 0)), ((0, -3325, 90, -128),)
DEPARTS = (("DIAG", "Diagonale", "Départ en diagonale"), ("DECALE", "Décalé", "Départ un peu à côté de l'axe du but"), ("BUT", "Au but", "Départ juste devant son but"))


def _places(scene, depart):
    """places d'une équipe, celle qui est choisie d'abord ; None : cette map n'a pas de coup d'envoi (Knockout)"""
    c = str(scene.get("rl_map") or "")
    if c.startswith("KO_"): return None
    d, e, b = PLACES.get(c, PLACES[""]); return {"DIAG": d + e + b, "DECALE": e + d + b, "BUT": b + d + e}[depart]


def _equipes(scene):
    """[(voiture, 0 bleu ou 1 orange)] ; sans choix, la première moitié est bleue"""
    L = [a for a in scene.objects if _est_voiture(None, a)]; return [(a, int(a.get("rl_equipe", int(i >= (len(L) + 1) // 2)))) for i, a in enumerate(L)]


def _deja_animee(o):
    return bool(o.animation_data and o.animation_data.action) and any(c.data_path in ("location", 'pose.bones["C_Racine"].location') and len(c.keyframe_points) for c in _courbes(o))


def _garer(a, place, equipe):
    """voiture posée à l'arrêt sur sa place, roues au sol"""
    import rl_porting_rig as rig
    x, y, cap, h = place
    if equipe: x, y, cap = -x, -y, cap + 180
    r = a.pose.bones["C_Racine"]; tete = a.data.bones["C_Racine"].head_local.copy(); mi = (a.matrix_world if a.parent or len(a.constraints) else a.matrix_basis).inverted()
    R = mi.to_quaternion() @ Euler((0, 0, -math.radians(cap))).to_quaternion(); loc = mi @ _pos(x, y, h) - R @ Vector((0, 0, float(r.get("Sol z0", 0.0)))) + R @ tete - tete
    for k in rig.CLES:
        if k in r.keys(): r[k] = 0.0
    r.rotation_mode = "XYZ"; r.location = loc; r.rotation_euler = R.to_euler("XYZ"); a.update_tag()


class RLE_OT_equipe(bpy.types.Operator):
    """Change l'équipe de cette voiture"""
    bl_idname = "rl_envoi.equipe"
    bl_label = "Changer d'équipe"
    bl_options = {"REGISTER", "UNDO"}
    nom: bpy.props.StringProperty(options={"HIDDEN"})

    def execute(self, context):
        for a, e in _equipes(context.scene): a["rl_equipe"] = 1 - e if a.name == self.nom else e
        return {"FINISHED"}


class RLE_OT_placer(bpy.types.Operator):
    """Pose la balle au centre et chaque voiture à sa place du coup d'envoi. Ce qui est déjà animé n'est pas touché"""
    bl_idname = "rl_envoi.placer"
    bl_label = "Placer la balle et les voitures"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        S = context.scene; P = _places(S, S.rl_envoi_depart); n, reste, animees = [0, 0], 0, 0
        if context.mode != "OBJECT": self.report({"WARNING"}, TRAD("Repasse d'abord en mode Objet")); return {"CANCELLED"}
        if P is None: self.report({"WARNING"}, TRAD("Pas de coup d'envoi sur cette map")); return {"CANCELLED"}
        o = getattr(S, "voiture_balle", None)
        if o is None or o.name not in S.objects: bpy.ops.voiture.ajouter_balle(); o = S.voiture_balle
        if _deja_animee(o): animees += 1
        else:
            pts = [Vector(c) for c in o.bound_box]; dims = sorted(max(q[i] for q in pts) - min(q[i] for q in pts) for i in range(3)); base = o.parent.matrix_world.to_scale().x if o.parent else 1.0
            o.scale = (RAYON_BALLE * ECH / max(dims[1] / 2, 1e-6) / base,) * 3; M = (o.parent.matrix_world @ o.matrix_parent_inverse).inverted() if o.parent else Matrix(); o.location = M @ Vector((0, 0, RAYON_BALLE * ECH))
        for a, e in _equipes(S):
            if _deja_animee(a): animees += 1; continue
            if n[e] >= len(P): reste += 1; continue
            _garer(a, P[n[e]], e); n[e] += 1
        if animees or reste: self.report({"WARNING"}, TRAD("Déjà animés, pas déplacés : %d" % animees if animees else "Plus de place dans l'équipe : %d" % reste))
        else: self.report({"INFO"}, TRAD("Coup d'envoi prêt"))
        return {"FINISHED"}


class RLE_PT_envoi(bpy.types.Panel):
    bl_idname = "RLE_PT_envoi"
    bl_label = "Coup d'envoi"
    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "Voiture"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        l, S = TRAD.ui(self.layout), context.scene; L = _equipes(S)
        if not L: l.label(text="Envoie des voitures depuis RL Porting", icon="INFO")
        else:
            c = l.box().column(align=True)
            for a, e in L:
                g = c.split(factor=.62, align=True); g.label(text=a.users_collection[0].name if a.users_collection and a.users_collection[0] != S.collection else a.name)
                g.operator("rl_envoi.equipe", text="Orange" if e else "Bleu", icon="COLLECTION_COLOR_02" if e else "COLLECTION_COLOR_05").nom = a.name
        n = sum(1 for a in S.objects if a.type == "ARMATURE" and "rig_os_du_jeu" in a.keys() and a.parent is None and "C_Racine" not in a.pose.bones)
        if n: l.label(text="Voitures sans rig, pas placées : %d" % n, icon="ERROR")
        l.row(align=True).prop(S, "rl_envoi_depart", expand=True)
        g = l.row(); g.scale_y = 1.4; g.operator("rl_envoi.placer", icon="PIVOT_BOUNDBOX")


CLASSES = (RLC_Choix, RLC_Plan, RLC_OT_ici, RLC_OT_ou, RLC_OT_creer, RLC_OT_refaire, RLC_OT_plan, RLC_OT_enlever, RLC_OT_voir, RLC_PT_camera, RLE_OT_equipe, RLE_OT_placer, RLE_PT_envoi)


def register(pont=None):
    for c in CLASSES: TRAD.poser(c)
    bpy.types.Scene.rl_replay_choix = bpy.props.CollectionProperty(type=RLC_Choix)
    bpy.types.Scene.rl_replay_plans = bpy.props.CollectionProperty(type=RLC_Plan)
    bpy.types.Scene.rl_replay_actif = bpy.props.IntProperty()
    bpy.types.Scene.rl_replay_compte = bpy.props.IntProperty()
    bpy.types.Scene.rl_envoi_depart = TRAD.props.EnumProperty(name="Départ", description="Place des premières voitures ; les suivantes prennent les autres places", items=DEPARTS)
    bpy.app.handlers.load_post.append(_au_chargement); bpy.app.timers.register(_au_chargement, first_interval=.5)
    bpy.types.WindowManager.rl_camera_fichier = TRAD.props.StringProperty(name="Fichier", description="Chemin de caméra BakkesMod (dossier campaths), enregistrement Cinematics Buddy (.txt) ou replay de match (.replay)", subtype="FILE_PATH", update=_choisi)
    bpy.types.WindowManager.rl_replay_moment = bpy.props.EnumProperty(name="Moment", items=_moments)
    bpy.types.WindowManager.rl_replay_vue = bpy.props.EnumProperty(name="Joueur", items=_vues)
    for k, n, d in (("camera", "Caméra", "Poser la caméra du replay"), ("balle", "Balle", "Animer la balle de la scène, ou une balle simple"), ("voitures", "Voitures", "Animer les voitures de la scène ; un repère remplace celles qui manquent")):
        setattr(bpy.types.WindowManager, "rl_replay_" + k, TRAD.props.BoolProperty(name=n, description=d, default=True))


def unregister():
    if _au_chargement in bpy.app.handlers.load_post: bpy.app.handlers.load_post.remove(_au_chargement)
    for k in ("rl_replay_choix", "rl_replay_plans", "rl_replay_actif", "rl_replay_compte", "rl_envoi_depart"):
        if hasattr(bpy.types.Scene, k): delattr(bpy.types.Scene, k)
    for k in ("rl_camera_fichier", "rl_replay_moment", "rl_replay_vue", "rl_replay_camera", "rl_replay_balle", "rl_replay_voitures"):
        if hasattr(bpy.types.WindowManager, k): delattr(bpy.types.WindowManager, k)
    for c in reversed(CLASSES):
        try: bpy.utils.unregister_class(c)
        except Exception: pass
