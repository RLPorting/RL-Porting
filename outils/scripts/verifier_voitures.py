"""blender -b --factory-startup --python verifier_voitures.py -- <dossier Voitures> <sortie.jsonl>
Audit des materiaux/shaders de chaque voiture : carrosserie et chassis avec leur groupe de shader, entrees du decal et des phares,
images introuvables, noeuds image vides, roues. Une ligne JSON par voiture (cle « pb » = problemes ; vide = voiture saine)."""
import bpy, sys, os, glob, json, re
racine, sortie = sys.argv[sys.argv.index("--") + 1:][:2]
out = open(sortie, "w", encoding="utf-8")
for blend in sorted(glob.glob(os.path.join(racine, "*", "*.blend"))):
    d = os.path.basename(os.path.dirname(blend))
    if os.path.basename(blend) != d + ".blend":
        continue
    pb = []
    r = {"voiture": d, "pb": pb}
    try:
        bpy.ops.wm.open_mainfile(filepath=blend)
        base = os.path.dirname(blend)
        objs = [o for o in bpy.data.objects if o.type == "MESH"]
        corps = [o for o in objs if not o.name.startswith("Roue_")]
        roues = [o for o in objs if o.name.startswith("Roue_")]
        r["n_corps"] = len(corps); r["n_roues"] = len(roues)
        if not corps: pb.append("pas de carrosserie")
        if len(roues) != 4: pb.append("%d roues" % len(roues))
        # materiaux utilises
        mats = {}
        for o in objs:
            for s in o.material_slots:
                if s.material is None:
                    pb.append("emplacement vide sur " + o.name)
                else:
                    mats.setdefault(s.material.name, []).append(o.name)
        r["materiaux"] = sorted(mats)
        a_carro = a_chassis = False
        for m, noms in mats.items():
            mat = bpy.data.materials[m]
            if not mat.node_tree:
                pb.append("matiere sans noeuds: " + m); continue
            grp = [n for n in mat.node_tree.nodes if n.type == "GROUP" and n.node_tree]
            low = m.lower()
            if "carrosserie" in low and "(texture)" in low:
                a_carro = True                      # carrosserie a simple texture (Homer, Mystery Machine) : pas de peinture ni de decal, normal
            elif "carrosserie" in low and re.search(r" \d+$", m):
                a_carro = True                      # peintures secondaires (« ... 2 ») : seule la principale porte le decal
            elif "carrosserie" in low:
                a_carro = True
                if not grp: pb.append("carrosserie sans groupe")
                else:
                    ins = [i.name for i in grp[0].inputs]
                    avec_decals = os.path.isfile(os.path.join(base, "decals", "decals.json"))     # pas de decals prepares = pas d'emplacement de decal, normal
                    for k, alt in (("Opacité du décal", "Décal (0/1)"), ("Couleur peinture", None), ("Métal", "Métal peinture")):      # groupes simplifiés : « Décal (0/1) », « Métal peinture »
                        if k not in ins and alt not in ins and (avec_decals or k != "Opacité du décal"): pb.append("carrosserie: entree manquante " + k)
                    if avec_decals and "Décal" not in grp[0].node_tree.nodes: pb.append("carrosserie: pas de noeud Décal")
            if "châssis" in low or "chassis" in low:
                a_chassis = True
                if not grp: pb.append("chassis sans groupe")
                else:
                    ins = [i.name for i in grp[0].inputs]
                    for k in ("Couleur phares", "Force phares", "Couleur feux arrière", "Force feux arrière"):
                        if k not in ins: pb.append("chassis: entree manquante " + k)
                    for i in grp[0].inputs:
                        if i.name == "Force phares" and i.default_value <= 0: pb.append("phares eteints (force 0)")
                        if i.name == "Couleur feux arrière":
                            v = tuple(i.default_value)
                            if v[0] > 0.8 and v[1] < 0.2 and v[2] < 0.2 and False: pass
        if not a_carro: pb.append("AUCUNE matiere de carrosserie")
        if not a_chassis: pb.append("AUCUNE matiere de chassis")
        # images : fichier present ?
        manq = []
        for im in bpy.data.images:
            if im.source != "FILE" or im.packed_file: continue
            fp = bpy.path.abspath(im.filepath, library=im.library) if im.filepath else ""
            if im.name in ("Render Result", "Viewer Node"): continue
            if not fp or not os.path.isfile(fp):
                if im.users > 0: manq.append(im.name)
        if manq: pb.append("images introuvables: " + ", ".join(manq[:4]) + (" (+%d)" % (len(manq) - 4) if len(manq) > 4 else ""))
        # noeuds image sans image
        vides = 0
        for m in bpy.data.materials:
            if m.node_tree and m.users:
                for n in m.node_tree.nodes:
                    if n.type == "TEX_IMAGE" and n.image is None and not n.mute: vides += 1
                    if n.type == "GROUP" and n.node_tree:
                        for nn in n.node_tree.nodes:
                            if nn.type == "TEX_IMAGE" and nn.image is None and nn.name != "Décal": vides += 1
        if vides: pb.append("%d noeud(s) image sans image" % vides)
        # roues
        for o in roues:
            if not len(o.material_slots) or not len(o.data.polygons): pb.append("roue vide " + o.name)
            s = o.scale
            if min(s) < 0.2 or max(s) > 3: pb.append("echelle de roue bizarre %s %s" % (o.name, tuple(round(x, 2) for x in s)))
        r["roues_propres"] = next((c.get("roues_propres") for c in bpy.data.collections if c.get("roues_propres")), None)
        # UV
        for o in corps:
            if not o.data.uv_layers: pb.append("pas d'UV sur " + o.name)
    except Exception as e:
        pb.append("exception " + repr(e))
    out.write(json.dumps(r, ensure_ascii=False) + "\n"); out.flush()
print("AUDIT_FIN")
