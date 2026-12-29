"""blender -b --factory-startup --python apercu_balles.py -- <a.blend> <b.blend> …   : image d'aperçu de chaque balle (studio simple, 3/4 avant), « apercu.png » à côté du fichier.
Le jeu n'a pas de miniature des balles. Un seul Blender pour toutes (2026-12-29 ; avant : un par balle)."""
import bpy, os, sys
from mathutils import Vector


def apercu(fichier):
    bpy.ops.wm.open_mainfile(filepath=fichier, load_ui=False)
    sc = bpy.context.scene
    objs = [o for o in bpy.data.objects if o.type == "MESH"]
    pts = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))); mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    ctr = (mn + mx) / 2; size = max((mx - mn).x, (mx - mn).y)
    sc.render.engine = "CYCLES"; sc.cycles.device = "CPU"; sc.cycles.samples = 28; sc.cycles.use_denoising = True
    sc.render.threads_mode = "FIXED"; sc.render.threads = 4
    sc.render.resolution_x, sc.render.resolution_y = 960, 540; sc.render.resolution_percentage = 100
    sc.view_settings.view_transform = "AgX"
    w = bpy.data.worlds.new("W"); sc.world = w; w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.05, 0.055, 0.07, 1); w.node_tree.nodes["Background"].inputs[1].default_value = 1.0
    def area(loc, power, sz, col=(1, 1, 1)):
        L = bpy.data.lights.new("L", "AREA"); L.energy = power; L.size = sz; L.color = col
        o = bpy.data.objects.new("L", L); sc.collection.objects.link(o); o.location = loc
        o.rotation_euler = (ctr - o.location).to_track_quat("-Z", "Y").to_euler()
    s = size
    area(ctr + Vector((s * 0.9, -s * 1.1, s * 1.3)), 150 * s * s, s * 1.3)
    area(ctr + Vector((-s * 1.2, -s * 0.8, s * 0.7)), 55 * s * s, s * 1.5, (0.85, 0.92, 1))
    area(ctr + Vector((-s * 0.8, s * 1.4, s * 1.0)), 90 * s * s, s * 1.0)
    bpy.ops.mesh.primitive_plane_add(size=s * 12, location=(ctr.x, ctr.y, mn.z))
    fl = bpy.context.active_object; m = bpy.data.materials.new("sol"); m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]; b.inputs["Base Color"].default_value = (0.06, 0.065, 0.075, 1); b.inputs["Roughness"].default_value = 0.45; fl.data.materials.append(m)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); sc.collection.objects.link(cam)
    cam.data.lens = 50; cam.data.show_passepartout = True; cam.data.passepartout_alpha = 1.0     # regle : toute camera creee a le passepartout
    cam.location = ctr + Vector((s * 1.55, -s * 1.35, s * 0.62))
    cam.rotation_euler = (ctr + Vector((0, 0, -s * 0.05)) - cam.location).to_track_quat("-Z", "Y").to_euler(); sc.camera = cam
    sc.render.filepath = os.path.join(os.path.dirname(fichier), "apercu.png")
    bpy.ops.render.render(write_still=True)


for f in sys.argv[sys.argv.index("--") + 1:]:
    try: apercu(f); print("APERCU", os.path.basename(f), flush=True)
    except Exception as e: print("ECHEC de l'aperçu de %s : %s" % (os.path.basename(f), e), flush=True)
