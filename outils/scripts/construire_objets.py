"""blender -b --factory-startup --python construire_objets.py -- <dossier_export> <dossier_sortie> [paquets...]   (env RL_SLOT = Topper | Antenna, RL_ETIQUETTE = Topper | Antenne)
Un .blend par objet (toppers, antennes) : tous les maillages utiles du paquet, une matiere « un panneau » par emplacement."""
import bpy, os, sys, json, re, math
SC = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))) + r"\scripts"
_src = open(os.path.join(SC, "construire_roues.py"), encoding="utf-8").read()
exec(_src[:_src.index("def construire")])
ETIQ = os.environ.get("RL_ETIQUETTE", "Objet")
EXCLU = re.compile(r"flipped|_fx|ghost|collision|\bcol\b|_lod[1-9]", re.I)

def tex_roles(mic, pdir=None):
    t = mic["tex"] if mic else {}
    def trouve(*mots, exclu=()):
        for k, v in t.items():
            kl = k.lower()
            if any(m in kl for m in mots) and not any(x in kl for x in exclu): return v.split(".")[-1]
    d = trouve("diffuse", "albedo", "basecolor", "color", exclu=("normal", "rgb")) or trouve("tex", exclu=("normal", "rgb", "mask"))
    n = trouve("normal", "nrm")
    m = trouve("rgb", "mask", "emm", "emis")
    if pdir and not d:       # matiere parente non exportee : on devine d'apres les noms de textures du paquet
        fs = [f[:-4] for f in os.listdir(os.path.join(pdir, "Texture2D"))] if os.path.isdir(os.path.join(pdir, "Texture2D")) else []
        fs = [f for f in fs if not re.search(r"thumb|blank|icon|matte", f, re.I)]
        pick = lambda pat: next((f for f in fs if re.search(pat, f, re.I)), None)
        d = pick(r"diffuse|albedo|_d$|_d_|color"); n = n or pick(r"normal|_n$|_nrm"); m = m or pick(r"_rgb|mask|_e$|emis|_m$")
    return (d, n, m), (None, None, None)

def construire(pkg):
    stem = pkg; pdir = os.path.join(EXPD, stem); cand = []
    for sub in ("SkeletalMesh3", "StaticMesh3"):
        d = os.path.join(pdir, sub)
        if os.path.isdir(d): cand += [os.path.join(d, f) for f in os.listdir(d) if f.lower().endswith((".psk", ".pskx"))]
    if not cand: return {"code": stem, "etat": "pas de mesh"}
    bons = sorted([c for c in cand if not EXCLU.search(os.path.basename(c))] or cand, key=os.path.getsize, reverse=True)[:6]
    nom, qual = NOMS.get(stem.lower() + ".upk", (re.sub(r"_SF$", "", re.sub(r"^[a-z]+_", "", stem, count=1, flags=re.I), flags=re.I), ""))
    label = re.sub(r'[<>:"/\|?*]', "", "%s (%s)" % (nom, stem)); dossier = os.path.join(SORTIE, label); os.makedirs(dossier, exist_ok=True)
    cible = os.path.join(dossier, label + ".blend")
    bpy.ops.wm.read_factory_settings(use_empty=True); build_groups()
    coll = bpy.data.collections.new(label); bpy.context.scene.collection.children.link(coll)
    tdir = os.path.join(dossier, "textures"); nb_tex = 0; groupes = {}
    for mesh in bons:
        try: P, W, F, nmat, _ = lire_psk(mesh)
        except Exception: continue
        if not P or not F: continue
        mm = noms_matt(mesh) or ["?"]
        me, slots = maillage_roue(os.path.splitext(os.path.basename(mesh))[0], P, W, F, nmat, set())
        for mi, role in slots:
            matnom = mm[mi] if mi < len(mm) else "?"
            if matnom not in groupes:
                mic = trouver_mic(pdir, matnom); v = mic["vec"] if mic else {}
                (d, n, m), _t = tex_roles(mic, pdir)
                D, N, M = png(d, tdir, True), png(n, tdir, False), png(m, tdir, False); nb_tex += bool(D)
                c1 = (v.get("CustomColor", v.get("Color", (0.8, 0.8, 0.8, 1)))[:3]) + (1,); c2 = (v.get("AccentColor", (1, 1, 1, 1))[:3]) + (1,)
                k = len(groupes)
                grp = groupe_roue("RL %s %d" % (stem, k), matnom, D, N, M, c1, c2, 0.3, 0.5)
                groupes[matnom] = un_panneau("RL %s %d" % (stem, k), grp, "%s | %s" % (label, matnom))
            me.materials.append(groupes[matnom])
        obj = bpy.data.objects.new(os.path.splitext(os.path.basename(mesh))[0], me); coll.objects.link(obj)
    if not coll.objects: return {"code": stem, "etat": "mesh vide"}
    coll.asset_mark()
    try: coll.asset_data.description = "%s Rocket League : %s %s" % (ETIQ, nom, ("(" + qual + ")") if qual else ""); coll.asset_data.tags.new("Rocket League"); coll.asset_data.tags.new(ETIQ)
    except Exception: pass
    bpy.ops.wm.save_as_mainfile(filepath=cible)
    try: bpy.ops.file.make_paths_relative()
    except Exception: pass
    bpy.ops.wm.save_mainfile()
    return {"code": stem, "nom": nom, "qualite": qual, "etat": "ok", "label": label, "textures": nb_tex, "meshes": len(coll.objects)}

liste = PAQUETS or sorted(d for d in os.listdir(EXPD) if os.path.isdir(os.path.join(EXPD, d)))
for p in liste:
    try: r = construire(p)
    except Exception as e: import traceback; r = {"code": p, "etat": "erreur", "msg": traceback.format_exc()[-500:]}
    print("ROUE", json.dumps(r, ensure_ascii=False), flush=True)
print("RAPPORT_OBJETS")
