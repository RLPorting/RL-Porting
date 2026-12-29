"""Panneau N > Voiture > « Apparence » (maquette validée le 2026-12-23) : couleurs, décalcomanie, lumières, finition, roues et vitres
de la voiture sélectionnée (carrosserie, roue, squelette, antenne...). Fichier voisin de rl_porting_bridge.py, copié avec l'addon.
Rien n'est dupliqué : le panneau montre directement les réglages des groupes « RL ... », l'éditeur de nœuds et lui sont toujours d'accord.
Décal pas encore fabriqué : l'outil de l'appli (lote_decals.py) le prépare en arrière-plan, puis il est posé et intégré au .blend."""
import bpy, json, os, re, subprocess, tempfile, time
import bpy.utils.previews
try: from rl_porting_langue import TRAD           # affichage en anglais si l'appli est réglée sur English (2026-12-29)
except ImportError:
    def TRAD(s): return s
    TRAD.ui, TRAD.props, TRAD.poser = (lambda l: l), bpy.props, bpy.utils.register_class

_pont = None                                  # module rl_porting_bridge, donné par register()
_vignettes = None                             # vignettes des décals déjà affichées
_etat = {"prises": {}, "message": "", "travail": None, "caches": {}, "listes": {}, "chemins": (None, {}), "dossiers": {}, "jsons": {}}
PAR_PAGE = 10
ORIGINE, AUCUN = -1, 0                        # « D'origine » : dessin livré avec la voiture (Lightning McQueen)
EQUIPES = 9001                                # décals d'équipes, communs à toutes les voitures : leurs numéros commencent là (decals_universelles.py, 2026-12-28)


# ------------------------------------------------------------------ la voiture sélectionnée
class Voiture:
    def __init__(s, objets, col):
        s.objets, s.col = objets, col
        s.commandes = next((x for o in objets if o.type == "ARMATURE" for x in (o.pose.bones.get("C_Racine"), o) if x is not None and "Boost" in x.keys()), None)      # curseurs Frein et Boost
        s.roues = [o for o in objets if o.type == "MESH" and o.name.startswith("Roue_")]
        s.matieres = _matieres(o for o in objets if o.type == "MESH" and not o.name.startswith("Roue_"))
        s.code = next((k.group(1) for _, g in _groupes(s.matieres) for k in [re.match(r"RL (\S+)(?: \d+)? \| ", g.node_tree.name)] if k), "")
        n = re.sub(r"\.\d{3}$", "", col.name if col else "")
        s.nom = re.sub(r"\s*\([^()]*\)$", "", n) if n and not n.startswith("(") else s.code or "Voiture"


def _matieres(objets):
    vues = []
    for o in objets:
        for s in o.material_slots:
            if s.material is not None and s.material not in vues:
                vues.append(s.material)
    return vues


def _groupes(matieres):
    """(matière, nœud de groupe) de chaque groupe posé dans ces matières"""
    for m in matieres:
        if m.node_tree:
            for n in m.node_tree.nodes:
                if n.type == "GROUP" and n.node_tree:
                    yield m, n


def voiture(context):
    """voiture de l'objet actif, sinon d'un objet sélectionné ; None si rien d'elle n'est sélectionné"""
    for o in [context.view_layer.objects.active] + list(context.selected_objects[:8]):
        if o is None:
            continue
        a, rig = o, None
        while a is not None:                    # on remonte jusqu'au rig le plus haut : roue -> squelette du jeu -> commandes
            if a.type == "ARMATURE" and ("rig_sur_jeu" in a.keys() or "rig_os_du_jeu" in a.keys()):
                rig = a
            a = a.parent
        if rig is not None:                     # tout ce qui lui est accroché, sauf l'antenne et le topper (rangés à part)
            cols = set(rig.users_collection)
            return Voiture([rig] + [x for x in rig.children_recursive if cols & set(x.users_collection)], next(iter(rig.users_collection), None))
        for c in o.users_collection:            # ancienne voiture, sans ce squelette
            objets = list(c.all_objects)
            if sum(x.type == "MESH" and x.name.startswith("Roue_") for x in objets) in (3, 4):
                return Voiture(objets, c)
    return None


# ------------------------------------------------------------------ les réglages de ses groupes
def prises(matieres):
    """{nom du réglage: [prises des groupes]}, celles qu'on peut vraiment régler (pas déjà branchées) ; et où les retrouver : {nom: [(matière, nœud)]}"""
    P, ou = {}, {}
    for m, n in _groupes(matieres):
        for s in n.inputs:
            if s.enabled and not s.hide and not s.is_linked and s.type in {"RGBA", "VALUE", "INT", "BOOLEAN"}:
                P.setdefault(s.name, []).append(s)
                ou.setdefault(s.name, []).append((m.name, n.name))
    return P, ou


# Un réglage présent dans PLUSIEURS matières de la voiture (garnitures, vitres...) : une seule case les change toutes.
PLUSIEURS = (("Couleur peinture", "c"), ("Couleur garniture", "c"), ("Couleur accent", "c"), ("Couleur carbone", "c"), ("Couleur équipe", "c"),
             ("Couleur décal", "c"), ("Teinte du décal", "c"), ("Couleur phares", "c"), ("Couleur feux arrière", "c"), ("Couleur boost", "c"),
             ("Couleur lumière 1", "c"), ("Couleur lumière 2", "c"), ("Couleur lumière 3", "c"), ("Teinte", "c"),
             ("Force phares", 2.0), ("Force feux arrière", 2.0), ("Force boost", 2.0), ("Force lumières", 2.0), ("Force lumières déco", 2.0), ("Opacité", 1.0),
             ("Métal peinture", 1.0), ("Rugosité peinture", 1.0), ("Vernis peinture", 1.0), ("Métal", 1.0), ("Rugosité", 1.0), ("Vernis", 1.0),
             ("Force paillettes", 10.0), ("Taille des paillettes", 50000.0), ("Couleur décal (0/1)", "o"), ("Lumières automatiques (rig)", "o"))
IDENT = {nom: "r%d" % i for i, (nom, _) in enumerate(PLUSIEURS)}


def _visees(nom):
    """les prises de ce réglage, retrouvées par leur nom (jamais gardées d'un affichage à l'autre : Ctrl+Z les périme)"""
    for mat, noeud in _etat["prises"].get(nom, ()):
        m = bpy.data.materials.get(mat)
        n = m.node_tree.nodes.get(noeud) if m and m.node_tree else None
        s = n.inputs.get(nom) if n else None
        if s is not None:
            yield s


def _propriete(nom, genre):
    if genre == "c":
        def lire(self):
            s = next(_visees(nom), None)
            return tuple(s.default_value)[:3] if s else (0.0, 0.0, 0.0)

        def ecrire(self, v):
            for s in _visees(nom):
                s.default_value = (v[0], v[1], v[2], s.default_value[3])
        return TRAD.props.FloatVectorProperty(name=nom, subtype="COLOR", size=3, min=0.0, soft_max=1.0, get=lire, set=ecrire, options={"SKIP_SAVE"})
    if genre == "o":
        def lire(self):
            s = next(_visees(nom), None)
            return bool(s.default_value) if s else False

        def ecrire(self, v):
            for s in _visees(nom):
                s.default_value = bool(v) if s.type == "BOOLEAN" else int(v)
        return TRAD.props.BoolProperty(name=nom, get=lire, set=ecrire, options={"SKIP_SAVE"})

    def lire(self):
        s = next(_visees(nom), None)
        return float(s.default_value) if s else 0.0

    def ecrire(self, v):
        for s in _visees(nom):
            s.default_value = v
    borne = {"soft_max": genre} if nom.startswith(("Force", "Taille")) else {"max": genre}      # une force se tape aussi au-delà du curseur
    return TRAD.props.FloatProperty(name=nom, min=0.0, get=lire, set=ecrire, options={"SKIP_SAVE"}, **borne)


Reglages = type("RLV_Reglages", (bpy.types.PropertyGroup,), {"__annotations__": {IDENT[n]: _propriete(n, g) for n, g in PLUSIEURS}})


class RLV_Etat(bpy.types.PropertyGroup):
    tout: TRAD.props.PointerProperty(type=Reglages)
    recherche: TRAD.props.StringProperty(name="Rechercher", description="Rechercher un décal", options={"SKIP_SAVE", "TEXTEDIT_UPDATE"},
                                        update=lambda s, c: setattr(s, "page", 1))
    page: TRAD.props.IntProperty(name="Page", description="Page de décals (tape un numéro ou fais glisser)", default=1, min=1, options={"SKIP_SAVE"})


def champ(layout, P, nom, texte="", glisse=False):
    """la case d'un réglage. Une seule matière : la vraie prise (elle accepte les images clés) ; plusieurs : la case commune"""
    L = P[nom]
    if len(L) == 1 and L[0].type != "INT" or nom not in IDENT:
        layout.prop(L[0], "default_value", text=texte, slider=glisse)
    else:
        layout.prop(bpy.context.scene.rl_voiture.tout, IDENT[nom], text=texte, slider=glisse)


def ligne(layout, texte):
    s = layout.split(factor=0.42, align=True)
    s.label(text=texte)
    return s.row(align=True)


def premier(P, *noms):
    return next((n for n in noms if n in P), None)


def section(layout, ident, titre, ouverte=True):
    entete, corps = layout.panel(ident, default_closed=not ouverte)
    entete.label(text=titre)
    return corps


# ------------------------------------------------------------------ les décals de la voiture
def chemins():
    """dossiers et programmes de l'appli, écrits par elle à chaque lancement (pont.json) ; {} si l'appli n'a jamais été ouverte"""
    f = _pont.FICHIER_PONT
    try:
        date = os.path.getmtime(f)
    except OSError:
        return {}
    if _etat["chemins"][0] != date:
        try:
            with open(f, encoding="utf-8") as g:
                _etat["chemins"] = (date, json.load(g))
        except Exception:
            return {}
    return _etat["chemins"][1]


def dossier(code):
    """dossier « Nom (code) » de cette voiture dans la bibliothèque de l'appli, s'il contient sa liste de décals"""
    if not code:
        return None
    for r in chemins().get("racines", []):
        try:
            date = os.stat(r).st_mtime_ns
        except OSError:
            continue
        if _etat["dossiers"].get(r, (None,))[0] != date:
            _etat["dossiers"][r] = (date, {m.group(1).lower(): os.path.join(r, n) for n in os.listdir(r) for m in [re.search(r"\(([^()]*)\)$", n)] if m})
        d = _etat["dossiers"][r][1].get(code.lower())
        if d and os.path.isfile(os.path.join(d, "decals", "decals.json")):
            return d
    return None


def _json(*chemin):
    """un .json de l'appli, relu seulement s'il a changé ; {} s'il manque"""
    f = os.path.join(chemins().get("outils") or "", *chemin)
    try:
        date = os.stat(f).st_mtime_ns
        if _etat["jsons"].get(f, (None,))[0] != date:
            with open(f, encoding="utf-8") as g:
                _etat["jsons"][f] = (date, json.load(g))
        return _etat["jsons"][f][1]
    except (OSError, ValueError):
        return {}


def equipes(code):
    """[(numéro, nom)] des décals d'équipes, si le jeu les accepte sur cette voiture"""
    v = _json("scripts", "decals_universelles.json").get("voitures", {}).get(code.lower()) or _json("decals_universelles", "voitures.json").get(code.lower())
    return [(int(x["n"]), x["nom"]) for x in _json("decals_universelles", "decals.json").get("decals", [])] if v and v[6] else []


def liste(code):
    """[(numéro, nom)] des décals de la voiture puis de ceux des équipes, comme dans l'appli ; None si elle n'a pas encore de liste"""
    d = dossier(code)
    if d is None:
        return None
    f = os.path.join(d, "decals", "decals.json")
    date = os.stat(f).st_mtime_ns
    if _etat["listes"].get(f, (None,))[0] != date:
        try:
            with open(f, encoding="utf-8") as g:
                L = json.load(g).get("decals", [])
        except Exception:
            return None
        raison = ("jamais sortis dans le jeu" if any(x.get("jamais_sorti") for x in L) else "ils sont animés, pas reproductibles" if any(x.get("non_reproductible") for x in L)
                  else "le seul est son look d'origine" if L else "le jeu n'en a pas")
        _etat["listes"][f] = (date, [(int(x["n"]), x["nom"].split(": ", 1)[-1]) for x in L if not (x.get("jamais_sorti") or x.get("non_reproductible") or x.get("rien_a_poser"))], raison)
    return [x for x in _etat["listes"][f][1] if (code, x[0]) not in _etat["caches"]] + equipes(code)


def pourquoi_vide(code):
    """pourquoi cette voiture n'a aucun décal utilisable (la liste vient d'être lue)"""
    d = dossier(code)
    return _etat["listes"].get(os.path.join(d, "decals", "decals.json"), (0, 0, ""))[2] if d else ""


def vignette(code, n):
    d = os.path.join(chemins().get("outils") or "", "decals_universelles") if n >= EQUIPES else dossier(code)
    f = os.path.join(d, *([] if n >= EQUIPES else ["decals"]), "mini", "decal_%04d.png" % n) if d else ""
    if not os.path.isfile(f):
        return 0
    if f not in _vignettes:
        _vignettes.load(f, f, "IMAGE")
    return _vignettes[f].icon_id


def emplacements(matieres):
    """groupes de carrosserie qui ont un emplacement de décal"""
    return [g for _, g in _groupes(matieres) if "Décal" in g.node_tree.nodes and g.node_tree.nodes["Décal"].type == "TEX_IMAGE"]


def _numero(im):
    """numéro d'un décal d'après son image ; None = dessin livré avec la voiture"""
    m = re.search(r"\|(\d+)$", im.get("rl_decal", "")) or re.match(r"decal_(\d{4})\.png", im.name)
    return int(m.group(1)) if m else None


def decal_pose(groupes):
    """numéro du décal posé (AUCUN, ORIGINE ou n)"""
    for g in groupes:
        im = g.node_tree.nodes["Décal"].image
        k = next((g.inputs[n].default_value for n in ("Décal (0/1)", "Opacité du décal") if n in g.inputs), 1)
        if im is None or im.name.startswith("RL décal vide") or not k:
            continue
        n = _numero(im)
        return ORIGINE if n is None else n
    return AUCUN


def dessin_origine(groupes):
    """image livrée avec la voiture (gardée sur le groupe la première fois qu'on la remplace), ou None"""
    for g in groupes:
        im = g.node_tree.get("rl_decal_origine") or g.node_tree.nodes["Décal"].image
        if im is not None and not im.name.startswith("RL décal vide") and _numero(im) is None:
            return im
    return None


def _poser(objets, im, garder=True):
    """im = None : sans décal"""
    G = emplacements(_matieres(o for o in objets if o.type == "MESH" and not o.name.startswith("Roue_")))
    o_ = dessin_origine(G)
    r = _pont.poser_decal_objets(objets, im)
    if o_ is not None and garder:
        for g in emplacements(_matieres(o for o in objets if o.type == "MESH" and not o.name.startswith("Roue_"))):
            g.node_tree["rl_decal_origine"] = o_
    return r


def _charger(png, code, n):
    """l'image d'un décal, intégrée au .blend ; reprise telle quelle si elle y est déjà"""
    cle = "%s|%d" % (code, n)
    im = next((i for i in bpy.data.images if i.get("rl_decal") == cle and (i.packed_file is not None or os.path.isfile(bpy.path.abspath(i.filepath)))), None)
    if im is None and png and os.path.isfile(png):
        im = bpy.data.images.load(png, check_existing=False)
        im.name = "decal_%04d.png" % n
        im.alpha_mode = "CHANNEL_PACKED"
        im.colorspace_settings.name = "sRGB"
        im["rl_decal"] = cle
        _pont.equipe(im, png)                          # décal d'équipe : ses réglages et son écusson
        im.pack()
    return im


RAISONS = (("pas de parametre de skin", "effet animé du jeu, pas reproductible en décal"), ("finition chrome", "ce décal ne change que la finition (chrome)"),
           ("repeint vide", "ce décal ne peint rien sur la carrosserie"), ("apparence de base", "c'est l'apparence d'origine de la voiture"),
           ("n'accepte pas", "le jeu ne l'accepte pas sur cette voiture"), ("export impossible", "décal illisible (pas encore sorti dans le jeu ?)"), ("paquet absent", "décal absent du jeu"))


def _preparer(v, n, nom):
    """fabrique l'image du décal avec l'outil de l'appli, sans bloquer Blender ; _suivre() la pose ensuite"""
    c, d = chemins(), dossier(v.code)
    outil = os.path.join(c.get("outils") or "", "scripts", "lote_decals.py")
    if not (os.path.isfile(outil) and os.path.isfile(c.get("python") or "") and re.fullmatch(r"pythonw?[\d.]*\.exe", os.path.basename(c["python"]).lower())):
        return "Ouvre RL Porting une fois, puis réessaie"
    env = dict(os.environ, RL_TOOLS=c["outils"], RL_COOKED=c.get("jeu", ""), RL_PYTHON=c["python"], RL_BLENDER=bpy.app.binary_path, RL_MINIATURES=c.get("miniatures", ""), RL_VOITURES=os.path.dirname(d))
    env["BLENDER_USER_EXTENSIONS"] = os.path.join(os.path.dirname(_pont.FICHIER_PONT), "blender_ext_vide")
    sortie = tempfile.TemporaryFile()
    p = subprocess.Popen([c["python"], "-I", outil, os.path.dirname(d), "--decal=%d" % n, v.code], stdout=sortie, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         env=env, creationflags=0x4000 | 0x08000000)          # priorité basse, sans fenêtre
    _etat["travail"] = {"p": p, "sortie": sortie, "n": n, "nom": nom, "code": v.code, "objets": [o.name for o in v.objets if o.type == "MESH"],
                        "png": os.path.join(d, "decals", "decal_%04d.png" % n), "t": time.time()}
    bpy.app.timers.register(_suivre, first_interval=0.3)
    return ""


def _suivre():
    t = _etat["travail"]
    if t is None:
        return None
    if t["p"].poll() is None:
        if time.time() - t["t"] < 240:
            return 0.3
        t["p"].kill()
    if bpy.app.is_job_running("RENDER"):                 # jamais pendant un rendu
        return 1.0
    try:
        t["sortie"].seek(0)
        texte = t["sortie"].read().decode("utf-8", "replace")
        t["sortie"].close()
        im = _charger(t["png"], t["code"], t["n"])
        objets = [o for o in map(bpy.data.objects.get, t["objets"]) if o is not None]
        if im is None:
            fin = next((l.split(" -> ", 1)[1] for l in texte.splitlines() if " -> " in l), "")
            print("RL Porting : décal « %s » (%s) non fabriqué : %s" % (t["nom"], t["code"], texte.strip()[-400:]))
            r = next((b for a, b in RAISONS if a in fin), "ce décal n'a pas pu être fabriqué")
            _etat["message"] = "%s : %s" % (t["nom"], r)
            if any(a in fin for a in ("apparence de base", "repeint vide", "pas de parametre de skin")):
                _etat["caches"][(t["code"], t["n"])] = True          # rien à poser : il sort de la liste
        elif not objets:
            _etat["message"] = "La voiture n'est plus dans la scène"
        else:
            r = _poser(objets, im)
            _etat["message"] = "" if r.get("ok") else r.get("erreur") or "Décal non posé"
            if im.packed_file is not None:                 # intégré au .blend : l'image de la bibliothèque ne sert plus
                for f in (t["png"], t["png"][:-4] + ".json", t["png"][:-4] + "_ecusson.png"):
                    try:
                        os.remove(f)
                    except OSError:
                        pass
            fen = bpy.context.window_manager.windows
            if r.get("ok") and fen:
                with bpy.context.temp_override(window=fen[0]):
                    bpy.ops.ed.undo_push(message="Décal « %s »" % t["nom"])
    except Exception as e:
        _etat["message"] = "Décal non posé : %s" % str(e)[:80]
    _etat["travail"] = None
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == "VIEW_3D":
                a.tag_redraw()
    return None


class RLV_OT_decal(bpy.types.Operator):
    bl_idname = "rl_voiture.decal"
    bl_label = "Poser ce décal"
    bl_description = "Pose ce décal sur la voiture (quelques secondes la première fois)"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}
    n: TRAD.props.IntProperty(options={"HIDDEN", "SKIP_SAVE"})
    nom: TRAD.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    @classmethod
    def poll(cls, context):
        return _etat["travail"] is None

    def execute(self, context):
        v = voiture(context)
        if v is None:
            return {"CANCELLED"}
        if bpy.app.is_job_running("RENDER"):
            self.report({"WARNING"}, TRAD("Un rendu est en cours, attends qu'il soit fini"))
            return {"CANCELLED"}
        _etat["message"] = ""
        if self.n == ORIGINE:
            im = dessin_origine(emplacements(v.matieres))
        elif self.n == AUCUN:
            im = None
        else:
            d = dossier(v.code)
            png = os.path.join(d, "decals", "decal_%04d.png" % self.n) if d else ""
            im = _charger(png, v.code, self.n)
            if im is None:
                _etat["message"] = _preparer(v, self.n, self.nom)
                return {"CANCELLED"}                         # posé par _suivre(), qui ajoute lui-même son étape à Ctrl+Z
        r = _poser(v.objets, im)
        if not r.get("ok"):
            self.report({"ERROR"}, TRAD(r.get("erreur") or "Décal non posé"))
            return {"CANCELLED"}
        return {"FINISHED"}


class RLV_OT_page(bpy.types.Operator):
    bl_idname = "rl_voiture.page"
    bl_label = "Changer de page"
    bl_options = {"INTERNAL"}
    page: TRAD.props.IntProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        context.scene.rl_voiture.page = self.page
        return {"FINISHED"}


def dessiner_decals(l, e, v, P):
    G = emplacements(v.matieres)
    if not G:
        l.label(text="Pas d'emplacement de décal ici")
        return
    L, pose = liste(v.code), decal_pose(G)
    if L == [] and pose == AUCUN and dessin_origine(G) is None:      # rien à choisir : le dire, plutôt qu'une liste vide (Valhalla de 007, 2026-12-23)
        l.label(text="Pas de décal pour cette voiture :", icon="INFO")
        l.label(text=pourquoi_vide(v.code), icon="BLANK1")
        return
    lignes = ([(ORIGINE, "D'origine")] if dessin_origine(G) is not None else []) + [(AUCUN, "Aucun")] + (L or [])
    if len(lignes) > PAR_PAGE:
        l.prop(e, "recherche", text="", icon="VIEWZOOM", placeholder="Rechercher")
        q = e.recherche.strip().lower()
        lignes = [x for x in lignes if q in x[1].lower()]
        if not lignes:
            l.label(text="Aucun décal à ce nom")
    t = _etat["travail"]
    pages = max(1, (len(lignes) - 1) // PAR_PAGE + 1)
    page = min(e.page, pages)
    col = l.column(align=True)
    for n, nom in lignes[(page - 1) * PAR_PAGE:page * PAR_PAGE]:
        r = col.row(align=True)
        g = r.row(align=True)
        g.ui_units_x = 2.0
        ico = vignette(v.code, n) if n > 0 else 0
        if ico:
            g.template_icon(icon_value=ico, scale=1.6)
        else:
            g.scale_y = 1.6
            g.alignment = "CENTER"
            g.label(text="", icon="LOOP_BACK" if n == ORIGINE else "X" if n == AUCUN else "TEXTURE")
        d = r.row(align=True)
        d.scale_y = 1.6
        o = d.operator("rl_voiture.decal", text=nom, icon="SORTTIME" if t and t["n"] == n else "CHECKMARK" if n == pose else "NONE", depress=n == pose)
        o.n, o.nom = n, nom
    if pages > 1:
        r = l.row(align=True)
        r.operator("rl_voiture.page", text="", icon="TRIA_LEFT").page = page - 1 or pages
        r.prop(e, "page", text="Page (sur %d)" % pages)
        r.operator("rl_voiture.page", text="", icon="TRIA_RIGHT").page = page % pages + 1
    if t:
        l.label(text="Préparation de « %s »..." % t["nom"], icon="SORTTIME")
    elif _etat["message"]:
        l.label(text=_etat["message"], icon="INFO")
    if L is None:
        l.label(text="Envoie-la depuis RL Porting pour ses décals", icon="INFO")
    # couleur du décal : seulement s'il y en a un (sans décal, elle change le nacré de la peinture d'origine : des reflets inattendus)
    change = "Couleur décal (0/1)" in P and bool(P["Couleur décal (0/1)"][0].default_value)
    if pose == AUCUN and not change:
        return
    if "Couleur décal (0/1)" in P:
        l.prop(e.tout, IDENT["Couleur décal (0/1)"], text="Changer sa couleur")
    k = premier(P, "Couleur décal", "Teinte du décal")
    if k:
        r = ligne(l, "Couleur décal")
        r.active = "Couleur décal (0/1)" not in P or change
        champ(r, P, k)


# ------------------------------------------------------------------ le panneau
def dessiner_lumieres(l, e, v, P):
    faites = set()
    for texte, k in (("Phares", "phares"), ("Feux arrière", "feux arrière"), ("Boost", "boost")):
        _lumiere(l, P, texte, "Couleur " + k, "Force " + k)
        faites |= {"Couleur " + k, "Force " + k}
    for n in sorted(P):                                     # autres lumières des anciennes voitures (clignotants...)
        k = n[6:]
        if n.startswith("Force ") and n not in faites and "Couleur " + k in P:
            _lumiere(l, P, k[:1].upper() + k[1:], "Couleur " + k, n)
    deco = [n for n in ("Couleur lumière 1", "Couleur lumière 2", "Couleur lumière 3") if n in P]
    for i, n in enumerate(deco):
        _lumiere(l, P, "Déco %d" % (i + 1) if len(deco) > 1 else "Déco", n, "Force lumières déco" if i == 0 else None)
    if not deco:
        _lumiere(l, P, "Déco", None, "Force lumières déco")
    if "Force lumières" in P:
        champ(ligne(l, "Toutes"), P, "Force lumières", glisse=True)
    a = "Lumières automatiques (rig)"
    if a in P:
        l.prop(e.tout, IDENT[a], text="Suivre le squelette (frein, boost)")
        if P[a][0].default_value and v.commandes is not None:      # commandes du squelette : elles acceptent les images clés
            for k in ("Frein", "Boost"):
                if k in v.commandes.keys():
                    ligne(l, "    " + k).prop(v.commandes, '["%s"]' % k, text="", slider=True)


def _lumiere(l, P, texte, couleur, force):
    couleur, force = couleur if couleur in P else None, force if force in P else None
    if not (couleur or force):
        return
    r = ligne(l, texte)
    if couleur:
        c = r.row(align=True)
        if force:
            c.ui_units_x = 2.4
        champ(c, P, couleur)
    if force:
        champ(r, P, force, glisse=True)


class RLV_PT_apparence(bpy.types.Panel):
    bl_idname = "RLV_PT_apparence"
    bl_label = "Apparence"
    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "Voiture"

    def draw(self, context):
        l, e, v = TRAD.ui(self.layout), context.scene.rl_voiture, voiture(context)
        if v is None:
            b = l.box()
            b.label(text="Clique sur une voiture", icon="AUTO")
            b.label(text="Carrosserie, roue ou rig")
            return
        P, _etat["prises"] = prises(v.matieres)
        l.box().label(text=v.nom, icon="AUTO")
        c = section(l, "rlv_couleurs", "Couleurs")
        if c:
            n_ = 0
            for texte, n in (("Peinture", "Couleur peinture"), ("Garnitures", "Couleur garniture"), ("Carbone", "Couleur carbone"), ("Accent", "Couleur accent"), ("Équipe", "Couleur équipe")):
                if n in P:
                    champ(ligne(c, texte), P, n)
                    n_ += 1
            if not n_:
                c.label(text="Couleurs fixes sur cette voiture")
        c = section(l, "rlv_decals", "Décalcomanie")
        if c:
            dessiner_decals(c, e, v, P)
        if any(n.startswith(("Force ", "Couleur lumière")) and n not in ("Force relief", "Force paillettes") for n in P):
            c = section(l, "rlv_lumieres", "Lumières")
            if c:
                dessiner_lumieres(c, e, v, P)
        F = [(t, premier(P, *n)) for t, *n in (("Métal", "Métal peinture", "Métal"), ("Rugosité", "Rugosité peinture", "Rugosité"), ("Vernis", "Vernis peinture", "Vernis"),
                                               ("Paillettes", "Force paillettes"), ("Finesse", "Taille des paillettes"))]
        if "Couleur peinture" in P and any(n for _, n in F):
            c = section(l, "rlv_finition", "Finition de la peinture", False)
            if c:
                for texte, n in F:
                    if n:
                        champ(ligne(c, texte), P, n, glisse=n != "Taille des paillettes")
        c = section(l, "rlv_roues", "Roues et vitres", False)
        if c:
            M = [(m, [(n, L[0]) for n, L in prises([m])[0].items() if L[0].type == "RGBA"]) for m in _matieres(v.roues)]
            M = [(m, C) for m, C in M if C]                 # chaque matière de la roue garde ses couleurs à elle (jante, pneu, logo...)
            pneus = ["Pneus" if any("pneu" in n.lower() for n, _ in C) and len(M) > 1 else "Jantes" if len(M) > 1 else "Roues" for _, C in M]
            for i, (m, C) in enumerate(M):
                c.label(text=pneus[i] + (" %d" % (pneus[:i + 1].count(pneus[i])) if pneus.count(pneus[i]) > 1 else ""))
                for n, s in C:
                    t = re.sub(r"^Couleur ", "", n)
                    ligne(c, "    " + t[:1].upper() + t[1:]).prop(s, "default_value", text="")
            if "Teinte" in P or "Opacité" in P:
                c.label(text="Vitres")
            if "Teinte" in P:
                champ(ligne(c, "    Teinte"), P, "Teinte")
            if "Opacité" in P:
                champ(ligne(c, "    Opacité"), P, "Opacité", glisse=True)


@bpy.app.handlers.persistent
def _ouverture(*_):
    """autre fichier ouvert : un décal en préparation ne le concerne plus"""
    _etat["travail"], _etat["message"] = None, ""


CLASSES = (Reglages, RLV_Etat, RLV_OT_decal, RLV_OT_page, RLV_PT_apparence)


def register(pont):
    global _pont, _vignettes
    _pont = pont
    for c in CLASSES:
        TRAD.poser(c)
    bpy.types.Scene.rl_voiture = TRAD.props.PointerProperty(type=RLV_Etat)
    _vignettes = bpy.utils.previews.new()
    bpy.app.handlers.load_post.append(_ouverture)


def unregister():
    global _vignettes
    if bpy.app.timers.is_registered(_suivre):
        bpy.app.timers.unregister(_suivre)
    _etat["travail"] = None
    if _ouverture in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_ouverture)
    if _vignettes is not None:
        bpy.utils.previews.remove(_vignettes)
        _vignettes = None
    if hasattr(bpy.types.Scene, "rl_voiture"):
        del bpy.types.Scene.rl_voiture
    for c in reversed(CLASSES):
        try:
            bpy.utils.unregister_class(c)
        except Exception:
            pass
