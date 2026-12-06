"""Calculs vectorisés (numpy) de RL Porting qui redonnent AU BIT PRÈS les nombres des boucles mathutils d'origine (2026-12-05).
Arithmétique de mathutils reproduite (vérifiée sur 40 jeux de données dans Blender 5.2) :
  - Matrix @ Vector (4x4 @ 3D) : chaque produit en float32, somme en double dans l'ordre des colonnes (w = 1), résultat arrondi en float32 ;
  - sum(vecteurs, Vector()) : additions float32 une à une dans l'ordre ; Vector / n : produit par (1.0f / n) en float32 ;
  - Vector.length : produits float32 additionnés en double du dernier composant au premier, racine en double.
Utilisé seulement quand le script appelant a mis RL_RAPIDE = True (construction des voitures) ; sinon les boucles d'origine tournent."""
import numpy as np


def co(me):
    """coordonnées des sommets d'un maillage (float32, n x 3)"""
    a = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get("co", a); return a.reshape(-1, 3)


def mul_mv(M, c, lignes=(0, 1, 2)):
    """[M @ v for v in c] (M = Matrix 4x4 de mathutils, c = float32 n x 3) -> float32 n x len(lignes)"""
    A = np.array(M, np.float32); out = np.empty((len(c), len(lignes)), np.float32)
    for j, r in enumerate(lignes):
        acc = np.zeros(len(c), np.float64)
        for k in range(3): acc += A[r, k] * c[:, k]
        acc += np.float64(A[r, 3] * np.float32(1.0))
        out[:, j] = acc.astype(np.float32)
    return out


def centre(p):
    """sum(p, Vector()) / len(p) -> float32 (3,)"""
    s = np.add.accumulate(np.vstack([np.zeros((1, 3), np.float32), p]), axis=0)[-1]
    return (s * (np.float32(1.0) / np.float32(len(p)))).astype(np.float32)


def dist_xz(p, cx, cz):
    """(Vector((p.x, 0, p.z)) - Vector((cx, 0, cz))).length pour chaque ligne de p -> float64 (n,)"""
    dx = p[:, 0] - np.float32(cx); dz = p[:, 2] - np.float32(cz)
    d = np.zeros(len(p), np.float64); d += dz * dz; d += np.float32(0) * np.float32(0); d += dx * dx
    return np.sqrt(d)


def coins_des_faces(me, masque_faces):
    """indices des coins (loops) des faces choisies, face après face, dans l'ordre de pl.vertices"""
    n = len(me.polygons)
    ls = np.empty(n, np.int32); me.polygons.foreach_get("loop_start", ls)
    lt = np.empty(n, np.int32); me.polygons.foreach_get("loop_total", lt)
    st = ls[masque_faces].astype(np.int64); tt = lt[masque_faces].astype(np.int64); tot = int(tt.sum())
    if tot == 0: return np.empty(0, np.int64)
    debut = np.concatenate(([0], np.cumsum(tt)[:-1]))
    return np.repeat(st - debut, tt) + np.arange(tot)


def sommets_des_coins(me):
    vi = np.empty(len(me.loops), np.int32); me.loops.foreach_get("vertex_index", vi); return vi


def materiaux_des_faces(me):
    m = np.empty(len(me.polygons), np.int32); me.polygons.foreach_get("material_index", m); return m


def tableau(dd, morceau, formats, decalages, pas=None):
    """lit un bloc du .psk (position, taille d'un élément, nombre) comme struct.unpack_from élément par élément -> liste de tuples Python"""
    p, s, c = morceau
    dt = np.dtype({"names": ["c%d" % i for i in range(len(formats))], "formats": list(formats), "offsets": list(decalages), "itemsize": pas or s})
    return np.frombuffer(dd, dt, count=c, offset=p).tolist() if c else []


def poids_bruts(dd, morceau):
    """RAWWEIGHTS : (poids float32, point, os) -> trois tableaux numpy"""
    p, s, c = morceau
    dt = np.dtype({"names": ["w", "p", "b"], "formats": ["<f4", "<i4", "<i4"], "offsets": [0, 4, 8], "itemsize": s})
    a = np.frombuffer(dd, dt, count=c, offset=p) if c else np.zeros(0, dt)
    return a["w"], a["p"], a["b"]
