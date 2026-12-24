"""Découpe des miniatures officielles du jeu (2026-12-22). Le jeu les livre sur fond noir OPAQUE ; dans l'image d'origine (sans perte) ce fond vaut exactement 0
et l'objet presque jamais, même dans l'ombre : on découpe donc sur le zéro exact, au lieu d'un seuil « assez sombre » qui mangeait les vitres et le côté du pneu.
Ne marche que sur une image sans perte (PNG / TGA) : une copie JPEG brouille le noir. PIL seulement (pas de numpy dans l'appli)."""

def fond_exact(im):
    """vrai si les bords de l'image sont vraiment à 0 (image sans perte, fond du jeu) ; une lueur peut toucher le bord, d'où 25 % seulement"""
    from PIL import ImageChops
    r, g, b = im.convert("RGB").split(); m = ImageChops.lighter(ImageChops.lighter(r, g), b); w, h = m.size
    d = m.crop((0, 0, w, 1)).tobytes() + m.crop((0, h - 1, w, h)).tobytes() + m.crop((0, 0, 1, h)).tobytes() + m.crop((w - 1, 0, w, h)).tobytes()
    return d.count(0) >= 0.25 * len(d)

def _lueurs(mm, fond, w, h, pas=5, aire=60):
    """zones qui montent tout doucement depuis le fond : la lueur autour de l'objet -> liste de pixels"""
    vu = bytearray(w * h); out = []; fin = (h - 1) * w
    for d in range(w * h):
        if fond[d] or vu[d] or not 0 < mm[d] <= pas: continue
        x = d % w
        if not ((x and fond[d - 1]) or (x < w - 1 and fond[d + 1]) or (d >= w and fond[d - w]) or (d < fin and fond[d + w])): continue
        zone = [d]; vu[d] = 1; k = 0
        while k < len(zone):
            i = zone[k]; k += 1; v = mm[i]; x = i % w
            for j in ((i - 1) if x else -1, (i + 1) if x < w - 1 else -1, i - w, (i + w) if i < fin else -1):
                if j >= 0 and not vu[j] and not fond[j] and 0 < mm[j] and v - pas <= mm[j] <= v + pas: vu[j] = 1; zone.append(j)
        if len(zone) >= aire: out += zone
    return out

def detourer_exact(im, r=2, plein=80, seuil_lueur=0.5):
    """noir exact relié aux bords -> transparent. Les passages de moins de 2r+1 pixels (rainures du pneu, fente entre deux pièces) ne laissent pas entrer le fond.
    Le contour garde son lissage et les lueurs deviennent translucides : le jeu les a mélangés avec le noir, on en retrouve l'opacité et la couleur.
    Une lueur s'éteint à presque 0 sur la plus grande partie de son contour (5 roues sur 1 213), un objet s'arrête net (225 voitures : 16 % du contour au plus)."""
    from PIL import Image, ImageChops, ImageFilter
    im = im.convert("RGB"); w, h = im.size; R, G, B = im.split(); m = ImageChops.lighter(ImageChops.lighter(R, G), B)
    zero = m.point([255] + [0] * 255); e = bytearray(zero.filter(ImageFilter.MinFilter(2 * r + 1)).tobytes()); vu = bytearray(w * h); fin = (h - 1) * w
    pile = [i for i in list(range(w)) + list(range(fin, h * w)) + list(range(0, h * w, w)) + list(range(w - 1, h * w, w)) if e[i]]; pop, push = pile.pop, pile.append
    while pile:
        i = pop()
        if not e[i]: continue
        e[i] = 0; vu[i] = 255; x = i % w
        if x: push(i - 1)
        if x < w - 1: push(i + 1)
        if i >= w: push(i - w)
        if i < fin: push(i + w)
    fond = ImageChops.multiply(Image.frombytes("L", (w, h), bytes(vu)).filter(ImageFilter.MaxFilter(2 * r + 1)), zero)
    al = bytearray(ImageChops.invert(fond).tobytes()); bord = ImageChops.subtract(fond.filter(ImageFilter.MaxFilter(3)), fond).tobytes(); mx = m.filter(ImageFilter.MaxFilter(3)).tobytes(); mm = m.tobytes(); px = bytearray(im.tobytes())
    def melange(i, a):
        al[i] = a
        for k in range(3 * i, 3 * i + 3): px[k] = min(255, px[k] * 255 // a)
    c = [v for v, b in zip(mm, bord) if b]                                   # valeurs du contour
    lueur = _lueurs(mm, fond.tobytes(), w, h) if c and sum(v <= 2 for v in c) >= seuil_lueur * len(c) else []; L = set(lueur)
    for i in lueur: melange(i, max(1, min(255, 255 * mm[i] // plein)))
    i = bord.find(255)
    while i >= 0:
        if i not in L: melange(i, max(40, min(255, 255 * mm[i] // max(1, mx[i]))))
        i = bord.find(255, i + 1)
    o = Image.frombytes("RGB", (w, h), bytes(px)).convert("RGBA"); o.putalpha(Image.frombytes("L", (w, h), bytes(al))); return o
