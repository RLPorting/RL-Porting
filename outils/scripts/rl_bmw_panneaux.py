"""BMW 1 Series RLE : UN SEUL PANNEAU par materiau (comme les voitures FTN).
Chaque materiau = 1 noeud groupe « RL BMW 1 Series RLE | ... » + la sortie. Les textures et le detail des decalcos
sont caches DANS le groupe ; dehors il ne reste que des reglages ranges en sections.
Pre-requis : exec(rl_shader_groups.py) et exec(rl_bmw_materials.py) (pour _group/_tex/_uv/_mat_reset), groupes « RL | ... » presents."""
import bpy

P = "RL BMW 1 Series RLE | "

def _grp_node_by_tree(nt, tree_name):
    return next((n for n in nt.nodes if n.type == "GROUP" and n.node_tree and n.node_tree.name == tree_name), None)

def _new_car_group(name):
    old = bpy.data.node_groups.get(name)
    if old is not None:
        bpy.data.node_groups.remove(old)
    ng = bpy.data.node_groups.new(name, "ShaderNodeTree")
    gi = ng.nodes.new("NodeGroupInput"); gi.location = (-2400, 0)
    go = ng.nodes.new("NodeGroupOutput"); go.location = (1400, 450)
    return ng, gi, go

def _sock(ng, name, stype, default=None, lo=None, hi=None, panel=None, factor=False, out=False):
    it = ng.interface.new_socket(name=name, in_out="OUTPUT" if out else "INPUT", socket_type=stype, parent=panel)
    if default is not None:
        try: it.default_value = default
        except Exception: pass
    if lo is not None: it.min_value = lo
    if hi is not None: it.max_value = hi
    if factor: it.subtype = "FACTOR"
    return it

IMG = bpy.data.images

def build_bmw_panneaux():
    D = bpy.data
    S = {}
    # ---------- relecture des reglages actuels (rien n'est perdu) ----------
    car = D.materials["RL Carrosserie (peinture)"].node_tree
    sel = car.nodes.get("DECALCOMANIE")
    S["num"] = int(sel.inputs[0].default_value) if sel else 3
    S["paint"] = tuple(car.nodes["Couleur peinture"].outputs[0].default_value) if "Couleur peinture" in car.nodes else (0.004, 0.004, 0.004, 1)
    gk = car.nodes.get("Peinture n°8 (Skyscraper Grey)")
    S["grey"] = tuple(gk.outputs[0].default_value) if gk else (0.166, 0.166, 0.166, 1)
    S["dcol"] = {i: tuple(car.nodes["Couleur décal %d" % i].outputs[0].default_value) if ("Couleur décal %d" % i) in car.nodes else (1, 1, 1, 1) for i in (1, 2, 3, 4)}
    gcar = _grp_node_by_tree(car, "RL | Carrosserie")
    if gcar is not None:
        S["metal"], S["vernis"], S["vernis_r"] = gcar.inputs["Métal"].default_value, gcar.inputs["Vernis"].default_value, gcar.inputs["Rugosité vernis"].default_value
        S["r_peint"], S["r_hors"] = gcar.inputs["Rugosité peinture"].default_value, gcar.inputs["Rugosité hors peinture"].default_value
    else:
        S["metal"], S["vernis"], S["vernis_r"], S["r_peint"], S["r_hors"] = 0.35, 0.7, 0.05, 0.22, 0.55
    gn = _grp_node_by_tree(car, "RL | Normale DXT5nm")
    S["nforce"] = gn.inputs["Force"].default_value if gn else 0.0
    ch = D.materials["RL Chassis"].node_tree
    gc = _grp_node_by_tree(ch, "RL | Châssis")
    S["ch"] = {k: (tuple(gc.inputs[k].default_value) if hasattr(gc.inputs[k].default_value, "__len__") else gc.inputs[k].default_value)
               for k in ("Couleur phares", "Force phares", "Couleur feux arrière", "Force feux arrière", "Métal", "Rugosité")}
    ja = D.materials["RL Jante"].node_tree
    gj = _grp_node_by_tree(ja, "RL | Jante")
    S["ja"] = (gj.inputs["Métal"].default_value, gj.inputs["Rugosité"].default_value)

    # ================= CARROSSERIE =================
    ng, gi, go = _new_car_group(P + "Carrosserie")
    p_dec = ng.interface.new_panel("Décalcomanies")
    p_pei = ng.interface.new_panel("Peinture")
    p_rel = ng.interface.new_panel("Relief")
    _sock(ng, "Décalcomanie (0 = aucune, 1 à 9)", "NodeSocketInt", S["num"], 0, 9, p_dec)
    names_dec = {1: "Couleur Flames (1)", 2: "Couleur Lightning (2)", 3: "Couleur Stripes (3)", 4: "Couleur Wings (4)"}
    for i in (1, 2, 3, 4): _sock(ng, names_dec[i], "NodeSocketColor", S["dcol"][i], panel=p_dec)
    _sock(ng, "Peinture n°8 (Skyscraper Grey)", "NodeSocketColor", S["grey"], panel=p_dec)
    _sock(ng, "Couleur peinture", "NodeSocketColor", S["paint"], panel=p_pei)
    _sock(ng, "Métal", "NodeSocketFloat", S["metal"], 0, 1, p_pei, True)
    _sock(ng, "Vernis", "NodeSocketFloat", S["vernis"], 0, 1, p_pei, True)
    _sock(ng, "Rugosité vernis", "NodeSocketFloat", S["vernis_r"], 0, 1, p_pei, True)
    _sock(ng, "Rugosité peinture", "NodeSocketFloat", S["r_peint"], 0, 1, p_pei, True)
    _sock(ng, "Rugosité hors peinture", "NodeSocketFloat", S["r_hors"], 0, 1, p_pei, True)
    _sock(ng, "Force du relief", "NodeSocketFloat", S["nforce"], 0, 5, p_rel)
    _sock(ng, "BSDF", "NodeSocketShader", out=True)

    uv = _uv(ng, -2100, 0)
    tD = _tex(ng, uv, IMG["Body_Bober_T2_D.tga"], True, -1800, 500, "Diffuse")
    tM = _tex(ng, uv, IMG["Body_Bober_T2_Blankskin.tga"], False, -1800, 200, "Masques (R = zone peinte)")
    tN = _tex(ng, uv, IMG["body_bober_t2_n.tga"], False, -1800, -150, "Normale")
    gnor = _group(ng, "RL | Normale DXT5nm", -1450, -150)
    ng.links.new(gi.outputs["Force du relief"], gnor.inputs["Force"])
    ng.links.new(tN.outputs["Color"], gnor.inputs["Couleur"]); ng.links.new(tN.outputs["Alpha"], gnor.inputs["Alpha"])
    sg = _group(ng, "RL | Sélecteur décal", -1450, 1250, "Sélecteur", 280)
    ng.links.new(gi.outputs["Décalcomanie (0 = aucune, 1 à 9)"], sg.inputs[0])
    pmix = ng.nodes.new("ShaderNodeMix"); pmix.data_type = "RGBA"; pmix.label = "Peinture / gris n°8"; pmix.location = (-1450, 850)
    ng.links.new(sg.outputs["Décal 8"], pmix.inputs["Factor"])
    ng.links.new(gi.outputs["Couleur peinture"], pmix.inputs[6]); ng.links.new(gi.outputs["Peinture n°8 (Skyscraper Grey)"], pmix.inputs[7])
    gp = _group(ng, "RL | Peinture", -1050, 450)
    ng.links.new(tD.outputs["Color"], gp.inputs["Diffuse"]); ng.links.new(tM.outputs["Color"], gp.inputs[1]); ng.links.new(pmix.outputs[2], gp.inputs["Peinture"])
    prev = gp.outputs["Couleur"]
    dimgs = {1: "Skin_Bober_Flames_T2_RGB.tga", 2: "Skin_Bober_Lightning_T2_RGB.tga", 3: "Skin_Bober_Stripes_T2_RGB.tga", 4: "Skin_Bober_Wings_T2_RGB.tga",
             5: "Skin_Bober_Livery1_T2_D.tga", 6: "Skin_Bober_T2_Livery2_D.tga", 7: "Skin_Bober_T2_Livery3_D.tga", 9: "Skin_Bober_Livery5_T2_D.tga"}
    masks = {7: "Skin_Bober_T2_Livery3_RGB.tga", 9: "Skin_Bober_Livery5_T2_RGB.tga"}
    for k, i in enumerate([1, 2, 3, 4, 5, 6, 7, 9]):
        y = 1050 - k * 360
        gd = _group(ng, "RL | Décal", -500, y, "Décal %d" % i, 240)
        ng.links.new(prev, gd.inputs["Base"]); ng.links.new(sg.outputs["Décal %d" % i], gd.inputs["Actif"])
        if i <= 4:
            t = _tex(ng, uv, IMG[dimgs[i]], False, -900, y, "Décal %d (forme = alpha)" % i)
            ng.links.new(gi.outputs[names_dec[i]], gd.inputs["Couleur du décal"]); ng.links.new(t.outputs["Alpha"], gd.inputs["Forme"])
        elif i in (5, 6):
            t = _tex(ng, uv, IMG[dimgs[i]], True, -900, y, "Décal %d (couleur + alpha)" % i)
            ng.links.new(t.outputs["Color"], gd.inputs["Couleur du décal"]); ng.links.new(t.outputs["Alpha"], gd.inputs["Forme"])
        else:
            t = _tex(ng, uv, IMG[dimgs[i]], True, -900, y, "Décal %d (couleur)" % i)
            mk = _tex(ng, uv, IMG[masks[i]], False, -900, y - 250, "Décal %d (masque)" % i)
            sp = ng.nodes.new("ShaderNodeSeparateColor"); sp.location = (-650, y - 250); sp.label = "R du masque"
            ng.links.new(mk.outputs["Color"], sp.inputs["Color"])
            ng.links.new(t.outputs["Color"], gd.inputs["Couleur du décal"]); ng.links.new(sp.outputs["Red"], gd.inputs["Forme"])
        prev = gd.outputs["Couleur"]
    gb = _group(ng, "RL | Carrosserie", 450, 450, width=300)
    ng.links.new(prev, gb.inputs["Couleur"]); ng.links.new(tM.outputs["Color"], gb.inputs[1]); ng.links.new(gnor.outputs["Normale"], gb.inputs["Normale"])
    for a, b in (("Métal", "Métal"), ("Vernis", "Vernis"), ("Rugosité vernis", "Rugosité vernis"), ("Rugosité peinture", "Rugosité peinture"), ("Rugosité hors peinture", "Rugosité hors peinture")):
        ng.links.new(gi.outputs[a], gb.inputs[b])
    go.location = (900, 450); ng.links.new(gb.outputs["BSDF"], go.inputs["BSDF"])
    g_car = ng

    # ================= CHASSIS =================
    ng, gi, go = _new_car_group(P + "Châssis")
    p_lum = ng.interface.new_panel("Lumières"); p_sur = ng.interface.new_panel("Surface")
    _sock(ng, "Couleur phares", "NodeSocketColor", S["ch"]["Couleur phares"], panel=p_lum)
    _sock(ng, "Force phares", "NodeSocketFloat", S["ch"]["Force phares"], 0, 50, p_lum)
    _sock(ng, "Couleur feux arrière", "NodeSocketColor", S["ch"]["Couleur feux arrière"], panel=p_lum)
    _sock(ng, "Force feux arrière", "NodeSocketFloat", S["ch"]["Force feux arrière"], 0, 50, p_lum)
    _sock(ng, "Métal", "NodeSocketFloat", S["ch"]["Métal"], 0, 1, p_sur, True)
    _sock(ng, "Rugosité", "NodeSocketFloat", S["ch"]["Rugosité"], 0, 1, p_sur, True)
    _sock(ng, "BSDF", "NodeSocketShader", out=True)
    uv = _uv(ng, -1300, 0)
    tD = _tex(ng, uv, IMG["Chassis_Bober_D.tga"], True, -1000, 350, "Diffuse")
    tN = _tex(ng, uv, IMG["Chassis_Bober_N.tga"], False, -1000, -50, "Normale")
    tM = _tex(ng, uv, IMG["Chassis_Bober_RGB.tga"], False, -1000, -450, "Masques (lumières)")
    gnor = _group(ng, "RL | Normale DXT5nm", -650, -50)
    ng.links.new(tN.outputs["Color"], gnor.inputs["Couleur"]); ng.links.new(tN.outputs["Alpha"], gnor.inputs["Alpha"])
    gcc = _group(ng, "RL | Châssis", -250, 100, width=300)
    ng.links.new(tD.outputs["Color"], gcc.inputs["Diffuse"]); ng.links.new(tM.outputs["Color"], gcc.inputs[1]); ng.links.new(gnor.outputs["Normale"], gcc.inputs["Normale"])
    for k in ("Couleur phares", "Force phares", "Couleur feux arrière", "Force feux arrière", "Métal", "Rugosité"):
        ng.links.new(gi.outputs[k], gcc.inputs[k])
    go.location = (250, 100); ng.links.new(gcc.outputs["BSDF"], go.inputs["BSDF"])
    g_ch = ng

    # ================= JANTE =================
    ng, gi, go = _new_car_group(P + "Jante")
    _sock(ng, "Métal", "NodeSocketFloat", S["ja"][0], 0, 1, None, True)
    _sock(ng, "Rugosité", "NodeSocketFloat", S["ja"][1], 0, 1, None, True)
    _sock(ng, "BSDF", "NodeSocketShader", out=True)
    uv = _uv(ng, -800, 0); t = _tex(ng, uv, IMG["RLWH162_D.tga"], True, -520, 0, "Diffuse jante")
    gj2 = _group(ng, "RL | Jante", -150, 0); ng.links.new(t.outputs["Color"], gj2.inputs["Diffuse"])
    ng.links.new(gi.outputs["Métal"], gj2.inputs["Métal"]); ng.links.new(gi.outputs["Rugosité"], gj2.inputs["Rugosité"])
    go.location = (200, 0); ng.links.new(gj2.outputs["BSDF"], go.inputs["BSDF"])
    g_ja = ng

    # ================= MATERIAUX : 1 panneau + sortie =================
    def un_panneau(matname, group, label):
        m, nt, out = _mat_reset(matname)
        g = nt.nodes.new("ShaderNodeGroup"); g.node_tree = group; g.name = "Panneau"; g.label = label
        g.location = (-200, 0); g.width = 340; g.use_custom_color = True; g.color = BLEU_GROUPE
        out.location = (250, 0); nt.links.new(g.outputs["BSDF"], out.inputs["Surface"])
        return g
    un_panneau("RL Carrosserie (peinture)", g_car, "BMW 1 Series RLE | Carrosserie")
    un_panneau("RL Chassis", g_ch, "BMW 1 Series RLE | Châssis")
    un_panneau("RL Jante", g_ja, "BMW 1 Series RLE | Jante")
    return {"groupes": [g.name for g in (g_car, g_ch, g_ja)], "decal": S["num"]}
