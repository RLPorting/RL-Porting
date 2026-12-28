"""reglages d'un materiau lus dans les paquets du jeu : variante de shader, valeurs, textures (avec leur drapeau sRGB)"""
import struct, os; from upklib import Pkg
class Paquet(Pkg):
    def __init__(s, f): super().__init__(f); s.par = {}; import os; b = os.path.basename(f).lower(); chez = lambda e: 0 < e["outer"] <= len(s.exports) and b == s.exports[e["outer"] - 1]["nom"].lower() + "_sf.upk"; [s.par.setdefault(e["nom"].lower(), e) for e in sorted(s.exports, key=lambda e: not chez(e)) if e["classe"] in ("Material", "MaterialInstanceConstant", "MaterialInstanceTimeVarying", "DecalMaterial")]
    def obj(s, i):
        """(nom, classe, export ou None)"""
        if i > 0 and i <= len(s.exports): e = s.exports[i - 1]; return e["nom"], e["classe"], e
        if i < 0 and -i <= len(s.imports): m = s.imports[-i - 1]; return m["nom"], m["classe"], None
        return None, None, None
    def lis(s, e):
        """(proprietes en clair, position de la suite binaire)"""
        fin = e["offset"] + e["taille"]
        for d in range(e["offset"], e["offset"] + 24, 4):
            if s._flux(d, fin): return s._lis(d, fin)
        return {}, e["offset"]
    def _lis(s, q, fin):
        b, P = s.b, {}
        while q + 8 <= fin:
            i = struct.unpack_from("<i", b, q)[0]
            if not 0 <= i < len(s.names): break
            nom = s.names[i]; q += 8
            if nom == "None": return P, q
            typ = s.fname(q); size, ix = struct.unpack_from("<ii", b, q + 8); q += 16; ex = ""
            if typ in ("StructProperty", "ByteProperty"): ex = s.fname(q); q += 8
            if typ == "BoolProperty": P[nom] = bool(b[q]); q += 1; continue
            f = q + size
            if typ == "ArrayProperty" and size > 4 and nom.endswith("ParameterValues"):
                n = struct.unpack_from("<i", b, q)[0]; q += 4; L = []
                for _ in range(n): x, q = s._lis(q, f); L.append(x)
                P[nom] = L
            elif typ == "StructProperty" and ex == "LinearColor": P[nom] = struct.unpack_from("<4f", b, q)
            elif typ == "ObjectProperty": P[nom] = struct.unpack_from("<i", b, q)[0]
            elif typ in ("NameProperty", "ByteProperty") and size == 8: P[nom] = s.fname(q)
            elif typ == "FloatProperty": P[nom] = struct.unpack_from("<f", b, q)[0]
            elif typ == "IntProperty": P[nom] = struct.unpack_from("<i", b, q)[0]
            q = f
        return P, q
def jeu_statique(p, q, fin, PAR=None):
    """interrupteurs propres à la matière ; PAR = identifiants connus du cache : sans ce test, une suite de zéros passe pour un identifiant et cache le vrai"""
    out = []; a = q
    while a < fin - 20:
        if PAR is not None and p.b[a:a + 16].hex() not in PAR: a += 1; continue
        n = struct.unpack_from("<i", p.b, a + 16)[0]
        if 0 < n < 60 and a + 20 + 32 * n <= fin:
            L = []
            for k in range(n):
                ni, nn, v, o = struct.unpack_from("<iiii", p.b, a + 20 + 32 * k)
                if not (0 <= ni < len(p.names)) or nn not in (0, 1) or v not in (0, 1) or o not in (0, 1): break
                L.append((p.names[ni], v))
            else: out.append((a, p.b[a:a + 16].hex(), tuple(sorted(L)))); a += 20 + 32 * n; continue
        a += 1
    return out
def liste_tex(p, q, fin):
    """tableaux de references de textures du materiau compile (dans l'ordre des indices du shader)"""
    out = []; a = q
    while a < fin - 8:
        n = struct.unpack_from("<i", p.b, a)[0]
        if 0 < n < 40 and a + 4 + 4 * n <= fin:
            L = [p.obj(i) for i in struct.unpack_from("<%di" % n, p.b, a + 4)]
            if all(x[1] and "Texture" in x[1] and "LightMap" not in x[1] and "ShadowMap" not in x[1] for x in L):      # un compteur (4) peut tomber par hasard sur une texture de lumière cuite : jamais dans une matière
                out.append((a, [(x[0], x[2] is not None, x[1]) for x in L])); a += 4 + 4 * n; continue
        a += 1
    return out
def materiau(p, nom, commun, PAR, prof=0):
    """nom = materiau du maillage -> dict(variantes [(guid, interrupteurs)], valeurs, textures {parametre: (nom, dans ce paquet)}, liste [(nom, dans ce paquet)])"""
    J_ = getattr(p, "jum", {}); i_ = nom if isinstance(nom, int) else J_.get(nom.lower()); e = p.exports[i_ - 1] if i_ else p.par.get(nom.lower()); q = p      # numéro exact quand plusieurs matières ont le même nom
    if e is None and commun is not None: e = commun.par.get(nom.lower()); q = commun
    if e is None: return None
    P, a = q.lis(e); fin = e["offset"] + e["taille"]; r = {"chaine": [e["nom"]], "variantes": [], "listes": [], "val": {}, "tex": {}, "classe": e["classe"], "props": P}
    ici = q is p
    if e["classe"] in ("Material", "DecalMaterial"): g = q.b[a + 16:a + 32].hex(); ids = [q.b[k:k + 16].hex() for k in range(a, fin - 15) if q.b[k:k + 16].hex() in PAR]; r["variantes"] = [(x, ()) for x in dict.fromkeys(ids)]; r["listes"] = [(n, L, ici) for n, L in liste_tex(q, a, fin)]; return r
    par, _, x = q.obj(P.get("Parent", 0)); base = materiau(q if x is not None else p, x["i"] + 1 if x is not None and "i" in x else par, commun, PAR, prof + 1) if par and prof < 8 else None
    if base: r["chaine"] += base["chaine"]; r["val"].update(base["val"]); r["tex"].update(base["tex"]); r["variantes"], r["listes"], r["props_base"] = base["variantes"], base["listes"], base.get("props_base", base["props"])
    for k in ("ScalarParameterValues", "VectorParameterValues"):
        for x in P.get(k, []): r["val"][x.get("ParameterName", "?").lower()] = x.get("ParameterValue", 0.0 if k[0] == "S" else (0, 0, 0, 1))
    for x in P.get("TextureParameterValues", []): n, c, o = q.obj(x.get("ParameterValue", 0)); r["tex"][x.get("ParameterName", "?").lower()] = (n, o is not None and ici)
    J = jeu_statique(q, a, fin, PAR)
    J = [x for x in J if x[1] in PAR]                                          # vrais identifiants seulement (le motif peut tomber sur autre chose)
    if J: r["variantes"] = [(g, s) for _, g, s in J]
    L = liste_tex(q, a, fin)
    if L and P.get("bHasStaticPermutationResource"): r["listes"] = [(n, l, ici) for n, l in L]
    return r
def srgb(p):
    """{texture: (sRGB, compression, format)}"""
    o = {}
    for e in p.exports:
        if e["classe"].startswith("Texture"): P, _ = p.lis(e); o[e["nom"]] = (P.get("SRGB", True), P.get("CompressionSettings", ""), P.get("Format", ""), P.get("AddressX", ""), P.get("AddressY", ""))
    return o
def couleurs(p, nom, n=None):
    """couleurs de sommets d'un StaticMesh (B, G, R, A), lues dans le paquet : UModel en oublie beaucoup. n = nombre de sommets attendu (premier niveau de detail)"""
    import re
    e = next((x for x in p.exports if x["classe"] in ("StaticMesh", "FracturedStaticMesh") and x["nom"].lower() == nom.lower()), None)
    if e is None: return None
    b, fin = p.b, e["offset"] + e["taille"]; o = e["offset"]
    while True:                                                                # flux : taille 4, nombre, taille 4, nombre, donnees
        o = b.find(b"\x04\0\0\0", o, fin)
        if o < 0 or o + 16 > fin: return None
        s, c, s2, c2 = struct.unpack_from("<4i", b, o)
        if s2 == 4 and c == c2 and c > 2 and o + 16 + 4 * c <= fin and (n is None or c == n): return b[o + 16:o + 16 + 4 * c]
        o += 1
def emplacements(p, e):
    """materiaux d'un SkeletalMesh, dans l'ordre des emplacements : [(classe, nom)]"""
    _, q = p.lis(e); n = struct.unpack_from("<i", p.b, q + 28)[0]
    return [(lambda x: (x[1] or "", x[0] or ""))(p.obj(i)) for i in struct.unpack_from("<%di" % n, p.b, q + 32)] if 0 < n < 24 else []
