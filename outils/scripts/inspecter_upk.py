"""Lecteur minimal des objets d'un .upk DECRYPTE de Rocket League (UE3, 868/34) : table des noms / imports / exports + proprietes etiquetees.
    python -I inspecter_upk.py <package_decrypte.upk> <ClasseARechercher> [max]
Affiche, pour chaque export de cette classe, ses proprietes (nom, type, valeur simple : int/float/bool/nom/objet/vecteur)."""
import struct, sys

class Pkg:
    def __init__(self, path):
        self.b = open(path, "rb").read(); b = self.b
        u = lambda o: struct.unpack_from("<i", b, o)[0]
        fl = u(12); o = 16 + fl + 4
        self.name_count, self.name_off, self.exp_count, self.exp_off, self.imp_count, self.imp_off = [u(o + 4 * i) for i in range(6)]
        self.names = []
        p = self.name_off
        for _ in range(self.name_count):
            n = u(p); p += 4
            if n >= 0: s = b[p:p + n].split(b"\0")[0].decode("latin1"); p += n
            else: s = b[p:p - 2 * n].decode("utf-16le").rstrip("\0"); p += -2 * n
            p += 8; self.names.append(s)
        self.imports = []
        p = self.imp_off
        for _ in range(self.imp_count):
            cp, cpn, cn, cnn, outer, on, onn = struct.unpack_from("<iiiiiii", b, p); p += 28
            self.imports.append({"classe": self.names[cn], "nom": self.names[on], "outer": outer})
        self.exports = []
        p = self.exp_off
        for i in range(self.exp_count):
            ci, si, ou, nm, nn, ar = struct.unpack_from("<iiiiii", b, p); p += 24
            fl_ = struct.unpack_from("<Q", b, p)[0]; p += 8
            sz = u(p); p += 4; off = struct.unpack_from("<q", b, p)[0]; p += 8; p += 4
            nc = u(p); p += 4 + 4 * nc + 16 + 4
            self.exports.append({"i": i, "outer": ou, "arch": ar, "classe_idx": ci, "nom": self.names[nm] if 0 <= nm < len(self.names) else "?", "taille": sz, "offset": off})
        for e in self.exports: e["classe"] = self.classe(e["classe_idx"])

    def classe(self, idx):
        if idx < 0: return self.imports[-idx - 1]["nom"] if -idx - 1 < len(self.imports) else "?"
        if idx > 0 and idx - 1 < len(self.exports): return self.exports[idx - 1]["nom"]
        return "Class"

    def fname(self, o):
        i, n = struct.unpack_from("<ii", self.b, o)
        return (self.names[i] if 0 <= i < len(self.names) else "?") + ("_%d" % (n - 1) if n > 0 else "")

    def props(self, e):
        """proprietes etiquetees : on cherche le debut du flux en testant des decalages (NetIndex, etc.)."""
        b = self.b; fin = e["offset"] + e["taille"]
        for deb in range(e["offset"], e["offset"] + 24, 4):
            res = self._flux(deb, fin)
            if res: return res
        return []

    def tableau(self, e, nom):
        """tableau de structures étiquetées d'un export (ProductAsset_Body_TA.AdditionalAxles : roues jumelles) -> [{champ: valeur}] ; [] s'il n'y en a pas"""
        b = self.b; fin = e["offset"] + e["taille"]; o = e["offset"]; R = []
        if nom not in self.names: return R
        i = self.names.index(nom)
        def saute(x):                                              # fin d'un flux de propriétés étiquetées
            while True:
                j = struct.unpack_from("<i", b, x)[0]
                if self.names[j] == "None": return x + 8
                t = self.fname(x + 8); s = struct.unpack_from("<i", b, x + 16)[0]; x += 24 + (1 if t == "BoolProperty" else s + (8 if t in ("StructProperty", "ByteProperty") else 0))
        while o < fin - 28:
            if struct.unpack_from("<ii", b, o) == (i, 0) and self.fname(o + 8) == "ArrayProperty":
                s, _, n = struct.unpack_from("<iii", b, o + 16); x = o + 28
                for _ in range(n): R.append({a: v for a, t, v in self._flux(x, o + 24 + s) or []}); x = saute(x)
                return R
            o += 1
        return R

    def _flux(self, p, fin):
        b = self.b; out = []
        try:
            while p + 8 <= fin:
                i = struct.unpack_from("<i", b, p)[0]
                if not (0 <= i < len(self.names)): return None
                nom = self.names[i]
                if nom == "None": return out if out else None
                typ = self.fname(p + 8)
                size, idx = struct.unpack_from("<ii", b, p + 16); q = p + 24
                if size < 0 or size > fin - q: return None
                extra = None
                if typ == "StructProperty": extra = self.fname(q); q += 8
                elif typ == "ByteProperty": extra = self.fname(q); q += 8
                elif typ == "BoolProperty": val = b[q]; q += 1; out.append((nom, typ, bool(val))); p = q; continue
                val = None
                if typ == "FloatProperty" and size == 4: val = round(struct.unpack_from("<f", b, q)[0], 5)
                elif typ == "IntProperty" and size == 4: val = struct.unpack_from("<i", b, q)[0]
                elif typ == "NameProperty" and size == 8: val = self.fname(q)
                elif typ == "ObjectProperty" and size == 4:
                    oi = struct.unpack_from("<i", b, q)[0]; val = ("export:" + self.exports[oi - 1]["nom"]) if 0 < oi <= len(self.exports) else (("import:" + self.imports[-oi - 1]["nom"]) if oi < 0 else None)
                elif typ == "ByteProperty" and size == 1: val = (extra, b[q])
                elif typ == "StructProperty" and extra in ("Vector", "Rotator") and size == 12: val = tuple(round(x, 4) for x in struct.unpack_from("<3f", b, q))
                elif typ == "StructProperty":                      # structure imbriquee : flux de proprietes etiquetees
                    sous = self._flux(q, q + size)
                    val = sous if sous is not None else "<%s %d octets>" % (extra, size)
                else: val = "<%s %d octets>" % (extra or typ, size)
                out.append((nom + ("[%d]" % idx if idx else ""), typ, val)); p = q + size
        except Exception:
            return None
        return None

if __name__ == "__main__":
    pk = Pkg(sys.argv[1]); cls = sys.argv[2]; mx = int(sys.argv[3]) if len(sys.argv) > 3 else 40
    n = 0
    for e in pk.exports:
        if e["classe"] == cls:
            print("#%d %s (%d octets)" % (e["i"], e["nom"], e["taille"]))
            for pr in pk.props(e): print("    ", pr)
            n += 1
            if n >= mx: break
    print("total", sum(1 for e in pk.exports if e["classe"] == cls), "objets de classe", cls)
