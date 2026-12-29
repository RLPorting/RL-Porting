"""Miniatures des voitures, faites avec les icones officielles sorties du jeu par maj_catalogue.py (export_icones\\<Body_X_T_SF>\\Texture2D\\*_TThumbnail.tga).
    python -I make_icones.py      (RL_MINIATURES : dossier de sortie)
« Nom (code).png », « Index des voitures.csv » (la liste que lit l'application) et « Planche N sur M.png » (nom + code sous chaque voiture).
Seul ce qui a change est refait ; seuls les fichiers faits ici sont remplaces ou retires (2026-12-29 : avant, tous les .png du dossier etaient effaces d'abord)."""
import csv, glob, io, json, math, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chaine
sys.path.insert(1, os.path.join(chaine.BASE, "pylibs"))
from PIL import Image, ImageDraw, ImageFont

EXP = os.path.join(chaine.BASE, "export_icones")
OUT = os.environ.get("RL_MINIATURES", os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "Miniatures")); INDEX = os.path.join(OUT, "Index des voitures.csv")
NON_VOITURE = re.compile(r"^(giftbox_|rocketpass_|genericmystery$)", re.I)          # caisses, cadeaux et récompenses rangés dans le jeu comme des carrosseries


def propre(s): return re.sub(r'[<>:"/\\|?*]', "", s).replace("[", "(").replace("]", ")").strip()

def vers_rgb(im, fond=(24, 26, 32)):
    im = im.convert("RGBA"); bg = Image.new("RGBA", im.size, fond + (255,)); bg.alpha_composite(im); return bg.convert("RGB")

def poser(im, chemin): im.save(chemin + ".tmp", "PNG"); chaine.echanger(chemin + ".tmp", chemin)          # l'application ne lit jamais une image à moitié écrite


os.makedirs(OUT, exist_ok=True)
with open(os.path.join(chaine.BASE, "telechargements", "items.json"), encoding="utf-8-sig") as f: noms = {i["AssetPackage"].lower().replace("_sf.upk", ""): i["Product"] for i in json.load(f)["Items"] if i.get("Slot") == "Body"}
try:
    with open(INDEX, encoding="utf-8-sig", newline="") as f: ancien = f.read()
except OSError: ancien = ""
lignes, refaites = [], 0
for f in sorted(glob.glob(os.path.join(glob.escape(EXP), "*", "Texture2D", "*_TThumbnail.tga"))):
    stem = os.path.splitext(os.path.basename(f))[0]
    if not stem.lower().startswith("body_") or "_dev_" in stem.lower(): continue
    code = stem[len("Body_"):-len("_TThumbnail")]
    if NON_VOITURE.match(code): continue
    nom = noms.get("body_" + code.lower()); fn = "%s (%s).png" % (propre(nom or "(sans nom) " + code), code); p = os.path.join(OUT, fn)
    with Image.open(f) as im:
        lignes.append({"Nom": nom or "", "Code": code, "Paquet": os.path.basename(os.path.dirname(os.path.dirname(f))), "Fichier": fn, "Taille": "%dx%d" % im.size})
        if not os.path.isfile(p) or os.path.getmtime(p) < os.path.getmtime(f): poser(vers_rgb(im), p); refaites += 1
lignes.sort(key=lambda r: (r["Nom"] or "~" + r["Code"]).lower())
if not lignes: print("aucune miniature sortie du jeu : la liste des voitures n'est pas changee"); sys.exit(1)

t = io.StringIO(newline=""); w = csv.DictWriter(t, fieldnames=["Nom", "Code", "Paquet", "Fichier", "Taille"]); w.writeheader(); w.writerows(lignes)
if t.getvalue() != ancien: chaine.ecrire(INDEX, t.getvalue(), "utf-8-sig")
garde = {r["Fichier"].lower() for r in lignes}
for r in csv.DictReader(io.StringIO(ancien, newline="")):                            # voiture renommée depuis la dernière fois : son ancienne image
    if (r.get("Fichier") or "").lower() not in garde and re.fullmatch(r'[^<>:"/\\|?*]+\.png', r.get("Fichier") or ""): chaine.effacer(os.path.join(OUT, r["Fichier"]))

# planches : 6 colonnes x 4 lignes, nom + code sous chaque voiture
TW, TH, LB, COLS, ROWS = 230, 230, 46, 6, 4; par = COLS * ROWS; nb = math.ceil(len(lignes) / par)
planches = ["Planche %d sur %d.png" % (p + 1, nb) for p in range(nb)]
if refaites or t.getvalue() != ancien or not all(os.path.isfile(os.path.join(OUT, p)) for p in planches):
    try: font = ImageFont.truetype("arial.ttf", 15); fonts = ImageFont.truetype("arial.ttf", 13)
    except Exception: font = fonts = ImageFont.load_default()
    for k, p in enumerate(planches):
        sheet = Image.new("RGB", (COLS * TW, ROWS * (TH + LB)), (14, 15, 19)); dr = ImageDraw.Draw(sheet)
        for i, r in enumerate(lignes[k * par:(k + 1) * par]):
            cx, cy = (i % COLS) * TW, (i // COLS) * (TH + LB)
            with Image.open(os.path.join(OUT, r["Fichier"])) as im: im = im.convert("RGB")
            im.thumbnail((TW - 8, TH - 8)); sheet.paste(im, (cx + (TW - im.width) // 2, cy + 4))
            dr.text((cx + 6, cy + TH + 2), (r["Nom"] or "?")[:30], font=font, fill=(235, 235, 240)); dr.text((cx + 6, cy + TH + 22), r["Code"][:34], font=fonts, fill=(130, 190, 255))
        poser(sheet, os.path.join(OUT, p))
    for x in os.listdir(OUT):
        if re.fullmatch(r"Planche \d+ sur \d+\.png", x) and x not in planches: chaine.effacer(os.path.join(OUT, x))
nom_ok = sum(1 for r in lignes if r["Nom"])
print("voitures :", len(lignes), "| avec nom :", nom_ok, "| sans nom (voitures recentes) :", len(lignes) - nom_ok, "| images refaites :", refaites, "| planches :", nb)
