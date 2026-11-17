"""blender -b --factory-startup --python verifier_rig.py -- <dossier Voitures>
Monte le rig sur CHAQUE voiture (copie en memoire, rien n'est enregistre) et verifie : rien ne bouge au repos, les roues avancent dans le bon sens,
seules les roues avant braquent. Variable RL_PORTING = dossier de l'application (par defaut : le depot)."""
import bpy, sys, os, glob, math
from mathutils import Vector
sys.path.insert(0, os.path.join(os.environ.get("RL_PORTING", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "blender_addon"))
import rl_porting_rig as R
R.register()
racine = sys.argv[sys.argv.index("--") + 1]
def bb(o):
    dg = bpy.context.evaluated_depsgraph_get(); e = o.evaluated_get(dg)
    p = [e.matrix_world @ Vector(c) for c in e.bound_box]
    return Vector([min(q[i] for q in p) for i in range(3)]), Vector([max(q[i] for q in p) for i in range(3)])
def pos(o, idx):
    dg = bpy.context.evaluated_depsgraph_get(); e = o.evaluated_get(dg); me = e.to_mesh(); p = e.matrix_world @ me.vertices[idx].co; e.to_mesh_clear(); return p
bons = mauvais = 0
liste = sorted(glob.glob(os.path.join(racine, "*", "*.blend")))
for blend in liste:
    d = os.path.basename(os.path.dirname(blend))
    if os.path.basename(blend) != d + ".blend":
        continue
    try:
        bpy.ops.wm.open_mainfile(filepath=blend)
        colls = [c for c in bpy.data.collections if c.name != "Collection" and len(c.all_objects)]
        if not colls:
            print("KO", d, "aucune collection"); mauvais += 1; continue
        coll = colls[0]
        if coll.name not in [c.name for c in bpy.context.scene.collection.children]:
            bpy.context.scene.collection.children.link(coll)
        avant = {o.name: (bb(o)[0].copy(), bb(o)[1].copy()) for o in coll.all_objects}
        arm = R.monter(coll)
        if arm is None:
            print("KO", d, "monter -> None (objets:", sorted(o.name for o in coll.all_objects)[:8], ")"); mauvais += 1; continue
        bpy.context.view_layer.update()
        freins = [o for o in coll.all_objects if o.name.startswith("Frein_")]
        def bb_union(o):                       # la caisse + ses freins detaches = la caisse d'origine
            l, h = bb(o)
            if o.type == "MESH" and not o.name.startswith(("Roue_", "Frein_", "COL_")):
                for f in freins:
                    fl, fh = bb(f); l = Vector([min(l[i], fl[i]) for i in range(3)]); h = Vector([max(h[i], fh[i]) for i in range(3)])
            return l, h
        def dist(n, lo, hi):                   # les roues (et leurs freins) peuvent descendre jusqu'au sol commun : on ne compare alors que x/y
            l, h = bb_union(bpy.data.objects[n])
            if n.startswith("Roue_") or not n.startswith(("COL_", "FORME_")):
                if not n.startswith("Roue_"):          # caisse : les freins détachés reculent dans la roue, la largeur peut donc diminuer
                    return max(abs(l.x - lo.x), abs(h.x - hi.x), abs(h.z - hi.z), max(0.0, h.y - hi.y), max(0.0, lo.y - l.y))   # ne doit pas s'élargir
                return max(Vector((l.x - lo.x, l.y - lo.y)).length, Vector((h.x - hi.x, h.y - hi.y)).length)
            return max((l - lo).length, (h - hi).length)
        ecart = max(dist(n, lo, hi) for n, (lo, hi) in avant.items())
        roues = [o for o in coll.all_objects if o.name.startswith("Roue_")]
        sols = [bb(o)[0].z for o in roues]
        sol_ok = max(sols) - min(sols) < 1e-3          # les 4 roues touchent le même sol
        rac = arm.pose.bones["C_Racine"]
        idx = {}
        for o in roues:
            dg = bpy.context.evaluated_depsgraph_get(); e = o.evaluated_get(dg); me = e.to_mesh()
            idx[o.name] = max(range(len(me.vertices)), key=lambda i: (e.matrix_world @ me.vertices[i].co).z); e.to_mesh_clear()
        idx2 = {}
        for o in roues:
            dg = bpy.context.evaluated_depsgraph_get(); e = o.evaluated_get(dg); me = e.to_mesh()
            idx2[o.name] = max(range(len(me.vertices)), key=lambda i: (e.matrix_world @ me.vertices[i].co).x); e.to_mesh_clear()
        t0 = {o.name: pos(o, idx[o.name]) for o in roues}
        u0 = {o.name: pos(o, idx2[o.name]) for o in roues}
        rac["Rotation roues"] = 0.4; rac["Rotation roues AR"] = 0.4; arm.update_tag(); bpy.context.view_layer.update()
        avance = all((pos(o, idx[o.name]) - t0[o.name]).x > 0.01 for o in roues)
        rac["Rotation roues"] = 0; rac["Rotation roues AR"] = 0; rac["Direction"] = 1.0; arm.update_tag(); bpy.context.view_layer.update()
        r2 = {o.name: bb(o) for o in roues}
        av = [o for o in roues if bb(o)[0].x > sum(bb(p)[0].x for p in roues) / 4]
        ar = [o for o in roues if o not in av]
        dir_ok = all((pos(o, idx2[o.name]) - u0[o.name]).length > 0.01 for o in av) and all((pos(o, idx2[o.name]) - u0[o.name]).length < 1e-4 for o in ar)
        ok = ecart < 1e-4 and sol_ok and avance and dir_ok and len(arm.data.bones) == 34 and 1.5 < rac["Empattement"] < 6 and 0.2 < rac["Rayon roue"] < 0.9
        bons += ok; mauvais += (not ok)
        print("OK " if ok else "KO ", d, "| ecart %.5f" % ecart, "sol", sol_ok, "avance", avance, "dir", dir_ok, "empatt %.2f rayon %.2f" % (rac["Empattement"], rac["Rayon roue"]), "corps", len(R.corps_de(arm)), flush=True)
    except Exception as e:
        print("KO", d, "exception", repr(e)); mauvais += 1
print("BILAN bons", bons, "mauvais", mauvais, "sur", len(liste))
