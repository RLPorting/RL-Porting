"""Matériaux du jeu dans Blender (2026-12-22) : les vrais calculs de Rocket League, traduits à l'avance, remontés en nœuds pour chaque voiture.
Appelé à la fin de construire_voiture.py : poser(...) remplace les matériaux de la carrosserie UN PAR UN ; ce qui échoue garde l'ancienne méthode.
Recettes : shaders_voitures.zip (calculs, noms de textures et réglages ; aucune texture ni fichier du jeu), refaites par « Mes outils\\Shaders RL ».
Montage (validé le 2026-12-22) : un groupe réglable = « Calculs du jeu » -> « Jeu vers Principled » -> « Peinture à paillettes » -> UN Principled BSDF.
Gardent l'ancienne méthode : la liste ANCIENNES (vide) et les voitures sans recette (sorties après la dernière mise à jour)."""
import bpy, os, re, json, math, struct, zipfile
ICI = os.path.dirname(os.path.abspath(__file__)); ZIP = os.path.join(ICI, "shaders_voitures.zip")
ANCIENNES = set()                                                 # vide depuis le 2026-12-23 : il a demandé les vrais shaders sur les 47 dernières aussi (Batmobiles, DB5, Cybertruck, validées une par une). Un code ajouté ici garde l'ancienne méthode
AJUSTE = {                                                         # ce que la recette seule ne donne pas (vérifié contre les miniatures le 2026-12-23)
    "pixie": {"peinture": None, "decal": ("skin_pixie_Rusteze_D", "export_decals/skin_pixie_rust_SF")},                                   # Lightning McQueen : rouge d'origine + livrée Rust-eze posée dans l'emplacement de décal
    "frog": {"Couleur décal": (0.5457, 0.2623, 0.0009, 1.0), "textures": {"2_Diffuse_Skin_Mask": ("Skin_Frog_Colorized_RGB", "export_decals/skin_frog_colorized_SF")}},      # Turtle Van : bas de caisse et aileron jaunes
    "darkcar": {"peinture": (0.3, 0.31, 0.33, 1.0)}, "berry": {"Couleur décal": (0.3, 0.31, 0.33, 1.0)}, "future": {"peinture": (0.36, 0.36, 0.35, 1.0)},              # Batmobile 2016, Tumbler, Cybertruck : gris de leur miniature
    "scar_a": {"garde": {"mic_endit_windshield"}},                 # vitre peinte de la NASCAR : l'ancienne matière est la bonne
}
CLAIRES = {"enspier_tier3"}                                       # validée avec la finition claire du jeu


def recettes(code):
    """{matériau du jeu en minuscules: recette} de cette voiture ; {} = ancienne méthode"""
    c = code.lower()
    if os.environ.get("RL_SHADERS_JEU", "1") == "0" or not os.path.isfile(ZIP): return {}
    if c in ANCIENNES and os.environ.get("RL_SHADERS_JEU") != "tout": return {}
    with zipfile.ZipFile(ZIP) as z:
        if c + ".json" not in z.namelist(): return {}
        return json.loads(z.read(c + ".json").decode("utf-8"))


# ------------------------------------------------------------------ calculs du shader : graphe de nombres (nœuds uniques, constantes repliées)
class Dag:
    def __init__(s, n=()): s.n = list(n); s.ix = {t: i for i, t in enumerate(s.n)}
    def mk(s, *t):
        k = s.ix.get(t)
        if k is None: k = s.ix[t] = len(s.n); s.n.append(t)
        return k
    def c(s, v): return s.mk("c", float(v) if v == v and abs(v) != math.inf else 0.0)
    def k(s, i): t = s.n[i]; return t[1] if t[0] == "c" else None
    def op(s, o, *a):
        n = s.n; K = [s.k(x) for x in a]; F = all(x is not None for x in K)
        if F and o in CALC:
            try: return s.c(CALC[o](*K))
            except (ValueError, ZeroDivisionError, OverflowError): return s.c(0)
        if o == "mad": return s.op("add", s.op("mul", a[0], a[1]), a[2])
        if o == "mul":
            for i in (0, 1):
                if K[i] == 0: return s.c(0)
                if K[i] == 1: return a[1 - i]
            for i in (0, 1):                                               # constante a droite, constantes regroupees, normalisation reconnue
                t = n[a[1 - i]]
                if K[i] is not None and t[0] == "mul" and s.k(t[2]) is not None: return s.op("mul", t[1], s.c(K[i] * s.k(t[2])))
                r = n[a[i]]
                if r[0] == "rsq" and n[r[1]][0] == "dot":
                    d = n[r[1]]
                    if d[1:4] == d[4:7] and a[1 - i] in d[1:4]: return s.mk("norm", *d[1:4], d[1:4].index(a[1 - i]))
            if K[0] is not None: a = (a[1], a[0])
        elif o == "add":
            for i in (0, 1):
                if K[i] == 0: return a[1 - i]
            for i in (0, 1):
                t = n[a[1 - i]]
                if K[i] is not None and t[0] == "add" and s.k(t[2]) is not None: return s.op("add", t[1], s.c(K[i] + s.k(t[2])))
            if n[a[0]] == ("neg", a[1]) or n[a[1]] == ("neg", a[0]): return s.c(0)
            if K[0] is not None: a = (a[1], a[0])
        elif o == "neg":
            if n[a[0]][0] == "neg": return n[a[0]][1]
            if n[a[0]][0] == "mul" and s.k(n[a[0]][2]) is not None: return s.op("mul", n[a[0]][1], s.c(-s.k(n[a[0]][2])))
        elif o == "abs":
            if n[a[0]][0] in ("abs", "sat", "sqrt", "exp2", "pow"): return a[0]
            if n[a[0]][0] == "neg": return s.op("abs", n[a[0]][1])
        elif o == "sat":
            if n[a[0]][0] == "sat": return a[0]
        elif o == "div" and K[1]: return s.op("mul", a[0], s.c(1 / K[1]))
        elif o == "dot":
            if all(x == 0 for x in K[:3]) or all(x == 0 for x in K[3:]): return s.c(0)
            for u, v in ((K[:3], a[3:]), (K[3:], a[:3])):                  # produit avec un axe : une seule composante
                if None not in u and sum(1 for x in u if x) == 1: i = next(i for i, x in enumerate(u) if x); return s.op("mul", v[i], s.c(u[i]))
        elif o == "exp2":
            t = n[a[0]]
            if t[0] == "mul":
                for i in (1, 2):
                    if n[t[i]][0] == "log2": return s.op("pow", n[t[i]][1], t[3 - i])
            if t[0] == "log2": return t[1]
        elif o == "sel":
            if K[0] is not None: return a[1] if K[0] else a[2]
            if a[1] == a[2]: return a[1]
            t = n[a[0]]
            if t[0] == "lt" and s.k(t[2]) is not None and 0 < s.k(t[2]) <= 1e-4 and n[t[1]][0] in ("abs", "sat", "max", "dot", "norm", "pow", "mul"): return a[2]      # garde-fou « x presque nul » du compilateur (pow)
        elif o in ("min", "max") and a[0] == a[1]: return a[0]
        elif o == "pow" and K[1] == 1: return a[0]
        if o in ("min", "max") and K[0] is not None: a = (a[1], a[0])
        if o == "max" and K[1] == 0 and n[a[0]][0] in ("sat", "abs", "sqrt", "pow"): return a[0]
        if o == "min" and K[1] == 1 and n[a[0]][0] == "max" and s.k(n[a[0]][2]) == 0: return s.mk("sat", n[a[0]][1])
        if o == "min" and K[1] == 1 and n[a[0]][0] == "sat": return a[0]
        return s.mk(o, *a)
_f = lambda x: x - math.floor(x)
CALC = {"add": lambda a, b: a + b, "mul": lambda a, b: a * b, "mad": lambda a, b, c: a * b + c, "neg": lambda a: -a, "abs": abs, "sat": lambda a: min(max(a, 0), 1), "div": lambda a, b: a / b, "min": min, "max": max, "sqrt": lambda a: math.sqrt(max(a, 0)), "rsq": lambda a: 1 / math.sqrt(a), "exp2": lambda a: 2 ** a, "log2": lambda a: math.log2(a), "pow": lambda a, b: abs(a) ** b, "frac": _f, "floor": math.floor, "ceil": math.ceil, "round": round, "trunc": math.trunc, "sin": math.sin, "cos": math.cos,
        "lt": lambda a, b: float(a < b), "ge": lambda a, b: float(a >= b), "eq": lambda a, b: float(a == b), "ne": lambda a, b: float(a != b), "sel": lambda c, a, b: a if c else b, "dot": lambda a, b, c, d, e, f: a * d + b * e + c * f, "and": lambda a, b: float(bool(a) and bool(b)), "or": lambda a, b: float(bool(a) or bool(b)), "not": lambda a: float(not a)}
def compte(D, racines):
    vu, p = set(), list(racines)
    while p:
        i = p.pop()
        if i in vu: continue
        vu.add(i); t = D.n[i]
        if t[0] == "c" or t[0] == "in": continue
        p += [x for x in (t[2:4] if t[0] == "tex" else t[1:4] if t[0] == "norm" else t[1:])]
    return vu


# ------------------------------------------------------------------ graphe -> nœuds Blender
SOP = {"add": "ADD", "mul": "MULTIPLY", "div": "DIVIDE", "min": "MINIMUM", "max": "MAXIMUM", "sqrt": "SQRT", "rsq": "INVERSE_SQRT", "pow": "POWER", "frac": "FRACT", "floor": "FLOOR", "ceil": "CEIL", "round": "ROUND", "trunc": "TRUNC", "sin": "SINE", "cos": "COSINE", "abs": "ABSOLUTE", "lt": "LESS_THAN"}
VOP = {"add": "ADD", "mul": "MULTIPLY", "div": "DIVIDE", "min": "MINIMUM", "max": "MAXIMUM", "pow": "POWER", "frac": "FRACTION", "floor": "FLOOR", "ceil": "CEIL", "abs": "ABSOLUTE", "sin": "SINE", "cos": "COSINE"}
S = bpy.types.NodeSocket
class Emet:
    def __init__(s, nt, D, images, couleurs="Couleurs jeu", uv="UVMap", uv2="UV2", reglages=None):
        s.nt, s.D, s.img = nt, D, images; s.ms, s.mv, s.mt = {}, {}, {}; s.cn, s.uvn, s.uv2n = couleurs, uv, uv2; s.manque = set(); s.reglages = reglages or {}; s.gi = None
    def new(s, t, **k):
        n = s.nt.nodes.new(t)
        for a, v in k.items(): setattr(n, a, v)
        return n
    def lie(s, e, v):
        if isinstance(v, S): s.nt.links.new(v, e)
        elif hasattr(e.default_value, "__len__"): e.default_value = (tuple(v) if isinstance(v, (tuple, list)) else (v,) * 3) + ((1.0,) if len(e.default_value) == 4 else ())
        else: e.default_value = v
    def M(s, op, *a, sat=False):
        n = s.new("ShaderNodeMath", operation=op, use_clamp=sat); [s.lie(n.inputs[i], v) for i, v in enumerate(a)]; return n.outputs[0]
    def V(s, op, *a, k=None):
        n = s.new("ShaderNodeVectorMath", operation=op); [s.lie(n.inputs[i], v) for i, v in enumerate(a)]
        if k is not None: s.lie(n.inputs["Scale"], k)
        return n.outputs["Value"] if op in ("DOT_PRODUCT", "LENGTH", "DISTANCE") else n.outputs[0]
    def sep(s, v):
        n = s.new("ShaderNodeSeparateXYZ"); s.lie(n.inputs[0], v); return tuple(n.outputs)
    def comb(s, a, b, c):
        n = s.new("ShaderNodeCombineXYZ"); [s.lie(n.inputs[i], v) for i, v in enumerate((a, b, c))]; return n.outputs[0]
    def mix(s, t, a, b, vec):
        n = s.new("ShaderNodeMix", data_type="VECTOR" if vec else "FLOAT", clamp_factor=False)
        if vec and isinstance(t, tuple): n.factor_mode = "NON_UNIFORM"; t = s.comb(*t)
        e = [i for i in n.inputs if i.enabled]; s.lie(e[0], t); s.lie(e[1], a); s.lie(e[2], b); return next(o for o in n.outputs if o.enabled)
    # ---- entrees
    def uvs(s, deux=False):
        k = "uv2" if deux else "uv"
        if k not in s.mt: n = s.new("ShaderNodeUVMap", uv_map=s.uv2n if deux else s.uvn); x = s.sep(n.outputs[0]); s.mt[k] = (n.outputs[0], x[0], s.M("SUBTRACT", 1.0, x[1]))
        return s.mt[k]
    def cam(s):
        """direction de la camera dans l'espace de la tangente du jeu (V vers le bas)"""
        if "cam" not in s.mt:
            g = s.new("ShaderNodeNewGeometry"); r = []
            for c in ((1.0, 0.5, 0.5, 1), (0.5, 0.0, 0.5, 1), None):
                if c: n = s.new("ShaderNodeNormalMap", uv_map=s.uvn); n.inputs["Color"].default_value = c; a = n.outputs[0]
                else: a = g.outputs["Normal"]
                r.append(s.V("DOT_PRODUCT", g.outputs["Incoming"], a))
            s.mt["cam"] = (s.comb(*r), *r)
        return s.mt["cam"]
    def reflet(s):
        """position dans l'image de reflets du jeu : direction reflechie (monde), x et y ramenes a 0-1"""
        if "refl" not in s.mt: g = s.new("ShaderNodeNewGeometry"); r = s.V("REFLECT", s.V("SCALE", g.outputs["Incoming"], k=-1.0), g.outputs["Normal"]); x = s.sep(s.V("MULTIPLY_ADD", r, (0.5, 0.5, 0.5), (0.5, 0.5, 0.5))); s.mt["refl"] = x
        return s.mt["refl"]
    def reglage(s, n):
        """entree du groupe (couleur ou nombre) -> (prise, (x, y, z))"""
        if ("r", n) not in s.mt:
            o = s.gi.outputs[n]
            if o.type == "RGBA": q = s.new("ShaderNodeSeparateColor"); s.nt.links.new(o, q.inputs[0]); s.mt[("r", n)] = (o, tuple(q.outputs))
            else: s.mt[("r", n)] = (o, (o, o, o))
        return s.mt[("r", n)]
    def coul(s):
        if "coul" not in s.mt:
            n = s.new("ShaderNodeAttribute", attribute_name=s.cn or ""); q = s.new("ShaderNodeSeparateColor"); s.nt.links.new(n.outputs["Color"], q.inputs[0])
            s.mt["coul"] = {"x": q.outputs[2], "y": q.outputs[1], "z": q.outputs[0], "w": n.outputs["Alpha"]} if s.cn else {c: 1.0 for c in "xyzw"}
        return s.mt["coul"]
    def tex(s, slot, u, v):
        k = ("t", slot, u, v)
        if k not in s.mt:
            n = s.new("ShaderNodeTexImage"); im = s.img.get(slot)
            if im is None: s.manque.add(slot)
            else:
                n.image = im[0]; n.extension = im[1]
                if im[0].name.startswith(("LightFalloff", "Types de peinture")): n.interpolation = "Closest"      # tables : EEVEE melangerait les lignes entre elles (mipmaps)
            du, dv = s.D.n[u], s.D.n[v]
            if du == ("in", "TEXCOORD0", "x") and dv == ("in", "TEXCOORD0", "y"): s.nt.links.new(s.uvs()[0], n.inputs[0])
            elif du == ("in", "TEXCOORD0", "z") and dv == ("in", "TEXCOORD0", "w"): s.nt.links.new(s.uvs(True)[0], n.inputs[0])
            else: s.nt.links.new(s.comb(s.sca(u), s.sca(s.D.op("add", s.D.op("neg", v), s.D.c(1))), 0.0), n.inputs[0])
            s.mt[k] = [n.outputs[0], None, n.outputs[1]]
        return s.mt[k]
    def canal(s, slot, u, v, c):
        t = s.tex(slot, u, v)
        if c == 3: return t[2]
        if t[1] is None: q = s.new("ShaderNodeSeparateColor"); s.nt.links.new(t[0], q.inputs[0]); t[1] = tuple(q.outputs)
        return t[1][c]
    def entree(s, n, c):
        if n == "TEXCOORD0": return s.uvs()[1 + "xy".index(c)] if c in "xy" else s.uvs(True)[1 + "zw".index(c)]
        if n in ("COL", "COLOR0"): return s.coul()[c]
        if n == "CAM": return s.cam()[1 + "xyz".index(c)] if c in "xyz" else 1.0
        if n == "REFLET": return s.reflet()["xy".index(c)]
        if n == "VUE":                                           # 1 = vu par la caméra (en direct, dans un miroir ou à travers une vitre) ; 0 = lumière envoyée sur le décor
            if "VUE" not in s.mt: o = s.new("ShaderNodeLightPath").outputs; s.mt["VUE"] = s.M("MAXIMUM", s.M("MAXIMUM", o["Is Camera Ray"], o["Is Singular Ray"]), o["Is Transmission Ray"])
            return s.mt["VUE"]
        if n in s.reglages: return s.reglage(n)[1]["xyz".index(c)] if c in "xyz" else 1.0
        s.manque.add(n + "." + c); return {"z": 1.0}.get(c, 0.0)
    # ---- calculs
    def lerp(s, i):
        """a + t (b - a) -> (a, b, t)"""
        n = s.D.n; T = n[i]
        if T[0] != "add": return None
        for m, a in ((T[1], T[2]), (T[2], T[1])):
            if n[m][0] != "mul": continue
            for t, d in ((n[m][1], n[m][2]), (n[m][2], n[m][1])):
                if n[d][0] != "add": continue
                for x, b in ((n[d][1], n[d][2]), (n[d][2], n[d][1])):
                    if n[x] == ("neg", a) or (n[a][0] == "c" and n[x][0] == "c" and n[x][1] == -n[a][1]): return a, b, t
        return None
    def sca(s, i):
        if i in s.ms: return s.ms[i]
        r = s.ms[i] = s._sca(i); return r
    def _sca(s, i):
        n = s.D.n; t = n[i]; o = t[0]
        if o == "c": return t[1]
        if o == "in": return s.entree(t[1], t[2])
        if o == "tex": return s.canal(*t[1:])
        if o == "norm": return s.normes(t[1:4])[t[4]]
        if o == "dot": return s.V("DOT_PRODUCT", s.vec(t[1:4]), s.vec(t[4:7]))
        l = s.lerp(i)
        if l: return s.mix(s.sca(l[2]), s.sca(l[0]), s.sca(l[1]), False)
        if o == "add":
            for a, b in ((t[1], t[2]), (t[2], t[1])):
                if n[b][0] == "neg": return s.M("SUBTRACT", s.sca(a), s.sca(n[b][1]))
            for a, b in ((t[1], t[2]), (t[2], t[1])):
                if n[a][0] == "mul" and a not in s.ms: return s.M("MULTIPLY_ADD", s.sca(n[a][1]), s.sca(n[a][2]), s.sca(b))
        if o == "neg": return s.M("MULTIPLY", s.sca(t[1]), -1.0)
        if o == "sat": return s.M("ADD", s.sca(t[1]), 0.0, sat=True)
        if o == "exp2": return s.M("POWER", 2.0, s.sca(t[1]))
        if o == "log2": return s.M("LOGARITHM", s.sca(t[1]), 2.0)
        if o == "ge": return s.M("SUBTRACT", 1.0, s.M("LESS_THAN", s.sca(t[1]), s.sca(t[2])))
        if o == "eq": return s.M("COMPARE", s.sca(t[1]), s.sca(t[2]), 1e-5)
        if o == "ne": return s.M("SUBTRACT", 1.0, s.M("COMPARE", s.sca(t[1]), s.sca(t[2]), 1e-5))
        if o == "not": return s.M("SUBTRACT", 1.0, s.sca(t[1]))
        if o == "and": return s.M("MULTIPLY", s.sca(t[1]), s.sca(t[2]))
        if o == "or": return s.M("MAXIMUM", s.sca(t[1]), s.sca(t[2]))
        if o == "sel": return s.mix(s.sca(t[1]), s.sca(t[3]), s.sca(t[2]), False)
        return s.M(SOP[o], *[s.sca(x) for x in t[1:]])
    def normes(s, v):
        k = ("n",) + tuple(v)
        if k not in s.mt:
            if all(s.D.n[x] == ("in", "CAM", c) for x, c in zip(v, "xyz")): s.mt[k] = s.cam()[1:] + (s.cam()[0],)
            else: r = s.V("NORMALIZE", s.vec(v)); s.mt[k] = s.sep(r) + (r,)
        return s.mt[k]
    def vec(s, v):
        v = tuple(v)
        if v in s.mv: return s.mv[v]
        r = s.mv[v] = s._vec(v); return r
    def _vec(s, v):
        n = s.D.n; T = [n[i] for i in v]; O = [t[0] for t in T]
        if all(o == "c" for o in O): return tuple(t[1] for t in T)
        if v[0] == v[1] == v[2]: return s.sca(v[0])                       # une valeur pour les trois : Blender la repand
        if all(o == "tex" for o in O) and len({t[1:4] for t in T}) == 1 and [t[4] for t in T] == [0, 1, 2]: return s.tex(*T[0][1:4])[0]
        if all(o == "norm" for o in O) and len({t[1:4] for t in T}) == 1 and [t[4] for t in T] == [0, 1, 2]: return s.normes(T[0][1:4])[3]
        if all(o == "in" for o in O) and [t[1:] for t in T] == [("CAM", c) for c in "xyz"]: return s.cam()[0]
        if all(o == "in" for o in O) and T[0][1] in s.reglages and [t[1:] for t in T] == [(T[0][1], c) for c in "xyz"]: return s.reglage(T[0][1])[0]
        L = [s.lerp(i) for i in v]
        if all(L):
            t = tuple(l[2] for l in L); return s.mix(s.sca(t[0]) if len(set(t)) == 1 else tuple(s.sca(x) for x in t), s.vec([l[0] for l in L]), s.vec([l[1] for l in L]), True)
        A = s.aligne(v)
        if A:
            o, G = A
            if o == "mul":
                for a, b in ((0, 1), (1, 0)):
                    if len(set(G[b])) == 1: return s.V("SCALE", s.vec(G[a]), k=s.sca(G[b][0]))
            if o == "add":
                for a, b in ((0, 1), (1, 0)):
                    if all(n[x][0] == "neg" for x in G[b]): return s.V("SUBTRACT", s.vec(G[a]), s.vec([n[x][1] for x in G[b]]))
            if o == "neg": return s.V("SCALE", s.vec(G[0]), k=-1.0)
            if o == "sat": return s.V("MINIMUM", s.V("MAXIMUM", s.vec(G[0]), (0.0,) * 3), (1.0,) * 3)
            if o == "sel" and len(set(G[0])) == 1: return s.mix(s.sca(G[0][0]), s.vec(G[2]), s.vec(G[1]), True)
            if o in VOP: return s.V(VOP[o], *[s.vec(g) for g in G])
        return s.comb(*[s.sca(i) for i in v])
    def aligne(s, v):
        """meme operation sur les trois composantes ? -> (operation, [operandes par rang]) ; remet dans l'ordre les additions/produits et complete x -> x*1 ou x+0"""
        n = s.D.n; D = s.D; T = [n[i] for i in v]; O = [t[0] for t in T]; o = max(set(O), key=O.count)
        if o in ("c", "tex", "in", "norm", "dot"): return None
        if len(set(O)) > 1:
            if o not in ("mul", "add") or O.count(o) < 2 or not all(D.k(t[2]) is not None for t in T if t[0] == o): return None
            T = [t if t[0] == o else (o, i, D.c(1 if o == "mul" else 0)) if t[0] != "c" or o == "add" else ("mul", next(x for x in T if x[0] == o)[1], D.c(0)) if t[1] == 0 else None for t, i in zip(T, v)]
            if None in T: return None
        G = [list(t[1:]) for t in T]
        if o in ("mul", "add", "min", "max"):
            sg = lambda i: (n[i][0], n[i][1:4] if n[i][0] in ("tex", "norm") else ())
            for k in (1, 2):
                a, b, r = G[k][0], G[k][1], G[0]
                if (r[0] == b or r[1] == a) and not (r[0] == a or r[1] == b): G[k].reverse()
                elif sg(r[0]) != sg(a) and sg(r[0]) == sg(b) and r[1] != b: G[k].reverse()
        return o, [tuple(g[j] for g in G) for j in range(len(G[0]))]
# ------------------------------------------------------------------ groupe reglable : reglages -> calculs du jeu -> un seul Principled BSDF
CO, FL, EN = "NodeSocketColor", "NodeSocketFloat", "NodeSocketInt"
LUM = ["Force lumières", "Couleur phares", "Couleur feux arrière", "Couleur boost", "Force phares", "Force feux arrière", "Force boost", "Couleur lumière 1", "Couleur lumière 2", "Couleur lumière 3", "Force lumières déco"]
TETE = ["Couleur peinture", "Couleur décal", "Décal (0/1)", "Couleur décal (0/1)", "Couleur garniture", "Couleur équipe", "Teinte", "Opacité"]
CACHES = {"Métal (+/-)", "Vernis (+/-)", "Couleur pièces peintes", "Couleur 3e matière", "Type de peinture", "Type hors peinture", "Type 3e matière", "Type de plastique", "Taille motif 3e matière", "Peinture à paillettes"}      # restent dans « Calculs du jeu », à leur valeur du jeu
MAT = [("Métal (+/-)", 0.0, -1.0, 1.0, "0 = comme dans le jeu. + : plus métallique, - : moins métallique"), ("Rugosité (×)", 1.0, 0.0, 4.0, "1 = comme dans le jeu. Plus petit : plus brillant et plus net. Plus grand : plus mat"), ("Reflets (×)", 1.0, 0.0, 4.0, "1 = comme dans le jeu. Force des reflets"), ("Vernis (+/-)", 0.0, -1.0, 1.0, "0 = comme dans le jeu. + : ajoute une couche de vernis par-dessus"), ("Force relief", 1.0, 0.0, 5.0, "1 = comme dans le jeu. Force de la normale")]
AIDE = {"Couleur carbone": "Couleur de la fibre de carbone. La couleur de départ est celle du jeu", "Force phares": "1 = comme dans le jeu, 0 = éteint", "Force feux arrière": "1 = comme dans le jeu, 0 = éteint", "Force boost": "0 = éteint, 1 = allumé, 2 = deux fois plus fort", "Couleur boost": "Couleur du boost, telle que la caméra la voit", "Force lumières": "Toutes les lumières de ce matériau", "Décal (0/1)": "0 = sans décal, 1 = avec le décal", "Couleur décal (0/1)": "0 = couleur du jeu, 1 = la couleur choisie dessous", "Type de peinture": "Numéro de finition du jeu, 0 à 31 (mat, brillant, métallisé, perlé...)", "Type hors peinture": "Numéro de finition du jeu pour les pièces non peintes, 0 à 31", "Type 3e matière": "Numéro de finition du jeu, 0 à 31", "Type de plastique": "Numéro de finition du jeu, 0 à 31"}
def prise(nt, n, ty, v=None, sortie=False, mini=None, maxi=None, panneau=None):
    k = nt.interface.new_socket(n, in_out="OUTPUT" if sortie else "INPUT", socket_type=ty, parent=panneau)
    if v is not None: k.default_value = v
    if mini is not None: k.min_value, k.max_value = mini, maxi
    k.description = AIDE.get(n, ""); return k
def ranger(nt, dx=230, dy=36):
    """colonnes selon la distance a la sortie, petits noeuds replies"""
    P = {}; fin = [n for n in nt.nodes if n.type == "GROUP_OUTPUT"]; file = [(n, 0) for n in fin]
    while file:
        n, p = file.pop()
        if P.get(n, -1) >= p: continue
        P[n] = p; file += [(l.from_node, p + 1) for i in n.inputs for l in i.links]
    C = {}
    for n in nt.nodes: C.setdefault(P.get(n, 0) if n.type != "GROUP_INPUT" else max(P.values()) + 1, []).append(n)
    for p, L in C.items():
        h = [270 if n.type == "TEX_IMAGE" else 700 if n.type in ("BSDF_PRINCIPLED", "GROUP_INPUT") else 330 if n.type in ("GROUP", "GROUP_OUTPUT") else dy + 6 if n.hide else 170 for n in L]; y = sum(h) / 2
        for n, a in zip(L, h): n.location = (-p * dx, y); y -= a
def convertir():
    """groupe commun « RL | Jeu vers Principled » : couleur mate + eclat + reflet du jeu -> valeurs du Principled (un socle dielectrique, le surplus en metal, le reflet net en vernis)"""
    g = bpy.data.node_groups.get("RL | Jeu vers Principled")
    if g: return g
    g = bpy.data.node_groups.new("RL | Jeu vers Principled", "ShaderNodeTree"); [prise(g, n, t) for n, t in (("Couleur", CO), ("Éclat", CO), ("Rugosité éclat", FL), ("Reflet", CO), ("Rugosité reflet", FL))]; [prise(g, n, FL, v, mini=a, maxi=b) for n, v, a, b, _ in MAT[:4]]; [prise(g, n, t, sortie=True) for n, t in (("Couleur", CO), ("Métal", FL), ("Rugosité", FL), ("Spéculaire", FL), ("Teinte spéculaire", CO), ("Vernis", FL), ("Rugosité vernis", FL))]
    E = Emet(g, None, {}); i = E.new("NodeGroupInput").outputs; o = E.new("NodeGroupOutput").inputs; M, V = E.M, E.V; haut = lambda c: M("MAXIMUM", M("MAXIMUM", *E.sep(c)[:2]), E.sep(c)[2])
    d, H = i["Couleur"], V("SCALE", i["Éclat"], k=i["Reflets (×)"]); R = V("SCALE", i["Reflet"], k=i["Reflets (×)"]); h, e0 = haut(H), haut(R)
    net = M("SUBTRACT", 1.0, M("DIVIDE", M("SUBTRACT", i["Rugosité reflet"], 0.15), 0.25, sat=True), sat=True)                  # reflet net -> vernis
    cw = M("MULTIPLY", M("DIVIDE", e0, VERNIS, sat=True), net); pris = M("DIVIDE", M("MULTIPLY", cw, VERNIS), M("MAXIMUM", e0, 1e-4), sat=True); R2 = V("SCALE", R, k=M("SUBTRACT", 1.0, pris)); e = haut(R2)
    S_ = V("ADD", H, R2); s = haut(S_); f = M("MINIMUM", s, SOCLE); reste = V("SCALE", S_, k=M("SUBTRACT", 1.0, M("DIVIDE", f, M("MAXIMUM", s, 1e-4)))); q = haut(reste)
    m = M("DIVIDE", q, M("ADD", M("ADD", q, haut(d)), 1e-4)); m = M("ADD", m, i["Métal (+/-)"], sat=True)
    E.lie(o["Couleur"], V("MINIMUM", V("ADD", d, reste), (1.0,) * 3)); E.lie(o["Métal"], m)
    E.lie(o["Rugosité"], M("MULTIPLY", M("DIVIDE", M("ADD", M("ADD", M("MULTIPLY", h, i["Rugosité éclat"]), M("MULTIPLY", e, i["Rugosité reflet"])), 5e-5), M("ADD", M("ADD", h, e), 1e-4)), i["Rugosité (×)"], sat=True))
    E.lie(o["Spéculaire"], M("DIVIDE", f, 2 * SOCLE_F0)); E.lie(o["Teinte spéculaire"], V("SCALE", S_, k=M("DIVIDE", 1.0, M("MAXIMUM", s, 1e-4))))
    E.lie(o["Vernis"], M("ADD", cw, i["Vernis (+/-)"], sat=True)); E.lie(o["Rugosité vernis"], M("MULTIPLY", i["Rugosité reflet"], i["Rugosité (×)"], sat=True))
    for n in g.nodes: n.hide = n.type in ("MATH", "VECT_MATH", "SEPXYZ", "COMBXYZ")
    ranger(g); return g
ZMIN, ZMAX = 0.1, 0.35
PAIL = [("Peinture à paillettes", 1.0, 0.0, 1.0, "1 = ta peinture (métal, paillettes, vernis) ; 0 = la finition brute du jeu"), ("Métal peinture", 0.9, 0.0, 1.0, "métal de la peinture"), ("Rugosité peinture", 0.22, 0.0, 1.0, "rugosité de la peinture"), ("Vernis peinture", 0.7, 0.0, 1.0, "vernis par-dessus la peinture"), ("Force paillettes", 1.0, 0.0, 10.0, "0 = peinture lisse, 1 = réglage d'origine, plus = paillettes plus marquées"), ("Taille des paillettes", 5000.0, 10.0, 50000.0, "plus le nombre est grand, plus elles sont fines")]
PASSE = [("Couleur", CO), ("Métal", FL), ("Rugosité", FL), ("Spéculaire", FL), ("Teinte spéculaire", CO), ("Vernis", FL), ("Rugosité vernis", FL)]
def paillettes():
    """groupe commun « RL | Peinture à paillettes » : sa peinture (Voronoi sur la rugosité et la normale, métal, vernis), posée là où le jeu met la couleur de peinture ; le reste traverse sans changer"""
    g = bpy.data.node_groups.get("RL | Peinture à paillettes")
    if g: return g
    g = bpy.data.node_groups.new("RL | Peinture à paillettes", "ShaderNodeTree"); [prise(g, n, t) for n, t in PASSE + [("Normale", "NodeSocketVector"), ("Zone peinture", FL)]]; [prise(g, n, FL, v, mini=a, maxi=b) for n, v, a, b, _ in PAIL]; [prise(g, n, FL, v) for n, v in (("Dose rugosité", 0.5), ("Dose normale", 0.15))]; [prise(g, n, t, sortie=True) for n, t in PASSE + [("Normale", "NodeSocketVector")]]
    E = Emet(g, None, {}); i = E.new("NodeGroupInput").outputs; o = E.new("NodeGroupOutput").inputs; M, V = E.M, E.V
    z = M("MULTIPLY", i["Zone peinture"], i["Peinture à paillettes"], sat=True); c = E.new("ShaderNodeTexCoord"); v = E.new("ShaderNodeTexVoronoi"); v.label = "Paillettes"; v.inputs["Detail"].default_value = 0.0; E.lie(v.inputs["Vector"], c.outputs["Object"]); E.lie(v.inputs["Scale"], i["Taille des paillettes"])
    gris = V("DOT_PRODUCT", v.outputs["Color"], (0.2126, 0.7152, 0.0722)); ru = M("ADD", M("MULTIPLY", gris, -0.46), 0.57)                                  # 0..1 -> 0.57..0.11, comme son montage
    p = E.mix(M("MULTIPLY", i["Dose rugosité"], i["Force paillettes"], sat=True), i["Rugosité peinture"], ru, False)
    E.lie(o["Couleur"], i["Couleur"]); E.lie(o["Métal"], E.mix(z, i["Métal"], i["Métal peinture"], False)); E.lie(o["Rugosité"], E.mix(z, i["Rugosité"], p, False)); E.lie(o["Spéculaire"], E.mix(z, i["Spéculaire"], 0.04 / (2 * SOCLE_F0) , False)); E.lie(o["Teinte spéculaire"], E.mix(z, i["Teinte spéculaire"], (1.0,) * 3, True)); E.lie(o["Vernis"], E.mix(z, i["Vernis"], i["Vernis peinture"], False)); E.lie(o["Rugosité vernis"], E.mix(z, i["Rugosité vernis"], 0.05, False))
    n = E.new("ShaderNodeNormalMap"); n.label = "Normale paillettes"; E.lie(n.inputs["Color"], v.outputs["Color"]); E.lie(n.inputs["Strength"], M("MULTIPLY", M("MULTIPLY", i["Dose normale"], i["Force paillettes"]), z)); geo = E.new("ShaderNodeNewGeometry")
    E.lie(o["Normale"], V("NORMALIZE", V("ADD", i["Normale"], V("SUBTRACT", n.outputs[0], geo.outputs["Normal"]))))
    for k in g.nodes: k.hide = k.type in ("MATH", "VECT_MATH", "SEPXYZ", "COMBXYZ")
    ranger(g); return g
IOR = 1.8; SOCLE_F0 = ((IOR - 1) / (IOR + 1)) ** 2; SOCLE = 2 * SOCLE_F0; VERNIS = 0.04
def groupe(nom, tr, images, params, uv2=True, couleurs=True, K=0.35, alpha=None, defauts=None, peinture=None, inutiles=(), emplacement=False, clarte=1.0, carbone=None):
    """groupe reglable. params = {entree: nom du reglage de texture} ; defauts = {reglage: valeur}. Renvoie (groupe, valeurs de depart, Emet)"""
    D = tr["D"]; S_ = tr["sorties"]; plats = [i for k, x in S_.items() for i in (x if isinstance(x, list) else [x]) if i is not None and k not in ("masque", "opacite")] + ([alpha] if alpha is not None else []); VU = compte(D, plats)
    util = {D.n[i][1] for i in VU if D.n[i][0] == "in" and D.n[i][1] in defauts}; dec = next((k for k, p in params.items() if (p or "").lower() == "skin" and any(D.n[i][0] == "tex" and D.n[i][1] == k for i in VU)), None)
    VAL = {n: int(round(defauts[n])) if n.startswith("Type") else defauts[n] for n in util}; c = bpy.data.node_groups.new(nom + " · calculs du jeu", "ShaderNodeTree")
    for n in sorted(util): v = VAL[n]; prise(c, n, CO, v) if isinstance(v, tuple) else prise(c, n, EN, int(v), mini=0, maxi=31) if n.startswith("Type") else prise(c, n, FL, v)
    SO = [("Couleur", CO), ("Éclat", CO), ("Rugosité éclat", FL), ("Reflet", CO), ("Rugosité reflet", FL), ("Normale", CO), ("Lumière", CO), ("Alpha", FL)]; Z = None
    if peinture and peinture.get("Peinture à paillettes", 1) > 0 and "Couleur peinture" in util: Z = tr.get("zone")
    if Z: SO.append(("Zone peinture", FL))
    if tr.get("zone carbone") is not None: SO.append(("Zone carbone", FL))
    [prise(c, n, t, sortie=True) for n, t in SO]
    E = Emet(c, D, images, "Couleurs jeu" if couleurs else None, uv2="UV2" if uv2 else "UVMap", reglages=VAL); E.gi = E.new("NodeGroupInput"); o = E.new("NodeGroupOutput").inputs; noir = (0.0,) * 3
    E.lie(o["Couleur"], E.vec(S_["diffus"]) if "diffus" in S_ else noir); L = []
    if "eclat" in S_: L.append((E.vec(S_["eclat"]), E.sca(S_["eclat_rug"])))
    if "speculaire" in S_:
        sp = E.vec(S_["speculaire"]); p = E.sca(S_["puissance"]); p = max(p, 1.0) if isinstance(p, float) else E.M("MAXIMUM", p, 1.0)
        if isinstance(p, float): f, ru = K * 8 / (p + 8), (2 / (p + 2)) ** 0.25
        else: f, ru = E.M("DIVIDE", 8.0 * K, E.M("ADD", p, 8.0)), E.M("POWER", E.M("DIVIDE", 2.0, E.M("ADD", p, 2.0)), 0.25)
        if not (isinstance(sp, (int, float)) and sp <= 0 or isinstance(sp, tuple) and max(sp) <= 0): L.append((E.V("SCALE", sp, k=f), ru))
    if len(L) == 2:
        a, b = [E.V("DOT_PRODUCT", x[0], (1 / 3,) * 3) for x in L]; L = [(E.V("ADD", L[0][0], L[1][0]), E.M("DIVIDE", E.M("ADD", E.M("MULTIPLY", a, L[0][1]), E.M("MULTIPLY", b, L[1][1])), E.M("MAXIMUM", E.M("ADD", a, b), 1e-4)))]
    E.lie(o["Éclat"], L[0][0] if L else noir); E.lie(o["Rugosité éclat"], L[0][1] if L else 0.5)
    E.lie(o["Reflet"], E.vec(S_["reflet"]) if "reflet" in S_ else noir); E.lie(o["Rugosité reflet"], E.sca(S_["reflet_rug"]) if "reflet_rug" in S_ else 0.08); E.lie(o["Lumière"], E.vec(S_["lumiere"])); plat = True
    lisse = "normale" in S_ and all((images.get(D.n[i][1]) or [None])[0] is not None and images[D.n[i][1]][0].name.lower().startswith(("blank_n", "matte_n", "flat")) for i in compte(D, S_["normale"]) if D.n[i][0] == "tex" and params.get(D.n[i][1]))      # normales vides seulement : aucun relief
    if "normale" in S_ and not lisse:
        q = E.vec(S_["normale"])
        if not isinstance(q, tuple) or max(abs(a - b) for a, b in zip(q, (0.5, 0.5, 1))) > 0.01: x = E.sep(q); plat = False; E.lie(o["Normale"], E.comb(x[0], E.M("SUBTRACT", 1.0, x[1]), x[2]))
    if plat: E.lie(o["Normale"], (0.5, 0.5, 1.0))
    if tr.get("zone carbone") is not None: E.lie(o["Zone carbone"], E.sca(tr["zone carbone"]))
    a = E.sca(alpha) if alpha is not None else 1.0; E.lie(o["Alpha"], a); lu = E.vec(S_["lumiere"]); lum = not isinstance(lu, (tuple, float)) or (max(lu) if isinstance(lu, tuple) else lu) > 0.0005
    for n in c.nodes: n.hide = n.type not in ("TEX_IMAGE", "GROUP_INPUT", "GROUP_OUTPUT")
    if Z:
        z = [E.sca(k) for k in Z]; z = E.M("MAXIMUM", E.M("MAXIMUM", z[0], z[1]), z[2]); z = E.M("MULTIPLY", z, clarte) if clarte != 1 else z; z = E.M("MULTIPLY", E.M("SUBTRACT", z, ZMIN), 1 / (ZMAX - ZMIN), sat=True); E.lie(o["Zone peinture"], z)
        if clarte != 1: E.lie(o["Couleur"], E.V("SCALE", E.vec(S_["diffus"]), k=E.mix(z, 1.0, clarte, False)))      # texture de base très sombre (le jeu compte sur ses reflets) : la peinture retrouve la clarté des autres voitures
    ranger(c)
    # ---- groupe visible
    g = bpy.data.node_groups.new(nom, "ShaderNodeTree"); prise(g, "BSDF", "NodeSocketShader", sortie=True); nd = lambda n: n if dec is not None or n != "Couleur décal" else "Couleur accent"; dep = {}; vis = lambda n: n not in CACHES and n not in inutiles and nd(n) not in inutiles
    def entree(n, v, pan=None):
        a = nd(n); dep[a] = v
        if isinstance(v, tuple): prise(g, a, CO, v, panneau=pan)
        elif isinstance(v, int) and not n.startswith("Type"): prise(g, a, EN, v, mini=0, maxi=1, panneau=pan)
        elif n.startswith("Type"): prise(g, a, EN, int(v), mini=0, maxi=31, panneau=pan)
        else: prise(g, a, FL, v, mini=0.0, maxi=1.0 if n == "Opacité" else 2.0 if n.startswith(("Force phares", "Force feux", "Force boost", "Force lumières")) else 200.0 if n.startswith("Taille") else 50.0, panneau=pan)
    pose = dec is not None or emplacement                     # emplacement de décalcomanie : rempli par le pont de RL Porting
    if pose: VAL["Décal (0/1)"] = VAL["Couleur décal (0/1)"] = 0
    for n in TETE:
        if n == "Couleur décal" and pose: entree("Couleur décal", VAL.get(n, (1.0,) * 4)) if dec is not None else (prise(g, n, CO, (1.0,) * 4), dep.__setitem__(n, (1.0,) * 4))
        elif n in VAL and vis(n) and n != "Couleur décal": entree(n, VAL[n])
    if dec is None and "Couleur décal" in VAL and vis("Couleur accent"): entree("Couleur décal", VAL["Couleur décal"])
    if carbone: entree("Couleur carbone", tuple(carbone))
    if lum:
        p = g.interface.new_panel("Réglages lumières"); VAL["Force lumières"] = 1.0
        for n in LUM:
            if n in VAL and vis(n): entree(n, VAL[n], p)
    if Z:
        p = g.interface.new_panel("Peinture à paillettes")
        for n, v, a, b_, aide in [k for k in PAIL if vis(k[0])]: v = peinture.get(n, v); k = prise(g, n, FL, v, mini=a, maxi=b_, panneau=p); k.description = aide; dep[n] = v
    M_ = [k for k in MAT if vis(k[0]) and (k[0] != "Force relief" or not plat)]
    if M_: p = g.interface.new_panel("Réglages hors peinture" if Z else "Réglages")
    for n, v, a_, b, aide in M_: k = prise(g, n, FL, v, mini=a_, maxi=b, panneau=p); k.description = aide; dep[n] = v
    F = Emet(g, None, {}); gi = F.new("NodeGroupInput"); x = F.new("ShaderNodeGroup"); x.node_tree = c; x.label = "Calculs du jeu"; x.width = 220; v = F.new("ShaderNodeGroup"); v.node_tree = convertir(); v.label = "Jeu vers Principled"; v.width = 220; b = F.new("ShaderNodeBsdfPrincipled"); s = F.new("NodeGroupOutput"); W = g.links; peint = None
    if pose:                                                   # comme dans les groupes d'avant : le décal remplace la couleur de peinture AVANT les calculs (ombres, usure et garnitures restent par-dessus)
        t = F.new("ShaderNodeTexImage"); t.name = "Décal"; t.label = "Décal (choisi dans RL Porting)"; t.image = decal_vide(); u = F.new("ShaderNodeUVMap", uv_map="UVMap"); W.new(u.outputs[0], t.inputs[0])
        mt = F.new("ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY"); mt.label = "Teinte décal"; W.new(gi.outputs["Couleur décal (0/1)"], mt.inputs[0]); W.new(t.outputs["Color"], mt.inputs[6]); W.new(gi.outputs["Couleur décal"], mt.inputs[7]); fd = F.M("MULTIPLY", gi.outputs["Décal (0/1)"], t.outputs["Alpha"])
        if "Couleur peinture" in util: peint = F.mix(fd, gi.outputs["Couleur peinture"], mt.outputs[2], True)
    for i in x.inputs:
        if i.name == "Couleur peinture" and peint is not None: W.new(peint, i)
        elif i.name == "Couleur décal" and dec is not None:      # 2e couleur du dessin d'origine de la voiture ; avec un décal posé, ce dessin s'efface (dans le jeu, le décal le remplace)
            q = F.mix(gi.outputs["Couleur décal (0/1)"], tuple(VAL["Couleur décal"][:3]), gi.outputs["Couleur décal"], True); W.new(q if peint is None else F.mix(gi.outputs["Décal (0/1)"], q, peint, True), i)
        elif nd(i.name) in gi.outputs: W.new(gi.outputs[nd(i.name)], i)
        else: i.default_value = int(VAL[i.name]) if i.name.startswith("Type") else VAL[i.name]
    pose and peint is None and W.new(F.mix(fd, x.outputs["Couleur"], mt.outputs[2], True), v.inputs["Couleur"])      # carrosserie sans couleur de peinture : décal posé par-dessus
    [W.new(x.outputs[n], v.inputs[n]) for n in (*(() if pose and peint is None else ("Couleur",)), "Éclat", "Rugosité éclat", "Reflet", "Rugosité reflet")]; [W.new(gi.outputs[n], v.inputs[n]) for n, *_ in MAT[:4] if n in gi.outputs]
    if carbone:                                                # « Couleur carbone » : son gris de départ ne change rien, une couleur teinte la fibre et ses reflets
        cc = gi.outputs["Couleur carbone"]; r_, v_, b_ = F.sep(cc); te = F.V("SCALE", F.V("ADD", cc, (0.01,) * 3), k=F.M("DIVIDE", 1.0, F.M("ADD", F.M("MAXIMUM", F.M("MAXIMUM", r_, v_), b_), 0.01)))
        av = v.inputs["Couleur"].links[0].from_socket if v.inputs["Couleur"].is_linked else x.outputs["Couleur"]; zc = x.outputs.get("Zone carbone"); ou = (lambda a, b: b) if zc is None else (lambda a, b: F.mix(zc, a, b, True))      # carbone peint dans la carrosserie : seulement là où il est
        if carbone[0] > 0: fi = F.V("MULTIPLY", av, F.V("DIVIDE", cc, tuple(carbone[:3])))
        else: fi = F.V("ADD", x.outputs["Couleur"], F.V("SCALE", cc, k=F.M("ADD", 0.15, F.M("MULTIPLY", F.sep(x.outputs["Normale"])[0], 0.8))))      # carbone tout noir : rien à multiplier, la couleur s'ajoute en suivant le tissage
        W.new(ou(av, fi), v.inputs["Couleur"]); [W.new(ou(x.outputs[n], F.V("MULTIPLY", x.outputs[n], te)), v.inputs[n]) for n in ("Éclat", "Reflet")]
    b.inputs["IOR"].default_value = IOR; b.inputs["Coat IOR"].default_value = 1.5; n = None; q = v
    if not plat: n = F.new("ShaderNodeNormalMap", uv_map="UVMap"); W.new(x.outputs["Normale"], n.inputs["Color"]); "Force relief" in gi.outputs and W.new(gi.outputs["Force relief"], n.inputs["Strength"]); W.new(n.outputs[0], b.inputs["Coat Normal"])
    if Z:
        q = F.new("ShaderNodeGroup"); q.node_tree = paillettes(); q.label = "Peinture à paillettes"; q.width = 220; [W.new(v.outputs[k], q.inputs[k]) for k, _ in PASSE]; W.new(x.outputs["Zone peinture"], q.inputs["Zone peinture"]); [W.new(gi.outputs[k], q.inputs[k]) if k in gi.outputs else setattr(q.inputs[k], "default_value", peinture.get(k, v_)) for k, v_, *_ in PAIL]; q.inputs["Dose rugosité"].default_value, q.inputs["Dose normale"].default_value = peinture["doses"]
        if n: W.new(n.outputs[0], q.inputs["Normale"])
        else: W.new(F.new("ShaderNodeNewGeometry").outputs["Normal"], q.inputs["Normale"])
        W.new(q.outputs["Normale"], b.inputs["Normal"])
    elif n: W.new(n.outputs[0], b.inputs["Normal"])
    [W.new(q.outputs[a_], b.inputs[z]) for a_, z in (("Couleur", "Base Color"), ("Métal", "Metallic"), ("Rugosité", "Roughness"), ("Spéculaire", "Specular IOR Level"), ("Teinte spéculaire", "Specular Tint"), ("Vernis", "Coat Weight"), ("Rugosité vernis", "Coat Roughness"))]
    if lum: W.new(x.outputs["Lumière"], b.inputs["Emission Color"]); W.new(gi.outputs["Force lumières"], b.inputs["Emission Strength"]) if "Force lumières" in gi.outputs else setattr(b.inputs["Emission Strength"], "default_value", 1.0)
    else: b.inputs["Emission Strength"].default_value = 0.0
    if not isinstance(a, float) or a < 1: W.new(x.outputs["Alpha"], b.inputs["Alpha"])
    W.new(b.outputs[0], s.inputs[0]); ranger(g, 300); return g, dep, E
def matiere(nom, nom_groupe, tr, images, params, **k):
    m = bpy.data.materials.new(nom); m.use_nodes = True; nt = m.node_tree; nt.nodes.clear(); g, dep, E = groupe(nom_groupe, tr, images, params, **k); n = nt.nodes.new("ShaderNodeGroup"); n.node_tree = g; n.width = 300; n.location = (-340, 0); o = nt.nodes.new("ShaderNodeOutputMaterial"); nt.links.new(n.outputs[0], o.inputs[0])
    for a, v in dep.items(): n.inputs[a].default_value = v
    return m, E, n


# ------------------------------------------------------------------ textures, UV et couleurs de sommets
def decal_vide():
    im = bpy.data.images.get("RL décal vide") or bpy.data.images.new("RL décal vide", 4, 4, alpha=True)
    try: im.generated_color = (0, 0, 0, 0)
    except Exception: pass
    return im


class Textures:
    """images du jeu demandées par les recettes : même fichier PNG que l'ancienne méthode, mais un bloc Blender par espace de couleur"""
    def __init__(s, exp, dossier, image, commun, types):
        s.exp, s.dos, s.image, s.commun, s.types, s.vu = exp, dossier, image, commun, types, {}; s.racines = []
    def fichier(s, nom):
        for r in (s.exp, s.commun, *s.racines):
            f = os.path.join(r, "Texture2D", nom + ".tga")
            if os.path.isfile(f): return f
    def lire(s, t):
        """-> (image, prolongement) ou None"""
        nom = t["nom"]; cle = (nom, t.get("srgb"))
        if cle not in s.vu: s.vu[cle] = s._types() if nom == "TYPES" else s._courbes() if nom == "LightFalloffArray" else s._image(t)
        im = s.vu[cle]
        return im and (im, "EXTEND" if t.get("clamp") or nom == "TYPES" else "REPEAT")
    def _image(s, t):
        nom, im = t["nom"], None; f = s.fichier(nom) if nom else None
        if f and os.path.getsize(f) >= 200:
            avant = {x.name: x.colorspace_settings.name for x in bpy.data.images}; base = s.image(os.path.dirname(os.path.dirname(f)), nom, s.dos, bool(t["srgb"]))
            if base is not None:
                im = base.copy(); im.name = nom + ".png"
                if base.name in avant: base.colorspace_settings.name = avant[base.name]         # copie : l'ancien matériau garde son réglage de couleur s'il reste en place
        elif f: im = bpy.data.images.load(f); im.name = nom; im.pack()             # toute petite image (4 x 4) : gardée dans le fichier
        if im is None:
            if "unie" not in t: return None
            im = bpy.data.images.new(nom, 4, 4, alpha=True); im.generated_color = t["unie"]; im.pack()
        im.colorspace_settings.name = "sRGB" if t["srgb"] else "Non-Color"; im.alpha_mode = "CHANNEL_PACKED"; im["rl_jeu"] = nom; return im
    def _types(s):
        """résumé des 32 finitions du jeu (2 points x 4 lignes par finition)"""
        im = bpy.data.images.new("Types de peinture RL", 2, 128, alpha=True, float_buffer=True, is_data=True); px = []
        for y in range(128): a, b = s.types[(127 - y) // 4]; px += [a[0], a[1], a[2], 1, b[0], b[1], 0, 1]
        im.pixels.foreach_set(px); im.pack(); return im
    def _courbes(s):
        """table des finitions, lissée : 256 niveaux dans le jeu, ça ferait des marches dans les dégradés (les finitions « dessin animé » gardent leurs paliers)"""
        import numpy as np
        f = s.fichier("LightFalloffArray")
        if not f: return None
        o = bpy.data.images.load(f); o.colorspace_settings.name = "Non-Color"; o.alpha_mode = "CHANNEL_PACKED"; w, h = o.size; a = np.empty(w * h * 4, np.float32); o.pixels.foreach_get(a); a = a.reshape(h, w, 4); bpy.data.images.remove(o)
        n = 24; k = np.exp(-0.5 * (np.arange(-n, n + 1) / 9.0) ** 2); k /= k.sum()
        b = np.stack([np.stack([np.convolve(np.pad(a[y, :, c], n, mode="reflect", reflect_type="odd"), k, "valid") for c in range(4)], 1) for y in range(h)]); b = np.clip(b, 0, 1); d = np.abs(b - a); g = np.clip(1 - (d - 1.2 / 255) / (2.5 / 255), 0, 1); b = a + (b - a) * g
        im = bpy.data.images.new("Types de peinture RL - courbes", w, h, alpha=True, float_buffer=True, is_data=True); im.alpha_mode = "CHANNEL_PACKED"; im.pixels.foreach_set(b.astype(np.float32).ravel()); im.pack(); return im


def psk(f):
    q = open(f, "rb").read(); a = 0; C = {}
    while a < len(q) - 31: n, _, s, c = struct.unpack_from("<20siii", q, a); C[n.strip(b"\0").decode("latin1")] = (a + 32, s, c); a += 32 + s * c
    g = lambda k, fmt: [struct.unpack_from(fmt, q, C[k][0] + i * C[k][1]) for i in range(C[k][2])] if k in C else None
    o, s, c = C["VTXW0000"]; Wd = [struct.unpack_from("<iff", q, o + i * s) for i in range(c)]; return Wd, g("EXTRAUVS0", "<ff"), g("VERTEXCOLOR", "<4B"), g("FACE0000", "<3H") or g("FACE3200", "<3I") or []
def extras(me, f):
    """deuxieme jeu d'UV et couleurs de sommets, retrouves par (point, UV)"""
    Wd, U2, VC, Fa = psk(f); T = {}; W1 = [T.setdefault((p & 0xffffff, round(u, 4), round(v, 4)), i) for i, (p, u, v) in enumerate(Wd)]
    uv = me.uv_layers[0].data; ix = []; rate = 0
    for l in me.loops:
        u = uv[l.index].uv; k = (l.vertex_index, round(u.x, 4), round(1 - u.y, 4)); i = T.get(k)
        if i is None: i = next((T[(k[0], round(k[1] + a * 1e-4, 4), round(k[2] + b * 1e-4, 4))] for a in (-1, 0, 1) for b in (-1, 0, 1) if (k[0], round(k[1] + a * 1e-4, 4), round(k[2] + b * 1e-4, 4)) in T), None)
        rate += i is None; ix.append(i or 0)
    # 2026-12-28 : aux coutures du 2e dépliage, un même (point, UV) a plusieurs coins : c'est le triangle entier qui dit lequel (6 % de la peinture de l'Octane avait un coin d'à côté : décals d'équipes étirés là)
    D = {}; [D.setdefault(tuple(sorted((W1[a], W1[b], W1[c]))), (a, b, c)) for a, b, c in Fa]
    for p in me.polygons:
        L = list(p.loop_indices); t = D.get(tuple(sorted(ix[j] for j in L)))
        if t:
            for j in L: ix[j] = next(w for w in t if W1[w] == ix[j])
    if rate > len(ix) * 0.02: return False, False, "points retrouves %d%%" % (100 - 100 * rate / len(ix))
    if U2: a = me.uv_layers.new(name="UV2"); a.data.foreach_set("uv", [x for i in ix for x in (U2[i][0], 1 - U2[i][1])]); me.uv_layers.active_index = 0
    if VC: a = me.attributes.new("Couleurs jeu", "FLOAT_COLOR", "CORNER"); a.data.foreach_set("color", [x / 255 for i in ix for x in (VC[i][2], VC[i][1], VC[i][0], VC[i][3])])
    return bool(U2), bool(VC), "ok"


def case_lumieres(gn, CASE):
    """case en haut du panneau, décochée de base (sa demande du 2026-12-22)"""
    it = gn.node_tree.interface; c = next((i for i in it.items_tree if i.item_type == "SOCKET" and i.name == CASE), None)
    if c: c.default_value = False; gn.inputs[CASE].default_value = False; it.move_to_parent(c, c.parent, 0); c.description = "Cochée : les curseurs Boost et Frein du squelette allument le boost et renforcent les feux. Décochée : les Force du panneau décident seules."


def sa_peinture(g):
    """réglages de la peinture à paillettes validée, relus dans le groupe actuel de la voiture (sans groupe : coupée, curseur disponible)"""
    if g is None or "Taille des paillettes" not in g.inputs: return {"Peinture à paillettes": 0.0, "doses": (0.5, 0.15)}
    nt = g.node_tree; V = lambda n, d: next((float(g.inputs[k].default_value) for k in n if k in g.inputs), d); R = {}
    def source(s):
        while s.is_linked:
            x = s.links[0].from_node
            if x.type != "REROUTE": return x
            s = x.inputs[0]
    cst = lambda n, d: next((float(i.default_value) for i in n.inputs[:2] if not i.is_linked), d) if n and n.type == "MATH" else d
    nm = next((n for n in nt.nodes if n.type == "NORMAL_MAP" and (source(n.inputs["Color"]) or n).type == "TEX_VORONOI"), None); mr = next((n for n in nt.nodes if n.type == "MIX" and any((source(i) or n).type == "MAP_RANGE" for i in n.inputs if i.enabled)), None)
    return {"Peinture à paillettes": 1.0, "Métal peinture": V(["Métal peinture"], 0.9), "Rugosité peinture": V(["Rugosité peinture"], 0.22), "Vernis peinture": V(["Vernis"], 0.7), "Taille des paillettes": V(["Taille des paillettes"], 5000.0), "doses": (cst(source(mr.inputs[0]) if mr else None, 0.25), cst(source(nm.inputs["Strength"]) if nm else None, 0.05))}


# ------------------------------------------------------------------ carbone : couleur au choix (demandée le 2026-12-23)
CARBONES = {"MAT_Vehicle_CarbonFiber", "MAT_oblong_carbonfiber"}
GRIS_CARBONE = {"akuma_t1": 0.042, "akuma_t2": 0.042, "rafael": 0.042, "oblong": 0.045, "ran": 0.12, "arrow": 0.0067, "chrisp": 0.005}      # clarté mesurée de chaque carbone : une même couleur donne le même résultat sur toutes les voitures
def gris_carbone(code, r, df):
    """couleur de départ de « Couleur carbone » : elle donne exactement le rendu du jeu ; noir pour les six carbones que le jeu fait tout noirs ; None = ce n'est pas du carbone"""
    if r["modele"] not in CARBONES: return None
    v = 0.0 if r["modele"] == "MAT_Vehicle_CarbonFiber" and not {"Couleur 3e matière", "Couleur garniture"} & set(df) else GRIS_CARBONE.get(code.lower(), 0.135); return (v, v, v, 1.0)


def masque_carbone(D, r):
    """carbone peint DANS la carrosserie (toit et jupes de la Valhalla 007, Bugatti...) : c'est la « 3e matière » du jeu. -> nœud de son masque, ou None (2026-12-23)
    Trouvé par le calcul : le mélange entre un côté qui dépend de sa couleur et un côté qui n'en dépend pas (partout l'alpha de BodyMasks)"""
    n = D.n; K = "Couleur 3e matière"; dep = {}
    if K not in r["defauts"] or "diffus" not in r["sorties"] or not any("ertiary" in (t.get("param") or "") and str(t.get("nom")).lower().startswith("carbon") for _, t in r["textures"]): return None
    for i in sorted(compte(D, r["sorties"]["diffus"])):
        t = n[i]; dep[i] = t[0] == "in" and t[1] == K or t[0] not in ("c", "in") and any(dep.get(x) for x in (t[2:4] if t[0] == "tex" else t[1:4] if t[0] == "norm" else t[1:]))
    for i in sorted(dep, reverse=True):                           # le plus près de la sortie d'abord
        if not dep[i] or n[i][0] != "add": continue
        for m, a in ((n[i][1], n[i][2]), (n[i][2], n[i][1])):
            if n[m][0] != "mul": continue
            for t, d in ((n[m][1], n[m][2]), (n[m][2], n[m][1])):
                if n[d][0] == "add" and ("neg", a) in (n[n[d][1]], n[n[d][2]]) and not dep[t] and D.k(t) is None and not dep[a]: return t
    return None
def points(me, k, nb=5000):
    """nb points pris au hasard sur les faces de la matière k -> (u, v) dans le repère du jeu"""
    import numpy as np
    n = len(me.polygons); mi, li, nl, ar = np.empty(n, np.int32), np.empty(n, np.int32), np.empty(n, np.int32), np.empty(n, np.float32)
    for a, b in (("material_index", mi), ("loop_start", li), ("loop_total", nl), ("area", ar)): me.polygons.foreach_get(a, b)
    q = np.flatnonzero(mi == k)
    if not len(q) or ar[q].sum() <= 0: return None
    uv = np.empty(len(me.loops) * 2, np.float32); me.uv_layers[0].data.foreach_get("uv", uv); uv = uv.reshape(-1, 2); g = np.random.default_rng(4); p = ar[q].astype(np.float64); f = q[g.choice(len(q), nb, p=p / p.sum())]
    b = g.random((nb, 2), dtype=np.float32); b = np.where((b.sum(1) > 1)[:, None], 1 - b, b); o = li[f]; e = g.integers(0, np.maximum(nl[f] - 2, 1)); A, B, C = uv[o], uv[o + 1 + e], uv[o + 2 + e]; x = A + (B - A) * b[:, :1] + (C - A) * b[:, 1:]; return x[:, 0], 1 - x[:, 1]
def carbone_peint(D, r, df, IM, me, k):
    """(masque, couleur de départ) du carbone peint dans cette carrosserie s'il se voit (plus de 0,5 % de la matière) ; None sinon"""
    import numpy as np
    z = masque_carbone(D, r)
    if z is None: return None
    try:
        uv = points(me, k)
        if uv is None: return None
        c = np.broadcast_to(calcule(D, [z], IM, df, uv)[z], uv[0].shape) > 0.5
        if c.mean() < 0.005: return None
        V = calcule(D, r["sorties"]["diffus"], IM, df, uv); m = float(np.max([np.broadcast_to(V[i], uv[0].shape) for i in r["sorties"]["diffus"]], 0)[c].mean()); v = min(max(m / 0.55, 0.004), 0.5); return z, (v, v, v, 1.0)
    except Exception as e: print("carbone peint : %s" % e, flush=True); return None


# ------------------------------------------------------------------ boost : le fond s'allume aussi
OMBRE_BOOST = 0.4; FONDS_NOIRS = {"topple", "frog"}             # les seules (186 voitures passées au crible le 2026-12-23) où TOUT le panneau du fond est noir ; ailleurs ces ombres dessinent les ailettes et les joints du boost
def boost_sans_ombre(D, L):
    """le jeu multiplie toutes les lumières du châssis par les ombres peintes (alpha du masque) : un fond de boost laissé noir dans ces ombres ne s'allumait pas (BMW M4 GT3 EVO, signalé le 2026-12-23).
    Ici ces ombres ne descendent jamais sous OMBRE_BOOST pour le boost ; phares, feux et le reste gardent les leurs. -> (sorties, nombre de produits changés)"""
    n = D.n; dep, eteint, neuf, fait = {}, {}, {}, []
    def lie(i):
        if i not in dep: t = n[i]; dep[i] = False if t[0] in ("c", "tex") else t[1] == "Force boost" if t[0] == "in" else any(lie(j) for j in (t[1:4] if t[0] == "norm" else t[1:]))
        return dep[i]
    def zero(i):                                                 # le même calcul, boost éteint
        if not lie(i): return i
        if i not in eteint: t = n[i]; eteint[i] = D.c(0) if t[0] == "in" else D.op(t[0], *[zero(j) for j in t[1:]])
        return eteint[i]
    def part(i):                                                 # ce que le boost ajoute (None : pas une simple addition)
        if not lie(i): return D.c(0)
        if D.k(zero(i)) == 0: return i
        t = n[i]
        if t[0] != "add": return None
        u, v = part(t[1]), part(t[2]); return None if u is None or v is None else D.op("add", u, v)
    def refait(i):
        if not lie(i): return i
        if i not in neuf:
            t = n[i]; r = None
            if t[0] == "mul":
                for o, e in ((t[1], t[2]), (t[2], t[1])):
                    if n[o][0] == "tex" and n[o][4] == 3 and lie(e):
                        p = part(e)
                        if p is not None: r = D.op("add", D.op("mul", D.op("max", o, D.c(OMBRE_BOOST)), p), D.op("mul", o, zero(e))); fait.append(i)
                        break
            neuf[i] = r if r is not None else i if t[0] == "in" else D.op(t[0], *[refait(j) for j in t[1:]])
        return neuf[i]
    return [refait(i) for i in L], len(fait)


# ------------------------------------------------------------------ feux arrière et phares : la couleur choisie est celle qu'on voit (signalé le 2026-12-23)
def feux_libres(D, S_, quoi, C, C1):
    """le jeu multiplie la couleur du feu par la texture de la lampe, qui est déjà rouge : « Couleur feux arrière » en vert donnait du noir, le feu restait rouge.
    C = couleur du jeu, C1 = couleur montrée au départ. Pas changée : exactement le calcul du jeu. Changée : cette couleur, avec le dessin et la force du feu.
    Remplacé à l'endroit même où la couleur est multipliée : certaines voitures gardent la plus forte de leurs lampes au lieu de les additionner. -> sorties, ou None"""
    n = D.n; K = "Couleur " + quoi; dep = {}; O = D.op
    def lie(i):
        if i not in dep: t = n[i]; dep[i] = False if t[0] in ("c", "tex") else t[1] == K if t[0] == "in" else any(lie(j) for j in (t[1:4] if t[0] == "norm" else t[1:]))
        return dep[i]
    def pur(i):                                                   # produit de cette couleur par autre chose -> sa composante
        t = n[i]
        if t[0] == "in": return t[2]
        return pur(t[1] if lie(t[1]) else t[2]) if t[0] == "mul" and lie(t[1]) != lie(t[2]) else None
    P, vus = {"x": [], "y": [], "z": []}, set()
    def cherche(i):
        if i in vus or not lie(i): return
        vus.add(i); c = pur(i)
        if c: P[c].append(i)
        else: [cherche(j) for j in (n[i][1:4] if n[i][0] == "norm" else n[i][1:])]
    [cherche(i) for i in S_["lumiere"]]
    if not P["x"] or len({len(v) for v in P.values()}) != 1: return None
    def sub(i, R_, m):
        if not lie(i): return i
        if i not in m: t = n[i]; m[i] = R_(t) if t[0] == "in" else D.mk("norm", *[sub(j, R_, m) for j in t[1:4]], t[4]) if t[0] == "norm" else O(t[0], *[sub(j, R_, m) for j in t[1:]])
        return m[i]
    S = [D.mk("in", K, c) for c in "xyz"]; V = O("max", O("max", S[0], S[1]), S[2]); inv = O("div", D.c(1.0), O("max", V, D.c(1e-4))); T = [O("mul", x, inv) for x in S]; h1 = max(max(C1[:3]), 1e-4)      # teinte choisie, à pleine clarté
    e = [O("abs", O("add", x, D.c(-c / h1))) for x, c in zip(T, C1)]; t = O("sat", O("mul", O("max", O("max", e[0], e[1]), e[2]), D.c(5.0)))      # 0 = couleur de départ, 1 = autre couleur
    k = O("min", O("mul", V, D.c(1.0 / min(h1, 1.0))), D.c(1.0)); neuf, mu = {}, {}                             # une couleur sombre éclaire moins ; noir = éteint
    for q in zip(*[sorted(P[c]) for c in "xyz"]):
        E_ = [sub(i, lambda t: D.c(C["xyz".index(t[2])]), mu) for i in q]; haut = O("max", O("max", E_[0], E_[1]), E_[2])
        for i, x, y in zip(q, E_, T): neuf[i] = O("mul", k, O("add", x, O("mul", t, O("add", O("mul", y, haut), O("neg", x)))))
    def refait(i):
        if i in neuf: return neuf[i]
        return i if not lie(i) else D.mk("norm", *[refait(j) for j in n[i][1:4]], n[i][4]) if n[i][0] == "norm" else O(n[i][0], *[refait(j) for j in n[i][1:]])
    R2 = dict(S_); R2["lumiere"] = [refait(i) for i in S_["lumiere"]]; return R2


PIXELS = {}
def pixels_lin(im):
    """pixels d'une image Blender en valeurs linéaires (gardés le temps d'une voiture)"""
    import numpy as np
    if im.name in PIXELS: return PIXELS[im.name]
    w, h = im.size; p = np.empty(w * h * 4, np.float32); im.pixels.foreach_get(p); p = p.reshape(h, w, 4)
    if im.colorspace_settings.name == "sRGB" and not im.is_float: p = np.concatenate([np.where(p[..., :3] <= 0.04045, p[..., :3] / 12.92, ((np.maximum(p[..., :3], 0) + 0.055) / 1.055) ** 2.4), p[..., 3:]], -1)
    PIXELS[im.name] = p; return p
def calcule(D, racines, IM, vals, uv):
    """valeur de ces nœuds aux points uv (haut de l'image = 0, comme dans le jeu), avec les vraies textures -> {nœud: tableau}"""
    import numpy as np
    V = {}; bi = {"add": np.add, "mul": np.multiply, "min": np.minimum, "max": np.maximum}
    for i in sorted(compte(D, racines)):
        t = D.n[i]; o = t[0]; g = lambda k: V[t[k]]
        if o == "c": r = t[1]
        elif o == "in": x = vals.get(t[1]); r = uv["xy".index(t[2])] if t[1] == "TEXCOORD0" and t[2] in "xy" else (x["xyzw".index(t[2])] if isinstance(x, (tuple, list)) else x) if x is not None else 1.0 if t[2] == "z" or t[1] in ("COL", "COLOR0") else 0.5 if t[1] == "REFLET" else 0.0
        elif o == "tex":
            im = IM.get(t[1]); im = im[0] if isinstance(im, (tuple, list)) else im
            if im is None: r = 0.0
            else:
                p = pixels_lin(im); h, w = p.shape[:2]; u, v = [np.broadcast_to(np.asarray(V[t[k]], np.float32), uv[0].shape) for k in (2, 3)]; r = p[np.minimum(((1 - v) % 1.0 * h).astype(int), h - 1), np.minimum((u % 1.0 * w).astype(int), w - 1), t[4]]
        elif o == "norm": a = [V[x] for x in t[1:4]]; r = a[t[4]] / np.maximum(np.sqrt(a[0] ** 2 + a[1] ** 2 + a[2] ** 2), 1e-9)
        elif o in bi: r = bi[o](g(1), g(2))
        elif o == "neg": r = -g(1)
        elif o == "sat": r = np.clip(g(1), 0, 1)
        elif o == "abs": r = np.abs(g(1))
        else: r = np.vectorize(lambda *a: sur(o, *a), otypes=[np.float32])(*[np.broadcast_to(np.asarray(V[x], np.float32), uv[0].shape) for x in t[1:]])
        V[i] = r
    return V
def sur(o, *a):
    try: return CALC[o](*map(float, a))
    except (ValueError, ZeroDivisionError, OverflowError): return 0.0
def couleur_vue(D, L, quoi, df, IM, textures):
    """couleur moyenne de ce feu telle que le jeu l'affiche (couleur x texture), à pleine clarté : c'est elle que montre la case au départ"""
    import numpy as np
    C = df["Couleur " + quoi]; h = max(C[:3]) or 1.0; base = tuple(c / h for c in C[:3]) + (1.0,)
    try:
        uv = np.random.default_rng(3).random((2, 40000), dtype=np.float32); z = {k: 0.0 for k in df if k.startswith("Force ")}; z.update({k: (0.0,) * 4 for k in df if k.startswith("Couleur lumière")})
        a, b = [calcule(D, L, IM, {**df, **z, **x}, uv) for x in ({}, {"Force " + quoi: 1.0})]; e = np.stack([np.broadcast_to(np.maximum(b[i] - a[i], 0), uv[0].shape) for i in L], 1); m = e.sum(0); return tuple(float(x) for x in m / m.max()) + (1.0,) if m.max() > 1e-3 else base
    except Exception: return base


# ------------------------------------------------------------------ boost : la couleur choisie est celle qu'on voit (validé avec la maquette du panneau N, 2026-12-23)
VUE_BOOST, NET_BOOST = 1.1, 0.15
def teinte_boost(C):
    """couleur du boost du jeu -> celle à montrer : sans la part de blanc et un peu plus orange, sinon Blender (AgX) la rend rose"""
    b = min(C[:3]); h = max(c - b for c in C[:3])
    return tuple(((c - b) / h) ** 0.5 if h > 1e-6 else 1.0 for c in C[:3]) + (1.0,)
def boost_net(D, S_, C):
    """le jeu envoie un boost jusqu'à 225 fois plus lumineux qu'un blanc : Blender l'écrasait en rose et « Force boost » ne changeait plus rien au-dessus de 0,2.
    Ici : ce que voit la caméra = « Couleur boost » x « Force boost » x forme du boost ; ce qui éclaire le décor garde la force du jeu. Phares, feux et le reste ne bougent pas.
    -> (sorties, couleur de départ)"""
    import random
    n = D.n; F, K = "Force boost", "Couleur boost"; dep = {}
    def lie(i):
        if i not in dep: t = n[i]; dep[i] = False if t[0] in ("c", "tex") else t[1] in (F, K) if t[0] == "in" else any(lie(j) for j in (t[1:4] if t[0] == "norm" else t[1:]))
        return dep[i]
    def sub(i, R_, m):                                            # le même calcul, avec ces deux réglages remplacés
        if not lie(i): return i
        if i not in m: t = n[i]; m[i] = R_(t) if t[0] == "in" else D.mk("norm", *[sub(j, R_, m) for j in t[1:4]], t[4]) if t[0] == "norm" else D.op(t[0], *[sub(j, R_, m) for j in t[1:]])
        return m[i]
    L = S_["lumiere"]; mu, me_ = {}, {}
    plein = [sub(i, lambda t: D.c(1.0 if t[1] == F else C["xyz".index(t[2])]), mu) for i in L]; sans = [sub(i, lambda t: D.c(0.0), me_) for i in L]
    B = [D.op("add", a, D.op("neg", b)) for a, b in zip(plein, sans)]; haut = D.op("max", D.op("max", B[0], B[1]), B[2])
    if D.k(haut) is not None or not any(n[i][:2] == ("in", F) for i in compte(D, L)): return None      # pas de boost, ou flamme de moteur qui le suit déjà par sa transparence (Emperor)
    vus = sorted(compte(D, [haut])); rd = random.Random(5); pic = 0.0
    for e in range(240):                                          # force la plus haute de ce boost
        T, V = {}, {}
        for i in vus:
            t = n[i]; o = t[0]
            if o == "c": v = t[1]
            elif o == "in": v = T.setdefault(t[1:], rd.random())
            elif o == "tex": v = 1.0 if e == 0 else T.setdefault(t[1:], rd.random())
            elif o == "norm": a = [V[x] for x in t[1:4]]; v = a[t[4]] / max(sum(x * x for x in a) ** 0.5, 1e-9)
            else:
                try: v = CALC[o](*[V[x] for x in t[1:]])
                except (ValueError, ZeroDivisionError, OverflowError): v = 0.0
            V[i] = v
        pic = max(pic, V[haut])
    if pic < 1e-3: return None
    m = D.op("sat", D.op("mul", haut, D.c(1.0 / pic))); net = D.op("add", D.op("neg", D.op("exp2", D.op("mul", m, D.c(-1.4427 / NET_BOOST)))), D.c(1.0))      # 1 - e^(-m / 0,15) : bords doux, coeur plein
    decor, vue = D.op("mul", m, D.c(pic)), D.op("mul", net, D.c(VUE_BOOST)); q = D.op("add", decor, D.op("mul", D.mk("in", "VUE", "x"), D.op("add", vue, D.op("neg", decor)))); q = D.op("mul", q, D.mk("in", F, "x"))
    R2 = dict(S_); R2["lumiere"] = [D.op("add", b, D.op("mul", q, D.mk("in", K, c))) for b, c in zip(sans, "xyz")]; g = max(C[:3]); mo = {}
    for k, v in S_.items():                                       # la couleur du boost sert aussi ailleurs (reflets du Maestro) : même force qu'avant
        if k == "lumiere" or v is None: continue
        f = lambda i: sub(i, lambda t: D.op("mul", D.mk(*t), D.c(g)) if t[1] == K else D.mk(*t), mo); R2[k] = [f(i) for i in v] if isinstance(v, list) else f(v)
    return R2, teinte_boost(C)


# ------------------------------------------------------------------ pose sur la voiture construite
def poser(body, noms, code, chemin_psk, exp, commun, dossier_tex, image, arm=None, brancher=None, case=None, bleu=None):
    """body : carrosserie construite par l'ancienne méthode ; noms : matériau du jeu de chaque emplacement. -> compte rendu (dict), {} si rien à faire"""
    R_ = recettes(code)
    if not R_: return {}
    with zipfile.ZipFile(ZIP) as z: types = json.loads(z.read("types.json").decode("utf-8"))
    me = body.data; vieux = list(me.materials); T = Textures(exp, dossier_tex, image, commun, types); uv2, vc, etat = extras(me, chemin_psk); fait, garde = [], []
    g = next((n for m in vieux if m and m.node_tree for n in m.node_tree.nodes if n.type == "GROUP" and "Couleur peinture" in n.inputs), None); PE = sa_peinture(g); peint = tuple(g.inputs["Couleur peinture"].default_value) if g else None
    av = [m.name if m else None for m in vieux]                     # une même matière peut servir à deux emplacements (Cybertruck) : chacun aura la sienne, avec son nom
    for i in range(len(av)):
        if av[i] and av[i] in av[:i]: av[i] = next(x for x in (re.sub(r" \d+$", "", av[i]) + " %d" % k for k in range(2, 40)) if x not in av)
    AJ = AJUSTE.get(code.lower(), {}); base_ = os.path.dirname(ICI); T.racines = [os.path.join(base_, *x[1].split("/")) for x in [AJ.get("decal"), *AJ.get("textures", {}).values()] if x]
    if "peinture" in AJ: peint = AJ["peinture"]; bleu = None
    for i, nom in enumerate(noms):
        if nom.lower() not in R_ and re.sub(r"_\d+$", "", nom.lower()) in R_: nom = re.sub(r"_\d+$", "", nom)      # UModel numérote les noms en double (« MIC_Chassis_Future_2 »)
        if nom.lower() in AJ.get("garde", ()): garde.append([av[i] if i < len(av) and av[i] else nom, "ancienne matière gardée exprès"]); continue
        r = R_.get(nom.lower()); an = av[i] if i < len(av) and av[i] else nom
        if not r or r["etat"] != "ok": garde.append([an, r["etat"] if r else "pas de recette"]); continue
        m = gv = None
        try:
            for x in r["textures"]:
                if x[1].get("param") in AJ.get("textures", {}): x[1]["nom"] = AJ["textures"][x[1]["param"]][0]
            IM = {k: T.lire(t) for k, t in r["textures"]}; sans = [t["nom"] for k, t in r["textures"] if IM[k] is None]
            if sans: raise RuntimeError("textures introuvables : " + ", ".join(map(str, sans)))
            df = {k: tuple(v) if isinstance(v, list) else v for k, v in r["defauts"].items()}
            if "Couleur peinture" in df: df["Couleur peinture"] = peint or bleu or df["Couleur peinture"]
            if df.get("Type de peinture") == 1 and PE.get("Peinture à paillettes") and code.lower() not in CLAIRES: df["Type de peinture"] = 0.0      # finition claire du jeu (44 voitures) : elle délavait la couleur sous ta peinture à paillettes
            carb = gris_carbone(code, r, df)
            if "Couleur décal" in df and "Couleur décal" in AJ: df["Couleur décal"] = AJ["Couleur décal"]
            if "Force boost" in df: df["Force boost"] = 1.0          # 0 au repos dans le jeu : ici le réglage du groupe décide (case décochée)
            avait = bool(vieux[i] and vieux[i].node_tree and any(n.type == "GROUP" and n.node_tree and "Décal" in n.node_tree.nodes for n in vieux[i].node_tree.nodes))
            q = re.match(r"(?:RL )?(.*?)( \d+)?$", an); base, sf = q.group(1).replace("(peinture)", "").strip(), q.group(2) or ""
            tr = {"D": Dag([tuple(x) for x in r["D"]]), "sorties": r["sorties"], "zone": r.get("zone")}
            if code.lower() in FONDS_NOIRS and "Force boost" in df and "lumiere" in r["sorties"]: tr["sorties"] = {**r["sorties"], "lumiere": boost_sans_ombre(tr["D"], r["sorties"]["lumiere"])[0]}
            inut = set(r.get("inutiles") or ())
            peinte = carbone_peint(tr["D"], r, df, IM, me, i) if carb is None else None
            if peinte: tr["zone carbone"], carb = peinte
            for quoi in ("feux arrière", "phares"):
                kc = "Couleur " + quoi
                if kc in df and "lumiere" in r["sorties"]:
                    c1 = couleur_vue(tr["D"], tr["sorties"]["lumiere"], quoi, df, IM, r["textures"]); q_ = feux_libres(tr["D"], tr["sorties"], quoi, df[kc], c1)
                    if q_: tr["sorties"], df[kc] = q_, c1
            if "Couleur boost" in df and "lumiere" in r["sorties"]:
                q_ = boost_net(tr["D"], tr["sorties"], df["Couleur boost"])
                if q_: tr["sorties"], df["Couleur boost"] = q_; df["Force boost"] = 1.0; inut -= {"Couleur boost", "Force boost"}
            if vieux[i] and vieux[i].name == an: vieux[i].name = "ancien " + an
            gnom = "RL %s%s | %s" % (code, sf, base); gv = bpy.data.node_groups.get(gnom)
            if gv: gv.name = "ancien " + gnom                       # le nouveau groupe prend son nom exact (sinon « .001 »)
            m, E, gn = matiere(an, gnom, tr, IM, {k: t.get("param", "") for k, t in r["textures"]}, uv2=uv2, couleurs=vc, alpha=r["alpha"], defauts=df, peinture=PE, inutiles=(*inut, *(("Couleur garniture",) if carb and not peinte else ())), emplacement=avait, clarte=float(r.get("clarte", 1.0)), carbone=carb)
            if E.manque: raise RuntimeError("entrées inconnues : " + ", ".join(sorted(map(str, E.manque))))
            # tôles visibles des deux côtés (2026-12-24, sa demande : l'avant de la Breakout X était transparent vu de la roue) ; le jeu cache les faces de dos, on ne le garde
            # que pour les matières mélangées (vitres). Contrôlé sur les 213 voitures : rien ne change vu de l'extérieur.
            m.use_backface_culling = not r["deux"] and r["melange"] in ("BLEND_Translucent", "BLEND_Additive"); m["rl_mat"] = nom.lower()
            if r["melange"] == "BLEND_Translucent": m.surface_render_method = "BLENDED"
            if "Force boost" in gn.inputs and arm is not None and brancher: brancher(m.node_tree, gn, arm, an); case_lumieres(gn, case)
            if AJ.get("decal"):                                      # livrée d'origine dans l'emplacement de décal : « Décal (0/1) » à 0 pour l'enlever
                n = next((x for x in gn.node_tree.nodes if x.name == "Décal"), None); im = T.lire({"nom": AJ["decal"][0], "srgb": True, "ou": "voiture"}) if n else None
                if im: n.image = im[0]; gn.inputs["Décal (0/1)"].default_value = 1; next(x for x in gn.node_tree.interface.items_tree if x.item_type == "SOCKET" and x.name == "Décal (0/1)").default_value = 1
            me.materials[i] = m; fait.append(an)
        except Exception as e:                                       # ce matériau garde l'ancienne méthode
            if m is not None: bpy.data.materials.remove(m)
            if vieux[i] and vieux[i].name == "ancien " + an: vieux[i].name = an
            if gv:
                x = bpy.data.node_groups.get(gnom)
                if x is not None and x.users == 0: bpy.data.node_groups.remove(x)
                gv.name = gnom
            garde.append([an, str(e)[:200]])
    if fait:
        if sum(f.center.dot(f.normal) * f.area for f in me.polygons) < 0: me.flip_normals()          # faces à l'envers sur toutes les voitures (sans effet avant, les nouveaux matériaux masquent l'arrière des faces)
        if arm is not None and "Boost" in arm: arm["Boost"] = 0.0
        pose_ = {m.name for m in me.materials if m}
        for m in {m.name: m for m in vieux if m}.values():
            if m.name not in pose_ and m.users == 0: bpy.data.materials.remove(m)
        for _ in range(4):
            for x in [x for x in bpy.data.node_groups if x.users == 0]: bpy.data.node_groups.remove(x)
        for x in [x for x in bpy.data.images if x.users == 0 and x.name != "RL décal vide" and x.type == "IMAGE"]: bpy.data.images.remove(x)
        for x in bpy.data.images:
            if x.get("rl_jeu") and x.source == "FILE" and not x.packed_file: x.name = x["rl_jeu"] + ".png"
    PIXELS.clear(); return {"faits": fait, "gardes": garde, "uv": etat}
