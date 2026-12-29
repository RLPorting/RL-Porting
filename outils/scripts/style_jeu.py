"""python -I style_jeu.py <dossier> : les quelques images des menus de Rocket League qui habillent l'appli (boutons, onglets, fond de l'accueil), lues dans le jeu installé sur ce PC.
Aucune n'est livrée avec l'appli : sans le jeu ou sans UModel, la page garde un habillage simple. Le dossier de travail est effacé à la fin."""
import os, shutil, struct, subprocess, sys
ICI = os.path.dirname(os.path.abspath(__file__)); BASE = os.environ.get("RL_TOOLS") or os.path.dirname(ICI); JEU = os.environ.get("RL_COOKED", ""); BAS = 0x4000
sys.path[:0] = [ICI, os.path.join(BASE, "pylibs")]
BOUTONS = {"GFX_MainMenu_SF": {"honeycomb_pattern": "hexa", "navigation_bg": "nav", "nav_button_normal": "n1", "nav_button_pass": "n2", "nav_button_press": "n3", "start_game_button": "o1", "start_game_button_pass": "o2"},
           "GFxShell_SF": {"left_chevron": "chev"}, "GFX_PlayMenuV4_SF": {"TileButton_Over": "case", "playMenuCard_SelectFocus_small": "carte"}}
CARTES = {"EuroStadium_P_MapImage_SF": ("fond", (2048, 1024), 88), "FNI_Stadium_P_MapImage_SF": ("nouv", (640, 320), 86)}
FICHIERS = [n + ".png" for L in BOUTONS.values() for n in L.values()] + [n + ".jpg" for n, _, _ in CARTES.values()]


def faire(dossier):
    from PIL import Image
    if all(os.path.isfile(os.path.join(dossier, f)) for f in FICHIERS): return 0
    la = {f.lower(): f for f in os.listdir(JEU)}; P = [la[p.lower() + ".upk"] for p in (*BOUTONS, *CARTES) if p.lower() + ".upk" in la]; T = os.path.join(BASE, "decrypte_style"); n = 0
    os.makedirs(dossier, exist_ok=True); shutil.rmtree(T, ignore_errors=True); os.makedirs(T)
    def garder(im, nom, **k):
        so = os.path.join(dossier, nom); im.save(so + ".neuf", "PNG" if nom.endswith(".png") else "JPEG", **k); os.replace(so + ".neuf", so)
    try:
        subprocess.run([sys.executable, "-I", os.path.join(BASE, "scripts", "unpack_rl.py"), *P], env=dict(os.environ, RL_OUT=T, RL_COOKED=JEU, RL_TOOLS=BASE), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BAS, timeout=300)
        for p, noms in BOUTONS.items():
            subprocess.run([os.path.join(BASE, "umodel", "umodel_64.exe"), "-game=rocketleague", "-path=" + T, "-out=" + os.path.join(T, "exp"), "-export", *["-obj=" + x for x in noms], p + ".upk"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BAS, timeout=120, cwd=T)          # cwd : le journal d'UModel part avec le dossier de travail
            for x, so in noms.items():
                f = next((os.path.join(d, g) for d, _, L in os.walk(os.path.join(T, "exp", p)) for g in L if g.lower() in (x.lower() + ".tga", x.lower() + ".png")), None)
                if f: garder(Image.open(f).convert("RGBA"), so + ".png", optimize=True); n += 1
        for p, (so, taille, q) in CARTES.items():
            f = os.path.join(T, la.get(p.lower() + ".upk", "?"))
            if not os.path.isfile(f): continue
            b = open(f, "rb").read(); bc = 3 if b"PF_DXT5" in b else 1
            for w, h in ((2048, 1024), (1024, 512), (1024, 1024), (512, 512), (512, 256)):
                k = w * h if bc == 3 else w * h // 2; o = b.find(struct.pack("<2i", k, k))
                if o >= 0 and o + 8 + k <= len(b): garder(Image.frombytes("RGBA", (w, h), b[o + 8:o + 8 + k], "bcn", bc).convert("RGB").resize(taille, Image.LANCZOS), so + ".jpg", quality=q); n += 1; break
    finally: shutil.rmtree(T, ignore_errors=True)
    print("images des menus : %d sur %d" % (n, len(FICHIERS)), flush=True); return n


if __name__ == "__main__": faire(sys.argv[1])
