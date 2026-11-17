bl_info = {
    "name": "RL Porting Bridge",
    "author": "RL Porting",
    "version": (1, 0, 0),
    "blender": (4, 2, 0),
    "category": "Import-Export",
    "description": "Reçoit les voitures envoyées par l'application RL Porting et les ajoute à la scène (aucune interface)",
}
# Pont silencieux : écoute sur 127.0.0.1 (port ci-dessous). Aucune interface dans les panneaux de Blender.
# Messages (une ligne JSON) : {"action":"ping"}  |  {"action":"importer","blend":"...","collection":"..."}
import bpy, socket, json, os, re

PORT = 47820
_srv = None

# Sécurité (audit 2026-11-17) : l'application écrit à chaque lancement %LOCALAPPDATA%\RL Porting\pont.json
# {"jeton": ..., "racines": [dossiers de bibliothèque]} ; le pont n'accepte que les messages portant ce jeton,
# et n'ouvre que des fichiers situés dans ces dossiers.
FICHIER_PONT = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "RL Porting", "pont.json")


def _autorisation():
    try:
        with open(FICHIER_PONT, encoding="utf-8") as f:
            d = json.load(f)
        return d.get("jeton") or "", [os.path.normcase(os.path.abspath(r)) for r in d.get("racines", []) if r]
    except Exception:
        return "", []


def _chemin_permis(chemin, racines):
    if not chemin:
        return True
    c = os.path.normcase(os.path.abspath(chemin))
    return any(c == r or c.startswith(r.rstrip("\/") + os.sep) for r in racines)

try:                                         # rig des voitures (fichier voisin rl_porting_rig.py, copié avec l'addon)
    import rl_porting_rig as rig_voiture
except Exception as _e:
    rig_voiture = None
    print("RL Porting Bridge : rig indisponible (%s)" % _e)
try:
    _RIG_DATE = [os.path.getmtime(rig_voiture.__file__)]      # date du fichier au moment du chargement
except Exception:
    _RIG_DATE = [0.0]


def _rig_a_jour():
    """Recharge rl_porting_rig.py s'il a été mis à jour depuis le chargement (sinon Blender garderait l'ancien rig jusqu'au redémarrage)."""
    global rig_voiture
    if rig_voiture is None:
        return None
    try:
        d = os.path.getmtime(rig_voiture.__file__)
        if d != _RIG_DATE[0]:
            import importlib
            rig_voiture = importlib.reload(rig_voiture)
            print("RL Porting Bridge : rig rechargé")
        _RIG_DATE[0] = d
    except Exception as e:
        print("RL Porting Bridge : rechargement du rig impossible (%s)" % e)
    return rig_voiture


def _fix_paths(images, blend):
    """Les chemins relatifs « //textures/... » de la voiture sont relatifs à SON fichier : on les rend absolus."""
    base = os.path.dirname(blend)
    for im in images:
        fp = im.filepath
        if fp.startswith("//"):
            im.filepath = os.path.normpath(os.path.join(base, fp[2:]))


def _voiture_cible(prop, deja, nom=None):
    """Voiture sur laquelle accrocher une antenne / un topper : celle de la sélection (ou de l'objet actif), sinon la dernière importée qui a le socket."""
    if nom:
        c = _collection(nom)
        if c is not None and prop in c.keys():
            return c
    for o in deja:
        for c in (o.users_collection if o is not None else []):
            if prop in c.keys():
                return c
    for c in reversed(list(bpy.data.collections)):
        if prop in c.keys() and c.name in bpy.context.scene.collection.children:
            return c
    return None


HAUTEUR_MAT = 0.4        # hauteur du mât d'antenne du jeu (m) : le « topper » d'antenne se pose à son extrémité


def _mat_par_defaut(coll):
    """Mât d'antenne simple (cône fin de 0,4 m) pour les antennes livrées sans mât : le jeu leur donne son mât standard."""
    import bmesh
    me = bpy.data.meshes.new("Antenne_mat")
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=10, radius1=0.007, radius2=0.0035, depth=HAUTEUR_MAT)
    bmesh.ops.translate(bm, vec=(0, 0, HAUTEUR_MAT / 2), verts=bm.verts)
    bm.to_mesh(me); bm.free()
    for p in me.polygons:
        p.use_smooth = True
    mat = bpy.data.materials.get("RL Antenne (mât)") or bpy.data.materials.new("RL Antenne (mât)")
    mat.diffuse_color = (0.02, 0.02, 0.025, 1.0)
    me.materials.append(mat)
    ob = bpy.data.objects.new("Antenne_mat", me)
    coll.objects.link(ob)
    return ob


def _attacher(c, voiture, prop):
    """Place les objets de la collection `c` sur le socket de la voiture (position + inclinaison du jeu) et les lie à la caisse (ils suivent le rig).
    Antenne : le « topper » d'antenne (objets AT_*_SM) se pose au bout du mât ; une antenne sans mât reçoit le mât standard du jeu."""
    from mathutils import Matrix, Euler
    corps = next((o for o in voiture.all_objects if o.type == "MESH" and not o.name.startswith(("Roue_", "COL_"))), None)
    arm = next((o for o in voiture.all_objects if o.type == "ARMATURE"), None)
    ref = arm or corps
    if ref is None:
        return False
    x, y, z, rx, ry, rz = voiture[prop]
    M = ref.matrix_world @ Matrix.Translation((x, y, z)) @ Euler((rx, ry, rz), "ZYX").to_matrix().to_4x4()
    racines = [o for o in c.all_objects if o.parent is None]
    haut = Matrix.Translation((0, 0, 0))
    if prop == "socket_antenne":
        toppers = [o for o in racines if re.match(r"AT_.*_SM$", o.name)]
        a_un_mat = any(o.name == "Antenne_mat" or o.name == "Antenna_SK" or o.name.endswith("_SK") for o in racines)
        if toppers and not a_un_mat:
            racines.append(_mat_par_defaut(c))
        haut = Matrix.Translation((0, 0, HAUTEUR_MAT))
    for o in racines:
        pose = haut if (prop == "socket_antenne" and re.match(r"AT_.*_SM$", o.name)) else Matrix.Translation((0, 0, 0))
        o.matrix_world = M @ pose @ o.matrix_basis
        if corps is not None:
            monde = o.matrix_world.copy(); o.parent = corps; o.matrix_parent_inverse = corps.matrix_world.inverted(); o.matrix_world = monde
    return True


def importer(blend, nom, variante=None, toutes=False, attacher=None, voiture_nom=None):
    """variante = nom de la matiere à appliquer (groupes « un modèle, plusieurs textures »), toutes = charger aussi les matières de toutes les variantes"""
    if not blend.lower().endswith(".blend") or not os.path.isfile(blend):
        return {"ok": False, "erreur": "fichier introuvable"}
    prop = {"antenne": "socket_antenne", "chapeau": "socket_chapeau"}.get(attacher or "")
    voiture = _voiture_cible(prop, [bpy.context.view_layer.objects.active] + list(bpy.context.selected_objects), voiture_nom) if prop else None
    avant_img = set(bpy.data.images.keys())
    avant_mat = set(bpy.data.materials.keys())
    with bpy.data.libraries.load(blend, link=False) as (src, dst):
        if nom in src.collections:
            dst.collections = [nom]
        elif src.collections:
            dst.collections = [src.collections[0]]
        else:
            return {"ok": False, "erreur": "aucune collection dans ce fichier"}
        if toutes:
            dst.materials = list(src.materials)
        elif variante and variante in src.materials:
            dst.materials = [variante]
    colls = [c for c in dst.collections if c is not None]
    if not colls:
        return {"ok": False, "erreur": "import vide"}
    _fix_paths([bpy.data.images[k] for k in bpy.data.images.keys() if k not in avant_img], blend)
    if variante:
        mat = next((m for m in (dst.materials or []) if m is not None and m.name.split(".")[0] == variante.split(".")[0]), None)
        if mat is not None:
            for c in colls:
                for o in c.all_objects:
                    for s in o.material_slots:
                        s.material = mat
    sc = bpy.context.scene
    rig = None
    _rig_a_jour()
    for c in colls:
        sc.collection.children.link(c)
        c.asset_clear()                      # la copie dans la scène n'est plus un asset
        if rig_voiture is not None:
            try:
                rig = rig_voiture.monter(c) or rig   # voitures : squelette + commandes (comme Rocket Racing) ; ignoré pour les autres objets
            except Exception as e:
                print("RL Porting Bridge : rig non créé (%s)" % e)
        if voiture is not None:
            _attacher(c, voiture, prop)      # antenne / topper : posés sur le socket de la voiture ; tout le reste arrive au centre du monde (0, 0, 0)
    return {"ok": True, "collection": colls[0].name, "objets": sum(len(c.all_objects) for c in colls), "rig": rig is not None,
            "attache": voiture.name if voiture is not None else None}


def _collection(nom):
    """collection importee la plus recente dont le nom est « nom » ou « nom.001 »..."""
    cand = [c for c in bpy.data.collections if c.name == nom or c.name.startswith(nom + ".")]
    return sorted(cand, key=lambda c: c.name)[-1] if cand else None


def poser_decal(nom, png):
    """Pose l'image `png` dans l'emplacement « Décal » du materiau de carrosserie de la voiture (png vide = aucune decalcomanie)."""
    col = _collection(nom)
    if col is None:
        return {"ok": False, "erreur": "voiture absente de la scène"}
    img = None
    if png:
        if not os.path.isfile(png):
            return {"ok": False, "erreur": "image introuvable"}
        img = bpy.data.images.load(png, check_existing=True)
        img.alpha_mode = "CHANNEL_PACKED"
        img.colorspace_settings.name = "sRGB"
    vide = bpy.data.images.get("RL décal vide")
    n = 0
    for o in col.all_objects:
        for slot in o.material_slots:
            m = slot.material
            if m is None or m.node_tree is None:
                continue
            for g in m.node_tree.nodes:
                if g.type == "GROUP" and g.node_tree and "Décal" in g.node_tree.nodes and g.node_tree.nodes["Décal"].type == "TEX_IMAGE":
                    g.node_tree.nodes["Décal"].image = img or vide
                    if "Opacité du décal" in g.inputs:
                        g.inputs["Opacité du décal"].default_value = 1.0 if img else 0.0
                    n += 1
    return {"ok": n > 0, "materiaux": n, "erreur": None if n else "cette voiture n'a pas d'emplacement de décalcomanie"}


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



def poser_roues(nom, blend):
    """Remplace les 4 roues de la voiture `nom` (dans la scène) par le modèle du jeu de roues `blend` (même logique que roues_propres.py)."""
    import bmesh
    col = _collection(nom)
    if col is None:
        return {"ok": False, "erreur": "voiture absente de la scène"}
    if not os.path.isfile(blend):
        return {"ok": False, "erreur": "roues introuvables"}
    roues = [o for o in col.all_objects if o.type == "MESH" and o.name.startswith("Roue_")]
    if len(roues) != 4:
        return {"ok": False, "erreur": "cette voiture n'a pas 4 roues"}
    avant_img = set(bpy.data.images.keys())
    with bpy.data.libraries.load(blend, link=False) as (src, dst):
        if not src.objects:
            return {"ok": False, "erreur": "jeu de roues vide"}
        dst.objects = [src.objects[0]]
    modele = dst.objects[0]
    _fix_paths([bpy.data.images[k] for k in bpy.data.images.keys() if k not in avant_img], blend)
    me0 = modele.data
    somme = {}
    for p in me0.polygons:
        for v in p.vertices:
            t = somme.setdefault(p.material_index, [0.0, 0]); t[0] += me0.vertices[v].co.y; t[1] += 1
    moy = {i: t[0] / t[1] for i, t in somme.items()}
    sortie = 1 if (moy and moy[max(moy, key=lambda i: abs(moy[i]))] >= 0) else -1
    for o in roues:
        cote = 1 if o.matrix_world.translation.y > 0 else -1
        neuf = me0.copy(); neuf.name = "Roue_" + o.name[5:]
        if cote != sortie:
            bm = bmesh.new(); bm.from_mesh(neuf)
            for v in bm.verts:
                v.co.y = -v.co.y
            bmesh.ops.reverse_faces(bm, faces=bm.faces)
            bm.to_mesh(neuf); bm.free()
        ancien = o.data
        o.data = neuf
        if ancien.users == 0:
            bpy.data.meshes.remove(ancien)
    bpy.data.objects.remove(modele, do_unlink=True)
    neutraliser_roues([bpy.data.materials[k] for k in bpy.data.materials.keys() if k.startswith("RL wheel_")])
    return {"ok": True, "roues": 4}


def poser_peinture(nom, p):
    """Règle la peinture de la carrosserie de la voiture `nom` : p = {"c": [r, g, b] linéaire, "metal": 0..1, "vernis": 0..1} (clés facultatives)."""
    col = _collection(nom)
    if col is None:
        return {"ok": False, "erreur": "voiture absente de la scène"}
    n = 0
    for o in col.all_objects:
        for slot in o.material_slots:
            m = slot.material
            if m is None or m.node_tree is None:
                continue
            for g in m.node_tree.nodes:
                if g.type == "GROUP" and "Couleur peinture" in g.inputs:
                    c = p.get("c")
                    if c:
                        g.inputs["Couleur peinture"].default_value = (float(c[0]), float(c[1]), float(c[2]), 1.0)
                    for cle, nomsock in (("metal", "Métal"), ("vernis", "Vernis")):
                        if p.get(cle) is not None and nomsock in g.inputs:
                            g.inputs[nomsock].default_value = float(p[cle])
                    n += 1
    return {"ok": n > 0, "materiaux": n, "erreur": None if n else "cette voiture n'a pas de peinture réglable"}


def _executer(data, racines):
    """une action (déjà authentifiée) ; les chemins de fichiers sont vérifiés pour chaque action, y compris dans un lot"""
    act = data.get("action")
    for cle in ("blend", "png"):
        if not _chemin_permis(data.get(cle, ""), racines):
            return {"ok": False, "erreur": "refusé : fichier hors de la bibliothèque RL Porting"}
    if act == "ping":
        return {"ok": True, "blender": bpy.app.version_string, "fichier": os.path.basename(bpy.data.filepath) or "(non enregistré)", "capacites": ["lot"]}
    if act == "importer":
        return importer(data.get("blend", ""), data.get("collection", ""), data.get("variante"), bool(data.get("toutes")), data.get("attacher"), data.get("voiture"))
    if act == "peinture":
        return poser_peinture(data.get("collection", ""), data.get("peinture") or {})
    if act == "roues":
        return poser_roues(data.get("collection", ""), data.get("blend", ""))
    if act == "decal":
        return poser_decal(data.get("collection", ""), data.get("png", ""))
    return {"ok": False, "erreur": "action inconnue"}


def _lot(actions, racines):
    """plusieurs actions en UN aller-retour (une tenue : voiture, décal, peinture, roues, antenne, topper).
    « $collection » est remplacé par la collection de la 1re importation réussie (la voiture)."""
    reps, col = [], None
    for a in actions[:20]:
        if not isinstance(a, dict) or a.get("action") == "lot":
            reps.append({"ok": False, "erreur": "action invalide"}); continue
        if col is None and "$collection" in a.values():
            reps.append({"ok": False, "erreur": "voiture non importée"}); continue
        a = {k: (col if v == "$collection" else v) for k, v in a.items()}
        try:
            r = _executer(a, racines)
        except Exception as e:
            r = {"ok": False, "erreur": str(e)}
        if col is None and a.get("action") == "importer" and r.get("ok"):
            col = r.get("collection")
        reps.append(r)
    return {"ok": bool(reps) and reps[0].get("ok", False), "reponses": reps, "collection": col}


def _traiter(msg):
    try:
        data = json.loads(msg)
        jeton, racines = _autorisation()
        if not jeton or data.get("jeton") != jeton:
            return {"ok": False, "erreur": "refusé : relance RL Porting (ou mets à jour l'addon depuis les Réglages)"}
        if data.get("action") == "lot":
            return _lot(data.get("actions") or [], racines)
        return _executer(data, racines)
    except Exception as e:                    # jamais d'exception vers Blender
        return {"ok": False, "erreur": str(e)}


def _servir(conn):
    try:
        conn.settimeout(2.0)
        buf = b""
        while b"\n" not in buf and len(buf) < 65536:
            part = conn.recv(4096)
            if not part:
                break
            buf += part
        rep = _traiter(buf.decode("utf-8", "replace").strip())
        conn.sendall((json.dumps(rep, ensure_ascii=False) + "\n").encode("utf-8"))
    except Exception:
        pass
    finally:
        try:
            conn.close()
        except Exception:
            pass


def poll():
    """Appelée par le timer de Blender (thread principal) : traite TOUTES les connexions en attente (8 au plus par tour),
    puis revient dans 0,05 s s'il y a eu du travail, 0,1 s sinon (avant : une seule connexion par tour de 0,25 s)."""
    global _srv
    if _srv is None:
        return None
    n = 0
    while n < 8:
        try:
            conn, _ = _srv.accept()
        except (BlockingIOError, OSError):
            break
        _servir(conn); n += 1
    return 0.05 if n else 0.1


def _demarrer():
    global _srv
    if _srv is not None:
        return
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", PORT))
    except OSError:
        s.close()
        print("RL Porting Bridge : port %d occupé (une autre fenêtre Blender l'utilise ?)" % PORT)
        return
    s.listen(4)
    s.setblocking(False)
    _srv = s
    if not bpy.app.timers.is_registered(poll):
        bpy.app.timers.register(poll, first_interval=0.5, persistent=True)
    print("RL Porting Bridge : à l'écoute sur 127.0.0.1:%d" % PORT)


def _arreter():
    global _srv
    if bpy.app.timers.is_registered(poll):
        bpy.app.timers.unregister(poll)
    if _srv is not None:
        try:
            _srv.close()
        except Exception:
            pass
        _srv = None


def register():
    _demarrer()
    if rig_voiture is not None:
        try:
            rig_voiture.register()           # panneau N > Voiture + capteurs de sol
        except Exception as e:
            print("RL Porting Bridge : panneau Voiture non enregistré (%s)" % e)


def unregister():
    _arreter()
    if rig_voiture is not None:
        try:
            rig_voiture.unregister()
        except Exception:
            pass
