"""Lecture des banques de sons Wwise de Rocket League (.bnk), sans dépendance.
Un .bnk contient : BKHD (en-tête), DIDX/DATA (sons .wem intégrés : id, position, taille), HIRC (objets : un « Sound » = type 2,
qui pointe vers un id de .wem, intégré ou rangé à part dans CookedPCConsole\\<id>.wem quand il est long, comme les hymnes).
    python -I sons_bnk.py <fichier.bnk> [...]   -> résumé
Utilisé par sons_extraire.py."""
import os, struct, sys


def lire_bnk(path):
    """{'id': id de la banque, 'integres': {wem_id: (offset_absolu, taille)}, 'sons': [wem_id, ...] (ordre du HIRC), 'flux': set(wem_id rangés à part)}"""
    dd = open(path, "rb").read()
    pos, sections = 0, {}
    while pos + 8 <= len(dd):
        tag = dd[pos:pos + 4]; taille = struct.unpack_from("<I", dd, pos + 4)[0]
        sections[tag] = (pos + 8, taille); pos += 8 + taille
    res = {"id": None, "integres": {}, "sons": [], "flux": set()}
    if b"BKHD" in sections:
        res["id"] = struct.unpack_from("<I", dd, sections[b"BKHD"][0] + 4)[0]
    if b"DIDX" in sections and b"DATA" in sections:
        p, t = sections[b"DIDX"]; base = sections[b"DATA"][0]
        for i in range(t // 12):
            wid, off, sz = struct.unpack_from("<III", dd, p + i * 12)
            res["integres"][wid] = (base + off, sz)
    if b"HIRC" in sections:
        p, t = sections[b"HIRC"]
        n = struct.unpack_from("<I", dd, p)[0]; q = p + 4
        for _ in range(n):
            if q + 5 > p + t: break
            typ = dd[q]; tl = struct.unpack_from("<I", dd, q + 1)[0]; corps = q + 5
            if typ == 2 and tl >= 17:                         # CAkSound : id(4) plugin(4) type_flux(1) id_source(4) ...
                stream = dd[corps + 8]; wid = struct.unpack_from("<I", dd, corps + 9)[0]
                if wid not in res["sons"]:
                    res["sons"].append(wid)
                if stream != 0 and wid not in res["integres"]:
                    res["flux"].add(wid)
            q = corps + tl
    for wid in res["integres"]:
        if wid not in res["sons"]:
            res["sons"].append(wid)
    return res


_CLES = []
_CLE_OK = []


def _dechiffrer_ewem(path):
    """<id>.ewem = .wem chiffré (AES-ECB) avec une des clés publiques du jeu (telechargements\\keys.txt, comme les .upk).
    On garde la dernière clé qui a marché : elle sert pour presque tous les fichiers. Renvoie les octets du .wem ou None."""
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    pl = os.path.join(base, "pylibs")
    if os.path.isdir(pl) and pl not in sys.path:
        sys.path.append(pl)
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    except Exception:
        return None
    import base64
    if not _CLES:
        try:
            for l in open(os.path.join(base, "telechargements", "keys.txt"), encoding="utf-8", errors="ignore"):
                l = l.strip()
                try:
                    k = base64.b64decode(l)
                    if len(k) in (16, 24, 32): _CLES.append(k)
                except Exception:
                    pass
        except OSError:
            return None
    data = open(path, "rb").read()
    if len(data) < 16 or len(data) % 16:
        return None
    for k in _CLE_OK + _CLES:
        if Cipher(algorithms.AES(k), modes.ECB()).decryptor().update(data[:16])[:4] in (b"RIFF", b"RIFX"):
            d = Cipher(algorithms.AES(k), modes.ECB()).decryptor().update(data)
            if k not in _CLE_OK:
                _CLE_OK.insert(0, k)
            n = struct.unpack_from("<I" if d[:4] == b"RIFF" else ">I", d, 4)[0] + 8   # taille réelle (sans le bourrage AES)
            return d[:n]
    return None


def disponible(info, wid, dossier_jeu):
    """le son `wid` est-il lisible (intégré, <id>.wem ou <id>.ewem chiffré) ?"""
    return wid in info["integres"] or os.path.isfile(os.path.join(dossier_jeu, "%d.wem" % wid)) or os.path.isfile(os.path.join(dossier_jeu, "%d.ewem" % wid))


def octets_wem(bnk_path, info, wid, dossier_jeu):
    """contenu du .wem `wid` : le fichier complet <id>.wem du jeu s'il existe (un son long n'a dans la banque que son début,
    0,1 s préchargée, ex. les hymnes), sinon la version intégrée à la banque ; None s'il manque"""
    p = os.path.join(dossier_jeu, "%d.wem" % wid)
    if os.path.isfile(p):
        return open(p, "rb").read()
    pe = os.path.join(dossier_jeu, "%d.ewem" % wid)            # version complète chiffrée (une partie des hymnes)
    if os.path.isfile(pe):
        d = _dechiffrer_ewem(pe)
        if d:
            return d
    if wid in info["integres"]:
        off, sz = info["integres"][wid]
        with open(bnk_path, "rb") as f:
            f.seek(off); return f.read(sz)
    return None


if __name__ == "__main__":
    for f in sys.argv[1:]:
        r = lire_bnk(f)
        jeu = os.path.dirname(f)
        flux_ok = sum(os.path.isfile(os.path.join(jeu, "%d.wem" % w)) for w in r["flux"])
        print(os.path.basename(f), "| sons", len(r["sons"]), "| intégrés", len(r["integres"]), "| à part", len(r["flux"]), "(présents %d)" % flux_ok)
