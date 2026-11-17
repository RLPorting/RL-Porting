"""blender -b --factory-startup --python construire_balles.py -- <export_Mutators_Balls_SF> <dossier_sortie>
Construit un .blend par balle de Rocket League (collection asset, un panneau materiau « RL <balle> | Balle » : textures cachees dedans,
reglages dehors : Couleur lumiere, Force lumiere, Rugosite, Metal). Meshes et textures : export UModel de Mutators_Balls_SF.upk."""
import bpy, os, sys, json, re
SC = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))) + r"\scripts"
exec(open(os.path.join(SC, "rl_voiture_auto.py"), encoding="utf-8").read())      # lire_psk, mesh_depuis_psk, _group, _tex, _uv, _sock, _new_car_group...

args = sys.argv[sys.argv.index("--") + 1:]
EXP, SORTIE = args[0], args[1]
TEXD = os.path.join(EXP, "Texture2D"); MESHD = os.path.join(EXP, "StaticMesh3")

# nom affiche, code, mesh, diffuse, normale, emission (None si absent)
BALLES = [
    ("Balle par défaut", "DefaultBall", "Ball_DefaultBall00", "Ball_Default00_D", "Ball_Default00_N", "Ball_Default00_E"),
    ("God Ball", "GodBall", "GodBall_RL_SM", "Ball_Default00_D", "Ball_Default00_N", "Ball_Default00_E"),
    ("Basket", "Basketball", "Ball_Basketball_SM", "Ball_Basketball_D", "Ball_Basketball_N", None),
    ("Ballon de plage", "Beachball", "Ball_Beachball_SM", "Ball_Beachball_D", "Ball_BeachBall_N", None),
    ("Breakout", "Breakout", "Ball_Breakout_SM", "Ball_Breakout_D", "Ball_Breakout_N", None),
    ("Cube", "CubeBall", "Ball_CubeBall_SM", "Ball_CubeBall00_D", "Ball_CubeBall00_N", None),
    ("Luminous Airplane", "LuminousAirplane", "Ball_LuminousAirplane_SM", "ball_luminousairplane_d", "ball_luminousairplane_n", None),
    ("Nike", "Nike", "Ball_Nike_SM", "NikeBall_D", "NikeBall_N", "NikeBall_E"),
    ("Adidas", "Adidas", "ball_adidas_sm", "ball_adidas_d", "ball_adidas_n", None),
    ("Ballon de foot", "Soccer", "Ball_Soccer_SM", "SoccerBall_D", None, None),
    ("Sphere Gulp", "SphereGulp", "Ball_SphereGulp_SM", "Ball_SphereGulp_D_2k", "Ball_SphereGulp_N_2K", None),
    ("Œuf", "Egg", "eggball_sm", "eggball_RGBA", "eggball_N", None),
    ("Ballon américain", "Football", "Football_06_SM", "Hat_Football_RGBPacked", "Hat_Football_NormHeight", None),
    ("Palet de hockey", "HockeyPuck", "HockeyPuck_SM", "HockeyPuck_D", "HockeyPuck_N", None),
    ("Palet pizza", "PizzaPuck", "PizzaCheezyPuck_SM", "ball_pizza_cheese_d", "ball_pizza_n", None),
    ("Cube citrouille", "PumpkinCube", "PumpkinCube2_SM", "Ball_PumpkinCube_D", None, None),
]

def png(nom, dossier_tex, srgb):
    if not nom: return None
    src = os.path.join(TEXD, nom + ".tga")
    if not os.path.exists(src) or os.path.getsize(src) < 200: return None
    os.makedirs(dossier_tex, exist_ok=True); dst = os.path.join(dossier_tex, nom + ".png")
    if not os.path.exists(dst):
        hdr = open(src, "rb").read(18); w = int.from_bytes(hdr[12:14], "little"); h = int.from_bytes(hdr[14:16], "little")
        im = bpy.data.images.load(src); im.alpha_mode = "CHANNEL_PACKED"; im.scale(w, h)
        im.filepath_raw = dst; im.file_format = "PNG"; im.save(); bpy.data.images.remove(im)
    im = bpy.data.images.load(dst, check_existing=True); im.alpha_mode = "CHANNEL_PACKED"
    im.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
    return im

def groupe_balle(prefix, D, N, E, M=None, tint=None):
    ng, gi, go = _new_car_group(prefix + " | Balle")
    pl = ng.interface.new_panel("Lumière"); ps = ng.interface.new_panel("Surface")
    _sock(ng, "Couleur lumière", "NodeSocketColor", (1.0, 0.32, 0.04, 1) if tint else (0.15, 1.0, 0.35, 1), panel=pl)
    if tint: _sock(ng, "Teinte corps", "NodeSocketColor", tint, panel=ps)
    _sock(ng, "Force lumière", "NodeSocketFloat", (0.0 if tint else 3.0) if E else 0.0, 0, 50, pl)
    if M: _sock(ng, "Force noyau", "NodeSocketFloat", 6.0, 0, 50, pl)
    _sock(ng, "Rugosité", "NodeSocketFloat", 0.38, 0, 1, ps, True); _sock(ng, "Métal", "NodeSocketFloat", 0.0, 0, 1, ps, True)
    _sock(ng, "BSDF", "NodeSocketShader", out=True)
    uv = _uv(ng, -1300, 0)
    b = ng.nodes.new("ShaderNodeBsdfPrincipled"); b.location = (400, 0); b.name = "Balle"
    tD = _tex(ng, uv, D, True, -1000, 300, "Diffuse")
    if D and tint:
        mt = ng.nodes.new("ShaderNodeMix"); mt.data_type = "RGBA"; mt.blend_type = "MULTIPLY"; mt.location = (0, 300); mt.inputs["Factor"].default_value = 1.0
        ng.links.new(tD.outputs["Color"], mt.inputs[6]); ng.links.new(gi.outputs["Teinte corps"], mt.inputs[7]); ng.links.new(mt.outputs[2], b.inputs["Base Color"])
    elif D: ng.links.new(tD.outputs["Color"], b.inputs["Base Color"])
    else: b.inputs["Base Color"].default_value = (0.6, 0.6, 0.6, 1)
    gn = _group(ng, "RL | Normale DXT5nm", -650, -150)
    if N:
        tN = _tex(ng, uv, N, False, -1000, -150, "Normale")
        ng.links.new(tN.outputs["Color"], gn.inputs["Couleur"]); ng.links.new(tN.outputs["Alpha"], gn.inputs["Alpha"])
        ng.links.new(gn.outputs["Normale"], b.inputs["Normal"])
    if E:
        tE = _tex(ng, uv, E, False, -1000, -600, "Émission (masque)")
        me = ng.nodes.new("ShaderNodeMix"); me.data_type = "RGBA"; me.blend_type = "MULTIPLY"; me.location = (0, -450); me.inputs["Factor"].default_value = 1.0
        ng.links.new(tE.outputs["Color"], me.inputs[6]); ng.links.new(gi.outputs["Couleur lumière"], me.inputs[7])
        out = me.outputs[2]
        if M:   # noyau lumineux : canal rouge du masque RGB
            tM = _tex(ng, uv, M, False, -1000, -900, "Masque noyau")
            sp = ng.nodes.new("ShaderNodeSeparateColor"); sp.location = (-650, -900); ng.links.new(tM.outputs["Color"], sp.inputs["Color"])
            mc = ng.nodes.new("ShaderNodeMix"); mc.data_type = "RGBA"; mc.blend_type = "MULTIPLY"; mc.location = (-300, -900); mc.inputs["Factor"].default_value = 1.0
            ng.links.new(sp.outputs["Red"], mc.inputs[6]); ng.links.new(gi.outputs["Couleur lumière"], mc.inputs[7])
            mk = ng.nodes.new("ShaderNodeMix"); mk.data_type = "RGBA"; mk.blend_type = "MULTIPLY"; mk.location = (-150, -900); mk.inputs["Factor"].default_value = 1.0
            ng.links.new(mc.outputs[2], mk.inputs[6]); ng.links.new(gi.outputs["Force noyau"], mk.inputs[7])
            ma = ng.nodes.new("ShaderNodeMix"); ma.data_type = "RGBA"; ma.blend_type = "ADD"; ma.location = (200, -600); ma.inputs["Factor"].default_value = 1.0
            ml = ng.nodes.new("ShaderNodeMix"); ml.data_type = "RGBA"; ml.blend_type = "MULTIPLY"; ml.location = (0, -700); ml.inputs["Factor"].default_value = 1.0
            ng.links.new(me.outputs[2], ml.inputs[6]); ng.links.new(gi.outputs["Force lumière"], ml.inputs[7])
            ng.links.new(ml.outputs[2], ma.inputs[6]); ng.links.new(mk.outputs[2], ma.inputs[7]); out = ma.outputs[2]
        ng.links.new(out, b.inputs["Emission Color"])
        if M: b.inputs["Emission Strength"].default_value = 1.0
        else: ng.links.new(gi.outputs["Force lumière"], b.inputs["Emission Strength"])
    ng.links.new(gi.outputs["Rugosité"], b.inputs["Roughness"]); ng.links.new(gi.outputs["Métal"], b.inputs["Metallic"])
    go.location = (800, 0); ng.links.new(b.outputs["BSDF"], go.inputs["BSDF"])
    return ng

resultats = []
for nom, code, mesh, d, n, e in BALLES:
    pskx = os.path.join(MESHD, mesh + ".pskx")
    if not os.path.exists(pskx): resultats.append({"code": code, "etat": "mesh absent"}); continue
    bpy.ops.wm.read_factory_settings(use_empty=True)
    build_groups()
    label = re.sub(r'[<>:"/\\|?*]', "", "%s (%s)" % (nom, code)); dossier = os.path.join(SORTIE, label); os.makedirs(dossier, exist_ok=True)
    P, W, F, nmat, _ = lire_psk(pskx)
    me = mesh_depuis_psk(nom, P, W, F, nmat)
    D, N, E = png(d, dossier + r"\textures", True), png(n, dossier + r"\textures", False), png(e, dossier + r"\textures", False)
    defb = code in ("DefaultBall", "GodBall")
    M = png("Ball_Default00_RGB", dossier + "\\textures", False) if defb else None
    mat = un_panneau("RL Balle", groupe_balle("RL " + code, D, N, E, M, (0.95, 0.86, 0.58, 1) if defb else None), "%s | Balle" % label)
    for _ in range(max(nmat, 1)): me.materials.append(mat)
    obj = bpy.data.objects.new(nom, me)
    coll = bpy.data.collections.new(label); bpy.context.scene.collection.children.link(coll); coll.objects.link(obj)
    coll.asset_mark()
    try: coll.asset_data.description = "Balle Rocket League : %s" % nom; coll.asset_data.tags.new("Rocket League")
    except Exception: pass
    cible = os.path.join(dossier, label + ".blend")
    bpy.ops.wm.save_as_mainfile(filepath=cible)
    try: bpy.ops.file.make_paths_relative()
    except Exception: pass
    bpy.ops.wm.save_mainfile()
    resultats.append({"code": code, "nom": nom, "etat": "ok", "fichier": cible, "diffuse": bool(D), "normale": bool(N), "emission": bool(E), "sommets": len(P)})
print("RAPPORT_BALLES " + json.dumps(resultats, ensure_ascii=False))
