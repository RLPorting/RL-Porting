"""Miniatures des voitures Rocket League (equivalent du dossier « Miniatures » des voitures Fortnite).
Entree : export_icones\<Body_X_T_SF>\Texture2D\*_TThumbnail.tga (UModel). Sortie : <depot>\\Miniatures
  « Nom (code).png » + « Index des voitures.csv » + « Planche N sur M.png » (nom + code sous chaque voiture)
  + sous-dossier « Decalcomanies premium » (icones des skins premium de chaque voiture)."""
import sys, os, re, json, csv, glob, math
BASE = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, BASE + r"\pylibs")
from PIL import Image, ImageDraw, ImageFont

EXP = BASE + r"\export_icones"
OUT = os.environ.get("RL_MINIATURES", os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "Miniatures"))
os.makedirs(OUT, exist_ok=True); os.makedirs(OUT + r"\Decalcomanies premium", exist_ok=True)

items = json.load(open(BASE + r"\telechargements\items.json", encoding="utf-8"))["Items"]
noms = {}
for it in items:
    if it.get("Slot") == "Body":
        noms[it["AssetPackage"].lower().replace("_sf.upk", "")] = it["Product"]

# objets « mystere » presents dans les fichiers comme des corps de voiture mais qui n'en sont pas (caisses, cadeaux, recompenses)
NON_VOITURE = re.compile(r"^(giftbox_|rocketpass_|genericmystery$)", re.I)

# on repart d'un dossier propre : anciennes vignettes et planches (celles que ce script genere) supprimees
for _f in os.listdir(OUT):
    if _f.lower().endswith(".png") and os.path.isfile(os.path.join(OUT, _f)):
        os.remove(os.path.join(OUT, _f))

def propre(s):
    s = re.sub(r'[<>:"/\\|?*]', "", s).replace("[", "(").replace("]", ")")
    return s.strip()

def vers_rgb(im, fond=(24, 26, 32)):
    im = im.convert("RGBA"); bg = Image.new("RGBA", im.size, fond + (255,)); bg.alpha_composite(im); return bg.convert("RGB")

lignes = []
for f in sorted(glob.glob(EXP + r"\*\Texture2D\*_TThumbnail.tga")):
    stem = os.path.splitext(os.path.basename(f))[0]
    pkg = os.path.basename(os.path.dirname(os.path.dirname(f)))          # ex. Body_AA_T_SF
    im = Image.open(f)
    if stem.lower().startswith("body_") and "_dev_" not in stem.lower():
        code = stem[len("Body_"):-len("_TThumbnail")]
        if NON_VOITURE.match(code): continue
        nom = noms.get("body_" + code.lower(), None)
        etiquette = nom or ("(sans nom) " + code)
        fn = "%s (%s).png" % (propre(etiquette), code)
        vers_rgb(im).save(os.path.join(OUT, fn))
        lignes.append({"Nom": nom or "", "Code": code, "Paquet": pkg, "Fichier": fn, "Taille": "%dx%d" % im.size})
    elif stem.lower().startswith("skin_"):
        dossier = OUT + r"\Decalcomanies premium\\" + propre(pkg.replace("_T_SF", ""))
        os.makedirs(dossier, exist_ok=True)
        vers_rgb(im).save(os.path.join(dossier, propre(stem) + ".png"))

lignes.sort(key=lambda r: (r["Nom"] or "~" + r["Code"]).lower())
with open(OUT + r"\Index des voitures.csv", "w", newline="", encoding="utf-8-sig") as fh:
    w = csv.DictWriter(fh, fieldnames=["Nom", "Code", "Paquet", "Fichier", "Taille"]); w.writeheader(); w.writerows(lignes)

# planches : 6 colonnes x 4 lignes, nom + code sous chaque voiture
TW, TH, LB, COLS, ROWS = 230, 230, 46, 6, 4
try: font = ImageFont.truetype("arial.ttf", 15); fonts = ImageFont.truetype("arial.ttf", 13)
except Exception: font = fonts = ImageFont.load_default()
par = COLS * ROWS; nb = math.ceil(len(lignes) / par)
for p in range(nb):
    sheet = Image.new("RGB", (COLS * TW, ROWS * (TH + LB)), (14, 15, 19)); dr = ImageDraw.Draw(sheet)
    for i, r in enumerate(lignes[p * par:(p + 1) * par]):
        cx, cy = (i % COLS) * TW, (i // COLS) * (TH + LB)
        im = Image.open(os.path.join(OUT, r["Fichier"])).convert("RGB"); im.thumbnail((TW - 8, TH - 8))
        sheet.paste(im, (cx + (TW - im.width) // 2, cy + 4))
        dr.text((cx + 6, cy + TH + 2), (r["Nom"] or "?")[:30], font=font, fill=(235, 235, 240))
        dr.text((cx + 6, cy + TH + 22), r["Code"][:34], font=fonts, fill=(130, 190, 255))
    sheet.save(OUT + r"\Planche %d sur %d.png" % (p + 1, nb))
nom_ok = sum(1 for r in lignes if r["Nom"])
print("voitures :", len(lignes), "| avec nom :", nom_ok, "| sans nom (voitures recentes) :", len(lignes) - nom_ok, "| planches :", nb)
