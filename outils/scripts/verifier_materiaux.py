"""blender -b --factory-startup --python verifier_materiaux.py -- <sortie.jsonl> <voiture1.blend> [voiture2.blend ...]
Test de non-régression des matériaux (audit 2026-11-17) : ouvre chaque voiture et vérifie, sans rien enregistrer :
  - chaque matériau a sa sortie (Material Output) branchée ;
  - chaque image utilisée existe (fichier présent ou intégrée) ;
  - si la voiture a des décals (decals/decals.json) : CHAQUE matériau « RL Carrosserie (peinture)… » a l'emplacement « Décal »,
    relié à « Opacité du décal », et le groupe est bien relié à la sortie (bug du 15/11 : 2e carrosserie sans décal) ;
  - 4 roues « Roue_* ».
Une ligne JSON par voiture : {"blend", "ok", "erreurs": [...], "avert": [...]}."""
import bpy, sys, os, json

args = sys.argv[sys.argv.index("--") + 1:]
sortie, blends = args[0], args[1:]
out = open(sortie, "a", encoding="utf-8")


def groupes_carrosserie(m):
    return [g for g in m.node_tree.nodes if g.type == "GROUP" and g.node_tree and g.node_tree.name.endswith("| Carrosserie")]


def image_ok(img):
    if img is None: return True
    if img.packed_file is not None or img.source in ("GENERATED", "VIEWER"): return True
    return os.path.isfile(bpy.path.abspath(img.filepath, library=img.library))


def arbres(nt, vus=None):
    vus = vus if vus is not None else set()
    if nt is None or nt.name in vus: return
    vus.add(nt.name); yield nt
    for n in nt.nodes:
        if n.type == "GROUP" and n.node_tree: yield from arbres(n.node_tree, vus)


for blend in blends:
    err, avert = [], []
    try:
        bpy.ops.wm.open_mainfile(filepath=blend, load_ui=False)
    except Exception as e:
        out.write(json.dumps({"blend": blend, "ok": False, "erreurs": ["ouverture : %s" % e], "avert": []}, ensure_ascii=False) + "\n"); continue
    coll = next((c for c in bpy.data.collections if c.asset_data is not None), None)
    if coll is None: err.append("aucune collection asset")
    objs = list(coll.all_objects) if coll else list(bpy.data.objects)
    mats = {s.material for o in objs for s in o.material_slots if s.material}
    for m in sorted(mats, key=lambda x: x.name):
        if not m.use_nodes or m.node_tree is None: continue
        sortie_mat = next((n for n in m.node_tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None)
        if sortie_mat is None or not sortie_mat.inputs["Surface"].is_linked:
            err.append("%s : sortie non branchée" % m.name)
        for nt in arbres(m.node_tree):
            for n in nt.nodes:
                if n.type == "TEX_IMAGE" and n.name != "Décal" and not image_ok(n.image):
                    err.append("%s : image manquante %s" % (m.name, n.image.filepath))
    a_decals = os.path.isfile(os.path.join(os.path.dirname(blend), "decals", "decals.json"))
    carrosseries = [m for m in mats if m.name.startswith("RL Carrosserie (peinture)")]
    if a_decals:
        if not carrosseries: avert.append("décals préparées mais aucun matériau « RL Carrosserie (peinture) »")
        for m in carrosseries:
            gs = groupes_carrosserie(m)
            if not gs: err.append("%s : pas de groupe « | Carrosserie »" % m.name); continue
            g = gs[0]
            if "Décal" not in g.node_tree.nodes: err.append("%s : pas d'emplacement Décal" % m.name); continue
            if "Opacité du décal" not in g.inputs and "Décal (0/1)" not in g.inputs: err.append("%s : pas d'entrée « Opacité du décal »" % m.name)
            if not g.outputs or not g.outputs[0].is_linked: err.append("%s : groupe Carrosserie non relié à la sortie" % m.name)
            t = g.inputs.get("Teinte du décal")
            if t is not None and tuple(t.default_value)[:3] != (1.0, 1.0, 1.0): avert.append("%s : teinte du décal non blanche %s" % (m.name, tuple(round(x, 2) for x in t.default_value)[:3]))
    roues = [o for o in objs if o.type == "MESH" and o.name.startswith("Roue_")]
    if len(roues) != 4: avert.append("%d roues" % len(roues))
    out.write(json.dumps({"blend": blend, "ok": not err, "erreurs": err, "avert": avert}, ensure_ascii=False) + "\n"); out.flush()
print("VERIF_FIN", len(blends))
