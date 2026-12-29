"""Rig « os du jeu » d'une voiture Rocket League (validé sur l'Octane le 2026-11-22).
Utilisation dans Blender :  exec(open(r"...\\rig_os_du_jeu.py", encoding="utf-8").read());  rapport = monter_rig(corps, chemin_psk)
  - squelette du jeu (REFSKELT du .psk) + poids du jeu (RAWWEIGHTS, sommet i = point i du .psk), modificateur Armature en premier ;
  - roues (objets « Roue_* » ou propriété « rl_roue ») accrochées à l'os *_Disc_jnt (sinon *_WheelTranslation_jnt) ;
  - propriétés sur le squelette : Braquage (°, + = gauche), Rotation roues (tours), Suspension FL/FR/BL/BR (cm), Roues au sol (0/1),
    Frein, Boost (0..1) ;
  - caisse (chassis_jnt) : hauteur / roulis / tangage par plan moyen des 4 suspensions ; bras (axleShaft) suivant l'écart caisse-roue ;
    amortisseurs (Shock_A / Shock_B) en Damped Track l'un vers l'autre, sans boucle (voir CIBLE) ;
  - lumières : dans le groupe de châssis, case « Lumières automatiques (rig) » (cochée = Frein / Boost, décochée = les Force du panneau).
animer(squelette) crée l'animation d'essai (10 s : départ, virages, freinage, saut, réception, bosses)."""
import bpy, struct, math
from mathutils import Matrix, Quaternion, Vector

COINS = ("FL", "FR", "BL", "BR")
CIBLE = "_Shock_B_cible"          # 2026-12-29 : os vide, même place et même parent que Shock_B. Shock_A le vise au lieu de viser Shock_B, qui vise lui-même Shock_A :
#                                   cette boucle, Blender la coupait au hasard, et le bas de chaque amortisseur visait la place que le haut avait à l'image d'avant


def _rapide():
    """rl_calcul (numpy, mêmes nombres au bit près) si l'appelant a mis RL_RAPIDE (construire_voiture.py) ; sinon None = boucles d'origine"""
    if not globals().get("RL_RAPIDE"): return None
    try:
        import sys
        sc = globals().get("SC_RAPIDE")
        if sc and sc not in sys.path: sys.path.insert(0, sc)
        import rl_calcul
        return rl_calcul
    except Exception as e:
        print("calcul rapide indisponible :", e); return None


def lire_psk(chemin):
    dd = open(chemin, "rb").read(); ps = 0; ch = {}
    while ps + 32 <= len(dd):
        nm = dd[ps:ps + 20].split(b"\0")[0].decode("ascii", "replace"); fl, sz, ct = struct.unpack_from("<iii", dd, ps + 20); ps += 32; ch[nm] = (ps, sz, ct); ps += sz * ct
    o, s, c = ch["PNTS0000"]; pts = [Vector(struct.unpack_from("<3f", dd, o + i * 12)) for i in range(c)]
    o, s, c = ch["REFSKELT"]; os_ = []
    for i in range(c):
        b = dd[o + i * s:o + (i + 1) * s]; nom = b[:64].split(b"\0")[0].decode(); par = struct.unpack_from("<i", b, 72)[0]
        qx, qy, qz, qw = struct.unpack_from("<4f", b, 76); px, py, pz = struct.unpack_from("<3f", b, 92)
        q = Quaternion((qw, qx, qy, qz)); q = q if i == 0 else q.conjugated()          # convention PSK : rotations des os enfants inversées
        os_.append((nom, par, q, Vector((px, py, pz))))
    o, s, c = ch["RAWWEIGHTS"]; poids = [struct.unpack_from("<fii", dd, o + k * s) for k in range(c)]
    return pts, os_, poids


def _drv(pb, bone, chemin, idx, expr, arm, variables):
    pb[bone].driver_remove(chemin, idx)
    d = pb[bone].driver_add(chemin, idx).driver; d.type = "SCRIPTED"; d.expression = expr
    for nom, prop in variables:
        v = d.variables.new(); v.name = nom; v.type = "SINGLE_PROP"; v.targets[0].id = arm; v.targets[0].data_path = '["%s"]' % prop
    return d


def _prop(arm, n, v, mn, mx, desc):
    arm[n] = v; ui = arm.id_properties_ui(n); ui.update(min=mn, max=mx, soft_min=mn, soft_max=mx, description=desc)


def _regle(arm, **kw):
    for k in ("Suspension FL", "Suspension FR", "Suspension BL", "Suspension BR", "Braquage", "Rotation roues"): arm[k] = 0.0
    arm["Roues au sol"] = kw.pop("sol", 1.0)
    for k, v in kw.items(): arm[k.replace("_", " ")] = v
    arm.update_tag(refresh={"OBJECT", "DATA"}); dg = bpy.context.evaluated_depsgraph_get(); dg.update(); return arm.evaluated_get(dg)


def commandes(arm):
    """propriétés + drivers + contraintes du rig, recalculables (après un changement de taille du squelette, par ex.)"""
    B = arm.data.bones; pb = arm.pose.bones; noms = {b.name for b in B}
    for b in pb:
        for cc in [cc for cc in b.constraints if cc.name == "Suit l'amortisseur"]: b.constraints.remove(cc)
    # propriétés
    _prop(arm, "Braquage", 0.0, -35.0, 35.0, "degrés (roues avant, + = gauche)")
    _prop(arm, "Rotation roues", 0.0, -1000.0, 1000.0, "tours")
    for p in COINS: _prop(arm, "Suspension " + p, 0.0, -15.0, 15.0, "cm (+ = écrasée)")
    _prop(arm, "Roues au sol", 1.0, 0.0, 1.0, "1 = roues au sol, la caisse penche ; 0 = les roues bougent sous une caisse fixe")
    _prop(arm, "Frein", 0.0, 0.0, 1.0, "0 à 1 : feux arrière plus forts")
    _prop(arm, "Boost", 0.0, 0.0, 1.0, "0 à 1 : lueur du boost")
    K = arm.matrix_world.to_scale()[0]; c_cm = 100 * K          # cm (monde) -> unités du squelette : 1 unité = K mètres
    VARS = (("a", "Suspension FL"), ("b", "Suspension FR"), ("e", "Suspension BL"), ("f", "Suspension BR"), ("s", "Roues au sol"))
    for p in COINS:
        if p + "_Disc_jnt" in noms: pb[p + "_Disc_jnt"].rotation_mode = "XYZ"; _drv(pb, p + "_Disc_jnt", "rotation_euler", 1, "v*2*pi", arm, (("v", "Rotation roues"),))
        if p + "_Pivot_jnt" in noms: pb[p + "_Pivot_jnt"].rotation_mode = "XYZ"; _drv(pb, p + "_Pivot_jnt", "rotation_euler", 2, "radians(v)", arm, (("v", "Braquage"),))
        sol_ = float(pb[p + "_WheelTranslation_jnt"].get("sol", 0.0))           # roue descendue jusqu'au sol (poser_au_sol)
        _drv(pb, p + "_WheelTranslation_jnt", "location", 2, "v*(1-s)/%.6f%s" % (c_cm, (" + (%.6f)" % sol_) if sol_ else ""), arm, (("v", "Suspension " + p), ("s", "Roues au sol")))
    P = {p: B[p + "_WheelTranslation_jnt"].head_local.copy() for p in COINS}
    xF = (P["FL"].x + P["FR"].x) / 2; xB = (P["BL"].x + P["BR"].x) / 2; yA = (P["FL"].y + P["BL"].y) / 2; yB = (P["FR"].y + P["BR"].y) / 2
    mx = sum(p.x for p in P.values()) / 4; my = sum(p.y for p in P.values()) / 4
    pente_x = "((-(a+b)/2+(e+f)/2)/%.6f)" % (c_cm * (xF - xB)); pente_y = "((-(a+e)/2+(b+f)/2)/%.6f)" % (c_cm * (yA - yB))
    pb["chassis_jnt"].rotation_mode = "XYZ"
    _drv(pb, "chassis_jnt", "rotation_euler", 1, "-asin(max(-1,min(1,%s)))*s" % pente_x, arm, VARS)
    _drv(pb, "chassis_jnt", "rotation_euler", 0, "asin(max(-1,min(1,%s)))*s" % pente_y, arm, VARS)
    _drv(pb, "chassis_jnt", "location", 2, "(-(a+b+e+f)/4/%.6f - %s*%.6f - %s*%.6f)*s" % (c_cm, pente_x, mx, pente_y, my), arm, VARS)
    # bras : sens testé sur la pièce
    coin = {"FL": "a", "FR": "b", "BL": "e", "BR": "f"}; bras = {}
    for p in COINS:
        ax = p + "_axleShaft_jnt"
        if ax not in noms or p + "_Shock_c_jnt" not in noms: continue
        par = B[p + "_Shock_c_jnt"].parent                          # Batmobile 2022 : le vrai bras arrière droit s'appelle « …_jnt1 », l'os au nom habituel est vide
        if par is not None and par.name != ax and par.name.startswith(ax): ax = par.name
        pb[ax].rotation_mode = "XYZ"; h = B[ax].head_local; L = math.hypot(P[p].x - h.x, P[p].y - h.y)
        choix = None
        for sg in (1, -1):
            _drv(pb, ax, "rotation_euler", 1, "%d*asin(max(-1,min(1,%s/%.6f)))" % (sg, coin[p], c_cm * L), arm, VARS)
            e0 = _regle(arm, sol=0.0); c0 = e0.matrix_world @ e0.pose.bones[p + "_Shock_c_jnt"].head
            e1 = _regle(arm, sol=0.0, **{"Suspension_" + p: 10.0}); c1 = e1.matrix_world @ e1.pose.bones[p + "_Shock_c_jnt"].head
            dz = (c1 - c0).z
            if dz > 0 and (choix is None or dz > choix[1]): choix = (sg, dz)
        if choix is None:                                           # bras qui ne porte rien : il reste fixe, le reste du squelette se monte quand même
            pb[ax].driver_remove("rotation_euler", 1); pb[ax].rotation_euler[1] = 0.0; continue
        zi = "(-(a+b+e+f)/4/%.6f + %s*%.6f + %s*%.6f)" % (c_cm, pente_x, P[p].x - mx, pente_y, P[p].y - my)
        seff = "(%s*(1-s) + (-%s*%.6f)*s)" % (coin[p], zi, c_cm)
        _drv(pb, ax, "rotation_euler", 1, "%d*asin(max(-1,min(1,%s/%.6f)))" % (choix[0], seff, c_cm * L), arm, VARS); bras[p] = choix[0]
    # amortisseurs
    AX = {"TRACK_X": Vector((1, 0, 0)), "TRACK_Y": Vector((0, 1, 0)), "TRACK_Z": Vector((0, 0, 1)), "TRACK_NEGATIVE_X": Vector((-1, 0, 0)), "TRACK_NEGATIVE_Y": Vector((0, -1, 0)), "TRACK_NEGATIVE_Z": Vector((0, 0, -1))}
    amort = 0
    for p in COINS:
        for a_, b_ in ((p + "_Shock_A_jnt", p + "_Shock_B_jnt"), (p + "_Shock_B_jnt", p + "_Shock_A_jnt")):
            if a_ not in noms or b_ not in noms: continue
            ma = B[a_].matrix_local; d = (B[b_].head_local - B[a_].head_local)
            if d.length < 1e-6: continue
            d.normalize(); best = max(AX, key=lambda k: (ma.to_3x3() @ AX[k]).dot(d))
            if (ma.to_3x3() @ AX[best]).dot(d) > 0.98:
                cc = pb[a_].constraints.new("DAMPED_TRACK"); cc.name = "Suit l'amortisseur"; cc.target = arm; cc.track_axis = best; amort += 1
                cc.subtarget = p + CIBLE if b_.endswith("_Shock_B_jnt") and p + CIBLE in noms else b_
    _regle(arm)
    return bras, amort


def monter_rig(corps, chemin_psk, nom_squelette=None):
    pts, os_, poids = lire_psk(chemin_psk)
    me = corps.data
    if len(me.vertices) != len(pts): raise RuntimeError("le maillage n'a pas les sommets du .psk (%d / %d)" % (len(me.vertices), len(pts)))
    i = max(range(len(pts)), key=lambda k: abs(pts[k].x)); ech = me.vertices[i].co.x / pts[i].x            # unités du maillage par unité du jeu
    j = max(range(len(pts)), key=lambda k: abs(pts[k].y)); miroir = (me.vertices[j].co.y * pts[j].y) < 0
    S = Matrix.Diagonal((1, -1, 1, 1)) if miroir else Matrix.Identity(4)
    monde = []
    for k, (nom, par, q, p) in enumerate(os_):
        loc = Matrix.Translation(p * ech) @ q.to_matrix().to_4x4(); monde.append(loc if k == 0 else monde[par] @ loc)
    col = corps.users_collection[0]
    arm_d = bpy.data.armatures.new(nom_squelette or corps.name + "_Squelette"); arm_d.display_type = "OCTAHEDRAL"
    arm = bpy.data.objects.new(arm_d.name, arm_d); arm.show_in_front = True; col.objects.link(arm)
    arm.matrix_world = corps.matrix_world.copy()
    vl = bpy.context.view_layer; actif = vl.objects.active; sel = list(bpy.context.selected_objects)
    for o in sel: o.select_set(False)
    vl.objects.active = arm; arm.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    eb = {}
    lg = 0.04 * ech / 0.01
    for k, (nom, par, q, p) in enumerate(os_):
        b = arm_d.edit_bones.new(nom); m = S @ monde[k] @ S
        b.head = m.translation; b.tail = m.translation + m.to_3x3() @ Vector((0, lg, 0)); b.align_roll(m.to_3x3() @ Vector((0, 0, 1))); eb[k] = b
    for k, (nom, par, q, p) in enumerate(os_):
        if k > 0: eb[k].parent = eb[par]
    for p in COINS:
        bas = arm_d.edit_bones.get(p + "_Shock_B_jnt")
        if bas is None or p + "_Shock_A_jnt" not in arm_d.edit_bones: continue
        c = arm_d.edit_bones.new(p + CIBLE); c.head, c.tail, c.roll, c.parent, c.use_deform = bas.head, bas.tail, bas.roll, bas.parent, False
    bpy.ops.object.mode_set(mode="OBJECT")
    arm.select_set(False)
    for o in sel: o.select_set(True)
    vl.objects.active = actif
    # poids du jeu
    vg = {}
    for w, pt, bi in poids:
        nom = os_[bi][0]; g = vg.get(nom) or corps.vertex_groups.get(nom) or corps.vertex_groups.new(name=nom); vg[nom] = g
        g.add([pt], w, "REPLACE")
    md = corps.modifiers.new("Squelette (os du jeu)", "ARMATURE"); md.object = arm
    with bpy.context.temp_override(object=corps): bpy.ops.object.modifier_move_to_index(modifier=md.name, index=0)
    mw = corps.matrix_world.copy(); corps.parent = arm; corps.matrix_world = mw
    B = arm_d.bones; pb = arm.pose.bones
    noms = {n for n, _, _, _ in os_}
    # roues
    roues = [o for o in col.all_objects if o.type == "MESH" and (o.name.startswith("Roue_") or o.get("rl_roue") is not None)]
    accroche = {}
    bpy.context.evaluated_depsgraph_get().update()
    for o in roues:
        mw = o.matrix_world.copy(); rc = _rapide()
        if rc is not None: c = Vector(rc.centre(rc.mul_mv(mw, rc.co(o.data))).tolist())
        else: c = sum((mw @ v.co for v in o.data.vertices), Vector()) / len(o.data.vertices)
        cand = [p for p in COINS if p + "_WheelTranslation_jnt" in noms]
        p = min(cand, key=lambda q_: ((arm.matrix_world @ B[q_ + "_WheelTranslation_jnt"].head_local) - c).length)
        os_roue = p + "_Disc_jnt" if p + "_Disc_jnt" in noms else p + "_WheelTranslation_jnt"
        o.parent = arm; o.parent_type = "BONE"; o.parent_bone = os_roue; o.matrix_world = mw; accroche[o.name] = os_roue
    bras, amort = commandes(arm)
    sol = poser_au_sol(arm)
    # lumières : case « Lumières automatiques (rig) » dans le panneau du châssis, nœuds pilotés dans le groupe
    lum = []
    for s_ in corps.material_slots:
        m = s_.material
        if not m or not m.node_tree: continue
        for g in [n for n in m.node_tree.nodes if n.type == "GROUP" and n.node_tree]:
            lum += brancher_lumieres(m.node_tree, g, arm, m.name)
    return {"squelette": arm.name, "sol_cm": sol, "os": len(os_), "groupes_poids": len(vg), "miroir": miroir, "roues": accroche, "bras": bras,
            "amortisseurs": amort, "lumieres": lum, "drivers": len(arm.animation_data.drivers) if arm.animation_data else 0}


LUMIERES = (("Force feux arrière", "Frein"), ("Force boost", "Boost"))
CASE_LUMIERES = "Lumières automatiques (rig)"


def _bas_roues(arm):
    """{coin : z monde du bas de la roue} (roues liées aux os du squelette, maillage évalué)"""
    bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get()
    out = {}
    for o in [o for o in bpy.data.objects if o.parent == arm and o.parent_type == "BONE" and o.type == "MESH" and o.parent_bone[:2] in COINS]:
        oe = o.evaluated_get(dg); me = oe.to_mesh(); rc = _rapide()
        if len(me.vertices):
            if rc is not None: out[o.parent_bone[:2]] = float(rc.mul_mv(oe.matrix_world, rc.co(me), (2,)).min())
            else: out[o.parent_bone[:2]] = min((oe.matrix_world @ v.co).z for v in me.vertices)
        oe.to_mesh_clear()
    return out


def poser_au_sol(arm):
    """Dans le jeu, la suspension descend chaque roue jusqu'au sol ; sur les os au repos, une roue peut flotter (Octane : avant 2,5 cm, Dominus 5,8 cm,
    Fennec : arrière 1,4 cm). On descend la suspension de chaque roue qui flotte jusqu'au bas de la plus basse (décalage retenu dans pose.bones[…]["sol"],
    repris par le rig de l'appli) : roue, disque et bras suivent, la taille des roues reste celle du jeu. -> {coin : cm descendus}"""
    bas = _bas_roues(arm)
    if len(bas) < 2: return {}
    sol = min(bas.values()); pb = arm.pose.bones; K = arm.matrix_world.to_scale()[0] or 1.0
    fc = {f.data_path: f for f in (arm.animation_data.drivers if arm.animation_data else []) if f.array_index == 2}
    fait = {}
    for coin, z in bas.items():
        ecart = z - sol
        f = fc.get('pose.bones["%s_WheelTranslation_jnt"].location' % coin)
        if ecart < 0.002 or f is None: continue
        base = f.driver.expression.split(" + (")[0]
        for signe in (-1.0, 1.0):                              # sens de l'axe local de l'os vérifié à la mesure
            pb[coin + "_WheelTranslation_jnt"]["sol"] = signe * ecart / K
            f.driver.expression = base + " + (%.6f)" % (signe * ecart / K); f.driver.is_valid = True
            if abs(_bas_roues(arm).get(coin, z) - sol) < 0.002: break
        fait[coin] = round(ecart * 100, 1)
    return fait


def brancher_lumieres(nt, gn, arm, nom_mat=""):
    """DANS le groupe de châssis : case « Lumières automatiques (rig) » dans son panneau ; cochée = Force feux arrière × (1 + 3 × Frein)
    et Force boost × Boost (nœuds Valeur « Frein (rig) » / « Boost (rig) » pilotés par le squelette, dans le groupe) ; décochée = les Force du panneau."""
    g = gn.node_tree
    es = [x for x in LUMIERES if x[0] in gn.inputs]
    if not es: return []
    if g.nodes.get("Frein (rig)") or g.nodes.get("Boost (rig)"): return ["%s · déjà fait" % nom_mat]
    it = g.interface
    ref = next(i for i in it.items_tree if i.item_type == "SOCKET" and i.in_out == "INPUT" and i.name == es[0][0])
    case = it.new_socket(CASE_LUMIERES, in_out="INPUT", socket_type="NodeSocketBool", parent=ref.parent if ref.parent and ref.parent.item_type == "PANEL" else None)
    case.default_value = True; case.description = "Cochée : Frein / Boost du rig pilotent les feux arrière et le boost. Décochée : les valeurs Force du panneau."
    it.move(case, ref.position)
    for m_ in bpy.data.materials:                          # les nœuds déjà posés ne reprennent pas la valeur par défaut d'une nouvelle entrée
        if m_.node_tree:
            for n_ in m_.node_tree.nodes:
                if n_.type == "GROUP" and n_.node_tree == g: n_.inputs[CASE_LUMIERES].default_value = True
    gis = [n for n in g.nodes if n.type == "GROUP_INPUT"]
    gi = gis[0]
    x0 = min(n.location.x for n in g.nodes) - 500; y0 = max(n.location.y for n in g.nodes) + 300
    sortie = []
    for k, (entree, prop) in enumerate(es):
        liens = [l for l in g.links if l.from_node.type == "GROUP_INPUT" and l.from_socket.name == entree]
        y = y0 - k * 260
        v = g.nodes.new("ShaderNodeValue"); v.name = v.label = prop + " (rig)"; v.location = (x0, y); v.outputs[0].default_value = 0.0
        if prop == "Frein":
            f = g.nodes.new("ShaderNodeMath"); f.operation = "MULTIPLY_ADD"; f.label = "1 + 3 × Frein"; f.location = (x0 + 200, y)
            g.links.new(v.outputs[0], f.inputs[0]); f.inputs[1].default_value = 3.0; f.inputs[2].default_value = 1.0; fac = f.outputs[0]
        else:
            fac = v.outputs[0]
        mu = g.nodes.new("ShaderNodeMath"); mu.operation = "MULTIPLY"; mu.label = entree + " (rig)"; mu.location = (x0 + 400, y)
        g.links.new(gi.outputs[entree], mu.inputs[0]); g.links.new(fac, mu.inputs[1])
        mx = g.nodes.new("ShaderNodeMix"); mx.data_type = "FLOAT"; mx.label = entree + " (auto / manuel)"; mx.location = (x0 + 600, y)
        g.links.new(gi.outputs[CASE_LUMIERES], mx.inputs[0]); g.links.new(gi.outputs[entree], mx.inputs[2]); g.links.new(mu.outputs[0], mx.inputs[3])
        for l in liens:
            ts = l.to_socket; g.links.remove(l); g.links.new(mx.outputs[0], ts)
        d = v.outputs[0].driver_add("default_value").driver; d.type = "SCRIPTED"; d.expression = "x"
        x = d.variables.new(); x.name = "x"; x.type = "SINGLE_PROP"; x.targets[0].id_type = "OBJECT"; x.targets[0].id = arm; x.targets[0].data_path = '["%s"]' % prop
        d.is_valid = True
        sortie.append("%s · %s" % (nom_mat, entree))
    return sortie


def recentrer_roues(arm, corps, chemin_psk, decalage):
    """règle du jeu : CENTRE de chaque roue sur son os *_WheelTranslation_jnt + WheelMeshOffsetSide (decalage = {"F": .., "B": ..} en unités du jeu)"""
    pts, _, _ = lire_psk(chemin_psk); i = max(range(len(pts)), key=lambda k: abs(pts[k].x)); ech = corps.data.vertices[i].co.x / pts[i].x
    inv = arm.matrix_world.inverted(); R3 = arm.matrix_world.to_3x3(); out = {}
    for o in [o for o in bpy.data.objects if o.parent == arm and o.parent_type == "BONE"]:
        p = o.parent_bone[:2]; wt = arm.data.bones[p + "_WheelTranslation_jnt"].head_local
        ys = [(inv @ (o.matrix_world @ v.co)).y for v in o.data.vertices]; yc = (min(ys) + max(ys)) / 2; sg = 1 if yc > 0 else -1
        d = wt.y + sg * decalage.get(p[0], 0.0) * ech - yc
        mw = o.matrix_world.copy(); mw.translation += R3 @ Vector((0, d, 0)); o.matrix_world = mw; out[p] = d
    return out


def controle(arm):
    """mesures sur les 4 roues : suspension (cm), braquage (°), rotation (°), caisse au freinage (cm)"""
    pos = lambda e, n: e.matrix_world @ e.pose.bones[n].head
    mat = lambda e, n: e.matrix_world @ e.pose.bones[n].matrix
    noms = {b.name for b in arm.data.bones}; r = {}
    ad = arm.animation_data; act = ad.action if ad else None
    if ad: ad.action = None
    for p in COINS:
        wt = p + "_WheelTranslation_jnt"; dj = p + "_Disc_jnt" if p + "_Disc_jnt" in noms else wt
        e0 = _regle(arm, sol=0.0); w0 = pos(e0, wt); a0 = (mat(e0, dj).to_3x3() @ Vector((0, 1, 0))).normalized(); z0 = mat(e0, dj).to_3x3() @ Vector((0, 0, 1))
        e = _regle(arm, sol=0.0, **{"Suspension_" + p: 10.0}); su = (pos(e, wt) - w0).z
        e = _regle(arm, Braquage=20.0); a1 = (mat(e, dj).to_3x3() @ Vector((0, 1, 0))).normalized()
        e = _regle(arm, Rotation_roues=0.25); z1 = mat(e, dj).to_3x3() @ Vector((0, 0, 1))
        r[p] = {"suspension_cm": round(su * 100, 1), "braquage_deg": round(math.degrees(a0.angle(a1)) * (1 if a0.cross(a1).z > 0 else -1), 1), "rotation_deg": round(math.degrees(z0.angle(z1)), 1)}
    e0 = _regle(arm); A0 = {p: pos(e0, p + "_Shock_A_jnt") for p in COINS if p + "_Shock_A_jnt" in noms}
    e = _regle(arm, Suspension_FL=6, Suspension_FR=6, Suspension_BL=-5, Suspension_BR=-5)
    r["freinage_caisse_cm"] = {p: round((pos(e, p + "_Shock_A_jnt") - A0[p]).z * 100, 1) for p in A0}
    _regle(arm)
    if ad: ad.action = act
    return r


def animer_commandes(cmd, nom_action="Essai rig"):
    """animation d'essai de 10 s faite avec les COMMANDES de l'appli (rig au-dessus du squelette du jeu) :
    C_Racine (trajet), Direction, Rotation roues / Rotation roues AR, Roulis / Tangage (caisse), C_Roue_* (bosses, réception),
    Sol hauteur (saut), Frein / Boost. Les capteurs de sol sont coupés pendant l'animation (sinon ils réécrivent la hauteur)."""
    FPS = 24; N = 240; dt = 1.0 / FPS
    P = cmd.pose.bones; rac = P["C_Racine"]
    if cmd.animation_data and cmd.animation_data.action: cmd.animation_data.action = None
    B = cmd.data.bones
    xF = (B["wheel_disc_fr_l"].head_local.x + B["wheel_disc_fr_r"].head_local.x) / 2
    xB = (B["wheel_disc_bk_l"].head_local.x + B["wheel_disc_bk_r"].head_local.x) / 2
    L = (xF - xB) * cmd.matrix_world.to_scale()[0]
    Rf = float(cmd.get("rayon_fr_l", cmd.get("rayon_roue", 0.35))); Rb = float(cmd.get("rayon_bk_l", cmd.get("rayon_roue", 0.35)))
    amax = float(rac.get("Angle braquage", 25.0))
    def ss(a, b, t):
        if t <= a: return 0.0
        if t >= b: return 1.0
        x = (t - a) / (b - a); return x * x * (3 - 2 * x)
    def vitesse(t):
        v = 4.0 * ss(0, 1.5, t); v -= 2.5 * ss(5.5, 6.3, t); v += 2.5 * ss(6.5, 7.0, t); v -= 1.5 * ss(8.4, 8.6, t); v -= 2.5 * ss(9.2, 10.0, t); return max(v, 0.0)
    def braq(t):                                   # degrés, + = gauche
        return amax * (ss(1.6, 2.1, t) - ss(3.0, 3.5, t)) - amax * (ss(3.6, 4.1, t) - ss(5.0, 5.5, t)) + 0.4 * amax * math.sin(2 * math.pi * (t - 8.5) / 1.2) * (ss(8.5, 8.7, t) - ss(9.6, 9.8, t))
    T0, T1 = 7.0, 7.75
    roues = {"C_Roue_AVG": 0, "C_Roue_AVD": 1, "C_Roue_ARG": 2, "C_Roue_ARD": 3}
    x = Vector((0, 0, 0)); h = 0.0; rf = 0.0; rb = 0.0; vp = 0.0
    rac["Capteurs sol"] = 0.0; rac.keyframe_insert('["Capteurs sol"]', frame=1)
    for fr in range(1, N + 1):
        t = (fr - 1) * dt; v = vitesse(t); al = (v - vp) / dt if fr > 1 else 0.0; vp = v
        b = braq(t); w = v * math.tan(math.radians(b)) / L
        if fr > 1:
            h += w * dt; rf += v * dt / Rf; rb += v * dt / Rb
            x += Vector((math.cos(h), math.sin(h), 0)) * (v * dt / cmd.matrix_world.to_scale()[0])
        alat = v * w; air = T0 < t < T1
        rac.location = (x.x, x.y, 0.0); rac.rotation_euler = (0, 0, h)
        rac["Direction"] = -b / amax if amax else 0.0                    # Direction + = droite
        rac["Rotation roues"] = rf; rac["Rotation roues AR"] = rb
        rac["Roulis"] = max(-8.0, min(8.0, 1.6 * alat)); rac["Tangage"] = max(-6.0, min(6.0, -0.9 * al))
        rac["Sol hauteur"] = (0.55 * 4 * ((t - T0) / (T1 - T0)) * (1 - (t - T0) / (T1 - T0)) if air else 0.0) / cmd.matrix_world.to_scale()[0]
        rac["Frein"] = max(0.0, min(1.0, -al / 2.0)); rac["Boost"] = max(ss(0, 0.2, t) - ss(1.2, 1.5, t), ss(6.4, 6.5, t) - ss(7.4, 7.7, t))
        for n, i in roues.items():
            s = -0.10 * ss(T0, T0 + 0.15, t) if air else 0.0
            s += 0.12 * (ss(T1, T1 + 0.06, t) - ss(T1 + 0.12, T1 + 0.6, t))
            t0 = 8.6 + i * 0.25
            if t0 <= t <= t0 + 0.25: s += 0.08 * math.sin(math.pi * (t - t0) / 0.25)
            P[n].location = (0, 0, s / cmd.matrix_world.to_scale()[0]); P[n].keyframe_insert("location", index=2, frame=fr)
        rac.keyframe_insert("location", index=0, frame=fr); rac.keyframe_insert("location", index=1, frame=fr); rac.keyframe_insert("rotation_euler", index=2, frame=fr)
        for k in ("Direction", "Rotation roues", "Rotation roues AR", "Roulis", "Tangage", "Sol hauteur", "Frein", "Boost"):
            rac.keyframe_insert('["%s"]' % k, frame=fr)
    cmd.animation_data.action.name = nom_action
    return {"action": cmd.animation_data.action.name, "empattement_m": round(L, 3), "braquage_max": amax}


def animer(arm, nom_action="Essai rig", rayon=None):
    """animation d'essai de 10 s (240 images à 24 i/s) depuis la position actuelle du squelette"""
    FPS = 24; N = 240; dt = 1.0 / FPS; up = Vector((0, 0, 1))
    if arm.animation_data and arm.animation_data.action: arm.animation_data.action = None
    for k in ("Braquage", "Rotation roues", "Suspension FL", "Suspension FR", "Suspension BL", "Suspension BR", "Frein", "Boost"): arm[k] = 0.0
    arm["Roues au sol"] = 1.0
    arm.update_tag(refresh={"OBJECT", "DATA"}); bpy.context.evaluated_depsgraph_get().update()
    loc0 = arm.location.copy(); rz0 = arm.rotation_euler.z; B = arm.data.bones
    W = {p: arm.matrix_world @ B[p + "_WheelTranslation_jnt"].head_local for p in COINS}
    fwd0 = ((W["FL"] + W["FR"]) / 2 - (W["BL"] + W["BR"]) / 2); fwd0.z = 0; L = fwd0.length; fwd0.normalize()
    g0 = up.cross(fwd0); ctr = sum(W.values(), Vector()) / 4
    cote = {p: (1 if (W[p] - ctr).dot(g0) > 0 else -1) for p in W}
    R = rayon or 0.30
    def ss(a, b, t):
        if t <= a: return 0.0
        if t >= b: return 1.0
        x = (t - a) / (b - a); return x * x * (3 - 2 * x)
    def vitesse(t):
        v = 4.0 * ss(0, 1.5, t); v -= 2.5 * ss(5.5, 6.3, t); v += 2.5 * ss(6.5, 7.0, t); v -= 1.5 * ss(8.4, 8.6, t); v -= 2.5 * ss(9.2, 10.0, t); return max(v, 0.0)
    def braq(t):
        return 25 * (ss(1.6, 2.1, t) - ss(3.0, 3.5, t)) - 25 * (ss(3.6, 4.1, t) - ss(5.0, 5.5, t)) + 6 * math.sin(2 * math.pi * (t - 8.5) / 1.2) * (ss(8.5, 8.7, t) - ss(9.6, 9.8, t))
    T0, T1 = 7.0, 7.75
    x = loc0.copy(); h = 0.0; tours = 0.0; vp = 0.0
    for fr in range(1, N + 1):
        t = (fr - 1) * dt; v = vitesse(t); al = (v - vp) / dt if fr > 1 else 0.0; vp = v
        b = braq(t); w = v * math.tan(math.radians(b)) / L
        if fr > 1: h += w * dt; tours += v * dt / (2 * math.pi * R); x += (Matrix.Rotation(h, 3, "Z") @ fwd0) * v * dt
        alat = v * w; air = T0 < t < T1
        for p in COINS:
            s = -1.4 * alat * cote[p] + (-1.2 if p[0] == "F" else 1.2) * al
            if air: s = -10.0 * ss(T0, T0 + 0.15, t)
            s += 13.0 * (ss(T1, T1 + 0.06, t) - ss(T1 + 0.12, T1 + 0.6, t))
            if 8.6 <= t <= 9.6:
                t0 = 8.6 + COINS.index(p) * 0.25
                if t0 <= t <= t0 + 0.25: s += 8.0 * math.sin(math.pi * (t - t0) / 0.25)
            arm["Suspension " + p] = max(-12.0, min(12.0, s))
        hz = 0.55 * 4 * ((t - T0) / (T1 - T0)) * (1 - (t - T0) / (T1 - T0)) if air else 0.0
        arm.location = Vector((x.x, x.y, loc0.z + hz)); arm.rotation_euler.z = rz0 + h
        arm["Braquage"] = b; arm["Rotation roues"] = tours
        arm["Frein"] = max(0.0, min(1.0, -al / 2.0)); arm["Boost"] = max(ss(0, 0.2, t) - ss(1.2, 1.5, t), ss(6.4, 6.5, t) - ss(7.4, 7.7, t))
        arm.keyframe_insert("location", frame=fr); arm.keyframe_insert("rotation_euler", index=2, frame=fr)
        for k in ("Braquage", "Rotation roues", "Suspension FL", "Suspension FR", "Suspension BL", "Suspension BR", "Frein", "Boost"): arm.keyframe_insert('["%s"]' % k, frame=fr)
    arm.animation_data.action.name = nom_action
    return {"action": arm.animation_data.action.name, "empattement_m": round(L, 3)}
