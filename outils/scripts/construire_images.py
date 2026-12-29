"""blender -b --factory-startup --python construire_images.py -- <dossier_export> <dossier_sortie> [paquets...]   (env RL_SLOT, RL_ETIQUETTE)
Categories « images » (bannieres, bordures d'avatar, finitions de peinture) : un dossier par element avec toutes les textures en PNG,
un .blend (plan texture = asset) et apercu.png (la vignette officielle « Thumb_* » si elle existe, sinon la plus grande texture)."""
import bpy, os, sys, json, re, math
SC = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))) + r"\scripts"
_src = open(os.path.join(SC, "construire_roues.py"), encoding="utf-8").read()
exec(_src[:_src.index("def construire")])
ETIQ = os.environ.get("RL_ETIQUETTE", "Image")

def construire(pkg):
    stem = pkg; pdir = os.path.join(EXPD, stem); td = os.path.join(pdir, "Texture2D")
    if not os.path.isdir(td): return {"code": stem, "etat": "pas de texture"}
    fs = [f[:-4] for f in os.listdir(td) if f.lower().endswith(".tga") and os.path.getsize(os.path.join(td, f)) > 400]
    if not fs: return {"code": stem, "etat": "pas de texture"}
    nom, qual = NOMS.get(stem.lower() + ".upk", (re.sub(r"_SF$", "", re.sub(r"^[a-z]+_", "", stem, count=1, flags=re.I), flags=re.I), ""))
    label = re.sub(r'[<>:"/\\|?*]', "", "%s (%s)" % (nom, stem)); dossier = os.path.join(SORTIE, label); os.makedirs(dossier, exist_ok=True)
    tdir = os.path.join(dossier, "textures")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ims = {}
    def large(f):                                        # bannières : l'image en bandeau d'abord, pas une texture annexe plus lourde (« Nike ACG » montrait une trame de points, 2026-12-28)
        with open(os.path.join(td, f + ".tga"), "rb") as g: e = g.read(18)
        return ETIQ == "Bannière" and (e[12] + e[13] * 256) >= 3 * (e[14] + e[15] * 256)
    for f in sorted(fs, key=lambda f: (not large(f), -os.path.getsize(os.path.join(td, f + ".tga"))))[:8]:
        im = png(f, tdir, True)
        if im is not None: ims[f] = im
    if not ims: return {"code": stem, "etat": "illisible"}
    thumb = next((f for f in ims if f.lower().startswith("thumb")), None) or next(iter(ims))
    im = ims[thumb]; w, h = im.size
    # vignette officielle (384 px de large au plus) rangée comme miniature, seulement si l'icône du jeu n'est pas déjà là (plus d'« apercu.png » depuis le 2026-11-22)
    if not os.path.exists(os.path.join(dossier, "miniature.png")):
        ap = bpy.data.images.new("ap", w, h, alpha=True); ap.pixels.foreach_set(list(im.pixels)); k = min(1.0, 384.0 / max(w, h))
        if k < 1.0: ap.scale(max(1, int(w * k)), max(1, int(h * k)))
        ap.filepath_raw = os.path.join(dossier, "miniature.png"); ap.file_format = "PNG"; ap.save()
    # .blend : un plan par texture principale (materiau emissif = l'image, alpha respecte)
    coll = bpy.data.collections.new(label); bpy.context.scene.collection.children.link(coll)
    normales = [f for f in ims if re.search(r"(_n|normal|nrm)$", f, re.I)]
    if ETIQ == "Finition" and normales and len(normales) == len(ims):
        # une finition de peinture du jeu = SEULEMENT une normale (relief) : la couleur vient de la peinture de la voiture. On la montre comme dans la vignette :
        # une sphere de metal gris + cette normale, matiere « un panneau » reglable (couleur, metal, rugosite)
        build_groups()
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5, segments=64, ring_count=32); o = bpy.context.active_object; o.name = nom
        for p_ in o.data.polygons: p_.use_smooth = True
        bpy.context.scene.collection.objects.unlink(o); coll.objects.link(o)
        grp = groupe_roue("RL fin %s" % stem, "Finition", None, ims[normales[0]], None, (0.62, 0.64, 0.68, 1), (1, 1, 1, 1), 0.9, 0.3)
        o.data.materials.append(un_panneau("RL fin %s" % stem, grp, "%s | Finition" % label))
        coll.asset_mark()
        try: coll.asset_data.description = "%s Rocket League : %s (relief de la finition, a appliquer sur la peinture)" % (ETIQ, nom); coll.asset_data.tags.new("Rocket League"); coll.asset_data.tags.new(ETIQ)
        except Exception: pass
        cible = os.path.join(dossier, label + ".blend"); bpy.ops.wm.save_as_mainfile(filepath=cible)
        try: bpy.ops.file.make_paths_relative()
        except Exception: pass
        bpy.ops.wm.save_mainfile()
        return {"code": stem, "nom": nom, "qualite": qual, "etat": "ok", "label": label, "textures": len(ims), "type": "finition-normale"}
    x = 0.0
    for f, img in ims.items():
        iw, ih = img.size; s = 1.0 / max(iw, ih)
        bpy.ops.mesh.primitive_plane_add(size=1); o = bpy.context.active_object; o.name = f
        o.scale = (iw * s, ih * s, 1); o.rotation_euler = (math.pi / 2, 0, 0); o.location = (x, 0, 0); x += iw * s + 0.1
        bpy.context.scene.collection.objects.unlink(o); coll.objects.link(o)
        m = bpy.data.materials.new("RL %s" % f); m.use_nodes = True; nt = m.node_tree; nt.nodes.clear()
        t = nt.nodes.new("ShaderNodeTexImage"); t.image = img; t.location = (-500, 0)
        e = nt.nodes.new("ShaderNodeEmission"); e.location = (-150, 100); tr = nt.nodes.new("ShaderNodeBsdfTransparent"); tr.location = (-150, -100)
        mx = nt.nodes.new("ShaderNodeMixShader"); mx.location = (100, 0); out = nt.nodes.new("ShaderNodeOutputMaterial"); out.location = (300, 0)
        nt.links.new(t.outputs["Color"], e.inputs["Color"]); nt.links.new(t.outputs["Alpha"], mx.inputs["Fac"]); nt.links.new(tr.outputs[0], mx.inputs[1]); nt.links.new(e.outputs[0], mx.inputs[2]); nt.links.new(mx.outputs[0], out.inputs["Surface"])
        try: m.blend_method = "BLEND"
        except Exception: pass
        o.data.materials.append(m)
    coll.asset_mark()
    try: coll.asset_data.description = "%s Rocket League : %s %s" % (ETIQ, nom, ("(" + qual + ")") if qual else ""); coll.asset_data.tags.new("Rocket League"); coll.asset_data.tags.new(ETIQ)
    except Exception: pass
    cible = os.path.join(dossier, label + ".blend"); bpy.ops.wm.save_as_mainfile(filepath=cible)
    try: bpy.ops.file.make_paths_relative()
    except Exception: pass
    bpy.ops.wm.save_mainfile()
    return {"code": stem, "nom": nom, "qualite": qual, "etat": "ok", "label": label, "textures": len(ims)}

liste = PAQUETS or sorted(d for d in os.listdir(EXPD) if os.path.isdir(os.path.join(EXPD, d)))
for p in liste:
    try: r = construire(p)
    except Exception as e:
        import traceback; r = {"code": p, "etat": "erreur", "msg": traceback.format_exc()[-300:]}
    print("ROUE", json.dumps(r, ensure_ascii=False), flush=True)
print("RAPPORT_IMAGES")
