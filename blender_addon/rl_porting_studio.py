"""Panneau N > Voiture > « Studio photo » : un studio complet posé sous la voiture en un clic (2026-12-28).
Trois studios : garage de Rocket League sous UE6 (bande-annonce, ou essais des joueurs) et studio sombre. Cycles et EEVEE.
La scène n'est pas abîmée : « Retirer » remet le monde, le rendu et la caméra comme avant. Fichier voisin de rl_porting_bridge.py."""
import bpy, math, os
import bpy.utils.previews
import numpy as np
from mathutils import Matrix, Vector
try: from rl_porting_langue import TRAD           # affichage en anglais si l'appli est réglée sur English (2026-12-29)
except ImportError:
    def TRAD(s): return s
    TRAD.ui, TRAD.props, TRAD.poser = (lambda l: l), bpy.props, bpy.utils.register_class

NOM = "Studio photo RL"
ICI = os.path.dirname(os.path.abspath(__file__))
GENRES = (("ue6_video", "UE6", "Le garage de la bande-annonce UE6 : vagues sur le mur, de la couleur de la voiture"),
          ("ue6_joueurs", "UE6 néon", "Le garage essayé par les joueurs : anneau de lumière, mur presque uni"),
          ("sombre", "Sombre", "Grand studio noir au sol humide, reflets sur toute la carrosserie"))
T = math.tau

def coll(n, p): c = bpy.data.collections.new(n); p.children.link(c); return c
def objet(n, V, F, c, r, mat, lisse=False):
    me = bpy.data.meshes.new(n); me.from_pydata(V, [], F); me.update()
    if lisse: me.shade_smooth()
    o = bpy.data.objects.new(n, me); c.objects.link(o); o.parent = r; me.materials.append(mat); return o
def tour(prof, n=256, a0=0.0, a1=T):
    """profil (rayon, hauteur) tourné autour de l'axe ; UV : angle, longueur du profil"""
    plein = abs(a1 - a0 - T) < 1e-6; m = n if plein else n + 1; V = [(x * math.cos(a0 + (a1 - a0) * k / n), x * math.sin(a0 + (a1 - a0) * k / n), z) for x, z in prof for k in range(m)]
    F = [(j * m + k, j * m + (k + 1) % m, (j + 1) * m + (k + 1) % m, (j + 1) * m + k) for j in range(len(prof) - 1) for k in range(n)]; return V, F
def disque(r, z, n=256): return [(0, 0, z)] + [(r * math.cos(T * k / n), r * math.sin(T * k / n), z) for k in range(n)], [(0, 1 + k, 1 + (k + 1) % n) for k in range(n)]

def image_vagues(W=8192, H=1536):
    """les vagues du mur : bandes horizontales pliées, décalées d'une demi-bande à chaque couture"""
    if "Vagues du mur" in bpy.data.images: return bpy.data.images["Vagues du mur"]
    f = os.path.join(ICI, "rl_studio_vagues.png")
    if os.path.isfile(f): k = bpy.data.images.load(f); k.name = "Vagues du mur"; k.colorspace_settings.name = "Non-Color"; k.pack(); return k
    u = np.linspace(0, 1, W, endpoint=False)[None, :]; v = np.linspace(0, 1, H)[:, None]; R = 3                                   # motif répété 4 fois autour de la pièce
    s = u * R + .035 * np.sin(v * 5.2 + .4) + .012 * np.sin(v * 11); p = np.mod(s, 1); im = np.zeros((H, W), np.float32)
    C = [0, .14, .34, .50, .66, .86, 1]                                                                                            # coutures
    noeuds = [0, .05, .14, .22, .34, .42, .50, .58, .66, .78, .86, .95, 1]; b = [.02, .05, .03, .06, .0, -.10, -.21, -.10, .0, .05, .03, .06, .02]; e = [.95, .92, .95, 1.0, 1.15, 1.45, 2.0, 1.45, 1.15, 1.0, .95, .92, .95]; d = [.46, .52, .55, .52, .42, .26, .12, .20, .28, .28, .30, .38, .46]
    dec, ser, ep = (np.interp(p, noeuds, k) for k in (b, e, d)); ph = 13 * (v - .02) * ser + 13 * dec * (.35 + v)
    for i in range(len(C) - 1):
        z = (p >= C[i] + .004) & (p < C[i + 1] - .004); f = np.mod(ph + .5 * i, 1); pas = 13 * ser / H * 1.2; t = np.clip((ep / 2 - np.abs(f - .5)) / pas + .5, 0, 1); im = np.where(z, t, im)
    k = bpy.data.images.new("Vagues du mur", W, H, alpha=False, float_buffer=False); k.colorspace_settings.name = "Non-Color"; px = np.ones((H, W, 4), np.float32); px[..., :3] = im[..., None]; k.pixels.foreach_set(px.ravel()); k.pack(); return k

class M:
    """petit assistant de matière"""
    def __init__(s, nom): s.m = bpy.data.materials.new(nom); s.m.use_nodes = True; s.nt = s.m.node_tree; s.nt.nodes.clear(); s.out = s.n("ShaderNodeOutputMaterial")
    def n(s, t, **k): x = s.nt.nodes.new(t); [setattr(x, a, b) for a, b in k.items()]; return x
    def l(s, a, b): s.nt.links.new(a, b); return b
    def math(s, op, a, b=0.0, cl=False):
        x = s.n("ShaderNodeMath", operation=op, use_clamp=cl)
        for i, q in enumerate((a, b)): s.l(q, x.inputs[i]) if hasattr(q, "links") else setattr(x.inputs[i], "default_value", q)
        return x.outputs[0]
    def plage(s, a, x0, x1, y0, y1, lisse=True):
        x = s.n("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP" if lisse else "LINEAR"); s.l(a, x.inputs[0]); [setattr(x.inputs[i + 1], "default_value", q) for i, q in enumerate((x0, x1, y0, y1))]; return x.outputs[0]
    def bruit(s, v, ech, det=6, rug=.6, dist=0): x = s.n("ShaderNodeTexNoise"); s.l(v, x.inputs["Vector"]); x.inputs["Scale"].default_value = ech; x.inputs["Detail"].default_value = det; x.inputs["Roughness"].default_value = rug; x.inputs["Distortion"].default_value = dist; return x.outputs[0]
    def valeur(s, r, prop, k1=1.0, k2=1.0):
        """réglage de l'objet STUDIO UE6, avec un dosage propre à chaque version"""
        x = s.n("ShaderNodeValue"); x.label = prop; f = x.outputs[0].driver_add("default_value"); pilote(f, r, prop, None, "v * (%g if w < 1.5 else %g)" % (k1, k2)); v = f.driver.variables.new(); v.name = "w"; v.targets[0].id = r; v.targets[0].data_path = '["Version"]'; return x.outputs[0]
    def couleur(s, r):
        x = s.n("ShaderNodeCombineColor"); x.label = "Couleur"
        for i in range(3): pilote(x.inputs[i].driver_add("default_value"), r, "Couleur", i)
        return x.outputs[0]
def pilote(f, r, prop, i=None, expr="v"):
    d = f.driver; d.type = "SCRIPTED"; v = d.variables.new(); v.name = "v"; v.targets[0].id = r; v.targets[0].data_path = '["%s"]' % prop + ("" if i is None else "[%d]" % i); d.expression = expr

def beton(nom, r, teinte, mouille, seg=0, relief=.25):
    """sol usé : béton ciré sombre, taches, rayures, zones mouillées ; seg = joints rayonnants"""
    a = M(nom); g = a.n("ShaderNodeTexCoord").outputs["Object"]; b = a.n("ShaderNodeBsdfPrincipled"); a.l(b.outputs[0], a.out.inputs[0])
    gros, moyen, fin = a.bruit(g, .55, 5, .6, .6), a.bruit(g, 2.6, 9, .68, .4), a.bruit(g, 38, 4, .7); mx = a.n("ShaderNodeMix", data_type="RGBA"); a.l(a.plage(moyen, .34, .68, 0, 1), mx.inputs[0])
    mx.inputs[6].default_value = (*[teinte * .62] * 3, 1); mx.inputs[7].default_value = (teinte * 1.45, teinte * 1.42, teinte * 1.36, 1); eau = a.plage(gros, .60 - mouille * .22, .74 - mouille * .22, 0, 1)
    ru = a.math("ADD", a.plage(moyen, .3, .7, .30, .52), a.plage(fin, .3, .7, -.05, .05)); ru = a.math("SUBTRACT", ru, a.math("MULTIPLY", eau, .24)); h = a.math("MULTIPLY", a.math("ADD", moyen, a.math("MULTIPLY", fin, .35)), a.math("SUBTRACT", 1.0, a.math("MULTIPLY", eau, .8)))
    col = mx.outputs[2]
    if seg:
        xy = a.n("ShaderNodeSeparateXYZ"); a.l(g, xy.inputs[0]); an = a.math("MULTIPLY", a.math("ADD", a.math("ARCTAN2", xy.outputs[1], xy.outputs[0]), math.pi), seg / T); ray = a.n("ShaderNodeVectorMath", operation="LENGTH"); a.l(g, ray.inputs[0])
        e = a.math("ABSOLUTE", a.math("SUBTRACT", a.math("FRACT", an), .5)); e = a.math("MULTIPLY", e, a.math("MULTIPLY", ray.outputs["Value"], T / seg)); j = a.plage(e, .008, .016, 1, 0)
        k = a.n("ShaderNodeMix", data_type="RGBA"); a.l(j, k.inputs[0]); a.l(col, k.inputs[6]); k.inputs[7].default_value = (.004, .004, .004, 1); col = k.outputs[2]; ru = a.math("ADD", ru, a.math("MULTIPLY", j, .4))
    a.l(col, b.inputs["Base Color"]); a.l(ru, b.inputs["Roughness"]); bp = a.n("ShaderNodeBump"); bp.inputs["Strength"].default_value = relief; bp.inputs["Distance"].default_value = .006; a.l(h, bp.inputs["Height"]); a.l(bp.outputs[0], b.inputs["Normal"]); return a.m
def uni(nom, c, ru, me=0.0):
    a = M(nom); b = a.n("ShaderNodeBsdfPrincipled"); a.l(b.outputs[0], a.out.inputs[0]); b.inputs["Base Color"].default_value = (*c, 1); b.inputs["Roughness"].default_value = ru; b.inputs["Metallic"].default_value = me; return a.m
def lumineux(nom, r, prop, force):
    a = M(nom); e = a.n("ShaderNodeEmission"); e.inputs[0].default_value = (1, .97, .92, 1); a.l(a.math("MULTIPLY", a.valeur(r, prop), force), e.inputs[1]); a.l(e.outputs[0], a.out.inputs[0]); return a.m
def matiere_mur(r, H):
    """toile éclairée dans la couleur du studio : claire en bas, noire en haut, vagues plus sombres"""
    a = M("Mur du studio"); im = a.n("ShaderNodeTexImage"); im.image = image_vagues(); im.interpolation = "Cubic"; uv = a.n("ShaderNodeUVMap"); a.l(uv.outputs[0], im.inputs[0]); s = a.n("ShaderNodeSeparateXYZ"); a.l(uv.outputs[0], s.inputs[0]); v = s.outputs[1]
    vag = a.math("MULTIPLY", im.outputs[0], a.valeur(r, "Vagues", 1.0, .13)); cour = a.n("ShaderNodeFloatCurve"); cour.label = "Dégradé du mur (bas -> haut)"; a.l(v, cour.inputs[1]); c = cour.mapping.curves[0]; c.points[0].location = (0, 1); c.points[1].location = (1, 0)
    for x, y in ((.14, .90), (.34, .52), (.56, .17), (.78, .02)): c.points.new(x, y)
    cour.mapping.update(); f = a.math("MULTIPLY", cour.outputs[0], a.math("SUBTRACT", 1.0, a.math("MULTIPLY", vag, .48))); f = a.math("MULTIPLY", f, a.valeur(r, "Lumière du mur", 1.30, .50))
    mx = a.n("ShaderNodeMix", data_type="RGBA"); a.l(a.math("MULTIPLY", a.math("MULTIPLY", a.plage(v, .0, .75, .50, .06), a.valeur(r, "Blanc du bas", 1.0, .22)), a.math("SUBTRACT", 1.0, vag)), mx.inputs[0]); a.l(a.couleur(r), mx.inputs[6]); mx.inputs[7].default_value = (1, 1, 1, 1)                 # le bas tire vers le blanc
    e = a.n("ShaderNodeEmission"); a.l(mx.outputs[2], e.inputs[0]); a.l(f, e.inputs[1]); a.l(e.outputs[0], a.out.inputs[0]); return a.m

def panneau(nom, tx, ty, place, vers, force, c, r, bord=.6, col=(1, 1, 1), teinte=False):
    """panneau de studio aux bords doux : on ne le voit que dans les reflets"""
    o = objet(nom, [(-tx / 2, -ty / 2, 0), (tx / 2, -ty / 2, 0), (tx / 2, ty / 2, 0), (-tx / 2, ty / 2, 0)], [(0, 1, 2, 3)], c, r, None); o.data.materials.clear(); uv = o.data.uv_layers.new(name="UV")
    for i, p in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))): uv.data[i].uv = p
    o.location = place; o.rotation_euler = (Vector(vers) - Vector(place)).to_track_quat("Z", "Y").to_euler(); o.visible_camera = o.visible_shadow = False; o.display_type = "WIRE"
    a = M("Lumière " + nom); u = a.n("ShaderNodeTexCoord"); s = a.n("ShaderNodeSeparateXYZ"); a.l(u.outputs["UV"], s.inputs[0]); q = [a.plage(a.math("ABSOLUTE", a.math("SUBTRACT", s.outputs[i], .5)), .5, .5 - .5 * bord, 0, 1) for i in (0, 1)]
    dos = a.math("SUBTRACT", 1.0, a.n("ShaderNodeNewGeometry").outputs["Backfacing"]); f = a.math("MULTIPLY", a.math("MULTIPLY", a.math("MULTIPLY", q[0], q[1]), dos), a.math("MULTIPLY", a.valeur(r, "Lumière voiture"), force))
    e = a.n("ShaderNodeEmission"); e.inputs[0].default_value = (*col, 1); a.l(a.couleur(r), e.inputs[0]) if teinte else None; a.l(f, e.inputs[1]); t = a.n("ShaderNodeBsdfTransparent"); ad = a.n("ShaderNodeAddShader"); a.l(e.outputs[0], ad.inputs[0]); a.l(t.outputs[0], ad.inputs[1]); a.l(ad.outputs[0], a.out.inputs[0]); o.data.materials.append(a.m); lampe_eevee(nom, tx, ty, place, vers, force, c, r, col, teinte); return o


def noeuds(m):
    m.use_nodes = True; m.node_tree.nodes.clear(); return m.node_tree
def moteur(o, expr):
    """cache l'objet selon le moteur de rendu : les panneaux éclairent sous Cycles, les lampes sous EEVEE"""
    for q in ("hide_render", "hide_viewport"):
        d = o.driver_add(q).driver; d.type = "SCRIPTED"; v = d.variables.new(); v.name = "m"; v.targets[0].id_type = "OBJECT"; v.targets[0].id = bpy.data.objects[NOM]; v.targets[0].data_path = '["Eevee"]'; d.expression = expr
def lampe_eevee(nom, tx, ty, place, vers, force, c, r, col, teinte=False):
    """EEVEE n'éclaire pas avec des panneaux lumineux : une vraie lampe au même endroit, cachée sous Cycles"""
    d = bpy.data.lights.new("EEVEE " + nom, "AREA"); d.shape = "RECTANGLE"; d.size, d.size_y = tx * .8, ty * .8; d.color = col; k = force * tx * ty * EEVEE_GAIN * r.scale[0] ** 2
    o = bpy.data.objects.new(d.name, d); c.objects.link(o); o.parent = r; o.location = place; o.rotation_euler = (Vector(vers) - Vector(place)).to_track_quat("-Z", "Y").to_euler(); o.visible_camera = False
    pilote(d.driver_add("energy"), r, "Lumière voiture", None, "v * %g" % k); moteur(o, "m < 0.5")
    if teinte:
        for i in range(3): pilote(d.driver_add("color", i), r, "Couleur", i)
    return o
EEVEE_GAIN = 2.6
def camera(c, r, n, place, vers, foc, dx=0.0, dy=0.0):
    d = bpy.data.cameras.new(n); d.lens = foc; d.show_passepartout = True; d.passepartout_alpha = 1.0; d.shift_x, d.shift_y = dx, dy; d.clip_end = 500; o = bpy.data.objects.new(n, d); c.objects.link(o); o.parent = r; o.location = place; o.rotation_euler = (Vector(vers) - Vector(place)).to_track_quat("-Z", "Y").to_euler(); return o

def garage_ue6(c, r, version):
    """garage de Rocket League sous Unreal Engine 6 : 1 = bande-annonce, 2 = essais des joueurs"""
    couleur = (.35, .36, .38)
    de, an, jo, lu, ca = (coll(n, c) for n in ("Pièce", "Plateau bande-annonce", "Plateau joueurs", "Lumières du studio", "Caméras"))
    for n, v, mi, ma, de_ in (("Version", version, 1, 2, "1 = bande-annonce (vagues, anneau à trous) ; 2 = essais des joueurs (anneau lumineux, mur uni, montants)"), ("Vagues", 1.0, 0.0, 2.0, "force du motif de vagues sur le mur"), ("Lumière du mur", 1.0, 0.0, 5.0, "luminosité du mur"), ("Blanc du bas", 1.0, 0.0, 2.0, "le bas du mur tire vers le blanc"), ("Lumière voiture", 1.0, 0.0, 5.0, "panneaux blancs autour de la voiture"), ("Anneau", 1.0, 0.0, 5.0, "force de l'anneau lumineux (version 2)")):
        r[n] = v; r.id_properties_ui(n).update(min=mi, max=ma, soft_min=mi, soft_max=ma, description=de_)
    r["Couleur"] = [float(x) for x in couleur]; r.id_properties_ui("Couleur").update(subtype="COLOR", min=0.0, max=1.0, soft_min=0.0, soft_max=1.0, description="couleur du mur : dans le jeu, c'est celle de la voiture")
    noir, metal, lisse = uni("Noir satiné", (.006, .006, .007), .38), uni("Métal sombre", (.10, .10, .105), .34, .9), uni("Métal poli", (.42, .42, .43), .16, 1.0)
    P1, P2, RM, H = 2.74, 3.05, 8.4, 5.6
    # plateau tournant : plus petit dans la bande-annonce
    pl, tr = beton("Plateau", r, .040, .35), uni("Tranche du plateau", (.05, .05, .052), .30, .6)
    for P, g_, n_ in ((P1, an, "1"), (P2, jo, "2")): objet("Plateau (%s)" % n_, *disque(P - .02, .022), g_, r, pl); objet("Bord du plateau (%s)" % n_, *tour([(P - .02, .022), (P - .006, .019), (P, .012), (P, -.04)]), g_, r, tr, True)
    # version 1 : sol mouillé, bande métallique percée en segments
    so = beton("Sol mouillé", r, .050, 1.0); objet("Sol autour (1)", *tour([(P1, -.01), (3.11, -.01)]), an, r, so); objet("Sol extérieur (1)", *tour([(3.69, -.01), (RM - .5, -.01)]), an, r, so)
    n = 20
    for z, R0, R1 in ((.0, 3.09, 3.13), (.0, 3.66, 3.70)): objet("Rail", *tour([(R0, -.01), (R0, .022), (R0 + .008, .03), (R1 - .008, .03), (R1, .022), (R1, -.01)]), an, r, lisse, False)
    a = M("Bande percée"); g = a.n("ShaderNodeUVMap"); s = a.n("ShaderNodeSeparateXYZ"); a.l(g.outputs[0], s.inputs[0]); x, y = s.outputs[0], s.outputs[1]; ra = a.math("ADD", y, 0.0)
    lig = a.math("FLOOR", y); fx = a.math("SUBTRACT", a.math("FRACT", a.math("ADD", x, a.math("MULTIPLY", a.math("MODULO", lig, 2.0), .5))), .5); fy = a.math("SUBTRACT", a.math("FRACT", y), .5); di = a.math("SQRT", a.math("ADD", a.math("MULTIPLY", fx, fx), a.math("MULTIPLY", fy, fy))); pt = a.plage(di, .22, .29, 1, 0)
    b = a.n("ShaderNodeBsdfPrincipled"); mx = a.n("ShaderNodeMix", data_type="RGBA"); a.l(pt, mx.inputs[0]); mx.inputs[6].default_value = (.035, .035, .037, 1); mx.inputs[7].default_value = (.62, .62, .63, 1); a.l(mx.outputs[2], b.inputs["Base Color"]); a.l(a.plage(pt, 0, 1, .42, .22), b.inputs["Roughness"]); b.inputs["Metallic"].default_value = .85
    bp = a.n("ShaderNodeBump"); bp.inputs["Distance"].default_value = .006; bp.inputs["Strength"].default_value = .8; a.l(a.plage(di, .16, .30, 1, 0), bp.inputs["Height"]); a.l(bp.outputs[0], b.inputs["Normal"]); a.l(b.outputs[0], a.out.inputs[0])
    for k in range(n):
        a0, a1 = T * k / n + .006, T * (k + 1) / n - .006; V, F = tour([(3.14, .012), (3.65, .012)], 16, a0, a1); o = objet("Bande percée %02d" % (k + 1), V, F, an, r, a.m); uv = o.data.uv_layers.new(name="UV"); nx = 20
        for li in o.data.loops: i = li.vertex_index; uv.data[li.index].uv = ((i % 17) / 16 * nx + .5, 7.0 * (i // 17))
        am = (a1 + .006); objet("Barrette %02d" % (k + 1), *tour([(3.13, .012), (3.13, .026), (3.66, .026), (3.66, .012)], 1, am - .005, am + .005), an, r, metal)
    objet("Fond de bande", *tour([(3.12, .004), (3.67, .004)]), an, r, noir)
    # version 2 : anneau lumineux dans une gorge noire, dalles rayonnantes
    objet("Gorge", *tour([(P2, -.02), (3.225, -.02), (3.225, .0)]), jo, r, noir); objet("Anneau lumineux", *tour([(3.225, -.004), (3.225, .010), (3.232, .015), (3.268, .015), (3.275, .010), (3.275, -.004)]), jo, r, lumineux("Anneau lumineux", r, "Anneau", 16.0), True)
    objet("Gorge extérieure", *tour([(3.275, .0), (3.33, .0), (3.33, .006)]), jo, r, noir); objet("Dalles (2)", *tour([(3.33, .006), (RM - .5, .006)]), jo, r, beton("Dalles", r, .085, .55, 14, .2))
    # socle, mur, haut
    objet("Socle", *tour([(RM - .55, -.01), (RM - .55, .16), (RM - .50, .21), (RM - .30, .21), (RM - .28, .23), (RM - .28, .46), (RM - .22, .52), (RM - .02, .52)]), de, r, noir); objet("Filet du socle", *tour([(RM - .555, .165), (RM - .505, .213)]), de, r, metal)
    N = 256; prof = [(RM + .35 * (1 - z / .8) ** 2 if z < .8 else RM + .10 * ((z - .8) / (H - .8)) ** 2, .40 + z) for z in np.linspace(0, H, 40)]; V, F = tour(prof, N); w = objet("Mur", V, F, de, r, matiere_mur(r, H), True); uv = w.data.uv_layers.new(name="UV")
    for p in w.data.polygons:
        for q in p.loop_indices: i = w.data.loops[q].vertex_index; k, j = i % N, i // N; k = N if (k == 0 and p.index % N == N - 1) else k; uv.data[q].uv = (k / N, j / 39)
    objet("Plafond", *disque(RM + 1, H + .4), de, r, uni("Plafond noir", (.002, .002, .002), .9))
    lis = lumineux("Filet des montants", r, "Lumière du mur", .9)
    for k in range(8):                                                                                                               # montants noirs aux bords clairs, pied arrondi
        an_ = T * (k + .5) / 8; W = .17
        def arc(da, dr): return [((rr - dr) * math.cos(an_ + da / RM), (rr - dr) * math.sin(an_ + da / RM), z) for rr, z in PR]
        PR = [(RM - .30 - .0 + .0, .52), (RM - .22, .56), (RM - .12, .66), (RM - .06, .82), (RM - .04, 1.1), (RM - .02, 2.5), (RM, H + .3)]; m_ = len(PR)
        def ruban(nom, xs, mt): V = sum((arc(d_, e_) for d_, e_ in xs), []); return objet(nom, V, [(i * m_ + j, (i + 1) * m_ + j, (i + 1) * m_ + j + 1, i * m_ + j + 1) for i in range(len(xs) - 1) for j in range(m_ - 1)], jo, r, mt, True)
        ruban("Montant %d" % (k + 1), [(-W, -.1), (-W, .03), (-W + .02, .05), (W - .02, .05), (W, .03), (W, -.1)], noir); [ruban("Filet %d%s" % (k + 1, x_), [(s_ * (W + .01) - .012, .035), (s_ * (W + .01) + .012, .035)], lis) for x_, s_ in (("g", -1), ("d", 1))]
    objet("Cadre du haut", *tour([(RM - .02, 4.55), (RM - .07, 4.57), (RM - .07, 4.60), (RM - .02, 4.62)]), jo, r, metal)
    # lumières (panneaux doux)
    panneau("Plafonnier long", 7.0, 1.5, (0, -.9, 4.3), (0, 0, .4), 15.0, lu, r); panneau("Plafonnier arrière", 6.0, .8, (0, 2.6, 3.9), (0, 0, .5), 14.0, lu, r); panneau("Face", 5.0, 2.4, (5.2, -4.6, 2.6), (.6, 0, .5), 5.0, lu, r); panneau("Côté", 6.5, 1.2, (-1.5, -6.2, 2.4), (0, 0, .6), 4.5, lu, r)
    for s_ in (-1, 1): panneau("Retour couleur %s" % ("gauche" if s_ > 0 else "droite"), 6.0, 2.6, (-2.0, 6.6 * s_, 1.8), (0, 0, .6), 1.3, lu, r, teinte=True)
    for g_, e in ((an, "v != 1"), (jo, "v != 2")):
        for o in g_.objects:
            for q in ("hide_render", "hide_viewport"): pilote(o.driver_add(q), r, "Version", None, e)
    cams = [camera(ca, r, "Caméra bande-annonce", (2.55, -4.95, 1.38), (.08, 0, .16), 26), camera(ca, r, "Caméra joueurs", (5.0, -3.75, 1.35), (.0, 0, .58), 33), camera(ca, r, "Caméra plongée", (4.6, -4.6, 3.3), (0, 0, .45), 32)]
    return cams
def sol_sombre(c, racine, p, face):
    cx = z0 = 0.0
    """sol et mur d'une seule pièce (cyclo rond) : béton sombre, par endroits humide"""
    n, R, r, H = 160, 27.0, 8.0, 14.0; prof = [(0, 0), (3, 0), (6, 0), (10, 0), (15, 0), (R - r, 0)] + [(R - r + r * math.sin(a), r - r * math.cos(a)) for a in [math.radians(k * 7.5) for k in range(1, 13)]] + [(R, H)]
    V, F = [(0, 0, 0)], []
    for (x, z) in prof[1:]: V += [(x * math.cos(k * math.tau / n), x * math.sin(k * math.tau / n), z) for k in range(n)]
    F += [(0, 1 + k, 1 + (k + 1) % n) for k in range(n)]
    for j in range(len(prof) - 2): F += [(1 + j * n + k, 1 + (j + 1) * n + k, 1 + (j + 1) * n + (k + 1) % n, 1 + j * n + (k + 1) % n) for k in range(n)]
    me = bpy.data.meshes.new("Studio (sol et mur)"); me.from_pydata(V, [], F); me.shade_smooth(); o = bpy.data.objects.new("Studio (sol et mur)", me); c.objects.link(o); o.parent = racine
    m = bpy.data.materials.new("Béton du studio"); nt = noeuds(m); N, L = nt.nodes, nt.links; out = N.new("ShaderNodeOutputMaterial"); b = N.new("ShaderNodeBsdfPrincipled"); L.new(b.outputs[0], out.inputs[0]); g = N.new("ShaderNodeTexCoord")
    def bruit(ech, det, rug=.55): t = N.new("ShaderNodeTexNoise"); t.inputs["Scale"].default_value, t.inputs["Detail"].default_value, t.inputs["Roughness"].default_value = ech, det, rug; L.new(g.outputs["Object"], t.inputs["Vector"]); return t
    def plage(s, a, b_, x, y, lisse=False): k = N.new("ShaderNodeMapRange"); k.interpolation_type = "SMOOTHSTEP" if lisse else "LINEAR"; [setattr(k.inputs[i], "default_value", v) for i, v in ((1, a), (2, b_), (3, x), (4, y))]; L.new(s, k.inputs[0]); return k
    flaque, grain, fin = bruit(.42, 5), bruit(3.2, 8, .62), bruit(55, 4, .6); h = plage(flaque.outputs[0], .44, .58, .40, .085, True); h.label = "Humidité"; mix = N.new("ShaderNodeMath"); mix.operation = "ADD"; L.new(h.outputs[0], mix.inputs[0]); L.new(plage(grain.outputs[0], .3, .7, -.035, .055).outputs[0], mix.inputs[1])
    k = p["sol"]; cr = N.new("ShaderNodeMix"); cr.data_type = "RGBA"; cr.inputs[6].default_value = (.030 * k, .031 * k, .034 * k, 1); cr.inputs[7].default_value = (.058 * k, .059 * k, .062 * k, 1); L.new(plage(grain.outputs[0], .30, .70, 0, 1).outputs[0], cr.inputs[0]); sx = N.new("ShaderNodeSeparateXYZ"); L.new(g.outputs["Object"], sx.inputs[0]); mur = plage(sx.outputs["Z"], .02, .9, 0, 1, True); mur.label = "Mur"; c2 = N.new("ShaderNodeMix"); c2.data_type = "RGBA"; c2.inputs[7].default_value = (.045 * k, .046 * k, .049 * k, 1); L.new(mur.outputs[0], c2.inputs[0]); L.new(cr.outputs[2], c2.inputs[6]); L.new(c2.outputs[2], b.inputs["Base Color"]); r2 = N.new("ShaderNodeMix"); r2.data_type = "FLOAT"; r2.inputs[3].default_value = .75; L.new(mur.outputs[0], r2.inputs[0]); L.new(mix.outputs[0], r2.inputs[2]); L.new(r2.outputs[0], b.inputs["Roughness"])
    bp = N.new("ShaderNodeBump"); bp.inputs["Strength"].default_value = .10; bp.inputs["Distance"].default_value = .004; vm = N.new("ShaderNodeVectorMath"); vm.operation = "SUBTRACT"; ce = Vector((cx, 0, 0)) - face * 26 + Vector((-face.y, face.x, 0)) * p["halo_x"]; vm.inputs[1].default_value = (ce.x, ce.y, p["halo_z"]); L.new(g.outputs["Object"], vm.inputs[0]); vs = N.new("ShaderNodeVectorMath"); vs.operation = "MULTIPLY"; vs.inputs[1].default_value = (1 / p["halo_l"], 1 / p["halo_l"], 1 / p["halo_h"]); L.new(vm.outputs[0], vs.inputs[0]); lg = N.new("ShaderNodeVectorMath"); lg.operation = "LENGTH"; L.new(vs.outputs[0], lg.inputs[0]); pw = N.new("ShaderNodeMath"); pw.operation = "POWER"; pw.inputs[1].default_value = 2; L.new(lg.outputs["Value"], pw.inputs[0]); ng = N.new("ShaderNodeMath"); ng.operation = "MULTIPLY"; ng.inputs[1].default_value = -1; L.new(pw.outputs[0], ng.inputs[0]); ex = N.new("ShaderNodeMath"); ex.operation = "EXPONENT"; L.new(ng.outputs[0], ex.inputs[0]); hf = N.new("ShaderNodeMath"); hf.operation = "MULTIPLY"; hf.inputs[1].default_value = p["halo"]; hf.label = "Force du halo"; L.new(ex.outputs[0], hf.inputs[0]); hm = N.new("ShaderNodeMath"); hm.operation = "MULTIPLY"; L.new(hf.outputs[0], hm.inputs[0]); L.new(mur.outputs[0], hm.inputs[1]); b.inputs["Emission Color"].default_value = (*p["halo_c"], 1); L.new(hm.outputs[0], b.inputs["Emission Strength"])
    ad = N.new("ShaderNodeMath"); ad.operation = "MULTIPLY"; L.new(fin.outputs[0], ad.inputs[0]); L.new(plage(flaque.outputs[0], .44, .58, 1, .12, True).outputs[0], ad.inputs[1]); L.new(ad.outputs[0], bp.inputs["Height"]); L.new(bp.outputs[0], b.inputs["Normal"]); me.materials.append(m); return o

def studio_sombre(c, r, objets, large):
    """studio de la Lamborghini STO (2026-12-23), ramené à une voiture de 4,60 m"""
    r["Lumière voiture"] = 1.0; r.id_properties_ui("Lumière voiture").update(min=0.0, max=5.0, soft_min=0.0, soft_max=5.0, description="panneaux blancs autour de la voiture")
    p = dict(halo=.12, halo_z=1.6, halo_l=10.5, halo_h=5.5, halo_x=0.0, halo_c=(1.0, .91, .82), sol=1.0); a = math.radians(-36); face = Vector((math.cos(a), math.sin(a), 0)); de, lu, ca = (coll(n, c) for n in ("Décor", "Lumières du studio", "Caméras")); sol_sombre(de, r, p, face); k = .958
    f = lambda *t: tuple(x * k for x in t); roues = [o for o in objets if o.name.startswith("Roue_")]; caisse = [o for o in objets if o not in roues]
    def groupe(n, l): g = bpy.data.collections.new(n); [g.objects.link(o) for o in l]; return g
    G = {"tous": groupe("Studio RL : voiture", [o for o in objets if not o.name.startswith("Roue_FL")]), "caisse": groupe("Studio RL : carrosserie", caisse), "roues": groupe("Studio RL : roues", roues)}
    for n, t, pl, ve, fo, co, bo, g in (("Plafond", (6.6, 1.7), (-.5, .9, 3.7), (0, 0, .4), 3.4, (1, .985, .96), .6, "tous"), ("Flanc", (6.8, 2.9), (-5.9, -6.3, 1.55), (-.2, 0, .62), 3.0, (1, 1, 1), .6, "tous"), ("Nez", (4.6, 2.4), (7.4, 5.2, 1.35), (1.6, 0, .5), 4.2, (1, .97, .93), .65, "caisse"), ("Contre-jour", (5.2, 1.6), (-5.4, 5.6, 2.9), (0, 0, .8), 10.0, (.78, .88, 1), .6, "tous"), ("Filet avant", (3.2, .8), (3.6, 6.4, 1.5), (2.0, .4, .5), 7.0, (.85, .92, 1), .6, "caisse"), ("Réflecteur au sol", (3.4, 2.6), (4.7, -1.5, .05), (3.9, -1.2, 2.5), 1.8, (1, .98, .95), .8, "caisse"), ("Jantes", (5.6, 1.0), (-6.2, -5.4, .75), (-.2, 0, .36), 48.0, (1, .98, .95), .7, "roues")):
        panneau(n, t[0] * k, t[1] * k, f(*pl), f(*ve), fo, lu, r, bo, co)
        for o in lu.objects:
            if o.name.split(".")[0] in (n, "EEVEE " + n): o.light_linking.receiver_collection = G[g]
    d = bpy.data.lights.new("Douche", "AREA"); d.shape = "DISK"; d.size = 5; d.color = (1, .97, .93); pilote(d.driver_add("energy"), r, "Lumière voiture", None, "v * %g" % (420 * r.scale[0] ** 2)); o = bpy.data.objects.new("Douche", d); lu.objects.link(o); o.parent = r; o.location = (0, 0, 6.3); o.visible_camera = o.visible_glossy = False
    vue = 4.6 * abs(math.sin(a)) + large * abs(math.cos(a)); q = face * (vue / .80 / (2 * 18 / 85)); return [camera(ca, r, "Caméra trois quarts", (q.x, q.y, .53), (0, 0, .575), 85, .045), camera(ca, r, "Caméra phare et jante", (6.3, -4.0, .59), (1.68, -.60, .48), 90), camera(ca, r, "Caméra profil", (.0, -11.5, .75), (0, 0, .62), 75)]

# ------------------------------------------------------------------ poser, recaler, retirer
def studio(): return bpy.data.objects.get(NOM)
def repere(v):
    """milieu, sens, longueur et sol de la voiture, là où elle est dans la scène (pneus écrasés de 2,5 mm)"""
    dg = bpy.context.evaluated_depsgraph_get(); arm = next((o for o in v.objets if o.type == "ARMATURE" and "C_Racine" in o.pose.bones), None); M = Matrix()
    if arm: e = arm.evaluated_get(dg); b = e.pose.bones["C_Racine"]; M = e.matrix_world @ b.matrix @ b.bone.matrix_local.inverted()
    else: M = next((o.matrix_world for o in v.objets if o.type == "ARMATURE"), M)
    x = M.to_3x3().col[0]; an = math.atan2(x.y, x.x); R = np.array(Matrix.Rotation(-an, 3, "Z")); T_, bas = [], []; ob = [o for o in v.objets if o.type == "MESH" and o.visible_get()]
    for o in ob:
        e = o.evaluated_get(dg); m = e.to_mesh(); n = len(m.vertices)
        if n: a = np.empty(n * 3, np.float32); m.vertices.foreach_get("co", a); w = np.array(e.matrix_world); q = (a.reshape(-1, 3) @ w[:3, :3].T + w[:3, 3]) @ R.T; T_.append((q.min(0), q.max(0))); o.name.startswith("Roue_") and bas.append(q[:, 2].min())
        e.to_mesh_clear()
    mi, ma = np.min([t[0] for t in T_], 0), np.max([t[1] for t in T_], 0); L = float(ma[0] - mi[0]); c = R.T @ np.array(((mi[0] + ma[0]) / 2, (mi[1] + ma[1]) / 2, 0)); z = float(max(bas) if bas else mi[2]); return Vector((c[0], c[1], z + .0025 * L / 4.6)), an, L, float(ma[1] - mi[1]), ob
def peinture(v):
    """prise « Couleur peinture » de la voiture : (matière, chemin)"""
    for m in {s.material for o in v.objets if o.type == "MESH" and not o.name.startswith("Roue_") for s in o.material_slots if s.material and s.material.node_tree}:
        for n in m.node_tree.nodes:
            if n.type == "GROUP":
                for i, s in enumerate(n.inputs):
                    if s.name == "Couleur peinture" and not s.is_linked: return m, 'node_tree.nodes["%s"].inputs[%d].default_value' % (bpy.utils.escape_identifier(n.name), i)
def suivre(r, v):
    """le mur prend la couleur de la peinture, un peu plus vive, comme dans le jeu"""
    p = peinture(v)
    if not p: return False
    for i in range(3):
        d = r.driver_add('["Couleur"]', i).driver; d.type = "SCRIPTED"
        for k, n in enumerate("abc"): w = d.variables.new(); w.name = n; t = w.targets[0]; t.id_type = "MATERIAL"; t.id = p[0]; t.data_path = p[1] + "[%d]" % k
        d.expression = "%s * min(2.6, 0.75 / max(a, b, c, 0.01))" % "abc"[i]
    return True
def suivi(r): return bool(r.animation_data and any(f.data_path == '["Couleur"]' for f in r.animation_data.drivers))
def finition(sc):
    """léger halo sur ce qui éblouit, seulement si la scène n'a pas déjà son compositeur"""
    g = bpy.data.node_groups.new(NOM + " (halo)", "CompositorNodeTree"); g.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor"); N = g.nodes; a, b, o = N.new("CompositorNodeRLayers"), N.new("CompositorNodeGlare"), N.new("NodeGroupOutput")
    for k, v in (("Type", "Bloom"), ("Quality", "High"), ("Threshold", 1.6), ("Strength", .22), ("Size", .55)): b.inputs[k].default_value = v
    g.links.new(a.outputs["Image"], b.inputs["Image"]); g.links.new(b.outputs["Image"], o.inputs[0]); a.location.x, o.location.x = -300, 300; sc.compositing_node_group = g
def poser(sc, v, genre):
    deja = studio(); avant = {k: deja[k] for k in deja.keys() if k.startswith("avant_")} if deja else None; monde = deja.get("monde") if deja else sc.world; cam_avant = deja.get("cam") if deja else sc.camera; vue = sc.camera if deja else None; gardee = deja is not None and sc.camera is not None and sc.camera.name in {o.name for o in bpy.data.collections[NOM].all_objects}
    if deja: retirer(sc, False)
    lieu, an, L, large, objets = repere(v); c = coll(NOM, sc.collection); r = bpy.data.objects.new(NOM, None); c.objects.link(r); r.empty_display_type = "CIRCLE"; r.empty_display_size = 3.6; ech = L / 4.6; r.scale = (ech,) * 3; r.rotation_euler.z = an; r.location = lieu - Vector((0, 0, .022 * ech if genre != "sombre" else 0))
    r["genre"] = genre; r["Eevee"] = float("EEVEE" in sc.render.engine)
    for k, x in (avant or {"avant_look": sc.view_settings.look, "avant_vue": sc.view_settings.view_transform, "avant_compo": sc.compositing_node_group is not None}).items(): r[k] = x
    if monde: r["monde"] = monde
    if cam_avant: r["cam"] = cam_avant
    cams = studio_sombre(c, r, objets, large * 4.6 / L) if genre == "sombre" else garage_ue6(c, r, 1 if genre == "ue6_video" else 2)
    if genre != "sombre": suivre(r, v)
    w = bpy.data.worlds.new(NOM); w.use_nodes = True; f = w.node_tree.nodes.get("Background") or next(n for n in w.node_tree.nodes if n.type == "BACKGROUND"); f.inputs[0].default_value = (.020, .023, .030, 1) if genre == "sombre" else (0, 0, 0, 1); f.inputs[1].default_value = 1; sc.world = w
    for x in [x for x in bpy.data.worlds if x.name.startswith(NOM) and x.users == 0]: bpy.data.worlds.remove(x)
    if not r["avant_compo"]: finition(sc)
    if sc.view_settings.view_transform == "AgX": sc.view_settings.look = "AgX - Medium High Contrast"
    if gardee or sc.camera is None: sc.camera = cams[0] if genre != "ue6_joueurs" else cams[1]          # sa caméra à lui n'est jamais remplacée sans son clic
    if sc.eevee and hasattr(sc.eevee, "use_raytracing"): r["avant_rt"] = r.get("avant_rt", sc.eevee.use_raytracing); sc.eevee.use_raytracing = True
    return r
def retirer(sc, remettre=True):
    r = studio(); c = bpy.data.collections.get(NOM)
    if not r: return False
    if remettre:
        ob = {o.name for o in c.all_objects} if c else set(); sc.world = r.get("monde"); sc.view_settings.look = r.get("avant_look", "None")
        if sc.camera and sc.camera.name in ob: sc.camera = r.get("cam")
        if hasattr(sc.eevee, "use_raytracing"): sc.eevee.use_raytracing = bool(r.get("avant_rt", True))
    if not r.get("avant_compo") and sc.compositing_node_group and sc.compositing_node_group.name.startswith(NOM): g = sc.compositing_node_group; sc.compositing_node_group = None; bpy.data.node_groups.remove(g)
    donnees, mats = [], set()
    for o in list(c.all_objects) if c else [r]:
        if o.type == "MESH": mats |= set(o.data.materials)
        donnees.append(o.data); bpy.data.objects.remove(o)
    for d in donnees:
        if d is not None and d.users == 0: {"Mesh": bpy.data.meshes, "Camera": bpy.data.cameras}.get(type(d).__name__, bpy.data.lights).remove(d)
    for m in mats:
        if m and m.users == 0: bpy.data.materials.remove(m)
    for x in list(c.children_recursive) + [c] if c else []: bpy.data.collections.remove(x)
    for n in ("voiture", "carrosserie", "roues"):
        x = bpy.data.collections.get("Studio RL : " + n)
        if x: bpy.data.collections.remove(x)
    for w in [w for w in bpy.data.worlds if w.name.startswith(NOM) and w.users == 0]: bpy.data.worlds.remove(w)
    i = bpy.data.images.get("Vagues du mur")
    if remettre and i and i.users == 0: bpy.data.images.remove(i)
    return True
def cameras(): c = bpy.data.collections.get(NOM); return [o for o in c.all_objects if o.type == "CAMERA"] if c else []
@bpy.app.handlers.persistent
def _moteur(sc, *_):
    """lampes EEVEE ou panneaux Cycles : suit le moteur choisi dans les réglages de rendu"""
    r = bpy.data.objects.get(NOM)
    if r is not None and "Eevee" in r:
        x = float("EEVEE" in sc.render.engine)
        if r["Eevee"] != x: r["Eevee"] = x; r.update_tag()

# ------------------------------------------------------------------ le panneau (maquette validée le 2026-12-28)
_pont = _vignettes = None
def _voiture(context):
    p = getattr(_pont, "panneau_voiture", None); return p.voiture(context) if p else None

class RLS_OT_poser(bpy.types.Operator):
    bl_idname = "rl_studio.poser"
    bl_label = "Poser ce studio"
    bl_options = {"REGISTER", "UNDO"}
    genre: TRAD.props.StringProperty(options={"HIDDEN"})

    @classmethod
    def description(cls, context, p):
        return next((g[2] for g in GENRES if g[0] == p.genre), "Remettre le studio sous la voiture, à sa taille (roues changées, voiture déplacée)")

    def execute(self, context):
        v, r = _voiture(context), studio()
        if v is None or not any(o.type == "MESH" and o.visible_get() for o in v.objets):
            self.report({"WARNING"}, TRAD("Clique d'abord sur une voiture"))
            return {"CANCELLED"}
        garde = {}
        if r is not None and not self.genre:                                # Recaler : les réglages restent
            garde = {k: r[k] for k in REGLAGES if k in r}
            if "Couleur" in r and not suivi(r): garde["Couleur"] = list(r["Couleur"])
        actif = context.scene.camera.name if r is not None and context.scene.camera in cameras() else ""
        r = poser(context.scene, v, self.genre or (r["genre"] if r else "ue6_video"))
        if "Couleur" in garde: r.driver_remove('["Couleur"]')
        for k, x in garde.items(): r[k] = x
        if not self.genre and actif in bpy.data.objects: context.scene.camera = bpy.data.objects[actif]
        return {"FINISHED"}

class RLS_OT_retirer(bpy.types.Operator):
    """Enlever le studio et remettre le décor et les réglages d'avant"""
    bl_idname = "rl_studio.retirer"
    bl_label = "Retirer le studio"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        return {"FINISHED"} if retirer(context.scene) else {"CANCELLED"}

class RLS_OT_camera(bpy.types.Operator):
    """Regarder par cette caméra du studio (elle devient la caméra de la scène)"""
    bl_idname = "rl_studio.camera"
    bl_label = "Caméra du studio"
    bl_options = {"REGISTER", "UNDO"}
    nom: TRAD.props.StringProperty(options={"HIDDEN"})

    def execute(self, context):
        o = bpy.data.objects.get(self.nom)
        if o is None: return {"CANCELLED"}
        context.scene.camera = o
        if context.area and context.area.type == "VIEW_3D" and context.region_data: context.region_data.view_perspective = "CAMERA"
        return {"FINISHED"}

class RLS_OT_suivre(bpy.types.Operator):
    """Le mur prend la couleur de la voiture ; décoché, tu choisis la couleur du mur"""
    bl_idname = "rl_studio.suivre"
    bl_label = "Suivre la peinture de la voiture"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        r, v = studio(), _voiture(context)
        if r is None or "Couleur" not in r: return {"CANCELLED"}
        if suivi(r): x = list(r["Couleur"]); r.driver_remove('["Couleur"]'); r["Couleur"] = x; r.update_tag(); return {"FINISHED"}
        if v is None or not suivre(r, v): self.report({"WARNING"}, TRAD("Clique sur une voiture qui a une peinture réglable")); return {"CANCELLED"}
        r.update_tag(); return {"FINISHED"}

REGLAGES = ("Lumière voiture", "Lumière du mur", "Vagues", "Anneau")
CAMERAS = {"Caméra bande-annonce": "Côté", "Caméra joueurs": "3/4", "Caméra plongée": "Plongée", "Caméra trois quarts": "3/4", "Caméra phare et jante": "Phare", "Caméra profil": "Profil"}

class RLS_PT_studio(bpy.types.Panel):
    bl_idname = "RLS_PT_studio"
    bl_label = "Studio photo"
    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "Voiture"

    def draw(self, context):
        l, r, v = TRAD.ui(self.layout), studio(), _voiture(context); genre = r.get("genre") if r else None; g = l.row(align=True); g.enabled = v is not None
        for k, nom, _ in GENRES:
            c = g.box().column(align=True); i = _vignettes.get(k) if _vignettes else None
            if i: c.template_icon(icon_value=i.icon_id, scale=4.2)
            c.operator("rl_studio.poser", text=nom, depress=k == genre).genre = k
        if r is None: l.label(text="Un clic : le studio se pose sous la voiture" if v else "Clique d'abord sur une voiture"); return
        l.label(text="Caméras du studio"); g = l.row(align=True)
        for o in sorted(cameras(), key=lambda o: list(CAMERAS).index(o.name.split(".")[0]) if o.name.split(".")[0] in CAMERAS else 9): g.operator("rl_studio.camera", text=CAMERAS.get(o.name.split(".")[0], o.name), depress=context.scene.camera == o).nom = o.name
        def ligne(t): s = l.split(factor=.42, align=True); s.label(text=t); return s.row(align=True)
        if "Couleur" in r:
            s = suivi(r); c = ligne("Mur"); c.enabled = not s; c.prop(r, '["Couleur"]', text=""); l.operator("rl_studio.suivre", text="Suivre la peinture de la voiture", icon="CHECKBOX_HLT" if s else "CHECKBOX_DEHLT", emboss=False)
        for k in REGLAGES:
            if k in r and not (k == "Anneau" and genre != "ue6_joueurs"): ligne(k).prop(r, '["%s"]' % k, text="", slider=True)
        g = l.row(align=True); c = g.row(align=True); c.enabled = v is not None; c.operator("rl_studio.poser", text="Recaler", icon="FILE_REFRESH").genre = ""; g.operator("rl_studio.retirer", text="Retirer", icon="X")

CLASSES = (RLS_OT_poser, RLS_OT_retirer, RLS_OT_camera, RLS_OT_suivre, RLS_PT_studio)
def register(pont):
    global _pont, _vignettes
    _pont = pont
    for c in CLASSES: TRAD.poser(c)
    _vignettes = bpy.utils.previews.new()
    for k, _, _ in GENRES:
        f = os.path.join(ICI, "rl_studio_%s.jpg" % k)
        if os.path.isfile(f): _vignettes.load(k, f, "IMAGE")
    bpy.app.handlers.depsgraph_update_post.append(_moteur)
def unregister():
    global _vignettes
    if _moteur in bpy.app.handlers.depsgraph_update_post: bpy.app.handlers.depsgraph_update_post.remove(_moteur)
    if _vignettes is not None: bpy.utils.previews.remove(_vignettes); _vignettes = None
    for c in reversed(CLASSES):
        try: bpy.utils.unregister_class(c)
        except Exception: pass
