bl_info = {
    "name": "RL Porting Bridge",
    "author": "RL Porting",
    "version": (1, 0, 0),
    "blender": (4, 2, 0),
    "category": "Import-Export",
    "description": "Reçoit les voitures envoyées par l'application RL Porting et les ajoute à la scène ; panneau N > Voiture pour les régler",
}
# Pont silencieux : écoute sur 127.0.0.1 (port ci-dessous). Le panneau N > Voiture est dans rl_porting_panneau.py (apparence) et rl_porting_rig.py (conduite).
# Messages (une ligne JSON) : {"action":"ping"}  |  {"action":"importer","blend":"...","collection":"..."}
import bpy, socket, json, os, re, sys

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
    return any(c == r or c.startswith(r.rstrip("\\/") + os.sep) for r in racines)

try:                                         # rig des voitures (fichier voisin rl_porting_rig.py, copié avec l'addon)
    import rl_porting_rig as rig_voiture
except Exception as _e:
    rig_voiture = None
    print("RL Porting Bridge : rig indisponible (%s)" % _e)
try:                                         # panneau N > Voiture > Apparence (fichier voisin rl_porting_panneau.py, copié avec l'addon, 2026-12-23)
    import rl_porting_panneau as panneau_voiture
except Exception as _e:
    panneau_voiture = None
    print("RL Porting Bridge : panneau Apparence indisponible (%s)" % _e)
try:                                         # panneau N > Voiture > Studio photo (fichier voisin rl_porting_studio.py, copié avec l'addon, 2026-12-28)
    import rl_porting_studio as studio_photo
except Exception as _e:
    studio_photo = None
    print("RL Porting Bridge : studio photo indisponible (%s)" % _e)
try:                                         # panneau N > Voiture > Replay (fichier voisin rl_porting_camera.py, copié avec l'addon, 2026-12-29)
    import rl_porting_camera as replay
except Exception as _e:
    replay = None
    print("RL Porting Bridge : replay indisponible (%s)" % _e)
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
    """Rend absolus les chemins « //… » des images importées.
    Blender recalcule déjà les chemins relatifs par rapport au projet OUVERT quand celui-ci est enregistré : on garde ce chemin s'il
    mène à un fichier. Sinon seulement, le chemin est relatif au fichier de la bibliothèque. (Avant le 2026-11-21, on le joignait toujours
    au dossier de la bibliothèque : « 4. Porting\4. Porting\… », d'où les roues violettes dans un projet existant.)"""
    base = os.path.dirname(blend)
    for im in images:
        fp = im.filepath
        if not fp.startswith("//"):
            continue
        actuel = os.path.normpath(bpy.path.abspath(fp))
        if bpy.data.filepath and os.path.isfile(actuel):
            im.filepath = actuel
            continue
        cand = os.path.normpath(os.path.join(base, fp[2:]))
        if os.path.isfile(cand):
            im.filepath = cand
        else:
            ref = getattr(im, "library_weak_reference", None)          # fichier d'origine retenu par Blender
            if ref and ref.filepath:
                c2 = os.path.normpath(os.path.join(os.path.dirname(ref.filepath), fp[2:]))
                if os.path.isfile(c2):
                    im.filepath = c2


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


def _squelette_jeu(voiture):
    """squelette des os du jeu (posé par l'export : propriété « rig_os_du_jeu ») ; None pour une voiture sans squelette"""
    return next((o for o in voiture.all_objects if o.type == "ARMATURE" and "rig_os_du_jeu" in o.keys()), None)


def _attacher(c, voiture, prop):
    """Place les objets de la collection `c` sur le socket de la voiture (position + inclinaison du jeu) et les lie à l'os de la caisse
    (chassis_jnt du squelette du jeu, comme dans le jeu) : ils suivent la voiture ET la caisse qui penche. Sans squelette : liés à la carrosserie.
    Antenne : le « topper » d'antenne (objets AT_*_SM) se pose au bout du mât ; une antenne sans mât reçoit le mât standard du jeu."""
    from mathutils import Matrix, Euler
    corps = next((o for o in voiture.all_objects if o.type == "MESH" and not o.name.startswith(("Roue_", "COL_"))), None)
    jeu = _squelette_jeu(voiture)
    os_caisse = jeu.data.bones.get("chassis_jnt") if jeu is not None else None
    ref = corps or next((o for o in voiture.all_objects if o.type == "ARMATURE"), None)      # socket = coordonnées du maillage de la carrosserie (au repos)
    if ref is None:
        return False
    x, y, z, rx, ry, rz = voiture[prop]
    M = ref.matrix_world @ Matrix.Translation((x, y, z)) @ Euler((rx, ry, rz), "ZYX").to_matrix().to_4x4()
    M = M @ Matrix.Scale(float(voiture.get("echelle", 1.0)), 4)      # voitures agrandies (x3 depuis le 2026-11-21) : l'accessoire suit la taille de la voiture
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
        monde = M @ pose @ o.matrix_basis                              # position voulue, caisse au repos
        if os_caisse is not None:
            o.parent = jeu; o.parent_type = "BONE"; o.parent_bone = os_caisse.name
            o.matrix_parent_inverse = (jeu.matrix_world @ os_caisse.matrix_local @ Matrix.Translation((0, os_caisse.length, 0))).inverted()
            o.matrix_basis = monde                                     # inverse pris au REPOS de l'os : l'objet suit ensuite la caisse qui penche
        else:
            o.matrix_world = monde
            if corps is not None:
                o.parent = corps; o.matrix_parent_inverse = corps.matrix_world.inverted(); o.matrix_world = monde
    return True


def _signature_groupe(g):
    """contenu d'un groupe (entrées, nœuds, sous-groupes, images) sans les suffixes .001 : deux groupes de même signature sont identiques"""
    base = lambda n: re.sub(r"\.\d{3}$", "", n or "")
    it = [(i.item_type, getattr(i, "in_out", ""), i.name, getattr(i, "socket_type", "")) for i in g.interface.items_tree]
    nd = sorted((n.bl_idname, base(n.name), base(n.node_tree.name) if getattr(n, "node_tree", None) else "",
                 base(n.image.name) if getattr(n, "image", None) else "") for n in g.nodes)
    lk = sorted((base(l.from_node.name), l.from_socket.identifier, base(l.to_node.name), l.to_socket.identifier) for l in g.links)
    return repr((it, nd, lk))


def _groupe_pilote(g):
    """groupe (ou sous-groupe) branché sur une voiture précise, comme les feux : à ne jamais partager entre deux voitures"""
    return bool(g.animation_data and len(g.animation_data.drivers)) or any(n.type == "GROUP" and n.node_tree and _groupe_pilote(n.node_tree) for n in g.nodes)


def reutiliser_groupes(nouveaux=None):
    """« RL | Verre.001 », « .002 »… : un groupe importé identique à un groupe déjà présent est remplacé par celui-ci puis supprimé
    (avant le 2026-11-22, chaque voiture importée ajoutait sa copie). nouveaux = noms à traiter (None = tout le fichier). -> nombre retiré"""
    retires = 0
    for _ in range(4):                                   # sous-groupes d'abord : leurs parents deviennent ensuite identiques
        fait = False
        for g in list(bpy.data.node_groups):
            m = re.match(r"^(.*)\.\d{3}$", g.name)
            if not m or (nouveaux is not None and g.name not in nouveaux): continue
            ref = bpy.data.node_groups.get(m.group(1))
            if ref is None or ref == g or ref.bl_idname != g.bl_idname: continue
            if _groupe_pilote(ref) or _groupe_pilote(g): continue
            if _signature_groupe(ref) != _signature_groupe(g): continue
            g.user_remap(ref); bpy.data.node_groups.remove(g); retires += 1; fait = True
        if not fait: break
    return retires


def importer(blend, nom, variante=None, toutes=False, attacher=None, voiture_nom=None):
    """variante = nom de la matiere à appliquer (groupes « un modèle, plusieurs textures »), toutes = charger aussi les matières de toutes les variantes"""
    if not blend.lower().endswith(".blend") or not os.path.isfile(blend):
        return {"ok": False, "erreur": "fichier introuvable"}
    prop = {"antenne": "socket_antenne", "chapeau": "socket_chapeau"}.get(attacher or "")
    voiture = _voiture_cible(prop, [bpy.context.view_layer.objects.active] + list(bpy.context.selected_objects), voiture_nom) if prop else None
    avant_img = set(bpy.data.images.keys())
    avant_grp = set(bpy.data.node_groups.keys())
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
    reutiliser_groupes(set(bpy.data.node_groups.keys()) - avant_grp)       # pas de « RL | Verre.001 » à chaque voiture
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
    if os.path.basename(os.path.dirname(os.path.dirname(os.path.abspath(blend)))) == "Balles" and hasattr(sc, "voiture_balle"):      # une balle envoyée devient celle de la conduite
        b = next((o for o in colls[0].all_objects if o.type == "MESH"), None)
        if b is not None: sc.voiture_balle = b
    return {"ok": True, "collection": colls[0].name, "objets": sum(len(c.all_objects) for c in colls), "rig": rig is not None,
            "attache": voiture.name if voiture is not None else None}


def _afficher_scene(s):
    """montre cette scène dans la fenêtre, réglée pour voir la map comme dans le jeu (Aperçu matière, lumières et monde de la scène, compositeur, vue lointaine)"""
    w = bpy.context.window or bpy.context.window_manager.windows[0]
    w.scene = s
    for a in w.screen.areas:
        if a.type != "VIEW_3D":
            continue
        e = a.spaces.active
        e.shading.type = "MATERIAL"
        e.shading.use_scene_lights = e.shading.use_scene_world = True
        e.shading.use_compositor = "ALWAYS"
        e.clip_start, e.clip_end = 0.05, 60000
        e.overlay.show_floor = e.overlay.show_axis_x = e.overlay.show_axis_y = False      # sinon la grille se dessine par-dessus le terrain
        if s.camera is not None:
            e.region_3d.view_perspective = "CAMERA"


def _voitures(s):
    return [o for o in s.objects if o.type == "ARMATURE" and "C_Racine" in o.pose.bones]


def _emmener_voitures(avant, s):
    """la map s'ouvre dans sa propre scène : les voitures de la scène qu'on quitte y sont ajoutées aussi (les mêmes, pas des copies ; elles restent dans l'ancienne).
    Rien si la map a déjà une voiture. -> nombre de voitures emmenées"""
    if avant is None or avant == s or _voitures(s): return 0
    autos = _voitures(avant); faites = 0; va, vs = avant.view_layers[0], s.view_layers[0]
    couches = lambda c: [c] + [y for x in c.children for y in couches(x)]
    for a in autos:
        siens = {a, *a.children_recursive}; siens = {o for o in siens if o.name in avant.objects}
        colls = [c for c in avant.collection.children_recursive if any(o in siens for o in c.objects) and not c.get("rl_map")]
        # la collection de la voiture en entier (squelette du jeu, pièces) ; jamais une collection qui contient autre chose qu'elle, comme un décor
        gardees = [c for c in colls if a.name in c.objects and not any(o.type in {"LIGHT", "CAMERA"} or o.type == "ARMATURE" and "C_Racine" in o.pose.bones and o != a for o in c.all_objects)]
        for c in gardees:
            siens |= set(c.all_objects)
            if c.name not in s.collection.children: s.collection.children.link(c)
        for o in siens:
            if o.name not in s.objects: s.collection.objects.link(o)
        vs.update()
        for o in siens:                                                    # ce qui était caché le reste
            try:
                if o.name in va.objects and o.name in vs.objects: o.hide_set(o.hide_get(view_layer=va), view_layer=vs)
            except RuntimeError: pass
        etat = {c.collection: c for c in couches(va.layer_collection)}
        for c in couches(vs.layer_collection):
            if c.collection in etat and c.collection in {x for g in gardees for x in (g, *g.children_recursive)}:
                c.exclude, c.hide_viewport = etat[c.collection].exclude, etat[c.collection].hide_viewport
        faites += 1
    if faites:
        for o in vs.objects: o.select_set(False, view_layer=vs)
        a = va.objects.active if va.objects.active in autos else autos[0]; vs.objects.active = a
        try: a.select_set(True, view_layer=vs)
        except RuntimeError: pass
        b = getattr(avant, "voiture_balle", None)                          # la balle de la conduite suit aussi
        if b is not None and s.voiture_balle is None:
            if b.name not in s.objects: s.collection.objects.link(b)
            s.voiture_balle = b
        if hasattr(s, "voiture_modes"):                                    # le mode de conduite et ses réglages suivent aussi
            s.voiture_mode = avant.voiture_mode
            for k in avant.voiture_modes.bl_rna.properties.keys():
                if k not in ("rna_type", "name"): setattr(s.voiture_modes, k, getattr(avant.voiture_modes, k))
    return faites


def importer_map(blend, code):
    """map complète (2026-12-24) : sa SCÈNE entière (décor, ciel, lumières, étalonnage, compositeur, sol de conduite) est ajoutée au projet ouvert et affichée.
    La voiture de la scène ouverte y est ajoutée. Les scènes déjà là ne sont pas touchées ; la même map envoyée deux fois est seulement réaffichée."""
    s = next((x for x in bpy.data.scenes if code and x.get("rl_map") == code), None)          # déjà là : affichée sans rien fabriquer ni charger
    deja = s is not None
    if s is None:
        if not blend.lower().endswith(".blend") or not os.path.isfile(blend):
            return {"ok": False, "erreur": "fichier introuvable"}
        with bpy.data.libraries.load(blend, link=False) as (src, dst):
            if not src.scenes:
                return {"ok": False, "erreur": "aucune scène dans ce fichier"}
            dst.scenes = [src.scenes[0]]
        s = dst.scenes[0]
        if s is None:
            return {"ok": False, "erreur": "import vide"}
        s["rl_map"] = code
    w = bpy.context.window or bpy.context.window_manager.windows[0]; suivies = 0
    try: suivies = _emmener_voitures(w.scene, s)
    except Exception as e: print("RL Porting Bridge : voiture restée dans l'ancienne scène (%s)" % e)
    _afficher_scene(s)
    return {"ok": True, "voitures": suivies, "scene": s.name, "objets": len(s.objects), "deja": deja}


def _collection(nom):
    """collection importee la plus recente dont le nom est « nom » ou « nom.001 »..."""
    cand = [c for c in bpy.data.collections if c.name == nom or c.name.startswith(nom + ".")]
    return sorted(cand, key=lambda c: c.name)[-1] if cand else None


def decal_forme_blanche(img):
    """Décal « forme » (dessin d'une seule couleur, posée par l'appli) : l'image est mise en BLANC et sa couleur est rendue (linéaire)
    pour aller dans « Couleur décal » / « Teinte du décal ». Sinon la teinte multipliait la couleur déjà dans l'image (rouge x vert = noir,
    2026-12-04). Image en couleurs (vraie image du jeu) : rien ne change, renvoie None."""
    if img is None or img.get("rl_equipe"): return None        # décal d'équipe : ses couleurs sont dans ses réglages
    c = img.get("rl_forme_couleur_srgb")
    if c is None:
        try:
            import numpy as np
            a = np.empty(len(img.pixels), dtype=np.float32); img.pixels.foreach_get(a); a = a.reshape(-1, 4)
            rgb = a[a[:, 3] > 0.05, :3]
            if not len(rgb) or float(np.abs(rgb - rgb.mean(0)).max()) > 0.02: return None
            c = [float(x) for x in rgb.mean(0)]
            if min(c) > 0.98: return None                      # déjà blanche (rien à faire)
            img["rl_forme_couleur_srgb"] = c
            a[:, :3] = 1.0
            img.pixels.foreach_set(a.ravel()); img.update(); img.pack()
        except Exception as e:
            print("RL Porting Bridge : décal forme non converti (%s)" % e); return None
    lin = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return (lin[0], lin[1], lin[2], 1.0)


BASCULE_DECAL = "Couleur décal (0/1)"


def bascule_couleur_decal(nt):
    """Réglage « Couleur décal (0/1) » dans le groupe de carrosserie (2026-12-04) : 0 = le décal avec ses couleurs de base
    (image du jeu en couleurs ; forme d'une seule couleur = blanche), 1 = teinté par « Couleur décal » / « Teinte du décal ».
    Branché sur le facteur du mélange de teinte (Multiplier : 0 = image seule, 1 = image x teinte). Renvoie True s'il est en place."""
    gi_noms = ("Couleur décal", "Teinte du décal")
    teinte = None
    for n in nt.nodes:
        if n.type == "MIX" and getattr(n, "data_type", "") == "RGBA":
            for l in nt.links:
                if l.to_node == n and l.from_node.type == "GROUP_INPUT" and l.from_socket.name in gi_noms:
                    teinte = n; nom_teinte = l.from_socket.name; break
        if teinte: break
    if teinte is None: return False
    fac = teinte.inputs[0]
    if fac.is_linked: return any(l.from_socket.name == BASCULE_DECAL for l in fac.links)
    it = next((i for i in nt.interface.items_tree if getattr(i, "in_out", "") == "INPUT" and i.name == BASCULE_DECAL), None)
    if it is None:
        it = nt.interface.new_socket(BASCULE_DECAL, in_out="INPUT", socket_type="NodeSocketInt")
        it.min_value, it.max_value, it.default_value = 0, 1, 0
        it.description = "0 : couleurs de base du décal (blanc pour un décal d'une seule couleur) ; 1 : teinté par la couleur à côté"
        ref = next((i for i in nt.interface.items_tree if getattr(i, "in_out", "") == "INPUT" and i.name == nom_teinte), None)
        if ref is not None:
            try:
                if ref.parent and ref.parent.name: nt.interface.move_to_parent(it, ref.parent, ref.position)
                else: nt.interface.move(it, ref.position)
            except Exception: pass
    gi = nt.nodes.new("NodeGroupInput"); gi.label = BASCULE_DECAL
    gi.location = (teinte.location.x - 220, teinte.location.y + 120)
    for o in gi.outputs:
        o.hide = o.name != BASCULE_DECAL
    nt.links.new(gi.outputs[BASCULE_DECAL], fac)
    return True


# ------------------------------------------------------------------ décals d'équipes (2026-12-28)
# Un seul dessin pour toutes les voitures (RLCS 2025, 2026, 2027). Le jeu le lit sur le 2e dépliage de la carrosserie (« UV2 ») et pose l'écusson
# à la place que chaque voiture lui donne. L'outil decals_universelles.py écrit ces réglages (.json) et l'écusson à côté de l'image du dessin.
def equipe(img, png):
    """attache à l'image d'un décal d'équipe ses réglages et son écusson, intégrés au .blend avec elle (sans effet sur les autres décals)"""
    base = os.path.splitext(png or "")[0]
    if img is None or img.get("rl_equipe") or not os.path.isfile(base + ".json"):
        return
    with open(base + ".json", encoding="utf-8") as f:
        d = json.load(f)
    if os.path.isfile(base + "_ecusson.png"):
        e = bpy.data.images.load(base + "_ecusson.png", check_existing=False)
        e.alpha_mode = "CHANNEL_PACKED"
        e.colorspace_settings.name = "sRGB"
        e.pack()
        img["rl_ecusson"] = e
    img["rl_equipe"] = json.dumps(d)


def debrancher_equipe(nt):
    """remet le montage normal du décal, tel qu'il était avant le décal d'équipe"""
    if not nt.get("rl_equipe"):
        return
    for n in [n for n in nt.nodes if n.get("rl_equipe")]:
        nt.nodes.remove(n)
    for a, i, b, j in json.loads(nt["rl_equipe"]):
        a, b = nt.nodes.get(a), nt.nodes.get(b)
        if a and b:
            nt.links.new(a.outputs[i], b.inputs[j])
    del nt["rl_equipe"]


def brancher_equipe(nt, img):
    """monte un décal d'équipe dans le groupe de carrosserie, avec le calcul du jeu : le dessin, ses parties réglables, l'écusson par-dessus.
    Les nœuds ajoutés sont rangés sous les autres et marqués « rl_equipe », les liens remplacés sont notés sur le groupe : debrancher_equipe remet tout."""
    import math
    debrancher_equipe(nt)
    d, ecusson, N, L, notes = json.loads(img["rl_equipe"]), img.get("rl_ecusson"), nt.nodes, nt.links, []
    tex = N["Décal"]
    couleur, transparence = tex.outputs["Color"], tex.outputs["Alpha"]
    teinte = next((l.to_node for l in L if l.from_socket == couleur and l.to_node.type == "MIX" and l.to_node.data_type == "RGBA" and l.to_socket == l.to_node.inputs[6]
                   and l.to_node.blend_type == "MULTIPLY"), None)
    depart = teinte.outputs[2] if teinte else couleur
    vers_couleur, vers_opacite = [l.to_socket for l in L if l.from_socket == depart], [l.to_socket for l in L if l.from_socket == transparence]
    x0, y0 = tex.location.x - 900, min(n.location.y for n in N) - 450

    def noeud(genre, nom, x, y, **reglages):
        n = N.new(genre)
        n["rl_equipe"] = 1
        n.label, n.location = nom, (x0 + x, y0 + y)
        for k, v in reglages.items():
            setattr(n, k, v)
        return n

    def melange(nom, x, y, dose, a, b):
        n = noeud("ShaderNodeMix", nom, x, y, data_type="RGBA")
        for prise, v in ((n.inputs[0], dose), (n.inputs[6], a), (n.inputs[7], b)):
            if isinstance(v, bpy.types.NodeSocket):
                L.new(v, prise)
            else:
                prise.default_value = v
        return n.outputs[2]

    def remplacer(prise, source):
        for l in list(prise.links):
            notes.append([l.from_node.name, list(l.from_node.outputs).index(l.from_socket), prise.node.name, list(prise.node.inputs).index(prise)])
        L.new(source, prise)

    uv = noeud("ShaderNodeUVMap", "2e dépliage (décals d'équipes)", 0, 0, uv_map="UV2").outputs[0]
    fini = depart
    if d.get("zone"):                                  # 2027 : parties dont le joueur choisit la couleur (transparence de l'image = 1 - zone)
        g = noeud("NodeGroupInput", "Réglages du décal", 560, 330)
        noms = [teinte.inputs[k].links[0].from_socket.name if teinte and teinte.inputs[k].is_linked else "" for k in (0, 7)]
        for o in g.outputs:
            o.hide = o.name not in noms
        dose, choix = [g.outputs[n] if n else v for n, v in zip(noms, (0.0, (1.0, 1.0, 1.0, 1.0)))]
        zone = melange("Couleur des parties réglables", 820, 330, dose, (*d["depart"], 1.0) if d.get("depart") else couleur, choix)
        fini = melange("Dessin et parties réglables", 1060, 330, transparence, zone, couleur)
    if ecusson is not None:
        (sx, sy, ox, oy), rotation = d["place"], math.radians(d.get("rotation") or 0.0)

        def place(nom, y, ox, r):
            """coordonnées de l'écusson : 0..1 = dedans ; formule du jeu, avec l'axe vertical de Blender"""
            m = noeud("ShaderNodeMapping", nom, 220, y)
            a, b = 12 / sx, 12 / sy
            u, v = a * 0.5 * (1 + ox), b * 0.5 * (1 - oy)
            m.inputs["Scale"].default_value = (a, b, 1.0)
            m.inputs["Rotation"].default_value = (0.0, 0.0, r)
            m.inputs["Location"].default_value = (0.5 - (u * math.cos(r) - v * math.sin(r)), 0.5 - (u * math.sin(r) + v * math.cos(r)), 0.0)
            L.new(uv, m.inputs["Vector"])
            return m.outputs[0]
        p = place("Place de l'écusson", 0, ox, -rotation)
        if d.get("miroir"):                              # deux écussons, un par côté de la voiture
            q = place("Place de l'écusson (autre côté)", -400, -ox, rotation)
            c = noeud("ShaderNodeSeparateXYZ", "", 220, 160)
            L.new(uv, c.inputs[0])
            t = noeud("ShaderNodeMath", "Quel côté ?", 420, 160, operation="LESS_THAN")
            L.new(c.outputs[0], t.inputs[0])
            t.inputs[1].default_value = 0.5
            k = noeud("ShaderNodeMix", "Écusson du bon côté", 600, 0, data_type="VECTOR")
            for a, b in ((t.outputs[0], k.inputs[0]), (p, k.inputs[4]), (q, k.inputs[5])):
                L.new(a, b)
            p = k.outputs[1]
        e = noeud("ShaderNodeTexImage", "Écusson de l'équipe", 820, 0, image=ecusson, extension="CLIP")
        L.new(p, e.inputs[0])
        fini = melange("Écusson par-dessus", 1300, 200, e.outputs["Alpha"], fini, e.outputs["Color"])
    plein = noeud("ShaderNodeValue", "Le décal couvre toute la peinture", 1060, 60)
    plein.outputs[0].default_value = 1.0
    if tex.inputs[0].is_linked:
        remplacer(tex.inputs[0], uv)
    else:
        L.new(uv, tex.inputs[0])
    for prise in vers_opacite:
        remplacer(prise, plein.outputs[0])
    if fini != depart:
        for prise in vers_couleur:
            remplacer(prise, fini)
    nt["rl_equipe"] = json.dumps(notes)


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
        equipe(img, png)
    return poser_decal_objets(list(col.all_objects), img)


def poser_decal_objets(objets, img):
    """Même chose, pour les objets d'une voiture et une image déjà chargée (None = sans décal) : sert aussi au panneau N > Voiture."""
    vide = bpy.data.images.get("RL décal vide")
    teinte = decal_forme_blanche(img)
    n = 0
    eq = json.loads(img["rl_equipe"]) if img is not None and img.get("rl_equipe") else None      # décal d'équipe (2026-12-28)
    if eq:
        porte = [o for o in objets if o.type == "MESH" and any(g.type == "GROUP" and g.node_tree and "Décal" in g.node_tree.nodes
                                                              for s in o.material_slots if s.material and s.material.node_tree for g in s.material.node_tree.nodes)]
        if porte and not any("UV2" in o.data.uv_layers for o in porte):
            return {"ok": False, "erreur": "voiture envoyée avec une ancienne version : renvoie-la depuis RL Porting pour lui mettre un décal d'équipe"}
        if eq.get("zone"):
            teinte = (*eq["couleur"], 1.0)              # « Changer sa couleur » part de la couleur de l'équipe
    a_elle = {s.material.name for o in objets for s in o.material_slots if s.material}
    copies = {}
    def seule(g):
        """2 fois la même voiture dans la scène : elles partagent leur groupe (reutiliser_groupes), donc aussi l'image du décal ; celle-ci reçoit sa copie (2026-12-23)"""
        t = g.node_tree
        if t.name not in copies:
            ailleurs = any(x.type == "GROUP" and x.node_tree == t for m in bpy.data.materials if m.name not in a_elle and m.node_tree for x in m.node_tree.nodes)
            copies[t.name] = t.copy() if ailleurs else t
        if g.node_tree != copies[t.name]: g.node_tree = copies[t.name]
    for o in objets:
        for slot in o.material_slots:
            m = slot.material
            if m is None or m.node_tree is None:
                continue
            for g in m.node_tree.nodes:
                if g.type == "GROUP" and g.node_tree and "Décal" in g.node_tree.nodes and g.node_tree.nodes["Décal"].type == "TEX_IMAGE":
                    seule(g)
                    debrancher_equipe(g.node_tree)
                    g.node_tree.nodes["Décal"].image = img or vide
                    for cle_ in ("Opacité du décal", "Décal (0/1)"):      # « Décal (0/1) » : groupe Carrosserie (paillettes)
                        if cle_ in g.inputs:
                            g.inputs[cle_].default_value = 1 if img else 0
                    for cle_ in ("Couleur décal", "Teinte du décal"):       # forme : sa couleur du jeu va dans la teinte ; image : teinte blanche (neutre)
                        if cle_ in g.inputs:
                            g.inputs[cle_].default_value = teinte or (1.0, 1.0, 1.0, 1.0)
                    if bascule_couleur_decal(g.node_tree) and BASCULE_DECAL in g.inputs:
                        g.inputs[BASCULE_DECAL].default_value = 0       # couleurs de base ; 1 = teinte (couleur du jeu pour une forme)
                    if eq:
                        brancher_equipe(g.node_tree, img)
                    n += 1
    return {"ok": n > 0, "materiaux": n, "erreur": None if n else "cette voiture n'a pas d'emplacement de décalcomanie"}


def neutraliser_roues(mats):
    """Couleurs de jantes : une « Couleur principale » tres saturee est un reglage d'apercu du jeu (jante verte...) -> gris clair ;
    une carte de normales branchee sur la couleur de base (diffuse absente) -> la couleur principale du materiau."""
    import re, colorsys
    for m in mats:
        if m is None or not m.node_tree or not m.name.startswith("RL wheel_") or m.get("rl_mat"):      # « rl_mat » : matériau du jeu (2026-12-23), ses couleurs sont déjà celles de la miniature
            continue
        for g in m.node_tree.nodes:
            if g.type != "GROUP" or not g.node_tree:
                continue
            nt = g.node_tree
            if "Couleur principale" in g.inputs:
                _, sa, v = colorsys.rgb_to_hsv(*tuple(g.inputs["Couleur principale"].default_value)[:3])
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



def _bord_ext_maillage(me, s):
    """bord extérieur du pneu d'un maillage de roue, en Y local (côté s = ±1) : sommets de la bande de roulement (80 à 105 % du rayon,
    rayon pris au 98e centile pour ignorer les coins d'un plan carré ou un effet qui déborde), donc sans la pointe d'un moyeu (Ripper)"""
    import math
    try:                                    # 2026-12-06 : coordonnées lues d'un coup (numpy), mêmes math.hypot et mêmes comparaisons -> même résultat au bit près
        import numpy as np
        a = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get("co", a); a = a.reshape(-1, 3)
        r = list(map(math.hypot, a[:, 0].tolist(), a[:, 2].tolist()))
        if not r: return None
        rt = sorted(r)[int(0.98 * (len(r) - 1))]
        rr = np.array(r, np.float64)
        m = (0.8 * rt <= rr) & (rr <= 1.05 * rt)
        return float((s * a[m, 1].astype(np.float64)).max()) if m.any() else None
    except ImportError:
        pass
    rs = sorted(math.hypot(v.co.x, v.co.z) for v in me.vertices)
    if not rs: return None
    rt = rs[int(0.98 * (len(rs) - 1))]
    ys = [s * v.co.y for v in me.vertices if 0.8 * rt <= math.hypot(v.co.x, v.co.z) <= 1.05 * rt]
    return max(ys) if ys else None


BORD_OEM = 0.0671          # bord extérieur du pneu de la roue de base OEM+ dans le repère de la roue (mesuré le 2026-12-05 : 0,0671 des deux côtés)


def bord_exterieur_pneu(o, s):
    """où le pneu d'origine de cette roue avait son bord extérieur : roue de base OEM+ posée par la construction (son origine est sur
    l'os + WheelMeshOffsetSide, comme dans le jeu) -> même valeur pour toutes les voitures. Une roue déjà changée avec l'ancienne
    règle se recale donc aussi sur la bonne place."""
    v = o.get("rl_bord_ext")
    if v is not None: return float(v)
    if BORD_OEM is not None: return BORD_OEM
    return _bord_ext_maillage(o.data, s)


def poser_roues(nom, blend):
    """Remplace les 4 roues de la voiture `nom` (dans la scène) par le modèle du jeu de roues `blend` (même logique que roues_propres.py)."""
    import bmesh
    col = _collection(nom)
    if col is None:
        return {"ok": False, "erreur": "voiture absente de la scène"}
    if not os.path.isfile(blend):
        return {"ok": False, "erreur": "roues introuvables"}
    roues = [o for o in col.all_objects if o.type == "MESH" and o.name.startswith("Roue_")]
    if len(roues) not in (3, 4):                        # 3 : Psyclops
        return {"ok": False, "erreur": "cette voiture n'a pas 4 roues"}
    avant_img = set(bpy.data.images.keys())
    avant_grp = set(bpy.data.node_groups.keys())
    with bpy.data.libraries.load(blend, link=False) as (src, dst):
        if not src.objects:
            return {"ok": False, "erreur": "jeu de roues vide"}
        dst.objects = [src.objects[0]]
    modele = dst.objects[0]
    _fix_paths([bpy.data.images[k] for k in bpy.data.images.keys() if k not in avant_img], blend)
    reutiliser_groupes(set(bpy.data.node_groups.keys()) - avant_grp)
    me0 = modele.data
    # Côté extérieur de chaque roue, dans son propre repère (axe Y local = essieu) : à l'opposé du centre de la voiture.
    # Règle du jeu (paquets wheel_* : FrontRight = maillage tel quel, FrontLeft = Scale3D Y -1) : le maillage brut est une roue DROITE,
    # sa face extérieure regarde vers -Y ; il est retourné pour les roues dont l'extérieur est vers +Y (2026-12-05, remplace la règle
    # « y moyen du matériau 0 », qui donnait le même résultat sur les roues testées mais dépendait de l'ordre des matériaux).
    from mathutils import Matrix, Vector
    bpy.context.view_layer.update()
    ctr = sum((r.matrix_world.translation for r in roues), Vector()) / len(roues)
    for o in roues:
        s = -1.0 if (o.matrix_world.inverted() @ ctr).y > 0 else 1.0
        # Règle du jeu (2026-12-24, valeurs lues dans TAGame) : la roue est posée par son origine sur l'os du disque + WheelMeshOffsetSide ; rayon = celui
        # demandé par la voiture / MeshRadius de la roue, largeur = celle de la voiture / MeshWidth de la roue. Les voitures fabriquées avant (sans « rl_cotes »)
        # gardent l'ancien calage sur le bord extérieur du pneu.
        jeu = o.get("rl_cotes")
        ref = None if jeu is not None else bord_exterieur_pneu(o, s)
        neuf = me0.copy(); neuf.name = "Roue_" + o.name[5:]
        if s > 0 and neuf.get("rl_tourne"): neuf.transform(Matrix.Rotation(3.141592653589793, 4, "Z"))      # le jeu tourne cette roue à gauche au lieu de la mettre en miroir : texte lisible des deux côtés (2026-12-23)
        elif s > 0:
            bm = bmesh.new(); bm.from_mesh(neuf)
            for v in bm.verts:
                v.co.y = -v.co.y
            bmesh.ops.reverse_faces(bm, faces=bm.faces)
            bm.to_mesh(neuf); bm.free()
        # Chaque modèle du jeu a son origine ailleurs (jusqu'à 7 unités du jeu d'écart, largeurs de 4 à 25) : posée telle quelle,
        # la roue sortait de la carrosserie ou rentrait dedans selon le modèle. On décale le maillage le long de l'essieu pour que le
        # bord extérieur de son pneu tombe pile sur celui de la roue d'origine (2026-12-05). L'axe de rotation ne change pas.
        e_neuf = float(neuf["rl_bord"]) if "rl_bord" in neuf else _bord_ext_maillage(neuf, s)      # mesuré à la construction, sans les pièces attachées (2026-12-23)
        if ref is not None and e_neuf is not None:
            neuf.transform(Matrix.Translation((0.0, s * (ref - e_neuf), 0.0)))
        if jeu is not None:
            c = [float(v) for v in me0.get("rl_cotes") or (16.0, 15.0)]; kr, kl = float(jeu[0]) / c[0], float(jeu[1]) / c[1]
            o.scale = (o.scale.x * kr, o.scale.y * kl, o.scale.z * kr); o["rl_cotes"] = c
            for md in o.modifiers:                      # roues jumelles (Battle Bus, Tumbler) : l'écart entre les deux ne change pas
                if md.type == "ARRAY": md.constant_offset_displace[1] /= kl
        ancien = o.data
        o.data = neuf
        if ancien.users == 0:
            bpy.data.meshes.remove(ancien)
    bpy.data.objects.remove(modele, do_unlink=True)
    neutraliser_roues([bpy.data.materials[k] for k in bpy.data.materials.keys() if k.startswith("RL wheel_")])
    r = {"ok": True, "roues": len(roues)}
    try:                                                # le nouveau pneu n'a pas la même place dans les ailes (2026-12-03)
        rv = _rig_a_jour()
        if rv is not None: r["ecrasement_max"] = rv.recalculer_ecrasement(col)
    except Exception as ex: r["ecrasement_erreur"] = str(ex)
    return r


def _voiture_selectionnee():
    """voiture dont un objet est sélectionné ou actif (carrosserie, roue, rig de commandes) ; None sinon (pas de repli sur la dernière importée)"""
    for o in [bpy.context.view_layer.objects.active] + list(bpy.context.selected_objects):
        if o is None: continue
        for c in o.users_collection:
            if c.name in bpy.context.scene.collection.children and sum(1 for x in c.all_objects if x.type == "MESH" and x.name.startswith("Roue_")) in (3, 4):
                return c
    return None


def roue_ou_import(blend, nom):
    """nouveau modèle de roue envoyé depuis l'appli (2026-11-24) : remplace les 4 roues de la voiture sélectionnée ; sans voiture sélectionnée, importe la roue seule"""
    v = _voiture_selectionnee()
    if v is not None:
        r = poser_roues(v.name, blend)
        if r.get("ok"): r["voiture"] = v.name
        return r
    return importer(blend, nom)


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
                    for cle, nomsock in (("metal", "Métal"), ("vernis", "Vernis"), ("vernis", "Vernis peinture")):      # « Vernis peinture » : matières du jeu (2026-12-22)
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
        return {"ok": True, "blender": bpy.app.version_string, "fichier": os.path.basename(bpy.data.filepath) or "(non enregistré)", "capacites": ["lot", "roue", "map", "equipes"]}
    if act == "peinture":
        return poser_peinture(data.get("collection", ""), data.get("peinture") or {})
    if act == "map":
        return importer_map(data.get("blend", ""), str(data.get("code") or ""))
    if act not in ("importer", "roues", "decal", "roue"):
        return {"ok": False, "erreur": "action inconnue"}
    avant = set(bpy.data.images.keys())
    if act == "importer":
        r = importer(data.get("blend", ""), data.get("collection", ""), data.get("variante"), bool(data.get("toutes")), data.get("attacher"), data.get("voiture"))
    elif act == "roues":
        r = poser_roues(data.get("collection", ""), data.get("blend", ""))
    elif act == "roue":
        r = roue_ou_import(data.get("blend", ""), data.get("collection", ""))
    else:
        r = poser_decal(data.get("collection", ""), data.get("png", ""))
    if r.get("ok"):
        r["textures_integrees"] = _integrer_textures(avant, data.get("png", ""))
    return r


def _integrer_textures(avant, png=""):
    """mode léger : les textures arrivées avec l'objet sont intégrées au .blend ouvert (« Pack ») ; l'appli peut ensuite supprimer
    ce qu'elle a construit, rien ne reste sur le disque"""
    n = 0
    for im in list(bpy.data.images):
        nouveau = im.name not in avant or (png and os.path.normcase(os.path.abspath(bpy.path.abspath(im.filepath))) == os.path.normcase(os.path.abspath(png)))
        if not nouveau or im.source != "FILE" or im.packed_file is not None:
            continue
        try:
            if os.path.isfile(bpy.path.abspath(im.filepath)):
                im.pack(); n += 1
        except Exception as e:
            print("RL Porting Bridge : texture non intégrée %s (%s)" % (im.name, e))
    return n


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


def _occupe():
    """rendu ou cuisson en cours : ajouter une voiture à ce moment-là peut faire planter Blender (2026-12-29)"""
    try: return any(bpy.app.is_job_running(j) for j in ("RENDER", "OBJECT_BAKE"))
    except Exception: return False


def _traiter(msg):
    try:
        data = json.loads(msg)
        jeton, racines = _autorisation()
        if not jeton or data.get("jeton") != jeton:
            return {"ok": False, "erreur": "refusé : relance RL Porting (ou mets à jour l'addon depuis les Réglages)"}
        if data.get("action") != "ping" and _occupe():
            return {"ok": False, "erreur": "Un rendu est en cours, attends qu'il soit fini"}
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


_ATTEND = [False]                             # le message « port occupé » n'est écrit qu'une fois


def _demarrer(force=False):
    """se met à l'écoute de l'application. Une autre fenêtre Blender écoute déjà : nouvel essai toutes les 5 s, celle-ci prend le relais dès que l'autre est fermée (2026-12-29)"""
    global _srv
    if _srv is not None or (bpy.app.background and not force):      # Blender sans fenêtre (rendu en ligne de commande, outils) : il prendrait les envois à la place de celui qui est ouvert
        return None
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", PORT))
    except OSError:
        s.close()
        if not _ATTEND[0]:
            print("RL Porting Bridge : une autre fenêtre Blender reçoit déjà les envois ; celle-ci prendra le relais quand elle sera fermée")
        _ATTEND[0] = True
        return 5.0
    s.listen(4)
    s.setblocking(False)
    _srv = s; _ATTEND[0] = False
    if not bpy.app.timers.is_registered(poll):
        bpy.app.timers.register(poll, first_interval=0.5, persistent=True)
    print("RL Porting Bridge : à l'écoute sur 127.0.0.1:%d" % PORT)
    return None


def _arreter():
    global _srv
    for f in (poll, _demarrer):
        if bpy.app.timers.is_registered(f):
            bpy.app.timers.unregister(f)
    if _srv is not None:
        try:
            _srv.close()
        except Exception:
            pass
        _srv = None


def register():
    if _demarrer() and not bpy.app.timers.is_registered(_demarrer):
        bpy.app.timers.register(_demarrer, first_interval=5.0, persistent=True)
    if panneau_voiture is not None:          # avant la conduite : il s'affiche au-dessus
        try:
            panneau_voiture.register(sys.modules[__name__])
        except Exception as e:
            print("RL Porting Bridge : panneau Apparence non enregistré (%s)" % e)
    if studio_photo is not None:
        try:
            studio_photo.register(sys.modules[__name__])
        except Exception as e:
            print("RL Porting Bridge : studio photo non enregistré (%s)" % e)
    if replay is not None:                   # avant la conduite (long panneau) : il s'affiche au-dessus
        try:
            replay.register()
        except Exception as e:
            print("RL Porting Bridge : panneau Replay non enregistré (%s)" % e)
    if rig_voiture is not None:
        try:
            rig_voiture.register()           # panneau N > Voiture + capteurs de sol
        except Exception as e:
            print("RL Porting Bridge : panneau Voiture non enregistré (%s)" % e)


def unregister():
    _arreter()
    if replay is not None:
        try:
            replay.unregister()
        except Exception:
            pass
    if studio_photo is not None:
        try:
            studio_photo.unregister()
        except Exception:
            pass
    if panneau_voiture is not None:
        try:
            panneau_voiture.unregister()
        except Exception:
            pass
    if rig_voiture is not None:
        try:
            rig_voiture.unregister()
        except Exception:
            pass
