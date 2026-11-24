"""Bibliotheque de shaders STANDARD pour les voitures Rocket League (groupes de noeuds « RL | ... »).

Usage :
    exec(open(r".../rl_shader_groups.py", encoding="utf-8").read())
    build_groups()          # (re)cree les 10 groupes dans le fichier courant
Les materiaux d'une voiture ne contiennent ensuite que : des noeuds Image Texture (a gauche)
-> un groupe -> la sortie. Voir build_bmw_materials() pour l'exemple de la BMW 1 Series RLE.
"""
import bpy

COL_GROUPE = (0.20, 0.32, 0.45)

# ------------------------------------------------------------------ outils
def _new_group(name, inputs, outputs):
    old = bpy.data.node_groups.get(name)
    if old is not None:
        bpy.data.node_groups.remove(old)
    ng = bpy.data.node_groups.new(name, "ShaderNodeTree")
    for (n, t, d, lo, hi, sub) in inputs:
        it = ng.interface.new_socket(name=n, in_out="INPUT", socket_type=t)
        if d is not None:
            try: it.default_value = d
            except Exception: pass
        if lo is not None: it.min_value = lo
        if hi is not None: it.max_value = hi
        if sub: it.subtype = sub
    for (n, t) in outputs:
        ng.interface.new_socket(name=n, in_out="OUTPUT", socket_type=t)
    gi = ng.nodes.new("NodeGroupInput"); gi.location = (-900, 0)
    go = ng.nodes.new("NodeGroupOutput"); go.location = (900, 0)
    return ng, gi, go

def _n(ng, type_, name, x, y, **props):
    n = ng.nodes.new(type_); n.name = n.label = name; n.location = (x, y)
    for k, v in props.items(): setattr(n, k, v)
    return n

def _l(ng, a, b): ng.links.new(a, b)

def _C(n, d=None, lo=None, hi=None, sub=None): return (n, "NodeSocketColor", d, lo, hi, sub)
def _F(n, d=None, lo=None, hi=None, sub=None): return (n, "NodeSocketFloat", d, lo, hi, sub)
def _V(n, d=None): return (n, "NodeSocketVector", d, None, None, None)
def _I(n, d=0, lo=None, hi=None): return (n, "NodeSocketInt", d, lo, hi, None)

# ------------------------------------------------------------------ groupes
def g_normale():
    ng, gi, go = _new_group("RL | Normale DXT5nm",
        [_C("Couleur", (0.5, 0.5, 1, 1)), _F("Alpha", 0.5, 0, 1, "FACTOR"), _F("Force", 1.0, 0, 5)], [("Normale", "NodeSocketVector")])
    sep = _n(ng, "ShaderNodeSeparateColor", "Separer", -600, 100)
    comb = _n(ng, "ShaderNodeCombineColor", "Recomposer (X dans l'alpha)", -100, 100)
    nm = _n(ng, "ShaderNodeNormalMap", "Normal Map", 200, 100); nm.convention = __import__("os").environ.get("RL_CONV", "DIRECTX")     # convention Unreal (vert inversé) : option du nœud, plus de « 1 - vert » à la main
    _l(ng, gi.outputs["Couleur"], sep.inputs["Color"])
    _l(ng, gi.outputs["Alpha"], comb.inputs["Red"]); _l(ng, sep.outputs["Green"], comb.inputs["Green"]); _l(ng, sep.outputs["Blue"], comb.inputs["Blue"])
    _l(ng, comb.outputs[0], nm.inputs["Color"]); _l(ng, gi.outputs["Force"], nm.inputs["Strength"]); _l(ng, nm.outputs["Normal"], go.inputs["Normale"])
    return ng

def g_peinture():
    ng, gi, go = _new_group("RL | Peinture",
        [_C("Diffuse", (0.4, 0.4, 0.4, 1)), _C("Masque (R = zone peinte)", (1, 0, 0, 1)), _C("Peinture", (0.3, 0.31, 0.33, 1))], [("Couleur", "NodeSocketColor")])
    sep = _n(ng, "ShaderNodeSeparateColor", "Separer masque", -500, 0)
    mix = _n(ng, "ShaderNodeMix", "Diffuse -> peinture", 0, 0, data_type="RGBA")
    _l(ng, gi.outputs["Masque (R = zone peinte)"], sep.inputs["Color"])
    _l(ng, sep.outputs["Red"], mix.inputs["Factor"]); _l(ng, gi.outputs["Diffuse"], mix.inputs[6]); _l(ng, gi.outputs["Peinture"], mix.inputs[7])
    _l(ng, mix.outputs[2], go.inputs["Couleur"])
    return ng

def g_decal():
    ng, gi, go = _new_group("RL | Décal",
        [_C("Base", (0.5, 0.5, 0.5, 1)), _C("Couleur du décal", (1, 1, 1, 1)), _F("Forme", 0.0, 0, 1, "FACTOR"), _F("Actif", 0.0, 0, 1, "FACTOR")], [("Couleur", "NodeSocketColor")])
    mul = _n(ng, "ShaderNodeMath", "Forme x Actif", -400, 0, operation="MULTIPLY")
    mix = _n(ng, "ShaderNodeMix", "Melange", 0, 0, data_type="RGBA")
    _l(ng, gi.outputs["Forme"], mul.inputs[0]); _l(ng, gi.outputs["Actif"], mul.inputs[1])
    _l(ng, mul.outputs[0], mix.inputs["Factor"]); _l(ng, gi.outputs["Base"], mix.inputs[6]); _l(ng, gi.outputs["Couleur du décal"], mix.inputs[7])
    _l(ng, mix.outputs[2], go.inputs["Couleur"])
    return ng

def g_selecteur():
    outs = [("Décal %d" % i, "NodeSocketFloat") for i in range(1, 10)]
    ng, gi, go = _new_group("RL | Sélecteur décal", [_I("Numéro (0 = aucun)", 0, 0, 9)], outs)
    for i in range(1, 10):
        c = _n(ng, "ShaderNodeMath", "= %d ?" % i, -300, 600 - i * 140, operation="COMPARE")
        c.inputs[1].default_value = float(i); c.inputs[2].default_value = 0.5
        _l(ng, gi.outputs["Numéro (0 = aucun)"], c.inputs[0]); _l(ng, c.outputs[0], go.inputs["Décal %d" % i])
    return ng

def g_carrosserie():
    ng, gi, go = _new_group("RL | Carrosserie",
        [_C("Couleur", (0.4, 0.4, 0.4, 1)), _C("Masque (R = zone peinte)", (1, 0, 0, 1)), _V("Normale"),
         _F("Métal", 0.35, 0, 1, "FACTOR"), _F("Vernis", 0.7, 0, 1, "FACTOR"), _F("Rugosité vernis", 0.05, 0, 1, "FACTOR"),
         _F("Rugosité peinture", 0.22, 0, 1, "FACTOR"), _F("Rugosité hors peinture", 0.55, 0, 1, "FACTOR")], [("BSDF", "NodeSocketShader")])
    sep = _n(ng, "ShaderNodeSeparateColor", "Separer masque", -500, -200)
    rg = _n(ng, "ShaderNodeMix", "Rugosité selon masque", -150, -200, data_type="FLOAT")
    b = _n(ng, "ShaderNodeBsdfPrincipled", "Carrosserie", 300, 0)
    _l(ng, gi.outputs["Masque (R = zone peinte)"], sep.inputs["Color"]); _l(ng, sep.outputs["Red"], rg.inputs["Factor"])
    _l(ng, gi.outputs["Rugosité hors peinture"], rg.inputs[2]); _l(ng, gi.outputs["Rugosité peinture"], rg.inputs[3])
    _l(ng, rg.outputs[0], b.inputs["Roughness"]); _l(ng, gi.outputs["Couleur"], b.inputs["Base Color"])
    _l(ng, gi.outputs["Métal"], b.inputs["Metallic"]); _l(ng, gi.outputs["Vernis"], b.inputs["Coat Weight"])
    _l(ng, gi.outputs["Rugosité vernis"], b.inputs["Coat Roughness"]); _l(ng, gi.outputs["Normale"], b.inputs["Normal"])
    _l(ng, b.outputs["BSDF"], go.inputs["BSDF"])
    return ng

def g_chassis():
    ng, gi, go = _new_group("RL | Châssis",
        [_C("Diffuse", (0.2, 0.2, 0.2, 1)), _C("Masques (G = phares, R-B = feux arrière)", (0, 0, 0, 1)), _V("Normale"),
         _C("Couleur phares", (0.226548, 0.707292, 1.0, 1)), _F("Force phares", 6.0, 0, 50), _C("Couleur feux arrière", (1, 0, 0, 1)), _F("Force feux arrière", 3.0, 0, 50),
         _F("Métal", 0.8, 0, 1, "FACTOR"), _F("Rugosité", 0.25, 0, 1, "FACTOR")], [("BSDF", "NodeSocketShader")])
    sep = _n(ng, "ShaderNodeSeparateColor", "Separer masques", -700, -300)
    fg = _n(ng, "ShaderNodeMath", "Phares x force", -450, -150, operation="MULTIPLY")
    ph = _n(ng, "ShaderNodeVectorMath", "Couleur phares", -200, -150, operation="SCALE")
    sub = _n(ng, "ShaderNodeMath", "R - B", -450, -450, operation="SUBTRACT", use_clamp=True)
    fa = _n(ng, "ShaderNodeMath", "Arrière x force", -250, -450, operation="MULTIPLY")
    ar = _n(ng, "ShaderNodeVectorMath", "Couleur arrière", 0, -450, operation="SCALE")
    som = _n(ng, "ShaderNodeVectorMath", "Somme lumières", 250, -300, operation="ADD")
    b = _n(ng, "ShaderNodeBsdfPrincipled", "Châssis", 550, 0)
    _l(ng, gi.outputs["Masques (G = phares, R-B = feux arrière)"], sep.inputs["Color"])
    _l(ng, sep.outputs["Green"], fg.inputs[0]); _l(ng, gi.outputs["Force phares"], fg.inputs[1])
    _l(ng, gi.outputs["Couleur phares"], ph.inputs[0]); _l(ng, fg.outputs[0], ph.inputs[3])
    _l(ng, sep.outputs["Red"], sub.inputs[0]); _l(ng, sep.outputs["Blue"], sub.inputs[1])
    _l(ng, sub.outputs[0], fa.inputs[0]); _l(ng, gi.outputs["Force feux arrière"], fa.inputs[1])
    _l(ng, gi.outputs["Couleur feux arrière"], ar.inputs[0]); _l(ng, fa.outputs[0], ar.inputs[3])
    _l(ng, ph.outputs[0], som.inputs[0]); _l(ng, ar.outputs[0], som.inputs[1])
    _l(ng, som.outputs[0], b.inputs["Emission Color"]); b.inputs["Emission Strength"].default_value = 1.0
    _l(ng, gi.outputs["Diffuse"], b.inputs["Base Color"]); _l(ng, gi.outputs["Métal"], b.inputs["Metallic"])
    _l(ng, gi.outputs["Rugosité"], b.inputs["Roughness"]); _l(ng, gi.outputs["Normale"], b.inputs["Normal"])
    _l(ng, b.outputs["BSDF"], go.inputs["BSDF"])
    return ng

def g_verre():
    ng, gi, go = _new_group("RL | Verre",
        [_C("Teinte", (0.85, 0.88, 0.97, 1)), _F("Opacité (1 = on ne voit pas dedans)", 1.0, 0, 1, "FACTOR"), _F("Rugosité", 0.02, 0, 1, "FACTOR"),
         _C("Couleur sombre", (0.006, 0.008, 0.016, 1))], [("Shader", "NodeSocketShader")])
    gl = _n(ng, "ShaderNodeBsdfGlass", "Verre", -250, 150); gl.inputs["IOR"].default_value = 1.45
    dk = _n(ng, "ShaderNodeBsdfPrincipled", "Vitre sombre", -250, -150)
    dk.inputs["Roughness"].default_value = 0.04; dk.inputs["Coat Weight"].default_value = 1.0; dk.inputs["Coat Roughness"].default_value = 0.0
    mx = _n(ng, "ShaderNodeMixShader", "Verre / sombre", 250, 0)
    _l(ng, gi.outputs["Teinte"], gl.inputs["Color"]); _l(ng, gi.outputs["Rugosité"], gl.inputs["Roughness"])
    _l(ng, gi.outputs["Couleur sombre"], dk.inputs["Base Color"])
    _l(ng, gi.outputs["Opacité (1 = on ne voit pas dedans)"], mx.inputs[0]); _l(ng, gl.outputs[0], mx.inputs[1]); _l(ng, dk.outputs[0], mx.inputs[2])
    _l(ng, mx.outputs[0], go.inputs["Shader"])
    return ng

def g_jante():
    ng, gi, go = _new_group("RL | Jante",
        [_C("Diffuse", (0.6, 0.6, 0.6, 1)), _F("Métal", 0.9, 0, 1, "FACTOR"), _F("Rugosité", 0.28, 0, 1, "FACTOR"), _V("Normale")], [("BSDF", "NodeSocketShader")])
    b = _n(ng, "ShaderNodeBsdfPrincipled", "Jante", 0, 0)
    _l(ng, gi.outputs["Diffuse"], b.inputs["Base Color"]); _l(ng, gi.outputs["Métal"], b.inputs["Metallic"])
    _l(ng, gi.outputs["Rugosité"], b.inputs["Roughness"]); _l(ng, gi.outputs["Normale"], b.inputs["Normal"]); _l(ng, b.outputs[0], go.inputs["BSDF"])
    return ng

def g_uni():
    ng, gi, go = _new_group("RL | Uni (pneu, plastique)",
        [_C("Couleur", (0.012, 0.012, 0.013, 1)), _F("Rugosité", 0.6, 0, 1, "FACTOR"), _F("Métal", 0.0, 0, 1, "FACTOR")], [("BSDF", "NodeSocketShader")])
    b = _n(ng, "ShaderNodeBsdfPrincipled", "Uni", 0, 0)
    _l(ng, gi.outputs["Couleur"], b.inputs["Base Color"]); _l(ng, gi.outputs["Rugosité"], b.inputs["Roughness"])
    _l(ng, gi.outputs["Métal"], b.inputs["Metallic"]); _l(ng, b.outputs[0], go.inputs["BSDF"])
    return ng

def build_groups():
    out = [g_normale(), g_peinture(), g_decal(), g_selecteur(), g_carrosserie(), g_chassis(), g_verre(), g_jante(), g_uni()]
    for g in out:
        g.use_fake_user = True
    return [g.name for g in out]
