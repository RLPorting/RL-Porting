"""Animaux d'AquaDome (requins, raie) : squelette et nage du jeu, figés à un instant, éclairés par les lampes du niveau (règle des objets mobiles du moteur). Appelé par maps_donnees.py.
Modèle et animation viennent du jeu (.psk et .psa sortis par UModel) ; ici, seulement le calcul de la pose."""
import os, json, struct, numpy as np


def blocs(p):
    b = open(p, "rb").read(); i = 0; R = {}
    while i + 32 <= len(b): n = b[i:i + 20].split(b"\0")[0].decode(); _, s, c = struct.unpack("<iii", b[i + 20:i + 32]); R[n] = (s, c, b[i + 32:i + 32 + s * c]); i += 32 + s * c
    return R


txt = lambda q: q.split(b"\0")[0].decode()
def mat(q):
    """quaternion (x, y, z, w) -> rotation, vecteurs en colonnes"""
    x, y, z, w = np.moveaxis(np.asarray(q, float), -1, 0); return np.stack([np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], -1), np.stack([2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], -1), np.stack([2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], -1)], -2)


class Animal:
    def __init__(s, psk, psa):
        K, A = blocs(psk), blocs(psa); z, n, b = K["REFSKELT"]; s.os = [txt(b[i * z:i * z + 64]) for i in range(n)]; q = [struct.unpack("<3i4f3f", b[i * z + 64:i * z + 104]) for i in range(n)]; s.pere = [x[2] for x in q]; s.q0 = np.array([x[3:7] for x in q]); s.t0 = np.array([x[7:10] for x in q])
        z, n, b = K["PNTS0000"]; s.P = np.frombuffer(b, np.float32).reshape(n, 3).astype(float); z, n, b = K["RAWWEIGHTS"]; s.W = np.frombuffer(b, np.dtype([("w", "<f4"), ("p", "<i4"), ("o", "<i4")]))
        z, n, b = K["VTXW0000"]; s.VT = np.frombuffer(b, np.dtype([("p", "<i4"), ("u", "<f4"), ("v", "<f4"), ("m", "u1"), ("r", "u1"), ("x", "<i2")])); z, n, b = K["FACE0000"]; s.F = np.frombuffer(b, np.dtype([("v", "<u2", 3), ("m", "u1"), ("a", "u1"), ("g", "<u4")]))
        z, n, b = A["BONENAMES"]; s.pistes = [txt(b[i * z:i * z + 64]) for i in range(n)]; z, n, b = A["ANIMINFO"]; s.seq = {}; z2, n2, k = A["ANIMKEYS"]; s.C = np.frombuffer(k, np.float32).reshape(n2, z2 // 4)
        for i in range(n): r = b[i * z:(i + 1) * z]; nb, _, _, _, _, _, ips, _, d, nf = struct.unpack("<4i3f3i", r[128:168]); s.seq[txt(r[:64])] = (d * nb, nf, nb, ips)
    def cles(s, nom, f): d, nf, nb, _ = s.seq[nom]; f = int(f) % nf; k = s.C[d + f * nb:d + (f + 1) * nb]; return {p: (k[i, :3].astype(float), k[i, 3:7].astype(float)) for i, p in enumerate(s.pistes)}
    def pose(s, nom=None, f=0):
        T, Q = s.t0.copy(), s.q0.copy()
        if nom:
            k = s.cles(nom, f)
            for i, o in enumerate(s.os):
                if o in k: T[i], Q[i] = k[o]
        R, X = [None] * len(s.os), [None] * len(s.os)
        for i, p in enumerate(s.pere):                                              # quaternions conjugués, sauf celui de la racine
            r = mat(np.array(Q[i]) * (np.array([-1, -1, -1, 1]) if i else 1))
            if i == 0: R[i], X[i] = r, np.array(T[i])
            else: R[i], X[i] = R[p] @ r, R[p] @ np.array(T[i]) + X[p]
        return R, X
    def sommets(s, nom, f):
        R0, X0 = s.pose(); R, X = s.pose(nom, f); V = np.zeros_like(s.P); t = np.zeros(len(s.P))
        for i in range(len(s.os)): m = s.W["o"] == i; p = s.W["p"][m]; w = s.W["w"][m][:, None]; V[p] += w * (((s.P[p] - X0[i]) @ R0[i]) @ R[i].T + X[i]); t[p] += w[:, 0]
        return V / np.maximum(t, 1e-6)[:, None]


def poser(W, L):
    """modèle figé -> exp\\<paquet>\\StaticMesh3\\<nom>.pskx ; rend sa lumière {clé: tableau} ; L = [{paquet, modele, nage, image, place, cap, numero, nom}]"""
    LUM = {}; NI = json.load(open(W + "/niveau.json", encoding="utf-8"))
    for a in L:
        e = "%s/exp/%s/" % (W, a["paquet"]); psk = e + "SkeletalMesh3/%s.psk" % a["modele"]; p = Animal(psk, e + "AnimSet/%s_Anims.psa" % a["modele"]); V = p.sommets(a["nage"], a["image"]).astype(np.float32); S = np.array([1, -1, 1]); g = a["cap"] * np.pi / 32768; Rz = np.array([[np.cos(g), -np.sin(g), 0], [np.sin(g), np.cos(g), 0], [0, 0, 1]]); M = (V * S) @ Rz.T + a["place"]
        b = open(psk, "rb").read(); i = b.index(b"PNTS0000"); n = struct.unpack("<i", b[i + 28:i + 32])[0]; os.makedirs(e + "StaticMesh3", exist_ok=True); open(e + "StaticMesh3/%s.pskx" % a["nom"], "wb").write(b[:i + 32] + V.tobytes() + b[i + 32 + 12 * n:])
        F = p.VT["p"][p.F["v"].astype(int)]; N = np.zeros_like(M); fn = np.cross(M[F[:, 1]] - M[F[:, 0]], M[F[:, 2]] - M[F[:, 0]]); [np.add.at(N, F[:, k], fn) for k in range(3)]; N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9); c = M.mean(0); N *= np.sign(np.sum(N * (M - c), 1).mean())
        li = lambda q: np.array([(x / 255) ** 2.2 if max(q) > 1.01 else x for x in q[:3]]); E = np.zeros_like(M)
        for l in NI["lampes"]:                                                      # toutes les lampes du niveau, au milieu de l'animal, harmoniques d'ordre 2
            v = np.array(l["pos"]) - c; r = np.linalg.norm(v)
            if l["genre"] == "Directional" or r >= l["rayon"]: continue
            k = max(0.0, 1 - (r / l["rayon"]) ** 2) ** l["chute"] * l["lum"]
            if l["genre"] == "Spot": co, ci = np.cos(np.radians(l["cone"])), np.cos(np.radians(min(l["cone_in"], l["cone"] - .01))); D = np.array(l["direction"], float); D /= np.linalg.norm(D); k *= float(np.clip((-(v / r) @ D - co) / max(ci - co, 1e-4), 0, 1)) ** 2      # projecteur : rien en dehors de son cône
            if k <= 1e-6: continue
            x = N @ (v / r); E += (li(l["couleur"]) * k)[None] * np.maximum(.25 + .5 * x + .15625 * (3 * x * x - 1), 0)[:, None]
        s = NI["soleil"]; x = -(N @ np.array(s["direction"])); E += (li(s["couleur"]) * s["lum"])[None] * np.maximum(x, 0)[:, None]; ci = NI["ciel"]; h = ((1 + N[:, 2]) / 2) ** 2; b_ = ((1 - N[:, 2]) / 2) ** 2; E += (li(ci["haut"]) * ci["haut_lum"])[None] * h[:, None] + (li(ci["bas"]) * ci["bas_lum"])[None] * b_[:, None]
        vi = p.VT["p"]; LUM["n%d" % a["numero"]] = E[vi].astype(np.float32); LUM["d%d" % a["numero"]] = np.ones((len(vi), 3), np.float32)
    return LUM
