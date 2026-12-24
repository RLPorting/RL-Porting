"""Pièces que le jeu accroche à la voiture (ProductAsset_Body_TA.Attachments) : ailerons et kits (Maverick, Outlaw GXT, Nexus SC, Breakout X…), verres de phares,
filets de portière, hologrammes. Elles manquaient sur 41 voitures (2026-12-24). Modèles et textures : l'export normal du paquet (StaticMesh3 / SkeletalMesh3).
Matières : recettes de shaders_pieces.zip (mêmes calculs que le jeu, même traduction que les roues) ; une matière déjà sur la carrosserie est partagée avec elle,
donc la peinture et les décals suivent. poser(...) est appelé à la fin de construire_voiture.py ; un souci sur une pièce la laisse de côté, la voiture reste bonne."""
import bpy, json, os, re, zipfile
import numpy as np
import shaders_jeu as J, shaders_roues as S

ICI = os.path.dirname(os.path.abspath(__file__)); ZIP = os.path.join(ICI, "shaders_pieces.zip")
PRISES = {"PAS_Hat": "HatSocket", "PAS_Front": "FrontSocket", "PAS_Antenna": "AntennaSocket", "PAS_UnderGlow": "Underglow", "PAS_Root": "chassis_jnt"}      # table ProductAttachmentSockets du jeu


def recettes(pkg):
    try:
        with zipfile.ZipFile(ZIP) as z: return json.loads(z.read(pkg.lower() + ".json").decode("utf-8"))
    except (OSError, KeyError, ValueError): return {}


def fiche(upk, pkg):
    """[{modele, sk, os, M (repère des .psk, sans l'os), mats, impose}] des pièces à modèle, lues dans la fiche de la voiture"""
    p = S._ouvre(upk); L = [e for e in p.exports if e["classe"] == "ProductAsset_Body_TA"]; n = re.sub(r"_sf$", "", pkg.lower())
    e = next((e for e in L if e["nom"].lower() == n), None) or (L[0] if len(L) == 1 else None)
    if e is None: return []
    d = S.lire(p, e["i"] + 1); prises = {}
    for z in p.exports:
        if z["classe"] == "SkeletalMeshSocket" and z["outer"] == d.get("Mesh"): q = S.lire(p, z["i"] + 1); prises[str(q.get("SocketName")).lower()] = q
    R = []
    for a in d.get("Attachments") or []:
        if not isinstance(a, dict): continue
        sk = a.get("SkeletalMesh") or 0; i = sk or a.get("StaticMesh") or 0
        if not (isinstance(i, int) and i > 0): continue                      # effets seuls (étincelles, fumée) : pas de modèle
        nom = PRISES.get(str(a.get("Socket")), "chassis_jnt"); q = prises.get(nom.lower()); M = S._matrice({k: a.get(k) for k in ("Translation", "Rotation", "Scale")})
        if q: M = S._matrice({"Translation": q.get("RelativeLocation"), "Rotation": q.get("RelativeRotation"), "Scale3D": q.get("RelativeScale")}) @ M; nom = str(q.get("BoneName"))
        k = a.get("Material") or 0; R.append({"modele": S._nom(p, i), "sk": bool(sk), "os": nom, "M": M, "mats": S._emplacements(p, i) if sk else [], "impose": S._nom(p, k) if isinstance(k, int) and k > 0 else None})
    return R


def poids(psk, me, ech, M):
    """pièce à squelette : [(os en minuscules, poids)] de chaque sommet, repris du point le plus proche du .psk (le maillage assemblé a perdu l'ordre des points)"""
    from mathutils.kdtree import KDTree
    q = S._psk(psk); P = (q["P"] @ M[:3, :3].T + M[:3, 3]) * ech; t = KDTree(len(P)); [t.insert(tuple(v), k) for k, v in enumerate(P)]; t.balance(); D = {}
    for w, k, b in q["poids"]: D.setdefault(k, []).append((q["noms_os"][b], w))
    return [D.get(t.find(v.co)[1], []) for v in me.vertices]


def matiere(nm, r, T, uv2, vc):
    """matière Blender d'une recette (même montage que les roues)"""
    IM = {s: T.lire(t if t.get("ou") or "unie" in t or t["nom"] == "TYPES" else dict(t, unie=S.neutre(t["nom"]))) for s, t in r["textures"]}; sans = [t["nom"] for s, t in r["textures"] if IM[s] is None]
    if sans: raise LookupError("textures introuvables : " + ", ".join(map(str, sans)))
    tr = {"D": J.Dag([tuple(x) for x in r["D"]]), "sorties": r["sorties"], "zone": None}; df = {a: tuple(v) if isinstance(v, list) else v for a, v in r["defauts"].items()}
    m, E, gn = J.matiere(nm, nm + " | Pièce", tr, IM, {s: t.get("param", "") for s, t in r["textures"]}, uv2=uv2, couleurs=vc, alpha=r["alpha"], defauts=df, peinture=None, inutiles=r.get("inutiles", ()))
    if E.manque: raise LookupError("entrées inconnues : " + ", ".join(sorted(map(str, E.manque))))
    m.use_backface_culling = not r["deux"] and r["melange"] in ("BLEND_Translucent", "BLEND_Additive")
    if r["melange"] in ("BLEND_Translucent", "BLEND_Additive"): m.surface_render_method = "BLENDED"
    return m


def poser(body, arm, pkg, exp, upk, commun, dossier_tex, image, ech, echelle=1.0):
    """-> compte rendu {pièce : état}. body : carrosserie finie (matières du jeu déjà posées) ; arm : squelette du jeu ou None"""
    from mathutils import Matrix
    L = fiche(upk, pkg); R_ = recettes(pkg); fait = {}
    if not L: return fait
    with zipfile.ZipFile(J.ZIP) as z: types = json.loads(z.read("types.json").decode("utf-8"))
    T = S.Textures(exp, dossier_tex, image, commun, types); siennes = {str(m["rl_mat"]): m for m in body.data.materials if m and "rl_mat" in m}; neuves = {}
    corps_psk = next((os.path.join(exp, "SkeletalMesh3", f) for f in sorted(os.listdir(os.path.join(exp, "SkeletalMesh3"))) if f.lower().endswith(".psk") and not any(f.lower() == x["modele"].lower() + ".psk" for x in L)), None)
    os_ = S._psk(corps_psk)["os"] if corps_psk else {}; vus = set()
    for x in L:
        if (x["modele"], x["M"].tobytes()) in vus: continue
        vus.add((x["modele"], x["M"].tobytes())); f = os.path.join("SkeletalMesh3", x["modele"] + ".psk") if x["sk"] else os.path.join("StaticMesh3", x["modele"] + ".pskx"); me = None
        try:
            M = os_.get(x["os"].lower(), np.eye(4)) @ x["M"]
            me, noms, uv2, vc, _ = S.assembler(body.name + " - " + x["modele"], exp, upk, [(f, M, None, (x["mats"], [x["impose"]] * 8 if x["impose"] else []), None)], R_, ech)
            for n in noms:
                if n not in siennes and "Couleur peinture" in R_[n]["defauts"]:      # pièce peinte comme la caisse, sous un autre nom de matière (capuchon de l'Emperor II)
                    m = next((m for m in body.data.materials if m and m.node_tree and any(g.type == "GROUP" and "Couleur peinture" in g.inputs for g in m.node_tree.nodes)), None)
                    if m: siennes[n] = m
                if n not in siennes and n not in neuves: neuves[n] = matiere("RL Pièce " + re.sub(r"^(mic|mat)_", "", n), R_[n], T, uv2, vc); neuves[n]["rl_mat"] = n
                me.materials.append(siennes.get(n) or neuves[n])
            P = poids(S._fichier(exp, f), me, ech, M) if x["sk"] else None; me.transform(Matrix.Scale(echelle, 4)); o = bpy.data.objects.new(me.name, me); body.users_collection[0].objects.link(o); o["rl_piece"] = x["modele"]
            if arm is not None:
                os_arm = {b.name.lower(): b.name for b in arm.data.bones}; base = os_arm.get(x["os"].lower(), "chassis_jnt"); G = {}
                for k in range(len(me.vertices)):
                    w = [(os_arm[a], b) for a, b in (P[k] if P else ()) if a in os_arm] or [(base, 1.0)]
                    for a, b in w: G.setdefault(a, {}).setdefault(round(b, 3), []).append(k)
                for a, d in G.items():
                    g = o.vertex_groups.new(name=a); [g.add(v, b, "REPLACE") for b, v in d.items()]
                md = o.modifiers.new("Squelette (os du jeu)", "ARMATURE"); md.object = arm; o.parent = arm
            else: o.parent = body
            fait[x["modele"]] = {"faces": len(me.polygons), "matières": ["%s%s" % (n, " (carrosserie)" if n in siennes else "") for n in noms]}
        except Exception as e:
            fait[x["modele"]] = "laissée : %s" % e
            if me is not None and me.users == 0: bpy.data.meshes.remove(me)
    for im in bpy.data.images:
        if im.get("rl_jeu") and im.source == "FILE" and not im.packed_file and not im.name.lower().endswith(".png"): im.name = im["rl_jeu"] + ".png"
    return fait
