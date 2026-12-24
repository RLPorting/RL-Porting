"""Decrypte + decompresse un .upk de Rocket League (formats 868/29..34) vers un .upk clair lisible par UModel.
Code ecrit pour cette session ; seule dependance externe : cryptography (installee dans pylibs)."""
import sys, struct, base64, zlib, os
BASE = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # dossier d'outils (pylibs, telechargements...)
sys.path.insert(0, BASE + r"\pylibs")
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

SRC = os.environ.get("RL_COOKED", r"C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole")   # dossier CookedPCConsole du jeu
OUT = os.environ.get("RL_OUT", BASE + r"\decrypte")   # dossier de sortie modifiable par la variable RL_OUT
def _cles():
    """cles de la communaute (depot public CrunchyRL/RLUPKTools) : telechargees au premier besoin ; aucune cle n'est fournie avec l'application"""
    f = os.path.join(BASE, "telechargements", "keys.txt")
    if not os.path.isfile(f):
        import urllib.request
        os.makedirs(os.path.dirname(f), exist_ok=True)
        data = urllib.request.urlopen("https://raw.githubusercontent.com/CrunchyRL/RLUPKTools/HEAD/keys.txt", timeout=120).read(5000001)
        if not data.split() or len(data) > 5000000 or any(len(base64.b64decode(l, validate=True)) != 32 for l in data.split()): raise RuntimeError("liste de cles recue mais refusee : contenu inattendu")      # 2026-12-22
        t = "%s.%d.tmp" % (f, os.getpid())                     # chacun son fichier provisoire : voiture et roue se construisent en même temps (2026-12-23)
        with open(t, "wb") as g: g.write(data)
        try: os.replace(t, f)
        except OSError:                                        # l'autre programme l'a posé avant et le lit : le sien est aussi bon
            os.remove(t)
            if not os.path.isfile(f): raise
    return [base64.b64decode(l.strip()) for l in open(f) if l.strip()]
KEYS = _cles()

def ecb(k, d):
    c = Cipher(algorithms.AES(k), modes.ECB()).decryptor()
    return c.update(d) + c.finalize()

def unpack(name):
    b = open(SRC + "\\" + name, "rb").read()
    i32 = lambda o: struct.unpack_from("<i", b, o)[0]
    assert struct.unpack_from("<I", b, 0)[0] == 0x9E2A83C1
    hs = i32(8)
    fl = i32(12)
    flags_off = 16 + fl
    nameoff = i32(flags_off + 4 + 4)
    depends = i32(flags_off + 4 + 4 + 4 * 6)
    # parcours de l'en-tete (meme logique que l'analyse precedente)
    p = flags_off + 4 + 11 * 4 + 16
    gc = i32(p); p += 4 + gc * 12
    p += 8
    comp_flags_off = p
    comp_flags = i32(p); p += 4
    cc = i32(p); p += 4 + cc * 16
    p += 4
    sc = i32(p); p += 4
    for _ in range(sc):
        l = i32(p); p += 4 + (l if l > 0 else -2 * l)
    tc = i32(p); p += 4
    for _ in range(tc):
        p += 20; k = i32(p); p += 4 + 4 * k
    garbage, chunks_off, last_block = i32(p), i32(p + 4), i32(p + 8)
    size = (hs - garbage - nameoff + 15) & ~15
    enc = b[nameoff:nameoff + size]
    bo = chunks_off % 16; bs = chunks_off - bo
    plain = None
    for idx, k in enumerate(KEYS):
        v = ecb(k, enc[bs:bs + 32])[bo:]
        ln, first = struct.unpack("<ii", v[:8])
        if ln >= 1 and first == depends:
            plain = ecb(k, enc); print("  cle", idx, "(0 = defaut)"); break
    if plain is None:
        raise RuntimeError("aucune cle ne convient")
    cnt = struct.unpack_from("<i", plain, chunks_off)[0]
    # detecter la taille d'une entree : 24 (ancien) ou 36 (nouveau)
    stride = None
    for s in (24, 36):
        o = chunks_off + 4
        ok = True
        prev_end = None
        for c in range(cnt):
            if o + 24 > len(plain): ok = False; break
            uo, us, co, cs = struct.unpack_from("<qiqi", plain, o)
            if prev_end is not None and uo != prev_end: ok = False; break
            prev_end = uo + us
            o += s
        if ok: stride = s; break
    if stride is None: raise RuntimeError("table des chunks illisible")
    chunks = []
    o = chunks_off + 4
    for c in range(cnt):
        chunks.append(struct.unpack_from("<qiqi", plain, o)); o += stride
    final = chunks[-1][0] + chunks[-1][1]
    out = bytearray(final)
    out[:nameoff] = b[:nameoff]
    out[nameoff:nameoff + size] = plain
    for uo, us, co, cs in chunks:
        q = co
        tag, blk, ctot, utot = struct.unpack_from("<iiii", b, q); q += 16
        blocks = []; s = 0
        while s < utot:
            cz, uz = struct.unpack_from("<ii", b, q); q += 8
            blocks.append((cz, uz)); s += uz
        w = uo
        for cz, uz in blocks:
            data = zlib.decompress(b[q:q + cz]); q += cz
            assert len(data) == uz, (len(data), uz)
            out[w:w + len(data)] = data; w += len(data)
    # drapeaux : plus cuisine, plus compresse
    struct.pack_into("<I", out, flags_off, struct.unpack_from("<I", out, flags_off)[0] & ~0x8)
    struct.pack_into("<I", out, comp_flags_off, 0)
    os.makedirs(OUT, exist_ok=True)
    open(OUT + "\\" + name, "wb").write(out)
    print("OK", name, "->", len(out), "octets (taille d'entree", stride, ",", cnt, "chunks)")

for n in sys.argv[1:]:
    try:
        unpack(n)
    except Exception as e:
        import traceback; traceback.print_exc(); print("ECHEC", n, e)
