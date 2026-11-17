"""Reconstruit les materiaux de la BMW 1 Series RLE autour des groupes « RL | ... » (rl_shader_groups.py).
Les valeurs actuelles (couleurs de peinture/decal, numero de decalcomanie, forces des lumieres...) sont relues avant
de vider les materiaux, donc rien de ce que l'utilisateur a regle n'est perdu.
Pre-requis : exec(rl_shader_groups.py) deja fait, groupes construits (build_groups())."""
import bpy

BLEU_GROUPE = (0.20, 0.32, 0.45)

def _find(nt, name, default=None):
    return nt.nodes.get(name) if nt and name in nt.nodes else default

def _mat_reset(name):
    m = bpy.data.materials.get(name)
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial"); out.name = out.label = "Sortie"
    return m, nt, out

def _group(nt, gname, x, y, label=None, width=260):
    g = nt.nodes.new("ShaderNodeGroup"); g.node_tree = bpy.data.node_groups[gname]
    g.location = (x, y); g.width = width; g.label = label or gname.replace("RL | ", "")
    g.use_custom_color = True; g.color = BLEU_GROUPE; return g

def _tex(nt, uv, image, srgb, x, y, label):
    t = nt.nodes.new("ShaderNodeTexImage"); t.image = image; t.location = (x, y); t.label = label; t.width = 240
    t.extension = "REPEAT"
    if image is not None:
        image.alpha_mode = "CHANNEL_PACKED"; image.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
    nt.links.new(uv.outputs["UV"], t.inputs["Vector"]); return t

def _uv(nt, x, y):
    u = nt.nodes.new("ShaderNodeUVMap"); u.uv_map = "UVMap"; u.location = (x, y); u.label = "UV"; return u

def _val(s):
    return tuple(s.default_value) if hasattr(s.default_value, "__len__") else s.default_value

def build_bmw_materials():
    D = bpy.data
    # ---------------- relecture de l'etat actuel ----------------
    ch = D.materials["RL Chassis"].node_tree
    car = D.materials["RL Carrosserie (peinture)"].node_tree
    pb = D.materials["RL Pare-brise"].node_tree
    vi = D.materials["RL Vitres"].node_tree
    ja = D.materials["RL Jante"].node_tree
    pn = D.materials["RL Pneu"].node_tree
    ga = D.materials["RL Garnitures"].node_tree

    S = {}
    pr = next(n for n in ch.nodes if n.type == "BSDF_PRINCIPLED")
    S["ch_metal"], S["ch_rough"] = pr.inputs["Metallic"].default_value, pr.inputs["Roughness"].default_value
    S["ch_img"] = {k: _find(ch, n).image for k, n in (("D", "Image Texture"), ("N", "Image Texture.001"), ("M", "LUM_Masques"))}
    S["ch_ph_col"] = tuple(_find(ch, "LUM_Couleur_phares").outputs[0].default_value)
    S["ch_ar_col"] = tuple(_find(ch, "LUM_Couleur_arriere").outputs[0].default_value)
    S["ch_ph_f"] = _find(ch, "LUM_Force_phares").inputs[1].default_value
    S["ch_ar_f"] = _find(ch, "LUM_Force_arriere").inputs[1].default_value

    cp = next(n for n in car.nodes if n.type == "BSDF_PRINCIPLED")
    S["car_metal"] = cp.inputs["Metallic"].default_value; S["car_coat"] = cp.inputs["Coat Weight"].default_value
    S["car_coatr"] = cp.inputs["Coat Roughness"].default_value
    S["car_img"] = {k: _find(car, n).image for k, n in (("D", "Image Texture"), ("M", "Image Texture.001"), ("N", "Image Texture.002"))}
    nm = next((n for n in car.nodes if n.type == "NORMAL_MAP"), None)
    S["car_nstr"] = nm.inputs["Strength"].default_value if nm else 0.0
    S["paint"] = tuple(_find(car, "Color").outputs[0].default_value)
    S["grey"] = tuple(_find(car, "DEC_gris8").outputs[0].default_value) if _find(car, "DEC_gris8") else (0.166, 0.166, 0.166, 1)
    S["decal_num"] = int(round(_find(car, "DECALCOMANIE").outputs[0].default_value)) if _find(car, "DECALCOMANIE") else 1
    S["dcol"] = {i: tuple(_find(car, "DEC_couleur_%d" % i).outputs[0].default_value) for i in (1, 2, 3, 4) if _find(car, "DEC_couleur_%d" % i)}
    S["dimg"] = {k: _find(car, k).image for k in ("DEC_img_1", "DEC_img_2", "DEC_img_3", "DEC_img_4", "DEC_img_5", "DEC_img_6",
                                                  "DEC_img_7", "DEC_masque_7", "DEC_img_9", "DEC_masque_9") if _find(car, k)}

    def glass_tint(nt):
        g = next((n for n in nt.nodes if n.type == "BSDF_GLASS"), None)
        return tuple(g.inputs["Color"].default_value) if g else (0.85, 0.88, 0.97, 1.0)
    S["pb_tint"], S["vi_tint"] = glass_tint(pb), glass_tint(vi)
    S["pb_op"] = _find(pb, "VIT_opacite").outputs[0].default_value if _find(pb, "VIT_opacite") else 1.0
    jp = next(n for n in ja.nodes if n.type == "BSDF_PRINCIPLED")
    S["ja_img"] = next(n.image for n in ja.nodes if n.type == "TEX_IMAGE")
    S["ja_metal"], S["ja_rough"] = jp.inputs["Metallic"].default_value, jp.inputs["Roughness"].default_value
    pp = next(n for n in pn.nodes if n.type == "BSDF_PRINCIPLED"); gp = next(n for n in ga.nodes if n.type == "BSDF_PRINCIPLED")
    S["pn"] = (tuple(pp.inputs["Base Color"].default_value), pp.inputs["Roughness"].default_value)
    S["ga"] = (tuple(gp.inputs["Base Color"].default_value), gp.inputs["Roughness"].default_value)

    # ---------------- RL Chassis ----------------
    m, nt, out = _mat_reset("RL Chassis")
    uv = _uv(nt, -1100, 0)
    tD = _tex(nt, uv, S["ch_img"]["D"], True, -820, 350, "Diffuse")
    tN = _tex(nt, uv, S["ch_img"]["N"], False, -820, -50, "Normale")
    tM = _tex(nt, uv, S["ch_img"]["M"], False, -820, -450, "Masques (lumières)")
    gn = _group(nt, "RL | Normale DXT5nm", -480, -50)
    gc = _group(nt, "RL | Châssis", -120, 100, width=300)
    nt.links.new(tN.outputs["Color"], gn.inputs["Couleur"]); nt.links.new(tN.outputs["Alpha"], gn.inputs["Alpha"])
    nt.links.new(tD.outputs["Color"], gc.inputs["Diffuse"]); nt.links.new(tM.outputs["Color"], gc.inputs[1])
    nt.links.new(gn.outputs["Normale"], gc.inputs["Normale"])
    gc.inputs["Couleur phares"].default_value = S["ch_ph_col"]; gc.inputs["Force phares"].default_value = S["ch_ph_f"]
    gc.inputs["Couleur feux arrière"].default_value = S["ch_ar_col"]; gc.inputs["Force feux arrière"].default_value = S["ch_ar_f"]
    gc.inputs["Métal"].default_value = S["ch_metal"]; gc.inputs["Rugosité"].default_value = S["ch_rough"]
    out.location = (300, 100); nt.links.new(gc.outputs["BSDF"], out.inputs["Surface"])

    # ---------------- RL Carrosserie (peinture) ----------------
    m, nt, out = _mat_reset("RL Carrosserie (peinture)")
    uv = _uv(nt, -1900, 0)
    tD = _tex(nt, uv, S["car_img"]["D"], True, -1500, 500, "Diffuse")
    tM = _tex(nt, uv, S["car_img"]["M"], False, -1500, 200, "Masques (R = zone peinte)")
    tN = _tex(nt, uv, S["car_img"]["N"], False, -1500, -150, "Normale")
    gn = _group(nt, "RL | Normale DXT5nm", -1100, -150); gn.inputs["Force"].default_value = S["car_nstr"]
    nt.links.new(tN.outputs["Color"], gn.inputs["Couleur"]); nt.links.new(tN.outputs["Alpha"], gn.inputs["Alpha"])
    cpaint = nt.nodes.new("ShaderNodeRGB"); cpaint.name = cpaint.label = "Couleur peinture"; cpaint.location = (-1500, 900)
    cpaint.outputs[0].default_value = S["paint"]
    cgrey = nt.nodes.new("ShaderNodeRGB"); cgrey.name = cgrey.label = "Peinture n°8 (Skyscraper Grey)"; cgrey.location = (-1500, 780)
    cgrey.outputs[0].default_value = S["grey"]
    sel = _group(nt, "RL | Sélecteur décal", -1100, 1250, "DÉCALCOMANIE (entier 0 à 9)", 280)
    sel.inputs[0].default_value = S["decal_num"]; sel.name = "DECALCOMANIE"
    pmix = nt.nodes.new("ShaderNodeMix"); pmix.data_type = "RGBA"; pmix.name = pmix.label = "Peinture / gris n°8"; pmix.location = (-1100, 850)
    nt.links.new(sel.outputs["Décal 8"], pmix.inputs["Factor"]); nt.links.new(cpaint.outputs[0], pmix.inputs[6]); nt.links.new(cgrey.outputs[0], pmix.inputs[7])
    gp = _group(nt, "RL | Peinture", -700, 450)
    nt.links.new(tD.outputs["Color"], gp.inputs["Diffuse"]); nt.links.new(tM.outputs["Color"], gp.inputs[1]); nt.links.new(pmix.outputs[2], gp.inputs["Peinture"])
    prev = gp.outputs["Couleur"]
    ids = [1, 2, 3, 4, 5, 6, 7, 9]
    for k, i in enumerate(ids):
        y = 1050 - k * 360
        gd = _group(nt, "RL | Décal", -150, y, "Décal %d" % i, 240)
        nt.links.new(prev, gd.inputs["Base"]); nt.links.new(sel.outputs["Décal %d" % i], gd.inputs["Actif"])
        if i in (1, 2, 3, 4):
            t = _tex(nt, uv, S["dimg"]["DEC_img_%d" % i], False, -560, y, "Décal %d (forme = alpha)" % i)
            c = nt.nodes.new("ShaderNodeRGB"); c.name = c.label = "Couleur décal %d" % i; c.location = (-560, y - 230)
            c.outputs[0].default_value = S["dcol"].get(i, (1, 1, 1, 1))
            nt.links.new(c.outputs[0], gd.inputs["Couleur du décal"]); nt.links.new(t.outputs["Alpha"], gd.inputs["Forme"])
        elif i in (5, 6):
            t = _tex(nt, uv, S["dimg"]["DEC_img_%d" % i], True, -560, y, "Décal %d (couleur + alpha)" % i)
            nt.links.new(t.outputs["Color"], gd.inputs["Couleur du décal"]); nt.links.new(t.outputs["Alpha"], gd.inputs["Forme"])
        else:
            t = _tex(nt, uv, S["dimg"]["DEC_img_%d" % i], True, -560, y, "Décal %d (couleur)" % i)
            mk = _tex(nt, uv, S["dimg"]["DEC_masque_%d" % i], False, -560, y - 250, "Décal %d (masque)" % i)
            sp = nt.nodes.new("ShaderNodeSeparateColor"); sp.location = (-300, y - 250); sp.label = "R du masque"
            nt.links.new(mk.outputs["Color"], sp.inputs["Color"])
            nt.links.new(t.outputs["Color"], gd.inputs["Couleur du décal"]); nt.links.new(sp.outputs["Red"], gd.inputs["Forme"])
        prev = gd.outputs["Couleur"]
    gb = _group(nt, "RL | Carrosserie", 350, 450, width=300)
    nt.links.new(prev, gb.inputs["Couleur"]); nt.links.new(tM.outputs["Color"], gb.inputs[1]); nt.links.new(gn.outputs["Normale"], gb.inputs["Normale"])
    gb.inputs["Métal"].default_value = S["car_metal"]; gb.inputs["Vernis"].default_value = S["car_coat"]; gb.inputs["Rugosité vernis"].default_value = S["car_coatr"]
    out.location = (750, 450); nt.links.new(gb.outputs["BSDF"], out.inputs["Surface"])

    # ---------------- verres ----------------
    for name, tint, op in (("RL Pare-brise", S["pb_tint"], S["pb_op"]), ("RL Vitres", S["vi_tint"], 0.0)):
        m, nt, out = _mat_reset(name)
        g = _group(nt, "RL | Verre", -100, 0)
        g.inputs["Teinte"].default_value = tint; g.inputs[1].default_value = op
        out.location = (250, 0); nt.links.new(g.outputs["Shader"], out.inputs["Surface"])

    # ---------------- jante ----------------
    m, nt, out = _mat_reset("RL Jante")
    uv = _uv(nt, -800, 0); t = _tex(nt, uv, S["ja_img"], True, -520, 0, "Diffuse jante")
    g = _group(nt, "RL | Jante", -150, 0); nt.links.new(t.outputs["Color"], g.inputs["Diffuse"])
    g.inputs["Métal"].default_value = S["ja_metal"]; g.inputs["Rugosité"].default_value = S["ja_rough"]
    out.location = (200, 0); nt.links.new(g.outputs["BSDF"], out.inputs["Surface"])

    # ---------------- pneu et garnitures ----------------
    for name, (col, ro) in (("RL Pneu", S["pn"]), ("RL Garnitures", S["ga"])):
        m, nt, out = _mat_reset(name)
        g = _group(nt, "RL | Uni (pneu, plastique)", -100, 0)
        g.inputs["Couleur"].default_value = col; g.inputs["Rugosité"].default_value = ro
        out.location = (250, 0); nt.links.new(g.outputs["BSDF"], out.inputs["Surface"])
    return {"decal_conserve": S["decal_num"], "peinture_conservee": S["paint"]}
