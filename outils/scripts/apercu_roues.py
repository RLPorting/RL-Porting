"""blender -b --factory-startup --python apercu_roues.py -- <dossier_roues> [--force] : apercu.png (384x384, Eevee) de chaque roue, un seul Blender."""
import bpy, os, sys, math
from mathutils import Vector
args = sys.argv[sys.argv.index("--") + 1:]; ROOT = args[0]; FORCE = "--force" in args
def rendre(blend, png):
    bpy.ops.wm.open_mainfile(filepath=blend)
    sc = bpy.context.scene
    objs = [o for o in bpy.data.objects if o.type == "MESH"]
    if not objs: return False
    pts = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))); mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    ctr = (mn + mx) / 2; s = max((mx - mn).length, 0.01)
    # côté EXTÉRIEUR de la roue (comme les miniatures officielles) : les rayons/le moyeu sont du côté où la jante a le plus de surface
    cote = -1.0
    try:
        aire = 0.0; mom = 0.0
        for o in objs:
            me = o.data; mw = o.matrix_world
            pn = lambda m: m is not None and m.node_tree is not None and any(nd.type == "GROUP" and nd.node_tree and nd.node_tree.name.endswith("| Pneu") for nd in m.node_tree.nodes)
            jante = {i for i, sl in enumerate(o.material_slots) if sl.material and not pn(sl.material)} or {0}
            for p in me.polygons:
                if p.material_index in jante:
                    c = mw @ p.center; aire += p.area; mom += p.area * (c.y - ctr.y)
        if aire > 0 and abs(mom / aire) > 1e-5: cote = 1.0 if mom > 0 else -1.0
        if any(o.get("rl_cote_inverse") for o in objs): cote = -cote      # face montrée par la miniature (roues_cotes_inverses.txt)
    except Exception: pass
    for e in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try: sc.render.engine = e; break
        except Exception: pass
    sc.render.resolution_x = sc.render.resolution_y = 384; sc.view_settings.view_transform = "AgX"
    w = bpy.data.worlds.new("W"); sc.world = w; w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.35, 0.37, 0.42, 1); w.node_tree.nodes["Background"].inputs[1].default_value = 1.0
    for loc, p in (((1.2, -1.4 * cote * -1, 1.0), 400), ((-1.4, -0.8 * cote * -1, 0.4), 150), ((0.2, 1.6 * cote * -1, 0.8), 150)):
        L = bpy.data.lights.new("L", "AREA"); L.energy = p * s * s; L.size = s
        o = bpy.data.objects.new("L", L); sc.collection.objects.link(o); o.location = ctr + Vector(loc) * s
        o.rotation_euler = (ctr - o.location).to_track_quat("-Z", "Y").to_euler()
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); sc.collection.objects.link(cam)
    cam.data.lens = 60; cam.data.show_passepartout = True; cam.data.passepartout_alpha = 1.0
    cam.location = ctr + Vector((0.45, cote, 0.28)).normalized() * s * 1.9
    cam.rotation_euler = (ctr - cam.location).to_track_quat("-Z", "Y").to_euler(); sc.camera = cam
    sc.render.film_transparent = False; sc.render.filepath = png; bpy.ops.render.render(write_still=True)
    return True
n = 0
for d in sorted(os.listdir(ROOT)):
    p = os.path.join(ROOT, d); b = os.path.join(p, d + ".blend"); a = os.path.join(p, "apercu.png")
    if os.path.isfile(b) and (FORCE or not os.path.exists(a)):
        try: rendre(b, a); n += 1
        except Exception as e: print("ECHEC", d, str(e)[:100])
        if n % 20 == 0: print("apercus", n, flush=True)
print("APERCUS_FINI", n)
