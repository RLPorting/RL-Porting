"""Écriture PNG rapide et sans perte pour les textures de RL Porting (2026-12-05).
Même résultat au pixel près que Image.save() de Blender (filtre PNG « Up »). 2026-12-09 : zlib niveau 5 au lieu de 7 (son accord) : compression ×2 plus rapide, PNG ~3,6 % plus gros, pixels identiques.
    ecrire(chemin, pixels, w, h, nc)   pixels = float32 lus dans Blender (lignes de bas en haut), nc = 4 (RGBA) ou 3 (RGB) ;
                                       l'image est découpée en bandes compressées sur plusieurs cœurs
    tga_en_png(chemin_tga)             -> (octets du PNG, w, h, nc) ou None : lecture OpenImageIO (alpha non associé = mêmes octets que Blender,
                                       vérifié sur 297 textures de 19 paquets le 2026-12-05) puis encodage, SANS bpy (fait pour tourner dans un thread)
    pool(), pool_lecture()             threads partagés : compression des bandes / lecture des TGA (moins de cœurs en mode jeu)"""
import zlib, struct, os, threading, numpy as np, concurrent.futures as cf

_POOL = []; _VERROU = threading.Lock()

def _coeurs():
    n = os.cpu_count() or 4
    return min(n, 4) if os.environ.get("RL_WORKERS") == "1" else n       # mode jeu : peu de cœurs

def nb_bandes():
    """nombre de bandes d'une image (12 sur un 8 cœurs / 16 threads, 2 en mode jeu). C'est LUI qui fixe les octets du PNG (chaque bande
    est un morceau du flux deflate) : c'était la taille du pool avant le 2026-12-06, il ne bouge pas quand le nombre de threads change."""
    return max(2, min(12, _coeurs() - 2))

def pool():
    """2026-12-06 : un thread de compression par thread du processeur (16 au lieu de 12 ici ; inchangé en mode jeu). La compression zlib
    relâche le GIL : mesuré sur la Fennec, 0,62 -> 0,49 s, PNG identiques au bit près (même découpage, voir nb_bandes)."""
    with _VERROU:
        if not _POOL:
            _POOL.append(cf.ThreadPoolExecutor(nb_bandes() if os.environ.get("RL_WORKERS") == "1" else max(2, _coeurs()), thread_name_prefix="png_rapide"))
    return _POOL[0]
_pool = pool

_LECT = []
def pool_lecture():
    """threads de lecture des TGA (préchargement) : ils confient la compression de leurs bandes à pool(), donc jamais d'attente croisée"""
    with _VERROU:
        if not _LECT:
            _LECT.append(cf.ThreadPoolExecutor(2 if os.environ.get("RL_WORKERS") == "1" else 4, thread_name_prefix="png_lecture"))
    return _LECT[0]

def _filtre_up(r, premiere):
    """r = lignes (haut en bas) en octets, précédées de la ligne du dessus sauf si premiere : -> lignes PNG filtrées (octet de filtre 2 = Up)"""
    n = r.shape[0] - (0 if premiere else 1)
    out = np.empty((n, r.shape[1] + 1), np.uint8); out[:, 0] = 2
    if premiere:
        out[0, 1:] = r[0]; np.subtract(r[1:], r[:-1], out=out[1:, 1:])
    else:
        np.subtract(r[1:], r[:-1], out=out[:, 1:])
    return out.tobytes()

def _bande(px, w, h, nc, l0, l1, niveau, derniere):
    """lignes PNG [l0, l1) (haut en bas) d'une image Blender en flottants : conversion en octets, filtre Up, morceau de flux deflate"""
    src = px.reshape(h, w, 4)
    b0 = max(l0 - 1, 0)                                                   # ligne du dessus (filtre Up), prise dans la bande précédente
    r = (src[h - 1 - b0:h - l1 - 1 if h - l1 - 1 >= 0 else None:-1, :, :nc] * 255 + 0.5).astype(np.uint8).reshape(l1 - b0, w * nc)
    brut = _filtre_up(r, l0 == 0)
    co = zlib.compressobj(niveau, zlib.DEFLATED, -15)
    return brut, co.compress(brut) + co.flush(zlib.Z_FINISH if derniere else zlib.Z_SYNC_FLUSH)

def _bande_u8(r, l0, l1, niveau, derniere):
    """lignes PNG [l0, l1) d'une image déjà en octets (haut en bas, une ligne par rangée de r)"""
    brut = _filtre_up(r[max(l0 - 1, 0):l1], l0 == 0)
    co = zlib.compressobj(niveau, zlib.DEFLATED, -15)
    return brut, co.compress(brut) + co.flush(zlib.Z_FINISH if derniere else zlib.Z_SYNC_FLUSH)

def _assembler(parts, w, h, nc):
    ad = 1
    for brut, _ in parts: ad = zlib.adler32(brut, ad)
    idat = b"\x78\xda" + b"".join(c for _, c in parts) + struct.pack(">I", ad & 0xffffffff)
    def ch(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6 if nc == 4 else 2, 0, 0, 0)) + ch(b"IDAT", idat) + ch(b"IEND", b"")

def ecrire_octets(chemin, data):
    tmp = chemin + ".part"
    with open(tmp, "wb") as f: f.write(data)
    os.replace(tmp, chemin)
    return len(data)

def ecrire(chemin, pixels, w, h, nc, niveau=5):
    n = max(1, min(h, nb_bandes() * 2))
    bornes = [h * i // n for i in range(n + 1)]
    fs = [pool().submit(_bande, pixels, w, h, nc, bornes[i], bornes[i + 1], niveau, i == n - 1) for i in range(n)]
    return ecrire_octets(chemin, _assembler([f.result() for f in fs], w, h, nc))

def tga_en_png(chemin, niveau=5):
    """TGA d'UModel -> PNG en mémoire, sans bpy. None = cas non couvert (l'appelant garde le chemin de Blender)."""
    hdr = open(chemin, "rb").read(18)
    if len(hdr) < 18 or hdr[1] != 0 or hdr[2] not in (2, 10) or hdr[16] not in (24, 32) or hdr[17] & 0x30: return None   # seuls cas vérifiés
    w = int.from_bytes(hdr[12:14], "little"); h = int.from_bytes(hdr[14:16], "little"); nc = 4 if hdr[16] == 32 else 3
    import OpenImageIO as oiio
    cfg = oiio.ImageSpec(); cfg.attribute("oiio:UnassociatedAlpha", 1)       # sans ça, OIIO prémultiplie l'alpha (Blender non)
    inp = oiio.ImageInput.open(chemin, cfg)
    if inp is None: return None
    try:
        sp = inp.spec()
        if sp.width != w or sp.height != h or sp.nchannels != nc: return None
        a = inp.read_image(0, 0, 0, nc, "uint8")                              # lignes de haut en bas
    finally:
        inp.close()
    if a is None or a.shape != (h, w, nc): return None
    r = np.ascontiguousarray(a).reshape(h, w * nc)
    n = max(1, min(h, nb_bandes()))
    bornes = [h * i // n for i in range(n + 1)]
    fs = [pool().submit(_bande_u8, r, bornes[i], bornes[i + 1], niveau, i == n - 1) for i in range(n)]
    return _assembler([f.result() for f in fs], w, h, nc), w, h, nc
