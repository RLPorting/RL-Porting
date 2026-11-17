"""blender -b --factory-startup --python roues_propres.py -- <voiture.blend> <roue.blend>
Remplace les 4 roues generiques (« Roue_* », OEM+) d'une voiture par SA roue (le jeu de roues de meme nom : voitures sous licence, etc.).
Garde position et echelle de chaque roue ; retourne le maillage du cote qui le demande (la face de la jante doit regarder vers l'exterieur).
Les images de la roue sont copiees dans <voiture>/textures (chemins relatifs). Enregistre le .blend de la voiture."""
import bpy, sys, os, shutil
import bmesh

def neutraliser_roues(mats):
    """Couleurs de jantes : une « Couleur principale » tres saturee est un reglage d'apercu du jeu (jante verte...) -> gris clair ;
    une carte de normales branchee sur la couleur de base (diffuse absente) -> la couleur principale du materiau."""
    import re, colorsys
    for m in mats:
        if m is None or not m.node_tree or not m.name.startswith("RL wheel_"):
            continue
        for g in m.node_tree.nodes:
            if g.type != "GROUP" or not g.node_tree:
                continue
            nt = g.node_tree
            if "Couleur principale" in g.inputs:
                c = tuple(g.inputs["Couleur principale"].default_value)[:3]; h, sa, v = colorsys.rgb_to_hsv(*c)
                if sa > 0.5 and v > 0.4:
                    g.inputs["Couleur principale"].default_value = (0.8, 0.8, 0.8, 1)
                    for it in nt.interface.items_tree:
                        if getattr(it, "in_out", "") == "INPUT" and it.name == "Couleur principale":
                            it.default_value = (0.8, 0.8, 0.8, 1)
            gi = next((n for n in nt.nodes if n.type == "GROUP_INPUT"), None)
            for l in list(nt.links):
                if l.to_socket.name == "Base Color" and l.from_node.type == "TEX_IMAGE" and l.from_node.image and re.search(r"_N\.\w+(\.\d+)?$", l.from_node.image.name):
                    dest = l.to_socket
                    nt.links.remove(l)
                    if gi and "Couleur principale" in [o.name for o in gi.outputs]:
                        nt.links.new(gi.outputs["Couleur principale"], dest)

a = sys.argv[sys.argv.index("--") + 1:]
CAR, ROUE = a[0], a[1]
bpy.ops.wm.open_mainfile(filepath=CAR)
roues = [o for o in bpy.data.objects if o.type == "MESH" and o.name.startswith("Roue_")]
assert len(roues) == 4, "4 roues attendues"
coll = roues[0].users_collection[0]
avant_img = set(bpy.data.images.keys()); avant_obj = set(bpy.data.objects.keys())
with bpy.data.libraries.load(ROUE, link=False) as (src, dst):
    dst.objects = [src.objects[0]]
modele = dst.objects[0]
assert modele is not None and modele.type == "MESH"
# images de la roue -> textures de la voiture
tex = os.path.join(os.path.dirname(CAR), "textures"); os.makedirs(tex, exist_ok=True)
for k in list(bpy.data.images.keys()):
    if k in avant_img:
        continue
    im = bpy.data.images[k]
    if im.packed_file or not im.filepath:
        continue
    fp = im.filepath
    srcp = os.path.normpath(os.path.join(os.path.dirname(ROUE), fp[2:])) if fp.startswith("//") else fp
    if os.path.isfile(srcp):
        nom = "roue_" + os.path.basename(srcp)
        shutil.copyfile(srcp, os.path.join(tex, nom))
        im.filepath = "//textures/" + nom
# cote exterieur du modele : le materiau qui s'ecarte le plus du plan median (la jante, creuse ou bombee)
me0 = modele.data
somme = {}
for p in me0.polygons:
    for v in p.vertices:
        s = somme.setdefault(p.material_index, [0.0, 0]); s[0] += me0.vertices[v].co.y; s[1] += 1
moy = {i: s[0] / s[1] for i, s in somme.items()}
cle = max(moy, key=lambda i: abs(moy[i]))
sortie = 1 if moy[cle] >= 0 else -1
print("ROUE modele", modele.name, "polys", len(me0.polygons), "face exterieure y", sortie, "moyennes", {i: round(m, 4) for i, m in moy.items()})
for o in roues:
    cote = 1 if o.matrix_world.translation.y > 0 else -1
    nouveau = me0.copy(); nouveau.name = "Roue_" + o.name[5:]
    if cote != sortie:
        bm = bmesh.new(); bm.from_mesh(nouveau)
        for v in bm.verts:
            v.co.y = -v.co.y
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
        bm.to_mesh(nouveau); bm.free()
    ancien = o.data
    interieur_avant = min(abs(o.location.y + o.scale.y * v.co.y) for v in ancien.vertices)   # face interieure = sur l'os (placement du jeu)
    o.data = nouveau
    o.scale.y = o.scale.x                                                                     # taille uniforme
    interieur = min(abs(o.location.y + o.scale.y * v.co.y) for v in nouveau.vertices)
    o.location.y += (1.0 if o.location.y > 0 else -1.0) * (interieur_avant - interieur)
    if ancien.users == 0:
        bpy.data.meshes.remove(ancien)
bpy.data.objects.remove(modele, do_unlink=True)
neutraliser_roues(bpy.data.materials)
coll["roues_propres"] = os.path.basename(ROUE)
bpy.ops.wm.save_mainfile()
print("ROUES_OK", CAR)
