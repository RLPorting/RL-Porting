"""blender -b --factory-startup --python decal_tous_materiaux.py -- <voiture.blend> [--essai]
Donne l'emplacement de décalcomanie (« Décal ») à TOUS les matériaux de carrosserie d'une voiture déjà construite.
Avant, seul le premier en avait un : sur les voitures à deux matériaux de carrosserie (Dodge Charger Daytona...), le plus grand
restait sans décalcomanie. On recopie le groupe du matériau qui a l'emplacement, en gardant les images et réglages de chaque matériau."""
import bpy, sys
args = sys.argv[sys.argv.index("--") + 1:]
blend = args[0]; essai = "--essai" in args
bpy.ops.wm.open_mainfile(filepath=blend)


def groupe(m):
    if not m or not m.node_tree: return None
    return next((g for g in m.node_tree.nodes if g.type == "GROUP" and g.node_tree and g.node_tree.name.endswith("| Carrosserie")), None)


def images_par_role(nt):
    """images du groupe repérées par l'entrée qu'elles alimentent (« Diffuse », « Masque... »)"""
    out = {}
    for n in nt.nodes:
        if n.type == "TEX_IMAGE" and n.name != "Décal":
            for l in n.outputs["Color"].links:
                out[l.to_socket.name] = n.image
    return out


mats = [m for m in bpy.data.materials if m.name.startswith("RL Carrosserie (peinture)")]
modele = next((groupe(m) for m in mats if groupe(m) and "Décal" in groupe(m).node_tree.nodes), None)
if modele is None:
    print("DECAL_RIEN pas d'emplacement modèle"); sys.exit(0)
faits = []
for m in mats:
    g = groupe(m)
    if g is None: continue
    if "Décal" in g.node_tree.nodes:
        continue
    imgs = images_par_role(g.node_tree)
    vals = {i.name: (tuple(i.default_value) if hasattr(i.default_value, "__len__") else i.default_value) for i in g.inputs if hasattr(i, "default_value")}
    ancien = g.node_tree.name
    nt = modele.node_tree.copy()
    for n in nt.nodes:                                     # images propres à ce matériau
        if n.type == "TEX_IMAGE" and n.name != "Décal":
            for l in n.outputs["Color"].links:
                if l.to_socket.name in imgs and imgs[l.to_socket.name] is not None:
                    n.image = imgs[l.to_socket.name]
    sortie_old = [(l.to_node, l.to_socket.name) for l in g.outputs[0].links]
    vieux = g.node_tree
    g.node_tree = nt
    vieux.name = ancien + " (avant décal)"; nt.name = ancien          # même nom qu'avant (« | Carrosserie » reconnu partout)
    if vieux.users == 0: bpy.data.node_groups.remove(vieux)
    for to_node, to_sock in sortie_old:                                # le changement de groupe coupe le lien vers la sortie
        m.node_tree.links.new(g.outputs[0], to_node.inputs[to_sock])
    for k, v in vals.items():                              # réglages (couleur de peinture, métal...) gardés
        if k in g.inputs:
            try: g.inputs[k].default_value = v
            except Exception: pass
    for k in ("Opacité du décal",):                         # entrées propres au décal : valeurs du modèle (sinon décalées)
        if k in g.inputs: g.inputs[k].default_value = 0.0
    if "Teinte du décal" in g.inputs: g.inputs["Teinte du décal"].default_value = (1.0, 1.0, 1.0, 1.0)
    faits.append(m.name)
print("DECAL_MATERIAUX", faits)
if faits and not essai:
    bpy.ops.wm.save_mainfile()
print("DECAL_OK", len(faits))
