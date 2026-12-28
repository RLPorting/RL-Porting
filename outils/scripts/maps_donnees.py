"""Données d'une map lues dans les fichiers du jeu : normales, couleurs peintes, lumière cuite, images de reflet fixes.
Appelé par maps_montage.py (dans Blender, qui a numpy). Rien n'est livré avec l'appli : tout sort du jeu installé sur le PC.
  calculer(W, paquets, src) : W contient scene.json, exp\\<paquet>\\... ; paquets = {nom: chemin du .upk en clair} ; src = sources.json de la map
Écrit dans W : normales.npz, couleurs.npz, couleurs_objets.npz, lumiere.npz, lumiere_couleur.png, lumiere_directions.png, env_cube*.npy"""
import os, json, math, struct, zlib, numpy as np
PAS = 100000                                                                    # numéro d'objet = rang du morceau x PAS + numéro dans le paquet
COMMUNS = ("Startup", "TAGame", "Engine")
lin = lambda a: np.where(a / 255. <= .04045, a / 255. / 12.92, ((a / 255. + .055) / 1.055) ** 2.4).astype(np.float32)
i32 = lambda b, o: struct.unpack_from("<i", b, o)[0]


def png(f, a):
    """image 8 bits RVB sans perte, sans bibliothèque"""
    h, w = a.shape[:2]; l = np.zeros((h, 1 + 3 * w), np.uint8); r = a.reshape(h, 3 * w); l[:, 0] = 1; l[:, 1:4] = r[:, :3]; l[:, 4:] = r[:, 3:] - r[:, :-3]      # filtre « différence avec le voisin de gauche »
    m = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    with open(f, "wb") as g: g.write(b"\x89PNG\r\n\x1a\n" + m(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + m(b"IDAT", zlib.compress(l.tobytes(), 6)) + m(b"IEND", b""))


def tga(f):
    """image TGA d'UModel -> tableau RVB (hauteur, largeur, 3)"""
    d = open(f, "rb").read(); n, _, t = d[0], d[1], d[2]; w, h, bpp, des = struct.unpack_from("<HHBB", d, 12); k = bpp // 8; o = 18 + n
    if t in (2, 3): a = np.frombuffer(d, np.uint8, w * h * k, o).reshape(h, w, k)
    else:                                                                       # compressé par plages
        s = bytearray(); fin = w * h * k
        while len(s) < fin:
            c = d[o]; o += 1; q = (c & 127) + 1
            if c & 128: s += d[o:o + k] * q; o += k
            else: s += d[o:o + k * q]; o += k * q
        a = np.frombuffer(bytes(s[:fin]), np.uint8).reshape(h, w, k)
    if not des & 32: a = a[::-1]
    return np.repeat(a[..., :1], 3, 2) if k == 1 else a[..., 2::-1].copy()


def bc1(d, t):
    """image compressée du jeu (blocs 4 x 4, BC1) -> (t, t, 3), mêmes arrondis que la bibliothèque d'images"""
    q = np.frombuffer(d, np.uint8, t * t // 2).reshape(-1, 8); c = q[:, :4].copy().view("<u2").astype(np.int32); ix = q[:, 4:].copy().view("<u4")[:, 0]
    e = lambda v: np.stack([(v >> 11 & 31) << 3 | (v >> 11 & 31) >> 2, (v >> 5 & 63) << 2 | (v >> 5 & 63) >> 4, (v & 31) << 3 | (v & 31) >> 2], -1)
    a, b = e(c[:, 0]), e(c[:, 1]); g = (c[:, 0] > c[:, 1])[:, None]; P = np.stack([a, b, np.where(g, (2 * a + b) // 3, (a + b) // 2), np.where(g, (a + 2 * b) // 3, 0)], 1)
    k = (ix[:, None] >> (2 * np.arange(16, dtype=np.uint32)) & 3).astype(np.int64); o = P[np.arange(len(P))[:, None], k].reshape(t // 4, t // 4, 4, 4, 3); return o.transpose(0, 2, 1, 3, 4).reshape(t, t, 3).astype(np.uint8)


# ------------------------------------------------------------------ modèles : normales d'origine et couleurs peintes
def normales(p, nom, n, uv):
    b = p.b
    for e in p.exports:
        if e["nom"] != nom or e["classe"] != "StaticMesh": continue
        a, f = e["offset"], e["offset"] + e["taille"]; m = struct.pack("<i", n); k = b.find(m, a, f)
        while k >= 0:
            if k - 8 >= a and k + 12 <= f:
                nt, st, _, fu, st2, n2 = struct.unpack_from("<6i", b, k - 8)
                if 1 <= nt <= 4 and fu in (0, 1) and st == st2 == 8 + nt * (8 if fu else 4) and n2 == n and k + 16 + st * n <= f:
                    d = np.frombuffer(b, np.uint8, st * n, k + 16).reshape(n, st); u = d[:, 8:8 + (8 if fu else 4)].copy().view(np.float32 if fu else np.float16).reshape(n, 2).astype(np.float32)
                    if abs(u - uv).max() < .02 * max(1, abs(uv).max()): return d[:, 4:7].astype(np.float32) / 127.5 - 1
            k = b.find(m, k + 1, f)
    return None


# ------------------------------------------------------------------ lumière cuite d'un objet (LODData)
def _lod(p, e, q):
    b, fin = p.b, e["offset"] + e["taille"]
    for d in range(0, 12, 4):                                                    # petit en-tête variable avant le tableau
        o = q + d; n = i32(b, o)
        if not 1 <= n <= 6: continue
        o += 4; a = i32(b, o)
        if not 0 <= a <= 64: continue
        o += 4 + 4 * a; c = i32(b, o)
        if not 0 <= c <= 64: continue
        o += 4 + 4 * c; t = i32(b, o); o += 4
        if t not in (0, 1, 2): continue
        r = {"type": t, "fin": fin}
        if t == 0: r["o"] = o; return r
        g = i32(b, o)
        if not 0 <= g <= 600: continue
        o += 4 + 16 * g
        if t == 2:
            T, S = [], []
            for k in range(3): T.append(i32(b, o)); S.append(struct.unpack_from("<3f", b, o + 4)); o += 16
            if not (0 < T[0] <= len(p.exports) and p.exports[T[0] - 1]["classe"] == "LightMapTexture2D"): continue      # fausse piste : ce ne sont pas des textures de lumière
            r.update(tex=T, ech=S, cs=struct.unpack_from("<2f", b, o), cb=struct.unpack_from("<2f", b, o + 8), o=o + 16); return r
        if not 0 < i32(b, o + 8) <= (fin - o) // 8: continue                     # nombre de sommets impossible : fausse piste
        r["o"] = o + 4; return r
    return None


def lod(p, e, PK):
    """premier niveau de détail ; certains composants commencent 8 octets plus loin : on repart alors de la fin de leurs vrais réglages"""
    r = _lod(p, e, p.lis(e)[1])
    if r: return r
    if not hasattr(p, "pk"): p.pk = PK(p.fichier)
    fin = e["offset"] + e["taille"]
    for d in range(e["offset"], min(fin - 24, e["offset"] + 64)):
        try: f = p.pk.flux(d, fin)
        except struct.error: f = None
        if f and any(x["nom"] in ("StaticMesh", "ReplacementPrimitive", "VisibilityId") for x in f):
            r = _lod(p, e, max(x["q"] + x["size"] for x in f) + 8)
            if r: return r


def cuite(p, S, dossier, PK, marge=0):
    """un paquet de niveau -> (couleur, directions, {clé: tableau}) ; S = ses objets, numérotés dans le paquet"""
    b = p.b; T = {f[:-4]: tga(dossier + "/" + f) for f in sorted(os.listdir(dossier)) if f.lower().endswith(".tga")} if os.path.isdir(dossier) else {}; DY = {}; ordre = {e["i"] + 1: e["nom"] for e in p.exports if e["classe"] == "LightMapTexture2D"}
    C = sorted(n for n in T if n.startswith("NormalizedAverageColor"))
    if not C: T["NormalizedAverageColor_vide"] = T["DirectionalMaxComponent_vide"] = np.zeros((16, 16, 3), np.uint8); C = ["NormalizedAverageColor_vide"]      # morceau de niveau sans texture de lumière
    LC = max(T[n].shape[1] for n in C); col, y_ = 0, 0                            # colonnes de la plus grande largeur, 12 000 lignes au plus (certaines cartes refusent les images plus hautes que 16 384)
    for n in C:
        if y_ and y_ + T[n].shape[0] > 12000: col += 1; y_ = 0
        DY[n] = (y_, col * LC); y_ += T[n].shape[0]
    H = max(DY[n][0] + T[n].shape[0] for n in C) + marge; LA = (col + 1) * LC; couleur, direc = np.zeros((H, LA, 3), np.uint8), np.zeros((H, LA, 3), np.uint8)
    for n in C: (y_, x_), (h_, w_) = DY[n], T[n].shape[:2]; couleur[y_:y_ + h_, x_:x_ + w_] = T[n]; direc[y_:y_ + h_, x_:x_ + w_] = T[n.replace("NormalizedAverageColor", "DirectionalMaxComponent")]
    pris = np.zeros((H, LA), bool); o = {}; COMP = {}
    for s in S:
        if s.get("src") == "banc": continue
        if s.get("src") == "feuillage":                                          # une touffe : l'image de lumière de son groupe, à la place écrite dans l'instance
            cle = lambda v: tuple(round(float(x), 4) for x in v)
            if not COMP: COMP.update({cle(r["ech"][1]): r for r in (lod(p, e, PK) for e in p.exports if e["classe"] == "InstancedStaticMeshComponent") if r and r["type"] == 2}); COMP[None] = None      # les échelles de l'image de lumière désignent le groupe
            r = COMP.get(cle(s["lm"]["scale"])) if s.get("lm") else None; r = dict(r, cb=tuple(s["lm"]["cb"])) if r else None
        else: r = lod(p, p.exports[s["i"]], PK) if s["i"] < len(p.exports) else None      # pièce d'un acteur animé (trou noir de Starbase ARC Darc) : posée sans composant dans le niveau, donc sans lumière cuite
        if not r or r["type"] == 0: continue
        if r["type"] == 1:
            n = i32(b, r["o"] + 4); q = r["o"] + 12; d = np.frombuffer(b[q:q + 8 * n], np.uint8).reshape(n, 2, 4); f = q + 8 * n; ech = [struct.unpack_from("<3f", b, f + 12 * k) for k in range(3)]
            if not all(0 < x < 100 for x in ech[1]):
                ok = next((k for k in range(0, 40) if all(abs(x - 1) < 1e-4 for x in struct.unpack_from("<3f", b, f + k)) and all(0 < x < 100 for x in struct.unpack_from("<3f", b, f + k + 12))), None); ech = [struct.unpack_from("<3f", b, f + ok + 12 * k) for k in range(3)] if ok is not None else None
            if ech is None: continue
            o["n%d" % s["i"]], o["d%d" % s["i"]] = lin(d[:, 0, [2, 1, 0]]) * np.array(ech[0], np.float32), lin(d[:, 1, [2, 1, 0]]) * np.array(ech[1], np.float32)
        else:
            a = ordre[r["tex"][0]]; h, w = T[a].shape[:2]; dy, dx = DY[a]; o["r%d" % s["i"]] = np.array([r["cs"][0] * w / LA, r["cs"][1] * h / H, (r["cb"][0] * w + dx) / LA, (r["cb"][1] * h + dy) / H], np.float32); o["e%d" % s["i"]] = np.array([r["ech"][0], r["ech"][1]], np.float32)
            y0, y1, x0, x1 = (int(v) for v in (r["cb"][1] * h + dy, (r["cb"][1] + r["cs"][1]) * h + dy, r["cb"][0] * w + dx, (r["cb"][0] + r["cs"][0]) * w + dx)); pris[max(0, y0 - 1):y1 + 2, max(0, x0 - 1):x1 + 2] = True
    libre = np.argwhere(~np.array([[pris[y:y + 8, x:x + 8].any() for x in range(0, LA, 8)] for y in range(0, H, 8)]))
    if not len(libre): return cuite(p, S, dossier, PK, 16)                        # image de lumière sans un coin libre : seize lignes de plus
    y, x = libre[-1] * 8; couleur[y:y + 8, x:x + 8] = direc[y:y + 8, x:x + 8] = 255; o["blanc"] = np.array([(x + 4) / LA, (y + 4) / H], np.float32); return couleur, direc, o


def reunir(L):
    """images de lumière des morceaux -> une seule ; L = [(rang, couleur, directions, clés)]"""
    X = sorted(L, key=lambda a: -a[1].shape[0]); HM = max(max(a[1].shape[0] for a in X), 2048); COL = []; OU = {}; LUM = {}
    for k, A, _, _ in X:
        h, w = A.shape[:2]; c = next((c for c in COL if c["w"] >= w and c["y"] + h <= HM), None)
        if not c: c = dict(x=sum(c["w"] for c in COL), w=w, y=0); COL.append(c)
        OU[k] = (c["x"], c["y"]); c["y"] += h
    LA, H = sum(c["w"] for c in COL), max(c["y"] for c in COL); G = [np.zeros((H, LA, 3), np.uint8) for _ in "cd"]
    for k, A, B, o in L:
        (x0, y0), (h, w) = OU[k], A.shape[:2]; G[0][y0:y0 + h, x0:x0 + w], G[1][y0:y0 + h, x0:x0 + w] = A, B
        for c, v in o.items():
            if c == "blanc":
                if k == 0 or "blanc" not in LUM: LUM["blanc"] = np.array([(v[0] * w + x0) / LA, (v[1] * h + y0) / H], np.float32)
            elif c[0] == "r": LUM["r%d" % (int(c[1:]) + PAS * k)] = np.array([v[0] * w / LA, v[1] * h / H, (v[2] * w + x0) / LA, (v[3] * h + y0) / H], np.float32)
            else: LUM["%s%d" % (c[0], int(c[1:]) + PAS * k)] = v
    return G[0], G[1], LUM


# ------------------------------------------------------------------ images de reflet fixes (six faces) -> panorama
def panorama(p, c):
    b = p.b; L = []
    for _, i in sorted((e["nom"], e["i"]) for e in p.exports if e["outer"] == c and e["nom"].startswith("CubemapFace")):
        e = p.exports[i]; f = None
        for t in (512, 256, 128, 64, 32):
            k = t * t // 2; m = struct.pack("<2i", k, k); o = b.find(m, e["offset"], e["offset"] + e["taille"] - 4)
            if o >= 0 and o + 8 + k <= e["offset"] + e["taille"]: f = bc1(b[o + 8:o + 8 + k], t); break
        L.append(f)
    F = np.stack(L).astype(np.float32) / 255; t = F.shape[1]; F = np.where(F <= .04045, F / 12.92, ((F + .055) / 1.055) ** 2.4); H, W = 128, 256; ph = (.5 - (np.arange(W) + .5) / W) * 2 * np.pi; th = (.5 - (np.arange(H) + .5) / H) * np.pi; T, Q = np.meshgrid(th, ph, indexing="ij"); x, y, z = np.cos(T) * np.cos(Q), -np.cos(T) * np.sin(Q), np.sin(T)
    A = np.stack([abs(x), abs(y), abs(z)], -1); k = A.argmax(-1); m = A.max(-1); sc = np.where(k == 0, np.where(x > 0, -z, z), np.where(k == 1, x, np.where(z > 0, x, -x))); tc = np.where(k == 0, -y, np.where(k == 1, np.where(y > 0, z, -z), -y)); f = np.where(k == 0, np.where(x > 0, 0, 1), np.where(k == 1, np.where(y > 0, 2, 3), np.where(z > 0, 4, 5))); bo = max(1, t // 32); u, v = (np.clip(((q / m + 1) / 2 * t).astype(int), bo, t - 1 - bo) for q in (sc, tc)); return F[f, v, u].astype(np.float32)


# ------------------------------------------------------------------ tout
def calculer(W, paquets, src, dit=lambda *a: None):
    from matiere import Paquet, couleurs; from pskx import lire; from lire_particules import PK
    P = {}
    def paquet(n):
        if n not in P: P[n] = Paquet(paquets[n]); P[n].fichier = paquets[n]
        return P[n]
    A = src.get("animaux") or []; FIGES = {a["numero"] for a in A}; LA = {}
    if A: from maps_animaux import poser; LA = poser(W, A)
    S = [o for o in json.load(open(W + "/scene.json", encoding="utf-8"))["objets"] if o.get("i") not in FIGES]; PQ = src["morceaux"]; NORM, COUL, COULO, NB, pb = {}, {}, {}, {}, []
    for n, (pk, nom) in src["maillages"].items():
        if any(n == a["nom"] for a in A): continue
        r = lire("%s/exp/%s/StaticMesh3/%s.pskx" % (W, pk, n)); NB[n] = len(r["vi"]); p = paquet(pk)
        if pk != "TAGame":
            q = normales(p, nom, NB[n], r["uv"][0])
            if q is None: pb.append(n)
            else: q = q * (1, -1, 1); l = np.linalg.norm(q, axis=1, keepdims=True); NORM[n] = (q / np.maximum(l, 1e-6)).astype(np.float32)
        c = couleurs(p, nom, NB[n])
        if c is not None: COUL[n] = np.frombuffer(c, np.uint8).reshape(-1, 4)[:, [2, 1, 0, 3]]
    dit("modèles lus : %d, normales absentes : %d" % (len(NB), len(pb))); LU = []; bas = {n.lower(): n for n in NB}
    for k, pq in enumerate(PQ):
        p = paquet(pq); L = [dict(o, i=o["i"] - PAS * k) for o in S if isinstance(o.get("i"), int) and o["i"] // PAS == k]; b = p.b
        for x in L:
            n = NB.get(bas.get(x["maillage"].lower()))
            if n is None or x.get("src") == "banc" or not 0 <= x["i"] < len(p.exports): continue
            e = p.exports[x["i"]]; j = b.find(struct.pack("<4i", 4, n, 4, n), e["offset"], e["offset"] + e["taille"])
            if j >= 0 and j + 16 + 4 * n <= e["offset"] + e["taille"]: COULO[str(x["i"] + PAS * k)] = np.frombuffer(b[j + 16:j + 16 + 4 * n], np.uint8).reshape(-1, 4)[:, [2, 1, 0, 3]]
        for x in L:                                                             # pièces d'un effet fixe posées une à une (trou noir de Starbase ARC Darc) : une couleur pour toute la pièce
            c = (src.get("peints") or {}).get(str(x["i"] + PAS * k)); n = NB.get(bas.get(x["maillage"].lower()))
            if c and n: COULO[str(x["i"] + PAS * k)] = np.tile(np.array(c, np.float32), (n, 1))
        LU.append((k, *cuite(p, L, "%s/exp/%s/LightMapTexture2D" % (W, pq), PK)))
    G = (LU[0][1], LU[0][2], LU[0][3]) if len(LU) == 1 else reunir(LU); G[2].update(LA); sans = src.get("sans") or {}
    for z, k in ((NORM, "normales"), (COUL, "couleurs"), (COULO, "couleurs_objets"), (G[2], "lumiere")): [z.pop(x, None) for x in sans.get(k, ())]      # absents de la map validée
    png(W + "/lumiere_couleur.png", G[0]); png(W + "/lumiere_directions.png", G[1])
    for f, z in (("normales", NORM), ("couleurs", COUL), ("couleurs_objets", COULO), ("lumiere", G[2])): np.savez(W + "/" + f + ".npz", **z)
    for f, (pk, c) in src["cubes"].items():
        p = paquet(pk); c = c if isinstance(c, int) else next(e["i"] + 1 for e in p.exports if e["classe"] == "TextureCube" and e["nom"] == c); np.save(W + "/" + f + ".npy", panorama(p, c))
    dit("lumière cuite %d x %d, %d objets peints, %d images de reflet" % (G[0].shape[1], G[0].shape[0], len(COULO), len(src["cubes"])))
