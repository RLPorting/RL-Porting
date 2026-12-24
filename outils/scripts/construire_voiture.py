"""blender -b --factory-startup --python construire_voiture.py -- <dossier_export> <code> <Nom> <dossier_sortie> [miniature.png]"""
import bpy, os, sys, json, re
SC = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))) + r"\scripts"
exec(open(os.path.join(SC, "rl_voiture_auto.py"), encoding="utf-8").read())
RL_RAPIDE = True          # calculs numpy au bit près (rl_calcul.py, 2026-12-05) à la place des boucles Python

args = sys.argv[sys.argv.index("--") + 1:]
EXP, CODE, NOM, SORTIE = args[0], args[1], args[2], args[3]
MINIA = args[4] if len(args) > 4 else None
try: precharger_textures(EXP)              # textures converties sur les autres cœurs pendant le montage du maillage (2026-12-05)
except Exception as e_: print("préchargement des textures impossible :", e_)
ECHELLE = float(os.environ.get("RL_ECHELLE", "3.0"))      # taille des voitures par rapport au jeu (1 unité du jeu = 1 cm à l'échelle 1)
LABEL = re.sub(r'[<>:"/\\|?*]', "", "%s (%s)" % (NOM, CODE)).replace("[", "(").replace("]", ")")   # meme nettoyage que lote.py : pas de « : » dans les noms de fichier
os.makedirs(SORTIE, exist_ok=True)
TEX = os.path.join(SORTIE, "textures")
rapport = {"voiture": LABEL, "materiaux": [], "manquantes": [], "roues": None}

for o in list(bpy.data.objects): bpy.data.objects.remove(o, do_unlink=True)
build_groups()
VERRE_3_MODES = verre_modele()          # « RL | Verre » : Mode Cycles (verre fin) / EEVEE / Opaque (modèle du 2026-11-22)

# ---------------- carrosserie ----------------
EXP_PAQUET = os.path.basename(EXP.rstrip("\\/"))            # paquet propre de la voiture (c'est lui qui donne la taille des essieux)
# Materiaux importes d'un autre paquet (Octane, Psyclops) : lus dans le .upk (materiaux_binaire) puis cherches dans le paquet commun Startup.upk (preparer_commun.py).
# On GARDE le modele et le squelette du paquet de la voiture : celui de Startup a des roues plus rapprochees (les disques de frein depasseraient des jantes).
sk_dir = os.path.join(EXP, "SkeletalMesh3")
cands = [f[:-4] for f in os.listdir(sk_dir) if f.endswith(".psk")]
def cle(s):
    mats = materiaux_du_sk(os.path.join(sk_dir, s + ".props.txt"))
    return (0 if mats else 1, 1 if "premium" in s.lower() else 0, s)
cands.sort(key=cle); sk = cands[0]
P, W, F, nmat, bones = lire_psk(os.path.join(sk_dir, sk + ".psk"))
rapport["sk"] = sk; rapport["nmat"] = nmat
# le .psk d'UModel est DÉJÀ dans le repère de Blender (comme pour les roues) : le retourner en Y donnait des voitures en miroir
# (plaque « A 4269 00 » de la DB5 à l'envers, roue avant gauche à droite) — corrigé le 2026-11-22
me = mesh_depuis_psk(NOM, P, W, F, nmat, miroir=True)
body = bpy.data.objects.new(NOM, me)
rapport["freins_sommets"] = marquer_freins(body, os.path.join(sk_dir, sk + ".psk"))          # disques + etriers : le rig les lie aux roues
coll = bpy.data.collections.new(LABEL); bpy.context.scene.collection.children.link(coll); coll.objects.link(body)

mats_sk = materiaux_du_sk(os.path.join(sk_dir, sk + ".props.txt"))
if len(mats_sk) < nmat:        # materiaux importes d'un autre paquet (Psyclops : chassis et carrosserie de l'Octane) : UModel les oublie, on lit la liste complete dans le .upk
    try:
        complet = materiaux_binaire(os.path.join(_TOOLS, "decrypte_voitures", EXP_PAQUET + ".upk"), sk)
        if len(complet) >= nmat: mats_sk = complet; rapport["materiaux_lus_dans_upk"] = True
    except Exception as ex:
        rapport["materiaux_upk"] = "erreur: %s" % ex
if len(mats_sk) > nmat:        # le modèle n'utilise pas toutes ses matières : vraie table lue dans le .upk (Breakout X : tout était décalé d'un cran, 2026-12-22)
    try:
        t_ = sections_binaire(os.path.join(_TOOLS, "decrypte_voitures", EXP_PAQUET + ".upk"), sk, nmat)
        if t_ and t_ != list(range(nmat)) and max(t_) < len(mats_sk): mats_sk = [mats_sk[k] for k in t_]; rapport["sections"] = t_
    except Exception as ex:
        rapport["sections"] = "erreur: %s" % ex
mic_dir = os.path.join(EXP, "MaterialInstanceConstant")
prefix = "RL " + CODE
def img(mic, *params, srgb=False):
    for p in params:
        if mic and p in mic["tex"]:
            im = image(EXP, mic["tex"][p], TEX, srgb)
            if im: return im
            rapport["manquantes"].append(mic["tex"][p])
    return None
n_vus = {}
m_plastique_cyber = None          # Cybertruck : garnitures et montants partagent le même matériau (une seule « Couleur plastique »)
def logos_textures(tx):
    """(image des logos, normale, masque de découpe ou None) d'un matériau « …decal »"""
    low = [t.lower() for t in tx]
    msk = next((t for t, l in zip(tx, low) if l.endswith("_mask")), None)
    nrm = next((t for t, l in zip(tx, low) if l.endswith("_n") or "normal" in l), None)
    dif = next((t for t, l in zip(tx, low) if t not in (nrm, msk) and (l.endswith("_d") or l.endswith("_bc") or "decal" in l)), None)
    return dif, nrm, msk
def suffixe_libre(base):
    """« » pour le premier matériau de ce nom, puis « 2 », « 3 »… (le compteur par type mélange carbone et logos, tous deux « autre »)"""
    k = 1
    while bpy.data.materials.get(base + ("" if k == 1 else " %d" % k)): k += 1
    return "" if k == 1 else " %d" % k
for i in range(nmat):
    cl, ref = mats_sk[i] if i < len(mats_sk) else ("", "")
    nm = ref.split(".")[-1] if ref else "slot_%d" % i
    chemin_mic = os.path.join(mic_dir, nm + ".props.txt")
    if not os.path.exists(chemin_mic):                         # materiau partage (ex. Psyclops : OctaneChassis_MIC) : on le cherche dans le paquet commun
        chemin_mic = os.path.join(EXP_COMMUN, "MaterialInstanceConstant", nm + ".props.txt")
    mic = lire_mic(chemin_mic) if os.path.exists(chemin_mic) else None
    typ = classer(nm, mic) if ref else "autre"
    sans_mic = False; D_alt = M_alt = None
    if typ == "autre" and not mic:          # carrosserie sans instance de materiau exportee (Octane, Batmobile 2016...) : peinture unie, textures trouvees par leur nom
        if "body" in nm.lower() or (CODE.lower() == "octane" and i == 1):
            typ = "carrosserie"; sans_mic = True
            T_ = os.path.join(EXP, "Texture2D"); fl_ = os.listdir(T_) if os.path.isdir(T_) else []
            d_ = next((f[:-4] for f in fl_ if re.search(r"body.*_d\.tga$", f, re.I)), None); m_ = next((f[:-4] for f in fl_ if re.search(r"bodymasks?\.tga$", f, re.I)), None)
            D_alt = image(EXP, d_, TEX, True) if d_ else None; M_alt = image(EXP, m_, TEX, False) if m_ else None
        elif CODE.lower() == "octane":
            typ = "garnitures"
    n_vus[typ] = n_vus.get(typ, 0) + 1
    suf = "" if n_vus[typ] == 1 else " %d" % n_vus[typ]
    tx3 = textures_material3(EXP, nm) if cl == "Material3" else []
    role_cyber = role_cybertruck(CODE, nm, typ) if modeles_disponibles() else None
    rec_ = recette_slot(CODE, i, nm)
    if rec_ and "modele_groupe" in rec_:                             # autre voiture d'une famille : nom de matériau libre dans CETTE voiture
        b_ = re.sub(r" \d+$", "", rec_["materiau"]); rec_ = dict(rec_, materiau=b_ + suffixe_libre(b_))
    if rec_:                                                         # voiture validée une à une (recettes_voitures.json, 2026-11-23)
        m = materiau_recette(rec_, EXP, TEX, rapport["manquantes"]); rapport.setdefault("modeles", []).append("recette : " + rec_["groupe"])
    elif role_cyber == "carrosserie":                                # Tesla Cybertruck : inox brossé (validé le 2026-11-23)
        g = groupe_cyber_carrosserie(prefix + suf, img(mic, "Diffuse", srgb=True), img(mic, "CurvaturePack"), image(EXP, "body_future_fxmasks", TEX, False), img(mic, "F2DetailNormal", "F1DetailNormal"))
        rapport.setdefault("modeles", []).append("carrosserie Cybertruck")
        m = un_panneau("RL Carrosserie (peinture)" + suf, g, "Carrosserie (inox brossé)")
    elif role_cyber == "couvre-benne":
        g = groupe_cyber_benne(prefix, image(EXP, "BrushedMetal_N", TEX, False)); rapport.setdefault("modeles", []).append("couvre-benne Cybertruck")
        m = un_panneau("RL Couvre-benne", g, "Couvre-benne (inox brossé)")
    elif role_cyber == "plastique":
        if m_plastique_cyber is None:
            g = groupe_cyber_plastique(prefix, image(EXP, "Body_future_coa", TEX, False)); rapport.setdefault("modeles", []).append("plastique Cybertruck")
            m_plastique_cyber = un_panneau("RL Garnitures", g, "Plastique (caoutchouc)")
        m = m_plastique_cyber
    elif typ == "chassis":
        masks_nom = (mic["tex"].get("Masks") or "") if mic else ""
        masque = masque_avec_ao(img(mic, "Masks"), mic, EXP, TEX)
        if masque is not None and re.search(r"pbr", masks_nom, re.I):
            # masque « PBR » : R = reflet general (pas une lumiere !), G = phares (petites formes), A = feux arriere. On en tire un masque de lumieres standard (G = phares, R = feux arriere, B = 0)
            import numpy as np
            w_, h_ = masque.size; px_ = np.empty(w_ * h_ * 4, dtype=np.float32); masque.pixels.foreach_get(px_); px_ = px_.reshape(-1, 4)
            sortie_ = np.zeros_like(px_); sortie_[:, 0] = px_[:, 3]; sortie_[:, 1] = px_[:, 1]; sortie_[:, 3] = 1.0
            nm_ = bpy.data.images.new(masque.name + " (lumieres)", w_, h_, alpha=False, is_data=True); nm_.pixels.foreach_set(sortie_.ravel()); nm_.pack(); masque = nm_
        if modeles_disponibles() and chassis_base_rgb(mic):          # même base que la DB5 : RGB_Masks + RGB_Emissives
            g = groupe_chassis_rgb(prefix + suf, img(mic, "Diffuse", srgb=True), img(mic, "Normal"), img(mic, "RGB_Masks"), img(mic, "RGB_Emissives"), mic)
            rapport.setdefault("modeles", []).append("châssis RGB_Masks")
            m = un_panneau("RL Châssis" + suf, g, "Châssis (RGB_Masks)")
        elif modeles_disponibles() and chassis_base_lumieres(mic):  # même base que la Valhalla : lumières en plus (AdditionalEmissiveMap)
            g = groupe_chassis_lumieres(prefix + suf, img(mic, "Diffuse", srgb=True), img(mic, "Normal"), masque, img(mic, "AdditionalEmissiveMap"), mic)
            rapport.setdefault("modeles", []).append("châssis lumières en plus")
            m = un_panneau("RL Châssis" + suf, g, "Châssis (lumières en plus)")
        elif modeles_disponibles() and chassis_base_octane(mic):    # même base que l'Octane : ton groupe « Châssis (brossé) »
            g = groupe_chassis_modele(prefix + suf, img(mic, "Diffuse", srgb=True), img(mic, "Normal"), masque, mic, TEX); rapport.setdefault("modeles", []).append("châssis")
            m = un_panneau("RL Châssis" + suf, g, "Châssis (brossé)")
        else:
            g = groupe_chassis(prefix + suf, img(mic, "Diffuse", srgb=True), img(mic, "Normal"), masque, mic)
            m = un_panneau("RL Châssis" + suf, g, "%s | Châssis" % LABEL)
    elif typ == "carrosserie" and modeles_disponibles() and carrosserie_battle_bus(mic):      # Battle Bus : Skin R = peinture, G = usure, le reste = couleur secondaire
        g = groupe_carrosserie_bb(prefix + suf, img(mic, "Diffuse", srgb=True), img(mic, "CurvaturePack"), img(mic, "Skin")); rapport.setdefault("modeles", []).append("carrosserie Battle Bus")
        m = un_panneau("RL Carrosserie (peinture)" + suf, g, "Carrosserie (paillettes + usure)")
    elif typ == "carrosserie" and modeles_disponibles() and carrosserie_base_octane(mic_c := (mic or mic_commun(CODE)), (D_c := (D_alt if sans_mic else img(mic, "Diffuse", srgb=True)))):
        # même base que l'Octane (diffuse = masque gris + courbure) : ton groupe « Carrosserie (paillettes) »
        cp_ = mic_c["tex"].get("CurvaturePack") if mic_c else None
        courb_ = image(EXP, cp_, TEX, False) if cp_ else None
        if carrosserie_avec_chrome(mic_c):                           # avec BodyMasks : groupe de la DB5 (zone chrome en plus)
            # 2026-12-06 : TrimColor du jeu + carbone du paquet sur la zone garniture (Valhalla 007), sauf si la voiture a sa propre matière carbone
            carb_ = None if any("carbon" in (r_ or "").lower() for _, r_ in mats_sk) else carbone_du_paquet(EXP, TEX)
            g = groupe_carrosserie_chrome(prefix + suf, D_c, courb_, biseaux_du_paquet(EXP, TEX), mic_c, carb_); rapport.setdefault("modeles", []).append("carrosserie chrome" + (" + carbone" if carb_ else ""))
            m = un_panneau("RL Carrosserie (peinture)" + suf, g, "Carrosserie (paillettes + chrome)")
        else:
            g = groupe_carrosserie_modele(prefix + suf, D_c, courb_, biseaux_du_paquet(EXP, TEX)); rapport.setdefault("modeles", []).append("carrosserie")
            m = un_panneau("RL Carrosserie (peinture)" + suf, g, "Carrosserie (paillettes)")
    elif typ == "carrosserie":
        dec_dir = os.path.join(SORTIE, "decals")
        if os.path.exists(os.path.join(dec_dir, "decals.json")):       # decalcomanies preparees par decals_voiture.py : un emplacement sur CHAQUE matériau de carrosserie (Dodge Charger : 2)
            g = groupe_carrosserie_decal(prefix + suf, (D_alt if sans_mic else img(mic, "Diffuse", srgb=True)), (M_alt if sans_mic else img(mic, "BodyMasks", "Skin")), mic)
            rapport["decals"] = len(json.load(open(os.path.join(dec_dir, "decals.json"), encoding="utf-8"))["decals"])
            m = un_panneau("RL Carrosserie (peinture)" + suf, g, "%s | Carrosserie" % LABEL)
        else:
            g = groupe_carrosserie(prefix + suf, (D_alt if sans_mic else img(mic, "Diffuse", srgb=True)), (M_alt if sans_mic else img(mic, "BodyMasks", "Skin")), mic, [])
            m = un_panneau("RL Carrosserie (peinture)" + suf, g, "%s | Carrosserie" % LABEL)
    elif typ == "corps_texture":
        m = bpy.data.materials.get("RL Carrosserie (texture)" + suf) or bpy.data.materials.new("RL Carrosserie (texture)" + suf)
        m.use_nodes = True; nt = m.node_tree; nt.nodes.clear()
        out_ = nt.nodes.new("ShaderNodeOutputMaterial"); out_.location = (400, 0)
        bs_ = nt.nodes.new("ShaderNodeBsdfPrincipled"); bs_.location = (100, 0); bs_.inputs["Metallic"].default_value = 0.2; bs_.inputs["Roughness"].default_value = 0.4
        nt.links.new(bs_.outputs["BSDF"], out_.inputs["Surface"])
        im_ = img(mic, "DiffuseMap", "Diffuse", srgb=True)
        if im_ is not None:
            tx_ = nt.nodes.new("ShaderNodeTexImage"); tx_.image = im_; tx_.location = (-300, 0); tx_.name = "Diffuse"
            nt.links.new(tx_.outputs["Color"], bs_.inputs["Base Color"])
    elif typ in ("autre", "garnitures") and modeles_disponibles() and "carbon" in nm.lower():     # carbone (Valhalla : MIC_Numb_CarbonFiber)
        sx = suffixe_libre("RL Carbone")
        g = groupe_carbone_modele(prefix + sx, TEX); rapport.setdefault("modeles", []).append("carbone")
        m = un_panneau("RL Carbone" + sx, g, "Carbone")
    elif typ == "autre" and modeles_disponibles() and cl == "Material3" and "decal" in nm.lower() and \
            logos_textures(tx3)[0]:                            # logos du modèle (Valhalla : MAT_Numb_decal ; BMW M3 : Chrisp_M3_decal + NormalMap)
        d3, n3, k3 = logos_textures(tx3)
        sx = suffixe_libre("RL Logos")
        g = groupe_logos_modele(prefix + sx, image_decoupee(EXP, d3, k3, TEX) if k3 else image(EXP, d3, TEX, True), image(EXP, n3, TEX, False) if n3 else None); rapport.setdefault("modeles", []).append("logos")
        m = un_panneau("RL Logos" + sx, g, "Logos")
    elif typ == "garnitures" and modeles_disponibles() and mic and "BodyTextures_Map" in mic["tex"] and (c3 := img(mic, "BodyTextures_Map")) is not None:
        g = groupe_garnitures_modele(prefix + suf, c3, mic); rapport.setdefault("modeles", []).append("garnitures")
        m = un_panneau("RL Garnitures" + suf, g, "Garnitures")
    elif typ == "garnitures":
        c = (mic["vec"].get("TrimColor") or mic["vec"].get("PlasticColor") or (0.012, 0.012, 0.013, 1)) if mic else (0.012, 0.012, 0.013, 1)
        m = materiau_simple("RL Garnitures" + suf, "RL | Uni (pneu, plastique)", {"Couleur": (c[0], c[1], c[2], 1), "Rugosité": 0.45})
    elif typ in ("verre", "pare-brise"):
        m = materiau_simple("RL Pare-brise" + suf if typ == "pare-brise" else "RL Vitres" + suf, "RL | Verre",
                            {"Mode": "Opaque" if typ == "pare-brise" else "Cycles"} if VERRE_3_MODES else
                            {"Opacité (1 = on ne voit pas dedans)": 1.0 if typ == "pare-brise" else 0.0})
    else:
        m = materiau_simple("RL %s (slot %d)" % ("autre", i), "RL | Uni (pneu, plastique)", {"Couleur": (0.18, 0.18, 0.2, 1), "Rugosité": 0.5})
    me.materials.append(m)
    rapport["materiaux"].append({"slot": i, "ref": ref, "type": typ, "mic": bool(mic), "images": sorted(mic["tex"]) if mic else []})

# ---------------- couleur de base : le bleu de l'Octane validé (2026-11-24) à la place des gris neutres de peinture ----------------
rapport["peinture_bleue"] = bleu_octane_par_defaut(me, CODE)

# ---------------- roues OEM+ ----------------
pos = positions_roues(bones); rapport["roues"] = sorted(pos)
if len(pos) >= 3 and os.path.isdir(WHEEL_EXPORT):          # 3 : Psyclops, une seule roue à l'avant (2026-12-24)
    wp = os.path.join(WHEEL_EXPORT, "StaticMesh3", "SM_wheel_rl204.pskx")
    Pw, Ww, Fw, _, _ = lire_psk(wp)
    Rmax = max(((x * x + z * z) ** 0.5) for x, y, z in Pw)
    Wmesh = (max(p[1] for p in Pw) - min(p[1] for p in Pw)) or 13.7
    # --- taille reelle des roues : ProductAsset_Body_TA.FrontAxle / BackAxle (WheelMeshRadius, WheelWidth, WheelMeshOffsetSide) ---
    axes = {"avant": {}, "arriere": {}}
    try:
        sys.path.insert(0, SC)
        from inspecter_upk import Pkg
        pk = Pkg(os.path.join(os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "decrypte_voitures", EXP_PAQUET + ".upk"))
        for e in pk.exports:
            if e["classe"] == "ProductAsset_Body_TA":
                pr = {n: v for n, t, v in pk.props(e)}
                for cle, nom_ax in (("FrontAxle", "avant"), ("BackAxle", "arriere")):
                    if isinstance(pr.get(cle), list): axes[nom_ax] = {n: v for n, t, v in pr[cle]}
                for x_ in pk.tableau(e, "AdditionalAxles"):          # roues jumelles (Battle Bus, Tumbler) : essieu en plus sur les mêmes disques
                    os_ = {n: v for n, t, v in x_.get("LeftWheel") or []}.get("BoneName", "")
                    if os_[:2] in ("FL", "BL"): axes["avant" if os_[0] == "F" else "arriere"].setdefault("Jumelles", []).append(float(x_.get("WheelMeshOffsetSide") or 0.0))
                break
        rapport["essieux"] = axes
    except Exception as ex:
        rapport["essieux"] = "erreur: %s" % ex
    rim = bpy.data.materials.new("RL Jante"); rim.use_nodes = True; nt = rim.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial"); out.location = (300, 0)
    uvn = _uv(nt, -800, 0); imr = image(WHEEL_EXPORT, "wheel_rl204_D", TEX, True)
    tx = _tex(nt, uvn, imr, True, -520, 0, "Diffuse jante")
    gj = _group(nt, "RL | Jante", -150, 0); nt.links.new(tx.outputs["Color"], gj.inputs["Diffuse"]); nt.links.new(gj.outputs["BSDF"], out.inputs["Surface"])
    tire = materiau_simple("RL Pneu", "RL | Uni (pneu, plastique)", {"Couleur": (0.012, 0.012, 0.013, 1), "Rugosité": 0.75})
    mats_roue = {}
    for k, (x, y, z) in pos.items():
        mir = y < 0          # roue du côté +Y (gauche) : modèle retourné pour que sa face extérieure regarde vers +Y
        if _rapide() is not None:                                # même maillage que la boucle ci-dessous, matériaux calculés une fois par côté
            if mir not in mats_roue:
                L_ = []
                for w0, w1, w2, mi, aux, sg in Fw:
                    ws = [Ww[w0], Ww[w1], Ww[w2]] if mir else [Ww[w2], Ww[w1], Ww[w0]]
                    cx = sum(Pw[w[0]][0] for w in ws) / 3; cz = sum(Pw[w[0]][2] for w in ws) / 3
                    L_.append(1 if (cx * cx + cz * cz) ** 0.5 > 0.72 * Rmax else 0)
                mats_roue[mir] = L_
            wm = mesh_depuis_psk("Roue_" + k, Pw, Ww, Fw, 2, miroir=mir, mat_faces=mats_roue[mir])
        else:
          wm = bpy.data.meshes.new("Roue_" + k); bm = bmesh.new()
          vv = [bm.verts.new((px * ECH, (py if mir else -py) * ECH, pz * ECH)) for px, py, pz in Pw]
          uvl = bm.loops.layers.uv.new("UVMap")
          for w0, w1, w2, mi, aux, sg in Fw:
              ws = [Ww[w0], Ww[w1], Ww[w2]] if mir else [Ww[w2], Ww[w1], Ww[w0]]
              try: f = bm.faces.new([vv[w[0]] for w in ws])
              except ValueError: continue
              cx = sum(Pw[w[0]][0] for w in ws) / 3; cz = sum(Pw[w[0]][2] for w in ws) / 3
              f.material_index = 1 if (cx * cx + cz * cz) ** 0.5 > 0.72 * Rmax else 0
              for loop, w in zip(f.loops, ws): loop[uvl].uv = (w[2], 1.0 - w[3])
          bm.to_mesh(wm); bm.free()
          for p in wm.polygons: p.use_smooth = True
        wm.materials.append(rim); wm.materials.append(tire)
        wo = bpy.data.objects.new("Roue_" + k, wm); coll.objects.link(wo)
        A = axes["avant"] if k.startswith("F") else axes["arriere"]
        # règle du jeu (2026-12-24), valeurs d'usine lues dans TAGame (Default__ProductAsset_Body_TA : 15 / 15 / 0 ; Default__ProductAsset_Wheel_TA : MeshRadius 16,
        # MeshWidth 15) : rayon et largeur réglés à part par la voiture, roue posée par son origine sur l'os du disque + WheelMeshOffsetSide. Remplace la « taille
        # uniforme » du 2026-11-22 (roues trop étroites ou trop larges, et 20 % trop petites à l'avant quand WheelMeshRadius manquait : Vanquish, Maple…).
        R_vis = A.get("WheelMeshRadius") or 15.0; L_vis = A.get("WheelWidth") or 15.0
        decs = sorted([A.get("WheelMeshOffsetSide") or 0.0] + A.get("Jumelles", [])); dec = decs[-1]          # roues jumelles : la vraie roue est celle de l'extérieur
        sx = R_vis / 16.0; sy = L_vis / 15.0
        wo.scale = (sx, sy, sx)                                  # echelle objet : facile a corriger a la main
        wo["rl_cotes"] = [16.0, 15.0]                            # MeshRadius, MeshWidth de la roue montée : l'addon remet l'échelle juste pour chaque autre roue
        if len(decs) > 1:                                        # l'autre roue du même essieu : copie automatique décalée vers l'intérieur
            ju = wo.modifiers.new("Roue jumelle", "ARRAY"); ju.count = len(decs); ju.use_relative_offset = False; ju.use_constant_offset = True
            ju.constant_offset_displace = (0.0, (1 if y > 0 else -1) * (decs[-2] - dec) * ECH / sy, 0.0)
        y_dec = y + (dec if y > 0 else -dec)                      # decalage lateral vers l'exterieur
        wo.location = (x * ECH, y_dec * ECH, z * ECH)          # os du .psk déjà dans le repère de Blender (FL à gauche = +Y)
        rapport.setdefault("roues_taille", {})[k] = {"R": R_vis, "L": L_vis, "dec": dec, "echelle": [round(sx, 3), round(sy, 3)]}
    rapport["roue_rayon_m"] = round(Rmax * ECH, 3)
    lib_roue = roue_de_base(SORTIE)                              # roue OEM+ validée de la bibliothèque (shaders du jeu) au lieu de la jante simple
    if lib_roue:
        try: rapport["roue_de_base"] = poser_roue_validee([o for o in coll.objects if o.name.startswith("Roue_")], lib_roue, TEX)
        except Exception as e_: rapport["roue_de_base"] = "erreur: %s" % e_

# ---------------- ancienne place des roues avant (avant le 2026-12-24 : os WheelTranslation, écartées des freins) : sert seulement au braquage maximal du rig,
# pour que chaque voiture tourne aussi court qu'avant (rl_porting_rig._braquage_max)
try:
    av_ = [o for o in coll.objects if o.name.startswith("Roue_F")]; vieux_ = positions_roues(bones, True); ici_ = {o: (o.location.copy(), o.scale.copy()) for o in av_}
    A_ = axes["avant"]; r_ = (A_.get("WheelMeshRadius") or A_.get("WheelRadius") or 12.5) / Rmax
    for o in av_:
        y_ = vieux_[o.name[5:7]][1]; o.location.y = (y_ + (A_.get("WheelMeshOffsetSide") or 0.0) * (1 if y_ > 0 else -1)) * ECH; o.scale = (r_, r_, r_)
    degager_freins(body, av_)
    for o in av_: o["rl_recul"] = (abs(ici_[o][0].y) - abs(o.location.y)) * ECHELLE; o.location, o.scale = ici_[o]
    bpy.context.view_layer.update()
except Exception as e_: rapport["braquage"] = "erreur: %s" % e_

# ---------------- asset + vignette ----------------
coll["roues_placees"] = True          # roues deja placees comme le jeu (roues_placement.py n'y retouchera pas)
coll.asset_mark()
try:
    coll.asset_data.description = "Voiture Rocket League : %s" % LABEL
    coll.asset_data.tags.new("Rocket League")
except Exception: pass
if MINIA and os.path.exists(MINIA):
    try:
        im = bpy.data.images.load(MINIA); im.scale(256, 256)
        pv = coll.preview_ensure(); pv.image_size = (256, 256); pv.image_pixels_float = list(im.pixels)
        bpy.data.images.remove(im); rapport["vignette"] = True
    except Exception as e:
        rapport["vignette"] = "erreur: %s" % e

# ---------------- sockets d'accroche (antenne, topper) : lus dans les proprietes du mesh squelettique ----------------
try:
    soc_, cur_ = {}, None
    for l_ in props(os.path.join(sk_dir, sk + ".props.txt")):
        l_ = l_.strip()
        m_ = re.match(r"SocketName = (\w+)", l_)
        if m_: cur_ = soc_.setdefault(m_.group(1), {}); continue
        if cur_ is None: continue
        m_ = re.match(r"RelativeLocation = \{ X=([-\d.eE]+), Y=([-\d.eE]+), Z=([-\d.eE]+) \}", l_)
        if m_: cur_["loc"] = tuple(float(v) for v in m_.groups())
        m_ = re.match(r"RelativeRotation = \{ Yaw=([-\d]+), Pitch=([-\d]+), Roll=([-\d]+) \}", l_)
        if m_: cur_["rot"] = tuple(int(v) for v in m_.groups())
    import math as _m
    for cle_, nom_ in (("socket_antenne", "AntennaSocket"), ("socket_chapeau", "HatSocket")):
        if nom_ in soc_ and "loc" in soc_[nom_]:
            x_, y_, z_ = soc_[nom_]["loc"]; yaw_, pit_, rol_ = soc_[nom_].get("rot", (0, 0, 0)); u_ = _m.tau / 65536.0
            coll[cle_] = [x_ * ECH * ECHELLE, -y_ * ECH * ECHELLE, z_ * ECH * ECHELLE, -rol_ * u_, -pit_ * u_, -yaw_ * u_]     # metres / radians (Euler ZYX), repere de la voiture
except Exception as e_:
    rapport["sockets"] = "erreur: %s" % e_

# ---------------- volets de boost : plaque mobile qui cache le boost -> masquée (modificateur désactivable)
try: rapport["volet_boost"] = volets_boost(body, os.path.join(sk_dir, sk + ".psk"))
except Exception as e_: rapport["volet_boost"] = "erreur: %s" % e_

# ---------------- reflets : Weighted Normal comme sur ton Octane validé (2026-11-22) — en dernier dans la pile
if _rapide() is not None: body.data.polygons.foreach_set("use_smooth", [True] * len(body.data.polygons))
else:
    for p_ in body.data.polygons: p_.use_smooth = True
wn_ = body.modifiers.get("WeightedNormal") or body.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
wn_.show_viewport = False; wn_.show_render = False                     # désactivé de base (performances, sa demande du 2026-11-24) : à cocher si besoin
wn_.mode = "FACE_AREA"; wn_.weight = 50; wn_.thresh = 0.01; wn_.keep_sharp = True; wn_.use_face_influence = False

# ---------------- taille : ECHELLE x la taille du jeu (x3 le 2026-11-21 : Octane ≈ 4,2 m, la taille d'une vraie voiture) ----------------
# carrosserie : agrandie dans le maillage ; roues : par l'échelle de l'objet (un jeu de roues posé par l'appli garde ainsi la bonne taille) ;
# accessoires : l'appli lit coll["echelle"] (pont) ; rig : K = K_RL x échelle
if ECHELLE != 1.0:
    from mathutils import Matrix as _Mx
    for o_ in coll.all_objects:
        if o_.type != "MESH": continue
        if o_.name.startswith("Roue_"):
            o_.location = o_.location * ECHELLE; o_.scale = o_.scale * ECHELLE
        else:
            o_.data.transform(_Mx.Scale(ECHELLE, 4)); o_.location = o_.location * ECHELLE
coll["echelle"] = ECHELLE
rapport["echelle"] = ECHELLE

# ---------------- rig sur les os du jeu (validé sur l'Octane, la Dominus et la Fennec le 2026-11-22) ----------------
# squelette du jeu + poids, roues accrochées aux disques, Braquage / Rotation roues / Suspension x4 / Roues au sol, caisse qui penche,
# bras et amortisseurs qui suivent, Frein / Boost (case « Lumières automatiques (rig) » dans le panneau du châssis). Le rig de l'appli
# (rl_porting_rig) réutilise ce squelette au lieu d'en créer un. En cas d'échec, la voiture reste sans squelette (ancien rig à l'import).
if os.environ.get("RL_RIG_JEU", "1") == "1":
    try:
        g_rig = {"__name__": "rig_os_du_jeu", "RL_RAPIDE": RL_RAPIDE, "SC_RAPIDE": SC}
        exec(open(os.path.join(SC, "rig_os_du_jeu.py"), encoding="utf-8").read(), g_rig)
        r_rig = g_rig["monter_rig"](body, os.path.join(sk_dir, sk + ".psk"), LABEL + " · squelette")
        arm_ = bpy.data.objects[r_rig["squelette"]]; arm_["rig_os_du_jeu"] = 1
        rapport["rig"] = r_rig
        rapport["rig_controle"] = g_rig["controle"](arm_)
    except Exception as e_:
        import traceback as _tb
        rapport["rig"] = "erreur: %s" % e_; rapport["rig_trace"] = _tb.format_exc()[-600:]

# ---------------- matériaux du jeu (2026-12-22) : les vrais calculs de Rocket League à la place des matériaux devinés, un par un ;
# sans recette ou en cas de souci, le matériau construit plus haut reste (ancienne méthode). RL_SHADERS_JEU=0 : tout à l'ancienne.
try:
    sys.path.insert(0, SC); import shaders_jeu
    noms_ = [mats_sk[i_][1].split(".")[-1] if i_ < len(mats_sk) and mats_sk[i_][1] else "" for i_ in range(nmat)]; rig_ = globals().get("g_rig") or {}
    rapport["shaders_jeu"] = shaders_jeu.poser(body, noms_, CODE, os.path.join(sk_dir, sk + ".psk"), EXP, EXP_COMMUN, TEX, image, globals().get("arm_"),
                                               rig_.get("brancher_lumieres"), rig_.get("CASE_LUMIERES"), None if voiture_sous_licence(CODE) else BLEU_OCTANE)
except Exception as e_:
    import traceback as _tb
    rapport["shaders_jeu"] = {"erreur": "%s" % e_, "trace": _tb.format_exc()[-600:]}

# ---------------- pièces accrochées par le jeu : ailerons, kits, verres de phares, filets, hologrammes (2026-12-24) ----------------
try:
    import pieces_voiture
    rapport["pieces"] = pieces_voiture.poser(body, globals().get("arm_"), EXP_PAQUET, EXP, os.path.join(_TOOLS, "decrypte_voitures", EXP_PAQUET + ".upk"), EXP_COMMUN, TEX, image, ECH, ECHELLE)
except Exception as e_:
    import traceback as _tb
    rapport["pieces"] = {"erreur": "%s" % e_, "trace": _tb.format_exc()[-600:]}

# ---------------- enregistrement (chemins relatifs) ----------------
cible = os.path.join(SORTIE, LABEL.replace("/", "-") + ".blend")
oublier_prechargement()
bpy.ops.wm.save_as_mainfile(filepath=cible)
try: bpy.ops.file.make_paths_relative()
except Exception: pass
bpy.ops.wm.save_mainfile()
rapport["fichier"] = cible
try:                                                           # fiche commune asset.json (HUB multi-jeux, audit 2026-11-17)
    sys.path.insert(0, SC); import asset_json
    asset_json.ecrire(SORTIE, asset_json.fiche(SORTIE, "voitures", "rocketleague", CODE, NOM, coll.name))
except Exception as e_:
    rapport["asset_json"] = "erreur: %s" % e_
print("RAPPORT_JSON " + json.dumps(rapport, ensure_ascii=False))
