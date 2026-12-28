"""Lecteur des systemes de particules (Cascade, UE3) d'un .upk decrypte de Rocket League.
    python -I lire_particules.py <package_decrypte.upk>          -> JSON des systemes (emetteurs, textures, taux, duree de vie, taille, vitesse, couleur)
Les distributions sont « cuites » dans des tables (LookupTable) : on lit le premier echantillon (temps 0) de chaque table."""
import struct, sys, json, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from inspecter_upk import Pkg

class PK(Pkg):
    def flux(self, p, fin):
        """comme Pkg._flux mais garde les offsets : liste de dicts {nom, typ, q, size, extra, val}"""
        b = self.b; out = []
        while p + 8 <= fin:
            i = struct.unpack_from("<i", b, p)[0]
            if not (0 <= i < len(self.names)): return None
            nom = self.names[i]
            if nom == "None": self.fin_flux = p + 8; return out
            typ = self.fname(p + 8); size, idx = struct.unpack_from("<ii", b, p + 16); q = p + 24
            if size < 0 or size > fin - q: return None
            extra = None
            if typ in ("StructProperty", "ByteProperty"): extra = self.fname(q); q += 8
            elif typ == "BoolProperty":
                out.append({"nom": nom, "typ": typ, "val": bool(b[q]), "q": q, "size": 0}); p = q + 1; continue
            d = {"nom": nom, "typ": typ, "q": q, "size": size, "extra": extra, "val": None, "idx": idx}
            if typ == "NameProperty" and size == 8: d["val"] = self.fname(q)
            if typ == "FloatProperty" and size == 4: d["val"] = struct.unpack_from("<f", b, q)[0]
            elif typ == "IntProperty" and size == 4: d["val"] = struct.unpack_from("<i", b, q)[0]
            elif typ == "ByteProperty" and size == 1: d["val"] = b[q]
            elif typ == "ObjectProperty" and size == 4: d["val"] = struct.unpack_from("<i", b, q)[0]
            elif typ == "StructProperty" and extra == "Rotator" and size == 12: d["val"] = struct.unpack_from("<3i", b, q)
            elif typ == "StructProperty" and extra in ("Vector", "Color", "LinearColor") and size in (12, 4, 16):
                d["val"] = struct.unpack_from("<3f", b, q) if size == 12 else (struct.unpack_from("<4f", b, q) if size == 16 else tuple(b[q:q + 4]))
            elif typ == "StructProperty": d["sous"] = self.flux(q, q + size)
            out.append(d); p = q + size
        return out

    def props2(self, e):
        fin = e["offset"] + e["taille"]
        for deb in range(e["offset"], e["offset"] + 24, 4):
            r = self.flux(deb, fin)
            if r: return {d["nom"]: d for d in r}
        return {}

    def objet(self, ref):
        if ref > 0 and ref - 1 < len(self.exports): return self.exports[ref - 1]
        return None

    def nom_ref(self, ref):
        if ref > 0 and ref - 1 < len(self.exports): return self.exports[ref - 1]["nom"]
        if ref < 0 and -ref - 1 < len(self.imports): return self.imports[-ref - 1]["nom"]
        return None

    def tableau_objets(self, d):
        if d is None or d["typ"] != "ArrayProperty": return []
        n = struct.unpack_from("<i", self.b, d["q"])[0]
        if n < 0 or 4 + 4 * n > d["size"]: return []
        return list(struct.unpack_from("<%di" % n, self.b, d["q"] + 4))

    def tableau_floats(self, d):
        if d is None or d["typ"] != "ArrayProperty": return []
        n = struct.unpack_from("<i", self.b, d["q"])[0]
        if n < 0 or 4 + 4 * n > d["size"]: return []
        return list(struct.unpack_from("<%df" % n, self.b, d["q"] + 4))

    def distribution(self, struct_d):
        """premiere valeur de la table cuite (ou constante) d'une RawDistribution : liste de floats, [] si absent"""
        if struct_d is None or not struct_d.get("sous"): return []
        s = {x["nom"]: x for x in struct_d["sous"]}
        t = self.tableau_floats(s.get("LookupTable"))
        if t: return t
        o = s.get("Distribution")
        if o and o["val"]:
            ob = self.objet(o["val"])
            if ob:
                pr = self.props2(ob); out = []
                for k in ("Constant", "Min", "Max"):
                    if k in pr and pr[k]["val"] is not None: out += list(pr[k]["val"]) if isinstance(pr[k]["val"], tuple) else [pr[k]["val"]]
                return out
        return []

def lire_package(path):
    pk = PK(path); res = []
    for e in pk.exports:
        if e["classe"] != "ParticleSystem": continue
        sysp = pk.props2(e); emetteurs = []
        for er in pk.tableau_objets(sysp.get("Emitters")):
            eo = pk.objet(er)
            if not eo: continue
            ep = pk.props2(eo); lods = pk.tableau_objets(ep.get("LODLevels"))
            lod = pk.objet(lods[0]) if lods else None
            em = {"nom": eo["nom"], "classe": eo["classe"], "modules": {}}
            if lod:
                lp = pk.props2(lod)
                mods = []
                for k in ("RequiredModule", "SpawnModule"):
                    if k in lp and lp[k]["val"]: mods.append(lp[k]["val"])
                mods += pk.tableau_objets(lp.get("Modules"))
                for mr in mods:
                    mo = pk.objet(mr)
                    if not mo: continue
                    mp_ = pk.props2(mo); info = {}
                    for nom, d in mp_.items():
                        if d["typ"] == "StructProperty" and d.get("sous") is not None: 
                            v = pk.distribution(d)
                            if v: info[nom] = [round(x, 4) for x in v[:8]]
                        elif d["typ"] == "ObjectProperty" and d["val"]: info[nom] = pk.nom_ref(d["val"])
                        elif d["typ"] in ("FloatProperty", "IntProperty", "BoolProperty", "ByteProperty") and d["val"] is not None: info[nom] = d["val"]
                    em["modules"][mo["classe"].replace("ParticleModule", "") + "#%d" % mo["i"]] = info
            emetteurs.append(em)
        res.append({"systeme": e["nom"], "emetteurs": emetteurs})
    return res

if __name__ == "__main__":
    print(json.dumps(lire_package(sys.argv[1]), indent=1, ensure_ascii=False))


def lire_mic_pk(pk, e):
    """MaterialInstanceConstant lu directement dans le .upk (quand UModel ne l'exporte pas) : parent, vecteurs, scalaires, textures."""
    pr = pk.props2(e); res = {"parent": None, "vec": {}, "sca": {}, "tex": {}}
    pa = pr.get("Parent")
    if pa and pa["val"]: res["parent"] = pk.nom_ref(pa["val"])
    for cle, dest in (("VectorParameterValues", "vec"), ("ScalarParameterValues", "sca"), ("TextureParameterValues", "tex")):
        d = pr.get(cle)
        if not d or d["typ"] != "ArrayProperty": continue
        b = pk.b; n = struct.unpack_from("<i", b, d["q"])[0]; p = d["q"] + 4; fin = d["q"] + d["size"]
        for _ in range(n):
            if p >= fin: break
            fl = pk.flux(p, fin)
            if fl is None: break
            p = pk.fin_flux; nom = None; val = None
            for x in fl:
                if x["nom"] == "ParameterName": nom = x["val"]
                elif x["nom"] == "ParameterValue":
                    if dest == "vec" and x["size"] == 16: val = struct.unpack_from("<4f", b, x["q"])
                    elif dest == "sca" and x["size"] == 4: val = struct.unpack_from("<f", b, x["q"])[0]
                    elif dest == "tex" and x["size"] == 4: val = pk.nom_ref(struct.unpack_from("<i", b, x["q"])[0])
            if nom is not None and val is not None: res[dest][nom] = val
    return res
