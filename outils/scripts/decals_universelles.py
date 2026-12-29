"""Décals d'équipes (RLCS 2025, 2026, 2027...) : UN seul dessin du jeu pour toutes les voitures qui les acceptent (2026-12-28, sa demande).
Le jeu ne les range pas par voiture (paquets « skin_auto<équipe>_NN » et « Skin_UniS25<équipe> ») : ils ne sortaient dans aucune liste.
  - liste et vignettes officielles communes : <outils>\\decals_universelles (refaites seulement si le jeu ou les clés changent), numéros fixes à partir de 9001 ;
  - decals_universelles.json (à côté de ce fichier) : [largeur, hauteur, décalage x, décalage y, rotation, miroir, accepte] de chaque voiture, lus dans sa fiche du jeu
    (TrimSheet1_* et EquipProfile.Skin) ; une voiture sortie après est lue dans son paquet la première fois et ajoutée à <outils>\\decals_universelles\\voitures.json ;
  - le décal choisi : <voiture>\\decals\\decal_9xxx.png (dessin ; transparence = 1 - zone réglable) + decal_9xxx_ecusson.png + decal_9xxx.json (place, couleur de départ).
Le pont de Blender les pose comme le jeu : dessin et écusson lus sur le 2e dépliage de la carrosserie (« UV2 »).
Calcul du jeu (programme lu) : (1 - w) x [(1 - g) x dessin + g x couleur choisie] + w x (a x écusson), a = transparence de l'écusson, w = a², g = vert du masque."""
import json, os, re, struct, sys
ICI = os.path.dirname(os.path.abspath(__file__))
PREMIER = 9001
MOTIF = re.compile(r"(?i)^skin_(?:auto\w+_\d\d|unis\d\d\w+?)(?:_t)?_sf\.upk$")

_LU = {}
def _lire(f, defaut):
    """contenu d'un .json, relu seulement s'il a changé (à ne pas modifier sur place)"""
    try:
        s = os.stat(f); m = (s.st_mtime_ns, s.st_size)
        if _LU.get(f, (None,))[0] != m:
            with open(f, encoding="utf-8") as g: _LU[f] = (m, json.load(g))
        return _LU[f][1]
    except (OSError, ValueError): return defaut
def _ecrire(f, d):
    os.makedirs(os.path.dirname(f), exist_ok=True); t = "%s.%d.tmp" % (f, os.getpid())
    with open(t, "w", encoding="utf-8") as g: json.dump(d, g, ensure_ascii=False, indent=1)
    os.replace(t, f)
def commun(outils): return os.path.join(outils, "decals_universelles")
def table(): return _lire(os.path.join(ICI, "decals_universelles.json"), {"voitures": {}, "decals": []})
def liste(outils): return _lire(os.path.join(commun(outils), "decals.json"), {}).get("decals", [])
def vignette(outils, n): return os.path.join(commun(outils), "mini", "decal_%04d.png" % int(n))
def voitures(outils): return {**_lire(os.path.join(commun(outils), "voitures.json"), {}), **table()["voitures"]}
def voiture(outils, code):
    """réglages d'une voiture, None si elle n'est pas encore connue"""
    return voitures(outils).get(code.lower())
def accepte(outils, code): v = voiture(outils, code); return bool(v and v[6])

# ------------------------------------------------------------------ la liste commune
def paquets(jeu):
    """{nom en minuscules: (nom, taille, date)} des paquets du jeu qui sont des décals d'équipes, et de leurs vignettes"""
    try: return {e.name.lower(): (e.name, e.stat().st_size, int(e.stat().st_mtime)) for e in os.scandir(jeu) if MOTIF.match(e.name)}
    except OSError: return {}
def signature(outils, jeu, P=None):
    """change quand le jeu ajoute ou modifie un de ces décals, quand la liste de clés ou la table changent"""
    import hashlib; h = hashlib.md5(repr(sorted((P or paquets(jeu)).values())).encode())
    for f in (os.path.join(outils, "telechargements", "keys.txt"), os.path.join(ICI, "decals_universelles.json")):
        try: h.update(b"%d %d" % (os.path.getsize(f), int(os.path.getmtime(f))))
        except OSError: h.update(b"absent")
    return h.hexdigest()
def a_jour(outils, jeu):
    d = _lire(os.path.join(commun(outils), "decals.json"), {}); P = paquets(jeu)
    return not P or d.get("signature") == signature(outils, jeu, P) and all(os.path.isfile(vignette(outils, x["n"])) for x in d.get("decals", []))

def assurer(outils, jeu, lance, dec, exp):
    """(re)fait la liste et les vignettes communes si besoin -> nombre de décals. `lance` lance un programme ; `dec`, `exp` = dossiers de travail des décals"""
    if a_jour(outils, jeu): return len(liste(outils))
    import shutil, time; verrou = os.path.join(commun(outils), "en_cours"); os.makedirs(commun(outils), exist_ok=True)
    for _ in range(240):                                            # une seule fois à la fois : l'appli la prépare au lancement pendant qu'une voiture peut déjà se fabriquer
        try: os.mkdir(verrou); break
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(verrou) > 120: os.rmdir(verrou)      # arrêté en route
            except OSError: pass
            time.sleep(.25)
            if a_jour(outils, jeu): return len(liste(outils))
        except OSError: break
    try: return _refaire(outils, jeu, lance, dec, exp)
    finally:
        try: os.rmdir(verrou)
        except OSError: pass
def _refaire(outils, jeu, lance, dec, exp):
    import shutil; import decals_sans_cle, decals_voiture
    P = paquets(jeu); sig = signature(outils, jeu, P); T = table(); connus = {x[1].lower() + "_sf.upk": x for x in T["decals"]}; avant = {x["paquet"].lower() + ".upk": x["n"] for x in liste(outils)}
    noms = {i["AssetPackage"].lower(): (i["Product"], i.get("Quality", "")) for i in _lire(os.path.join(outils, "telechargements", "items.json"), {}).get("Items", []) if i.get("Slot") == "Decal" and i.get("AssetPackage")}
    L = [k for k in sorted(P) if not k.endswith("_t_sf.upk") and decals_sans_cle.cle_ok(os.path.join(jeu, P[k][0]))]      # sans clé connue : illisible, pas montré (il arrivera avec sa clé)
    pris = {x[0] for x in T["decals"]} | set(avant.values()); num = {}
    for k in L:
        num[k] = connus[k][0] if k in connus else avant.get(k)
        if num[k] is None: num[k] = max(pris | {PREMIER - 1}) + 1; pris.add(num[k])
    mini = os.path.join(commun(outils), "mini"); os.makedirs(mini, exist_ok=True); t = {k: P[k[:-7] + "_t_sf.upk"][0] for k in L if k[:-7] + "_t_sf.upk" in P}
    for x in t.values(): shutil.rmtree(os.path.join(exp, x[:-4]), ignore_errors=True)
    if t:
        lance([os.environ.get("RL_PYTHON", sys.executable), "-I", os.path.join(ICI, "unpack_rl.py")] + list(t.values()), env=dict(os.environ, RL_OUT=dec, RL_TOOLS=outils, RL_COOKED=jeu))
        U = [os.path.join(outils, "umodel", "umodel_64.exe"), "-game=rocketleague", "-path=" + dec, "-out=" + exp, "-export", "-nomesh", "-nostat", "-noanim", "-nolightmap"]; prets = [x for x in t.values() if os.path.isfile(os.path.join(dec, x))]
        if prets and lance(U + [prets[0]] + ["-pkg=" + x for x in prets[1:]], cwd=dec).returncode:             # UModel a planté sur le lot : un par un
            for x in prets: shutil.rmtree(os.path.join(exp, x[:-4]), ignore_errors=True); lance(U + [x], cwd=dec)
        try: os.remove(os.path.join(dec, "notify.log"))
        except OSError: pass
    R = []
    for k in L:
        d = os.path.join(exp, t.get(k, "?")[:-4], "Texture2D"); f = next((os.path.join(d, x) for x in (os.listdir(d) if os.path.isdir(d) else []) if x.lower().endswith("thumbnail.tga")), None); v = os.path.join(mini, "decal_%04d.png" % num[k])
        try: decals_voiture.icone_vers_mini(f, v); ok = True
        except Exception: ok = False; os.path.isfile(v) or decals_voiture.Image.new("RGB", (160, 160), (26, 29, 36)).save(v)
        q = noms.get(k); an = connus[k][2] if k in connus else None; nom = an or (q[0] if q else re.sub(r"(?i)^skin_(?:auto|unis\d\d)|(?:_\d\d)?_sf\.upk$", "", P[k][0]).replace("_", " ").title())
        R.append({"n": num[k], "nom": nom, "qualite": decals_voiture.QUALITE.get(q[1], q[1]) if q else "Décal d'équipe", "paquet": P[k][0][:-4], "type": "équipe", "icone": ok})
    for x in t.values():
        shutil.rmtree(os.path.join(exp, x[:-4]), ignore_errors=True)
        try: os.remove(os.path.join(dec, x))
        except OSError: pass
    ancien = _lire(os.path.join(commun(outils), "decals.json"), {}).get("essai"); fini = ancien == sig or all(x["icone"] or x["paquet"].lower()[:-3] + "_t_sf.upk" not in P for x in R)      # vignettes ratées : retentées une fois
    annee = lambda x: -int((re.findall(r"20\d\d", x["nom"]) or ["9999"])[-1]); R.sort(key=lambda x: (annee(x), x["nom"].lower())); _ecrire(os.path.join(commun(outils), "decals.json"), {"version": 1, "signature": sig if fini else "", "essai": sig, "decals": R}); return len(R)

# ------------------------------------------------------------------ une voiture sortie après la table : lue dans son paquet
def _fiche(p, i, noms=None):
    """réglages d'un objet du jeu, structures et tableaux de structures compris -> {nom: valeur}"""
    b = p.b; e = p.exports[i]; fin = e["offset"] + e["taille"]
    def flux(q, fin):
        r = {}
        while q + 8 <= fin:
            k = struct.unpack_from("<i", b, q)[0]
            if not 0 <= k < len(p.names): return None
            nom = p.fname(q)
            if nom == "None": return r, q + 8
            t = p.fname(q + 8); s = struct.unpack_from("<i", b, q + 16)[0]; q += 24; x = None
            if not t.endswith("Property") or s < 0 or s > fin - q: return None
            if t in ("StructProperty", "ByteProperty"): x = p.fname(q); q += 8
            if t == "BoolProperty": r[nom] = bool(b[q]); q += 1; continue
            r[nom] = valeur(t, x, q, s); q += s
        return None
    def valeur(t, x, q, s):
        if t == "FloatProperty": return struct.unpack_from("<f", b, q)[0]
        if t == "IntProperty": return struct.unpack_from("<i", b, q)[0]
        if t == "NameProperty": return p.fname(q)
        if t == "ByteProperty": return p.fname(q) if s == 8 else b[q]
        if t == "ObjectProperty": return struct.unpack_from("<i", b, q)[0]
        if t == "StructProperty":
            if x == "LinearColor": return struct.unpack_from("<4f", b, q)
            r = flux(q, q + s); return r[0] if r else None
        if t == "ArrayProperty":
            n = struct.unpack_from("<i", b, q)[0]; L = []; z = q + 4
            for _ in range(max(0, min(n, 500))):
                r = flux(z, q + s)
                if not r: return L
                L.append(r[0]); z = r[1]
            return L
    for d in range(e["offset"], e["offset"] + 40, 4):
        try: r = flux(d, fin)
        except (struct.error, IndexError): r = None
        if r and r[0]: return r[0]
    return {}
def lire_voiture(fichier):
    """[largeur, hauteur, décalage x, décalage y, rotation, miroir, accepte] d'après le paquet déchiffré « body_<code>_SF.upk », None si illisible"""
    from inspecter_upk import Pkg
    p = Pkg(fichier); C = [(i, _fiche(p, i)) for i, e in enumerate(p.exports) if e["classe"] == "ProductAsset_Body_TA"]; nom = re.sub(r"(?i)_sf\.upk$", "", os.path.basename(fichier)).lower()
    if not C: return None
    s = next((f for i, f in C if p.exports[i]["nom"].lower() == nom), C[0][1]).get("SkinParameters") or {}; v = {x.get("Name"): x.get("Value") for k in ("VectorParameters", "ScalarParameters") for x in s.get(k) or []}
    ok = 1
    for e in p.exports:                                             # la règle du jeu : emplacement « Skin » de la fiche d'équipement
        if e["classe"] != "ProductEquipProfile_TA": continue
        o = _fiche(p, e["i"]).get("Skin")
        if not o: continue
        k = p.classe(p.exports[o - 1]["classe_idx"]) if o > 0 else p.imports[-o - 1]["classe"]; k = k.replace("ProductEquipProfileSlot_", "")
        if k == "Disabled_TA" or k == "ForcedProduct_TA" or k == "Custom_TA" and o > 0 and "Disabled" in str(_fiche(p, o - 1).get("SlotCustomization", "")): ok = 0
    T = v.get("TrimSheet1_Transform") or (2.0, 1.25, 0.0, 0.69)
    return [round(float(x), 5) for x in T] + [round(float(v.get("TrimSheet1_Rotation") or 0), 3), int(float(v.get("TrimSheet1Mirrored_Opacity") or 0) >= 1), ok]
def connaitre(outils, jeu, code, lance, dec):
    """voiture absente de la table : lue une fois dans le jeu et retenue -> ses réglages ou None"""
    v = voiture(outils, code)
    if v: return v
    nom = next((e.name for e in os.scandir(jeu) if e.name.lower() == "body_%s_sf.upk" % code.lower()), None)
    if not nom: return None
    import shutil; d = "%s_voiture_%d" % (dec, os.getpid())                                # dossier à lui : la liste et le décal d'une tenue se font en même temps (2026-12-29)
    try:
        lance([os.environ.get("RL_PYTHON", sys.executable), "-I", os.path.join(ICI, "unpack_rl.py"), nom], env=dict(os.environ, RL_OUT=d, RL_TOOLS=outils, RL_COOKED=jeu)); v = lire_voiture(os.path.join(d, nom))
    except Exception as e: print("réglages de %s illisibles : %s" % (code, e), flush=True); v = None
    finally: shutil.rmtree(d, ignore_errors=True)
    if v: q = os.path.join(commun(outils), "voitures.json"); _ecrire(q, {**_lire(q, {}), code.lower(): v})
    return v

# ------------------------------------------------------------------ le décal choisi
def _mediane(h):
    """médiane d'un histogramme de 256 valeurs"""
    n = sum(h); L = []
    for r in ((n - 1) // 2, n // 2):
        s = 0
        for v, x in enumerate(h):
            s += x
            if s > r: L.append(v); break
    return sum(L) / 2
def fabriquer(outils, code, n, ddec, ed, place):
    """`ed` = export UModel du paquet du décal ; `place` = réglages de la voiture -> (« équipe », None) ou (None, raison)"""
    from PIL import Image; import decals_voiture                       # sans numpy : le Python livré avec l'appli ne l'a pas
    M = os.path.join(ed, "MaterialInstanceConstant"); T = os.path.join(ed, "Texture2D"); cle = re.sub(r"(?i)^skin_|_sf$", "", os.path.basename(ed)).lower()
    L = [(f, decals_voiture.lire_mic(os.path.join(M, f))) for f in (sorted(os.listdir(M)) if os.path.isdir(M) else []) if f.endswith(".props.txt")]
    L = sorted((x for x in L if "1_Diffuse_Skin" in x[1]["tex"]), key=lambda x: (cle not in x[0].lower(), "TrimSheet" not in x[1]["tex"]))
    if not L: return None, "pas de parametre de skin"
    t = L[0][1]["tex"]; ouvre = lambda nom, mode: Image.open(os.path.join(T, t[nom] + ".tga")).convert(mode); lin = lambda x: x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4; srgb = lambda x: x * 12.92 if x <= .0031308 else 1.055 * x ** (1 / 2.4) - .055
    fond = ouvre("1_Diffuse_Skin", "RGB"); masque = t.get("2_Diffuse_Skin_Mask", ""); base = os.path.join(ddec, "decal_%04d" % int(n)); os.makedirs(ddec, exist_ok=True); d = {"n": int(n), "place": place[:4], "rotation": place[4], "miroir": place[5], "zone": 0}
    if masque and "blackalpha" not in masque.lower():
        g = ouvre("2_Diffuse_Skin_Mask", "RGB").getchannel("G")
        if g.size != fond.size: g = g.resize(fond.size, Image.BILINEAR)
        if g.getextrema()[1] > 10:
            z = g.point(lambda x: 255 if x > 229 else 0); c = [lin(_mediane(k.histogram(z)) / 255.0) for k in fond.split()] if z.getbbox() else [1.0] * 3; depart = next((x[3] for x in table()["decals"] if x[0] == int(n)), None)
            d.update(zone=1, depart=depart, couleur=[round(x, 5) for x in depart or c]); fond = fond.convert("RGBA"); fond.putalpha(g.point(lambda x: 255 - x))
    e = base + "_ecusson.png"
    if "TrimSheet" in t and os.path.isfile(os.path.join(T, t["TrimSheet"] + ".tga")):
        l = ouvre("TrimSheet", "RGBA"); a = l.getchannel("A"); B = [lin(x / 255) for x in range(256)]; ab = a.tobytes(); R = []
        C = {q: bytes(round(min(1.0, srgb(x * q / 255)) * 255) for x in B) for q in set(ab)}                      # couleur x transparence, calculées une fois par valeur
        for k in l.split()[:3]: R.append(Image.frombytes("L", l.size, bytes([C[q][x] for x, q in zip(k.tobytes(), ab)])))
        Image.merge("RGBA", (*R, a.point([round((x / 255) ** 2 * 255) for x in range(256)]))).save(e, compress_level=6)
    elif os.path.isfile(e): os.remove(e)
    _ecrire(base + ".json", d); fond.save(base + ".tmp.png", compress_level=6); os.replace(base + ".tmp.png", base + ".png")      # le dessin en dernier : s'il est là, ses voisins aussi
    return "équipe", None
