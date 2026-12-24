"""Tri des décals de chaque voiture (2026-12-06), d'après l'en-tête de leur paquet seulement (rien n'est exporté ni écrit à part decals.json) :
  - « jamais_sorti »      : sans nom dans items.json et aucune clé connue ne l'ouvre (Valhalla : skin_heaven_flames…) -> masqué ;
  - « non_reproductible » : effet calculé par le jeu (skins animés UberSkin, NFL, Onaka…) : la table des noms du paquet ne contient aucun
                            réglage que decals_voiture sait dessiner (Skin, 1_Diffuse_Skin, 1_Esport_Diffuse, DiffuseAlphaMap, métal) -> masqué ;
  - « nom_deduit »        : décal sans nom dans items.json (affiché avec son nom de code, « skin_grain_esportsfalcons ») -> nom lisible :
                            celui du même décal sur les autres voitures s'il est sans ambiguïté (flames -> Flames, bouncecube -> Tumbling Blocks),
                            sinon le nom de code mis en forme (Esports Falcons, Sphere Gulp 01).
La numérotation (n) ne change pas : choix déjà faits et tenues restent valables. L'appli ne montre pas les décals masqués (/api/decals).
    python -I decals_sans_cle.py <dossier_voitures> [code ...]"""
import sys, os, re, json, struct, base64, collections
BASE = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RL = os.environ.get("RL_COOKED", r"C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole")
sys.path.insert(0, BASE + r"\pylibs"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

_KEYS = []
def cles():
    """clés déjà téléchargées par unpack_rl (aucun téléchargement ici) ; [] si absentes -> on ne marque rien"""
    if not _KEYS:
        f = os.path.join(BASE, "telechargements", "keys.txt")
        if os.path.isfile(f): _KEYS.extend(base64.b64decode(l.strip()) for l in open(f) if l.strip())
    return _KEYS

def _aes(k, d):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    c = Cipher(algorithms.AES(k), modes.ECB()).decryptor(); return c.update(d) + c.finalize()

def _entete(chemin):
    """en-tête d'un paquet (même lecture que unpack_rl.unpack) ; seuls les octets de l'en-tête sont lus -> dict ou None"""
    with open(chemin, "rb") as f:
        b = f.read(65536)
        if len(b) < 64 or struct.unpack_from("<I", b, 0)[0] != 0x9E2A83C1: return None
        hs = struct.unpack_from("<i", b, 8)[0]
        if hs > len(b): b += f.read(hs - len(b))
    i32 = lambda o: struct.unpack_from("<i", b, o)[0]
    fl = i32(12); flags_off = 16 + fl
    nb_noms, nameoff, depends = i32(flags_off + 4), i32(flags_off + 8), i32(flags_off + 8 + 4 * 6)
    p = flags_off + 4 + 11 * 4 + 16
    gc = i32(p); p += 4 + gc * 12
    p += 8 + 4
    cc = i32(p); p += 4 + cc * 16
    p += 4
    sc = i32(p); p += 4
    for _ in range(sc):
        l = i32(p); p += 4 + (l if l > 0 else -2 * l)
    tc = i32(p); p += 4
    for _ in range(tc):
        p += 20; k = i32(p); p += 4 + 4 * k
    garbage, chunks_off = i32(p), i32(p + 4)
    size = (hs - garbage - nameoff + 15) & ~15
    enc = b[nameoff:nameoff + size]; enc = enc[:len(enc) & ~15]
    return {"enc": enc, "nb_noms": nb_noms, "depends": depends, "bo": chunks_off % 16, "bs": chunks_off - chunks_off % 16}

def _cle(h):
    """clé qui ouvre l'en-tête -> bytes, False si aucune, None si on ne peut pas savoir"""
    if not cles() or len(h["enc"]) < h["bs"] + 32: return None
    for k in cles():
        v = _aes(k, h["enc"][h["bs"]:h["bs"] + 32])[h["bo"]:]
        ln, first = struct.unpack("<ii", v[:8])
        if ln >= 1 and first == h["depends"]: return k
    return False

def cle_ok(chemin):
    """True si une clé ouvre le paquet, False si aucune, None si illisible (on ne marque rien dans ce cas)"""
    try:
        h = _entete(chemin)
        if h is None: return None
        k = _cle(h)
        return None if k is None else bool(k)
    except Exception:
        return None

def _paquet_clair(chemin):
    """paquet déchiffré + décompressé EN MÉMOIRE (même logique que unpack_rl.unpack, rien n'est écrit) -> (octets, liste des noms) ou None"""
    import zlib
    h = _entete(chemin); k = _cle(h) if h else None
    if not k: return None
    d = _aes(k, h["enc"]); p = 0; liste = []
    for _ in range(h["nb_noms"]):                                           # table des noms : au début de la zone chiffrée
        l = struct.unpack_from("<i", d, p)[0]
        if l > 0: liste.append(d[p + 4:p + 4 + l - 1].decode("latin-1")); p += 4 + l
        elif l < 0: liste.append(d[p + 4:p + 4 + (-l - 1) * 2].decode("utf-16-le", "replace")); p += 4 - 2 * l
        else: liste.append(""); p += 4
        p += 8                                                              # drapeaux du nom
    b = open(chemin, "rb").read(); co = h["bs"] + h["bo"]
    cnt = struct.unpack_from("<i", d, co)[0]; morceaux = None
    for pas in (24, 36):                                                    # taille d'une entrée de la table des morceaux
        o, fin, ok, m = co + 4, None, True, []
        for _ in range(cnt):
            if o + 24 > len(d): ok = False; break
            uo, us, cpos, cs = struct.unpack_from("<qiqi", d, o)
            if fin is not None and uo != fin: ok = False; break
            fin = uo + us; m.append((uo, us, cpos)); o += pas
        if ok: morceaux = m; break
    if not morceaux: return None
    out = bytearray(morceaux[-1][0] + morceaux[-1][1])
    for uo, us, q in morceaux:
        _tag, _blk, _ct, utot = struct.unpack_from("<iiii", b, q); q += 16; blocs = []; s_ = 0
        while s_ < utot:
            cz, uz = struct.unpack_from("<ii", b, q); q += 8; blocs.append((cz, uz)); s_ += uz
        w = uo
        for cz, uz in blocs:
            x = zlib.decompress(b[q:q + cz]); q += cz; out[w:w + len(x)] = x; w += len(x)
    return bytes(out), liste

def noms(chemin):
    """table des noms du paquet -> set, ou None si illisible"""
    try:
        r = _paquet_clair(chemin)
        return set(r[1]) if r else None
    except Exception:
        return None

UTILES = {"skin", "1_diffuse_skin", "1_esport_diffuse", "diffusealphamap"}      # réglages de texture que decals_voiture sait dessiner

def parametres_utiles(chemin):
    """réglages de texture que decals_voiture sait dessiner, trouvés dans les matériaux du paquet : motif exact d'une propriété
    « ParameterName (NameProperty, 8 octets) = <nom> » -> set (vide = effet calculé par le jeu), ou None si illisible.
    (« Skin » seul dans la table des noms ne suffit pas : la fiche produit du jeu, ProductAsset_Skin_TA, l'a aussi.)"""
    try:
        r = _paquet_clair(chemin)
        if not r: return None
        data, liste = r; idx = {n: i for i, n in enumerate(liste)}
        if "ParameterName" not in idx or "NameProperty" not in idx: return set()
        if any(n.lower().startswith("mat_hypercolor") for n in liste): return set()      # 2026-12-06 : teinte qui tourne (DeLorean « Time Stream »)
        tete =struct.pack("<iiiiii", idx["ParameterName"], 0, idx["NameProperty"], 0, 8, 0)
        trouves = {n for n in liste if n.lower() in UTILES and (tete + struct.pack("<ii", idx[n], 0)) in data}
        from decals_voiture import METAL
        trouves |= {n for n in liste if METAL.match(n)}
        return trouves
    except Exception:
        return None

def sans_nom(e):
    """pas de nom dans items.json : lote_decals met alors le nom du paquet (sans _SF) et aucune qualité (ou déjà renommé ici)"""
    if e.get("nom_deduit") or "?INT?" in e.get("nom", ""): return True                # ?INT?Products.X.Label? = texte absent du jeu
    return not e.get("qualite") and e.get("nom", "").lower() == re.sub(r"(?i)_sf$", "", e.get("paquet", "")).lower()

# ------------------------------------------------------------------ noms lisibles
MOTS = {"rocketpass": "Rocket Pass", "spheregulp": "Sphere Gulp", "halloweenscream": "Halloween Scream", "tornhalftone": "Torn Halftone",
        "pastelgraffiti": "Pastel Graffiti", "firechicken": "Fire Chicken", "nekopile": "Neko Pile", "sunnywave": "Sunny Wave",
        "heatwave": "Heatwave", "karminecorp": "Karmine Corp", "shopifyrebellion": "Shopify Rebellion", "twistedminds": "Twisted Minds",
        "spacestation": "Spacestation", "mancity": "Man City", "gentlemates": "Gentle Mates", "geng": "Gen.G", "wilcard": "Wildcard",
        "psplus": "PS Plus", "bouncecube": "Bounce Cube", "mibr": "MIBR"}
_ITEMS = []
def _decals_items():
    if not _ITEMS:
        try:
            it = json.load(open(os.path.join(BASE, "telechargements", "items.json"), encoding="utf-8"))["Items"]
            _ITEMS.extend((i["AssetPackage"].lower()[:-len("_sf.upk")], i["Product"]) for i in it if i.get("Slot") == "Decal" and i["AssetPackage"].lower().endswith("_sf.upk"))
        except Exception: pass
    return _ITEMS

def suffixe(code, paquet):
    s = re.sub(r"(?i)^skin_", "", re.sub(r"(?i)_sf$", "", paquet).lower())
    base = re.sub(r"(?i)_?(t|tier)\d+$", "", code).lower()
    return s[len(base) + 1:] if s.startswith(base + "_") else s

def _mot(t):
    if t in MOTS: return MOTS[t]
    if len(t) <= 3: return t.upper()                                       # sigles : TSM, NRG, M80, AW
    m = re.match(r"^([a-z]+?)(\d+)$", t)                                    # livery01 -> Livery 01, spheregulp12 -> Sphere Gulp 12
    if m: return _mot(m.group(1)) + " " + m.group(2)
    m = re.match(r"^(s\d+)([a-z]+)$", t)                                    # s23rocketpass -> S23 Rocket Pass
    if m: return m.group(1).upper() + " " + _mot(m.group(2))
    m = re.match(r"^(\d+)([a-z]+)$", t)                                     # 20tsm -> 20 TSM
    if m: return m.group(1) + " " + _mot(m.group(2))
    return t.upper() if len(t) <= 3 else t.capitalize()

def nom_lisible(code, paquet, prefixes=()):
    s = suffixe(code, paquet)
    p = s.split("_", 1)                                                     # ncrfd_sff : « ncrfd » = préfixe des autres décals de la voiture
    if len(p) == 2 and p[0] in prefixes: s = p[1]
    if not s: return None
    autres = collections.Counter(p.split(": ", 1)[-1] for a, p in _decals_items() if a.endswith("_" + s) and ": " in p)
    if autres:
        nom, nb = autres.most_common(1)[0]
        if nb >= 2 and nb >= 0.6 * sum(autres.values()): return nom
    if len(s) == 1: return "Variante " + s.upper()
    t = s.replace("-", "_").split("_")
    if t[0].startswith("esports") and t[0] != "esports": t = ["esports", t[0][7:]] + t[1:]
    n = " ".join(_mot(x) for x in t if x and x not in ("tierall", "sf"))
    return "Variante " + n if re.fullmatch(r"[A-Z]{1,3}", n) else n       # AW, SFF, H : sigle inconnu

def marquer(index, dispo=None, code=""):
    """index = liste « decals » d'un decals.json -> {"jamais_sorti": n, "non_reproductible": n, "renommes": n}"""
    if dispo is None: dispo = {f.lower(): f for f in os.listdir(RL)}
    nb = collections.Counter()
    pre = collections.Counter(re.sub(r"(?i)^skin_", "", x.get("paquet", "")).lower().split("_")[0] for x in index)
    pre = {k for k, v in pre.items() if v >= 2}
    for e in index:
        pq = dispo.get((e.get("paquet", "") + ".upk").lower())
        if not pq or e.get("jamais_sorti"): continue
        chemin = os.path.join(RL, pq); sn = sans_nom(e)
        if sn and cle_ok(chemin) is False:
            e["jamais_sorti"] = True; nb["jamais_sorti"] += 1; continue
        if not e.get("non_reproductible"):
            u = parametres_utiles(chemin)
            if u is not None and not u: e["non_reproductible"] = True; nb["non_reproductible"] += 1
        if sn and code:
            l = nom_lisible(code, e["paquet"], pre)
            if l and l != e["nom"]: e["nom"] = l; e["nom_deduit"] = True; nb["renommes"] += 1
    return nb

if __name__ == "__main__":
    sortie = sys.argv[1]; codes = {c.lower() for c in sys.argv[2:]}
    dispo = {f.lower(): f for f in os.listdir(RL)}
    total = collections.Counter()
    for v in sorted(os.listdir(sortie)):
        j = os.path.join(sortie, v, "decals", "decals.json")
        if not os.path.isfile(j): continue
        try: dj = json.load(open(j, encoding="utf-8"))
        except Exception: continue
        if codes and str(dj.get("code", "")).lower() not in codes: continue
        nb = marquer(dj.get("decals", []), dispo, dj.get("code", ""))
        if sum(nb.values()):
            tmp = j + ".tmp"
            json.dump(dj, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(tmp, j)
            print("%s : %s" % (v, dict(nb)), flush=True)
            total.update(nb)
    print("TOTAL", dict(total))
