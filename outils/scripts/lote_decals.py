"""Pilote des DECALCOMANIES : pour chaque voiture deja construite, trouve ses packages skin, les decrypte, les exporte (UModel),
les convertit (decals_voiture.py -> <voiture>\\decals\\decal_0001.png... + decals.json + mini\\), puis reconstruit le .blend de la voiture
(lote.py --force) pour qu'il ait son emplacement de decalcomanie. Reprend la ou il s'est arrete (saute les voitures dont decals.json existe).
    python -I lote_decals.py <dossier_voitures> [--force] [code1 code2 ...]
Rattachement : packages « skin_<code sans tier>_*_SF.upk » + decals de items.json dont le nom commence par « <Nom de la voiture>: »."""
import csv, os, sys, json, re, subprocess, time
def _lier_tfc(src, dst):
    """textures pleine resolution (Textures*.tfc du jeu) : lien physique (meme disque), sinon lien symbolique, sinon copie (disques differents : ~21 Go, une seule fois).
    Sans elles UModel n'exporte que les petites versions des textures (balles, roues et voitures floues, normales plates)."""
    import shutil
    for f in (os.link, os.symlink):
        try: f(src, dst); return
        except Exception: pass
    print("textures pleine resolution : copie de %s (%d Mo), une seule fois..." % (os.path.basename(src), os.path.getsize(src) >> 20), flush=True)
    try: shutil.copyfile(src, dst + ".part"); os.replace(dst + ".part", dst)
    except Exception as e: print("textures pleine resolution indisponibles (%s : %s)" % (os.path.basename(src), e), flush=True)
BASE = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RL = os.environ.get("RL_COOKED", r"C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole")
PY = os.environ.get("RL_PYTHON", sys.executable)
MINIA = os.environ.get("RL_MINIATURES", os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "Miniatures"))
DEC, EXP = BASE + r"\decrypte_decals", BASE + r"\export_decals"
BELOW = 0x00004000
sys.path.insert(0, BASE + r"\scripts")
import decals_voiture

args = sys.argv[1:]; sortie = args.pop(0); force = "--force" in args; codes = [a for a in args if not a.startswith("--")]
AVANT = "--avant-construction" in args      # appelé par lote.py juste avant de construire la voiture : elle n'existe pas encore, et lote.py la construit ensuite
os.makedirs(DEC, exist_ok=True); os.makedirs(EXP, exist_ok=True)

def run(cmd, env=None, timeout=1800):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, creationflags=BELOW, encoding="utf-8", errors="replace")

dispo = {f.lower(): f for f in os.listdir(RL)}
skins_all = [f for f in dispo.values() if f.lower().startswith("skin_") and f.lower().endswith("_sf.upk") and not f.lower().endswith("_t_sf.upk")]
items = json.load(open(BASE + r"\telechargements\items.json", encoding="utf-8"))["Items"]
noms_decal = {i["AssetPackage"].lower().replace("_sf.upk", ""): {"nom": i["Product"], "qualite": i.get("Quality", "")} for i in items if i.get("Slot") == "Decal"}
par_voiture = {}
for pk, info in noms_decal.items():
    if ": " in info["nom"]: par_voiture.setdefault(info["nom"].split(": ", 1)[0].strip().lower(), []).append(pk)
EXP_ICO = BASE + r"\export_decals_icones"; os.makedirs(EXP_ICO, exist_ok=True)

for tfc in [f for f in os.listdir(RL) if f.lower().startswith("textures") and f.lower().endswith(".tfc")]:
    t = os.path.join(DEC, tfc)
    if os.path.exists(t) and not os.path.samefile(t, os.path.join(RL, tfc)):  # recréé si le jeu a été mis à jour (sinon lien vers l'ancienne version)
        try: os.remove(t)
        except OSError: pass
    if not os.path.exists(t):
        _lier_tfc(os.path.join(RL, tfc), t)

def base_et_tier(code):
    m = re.search(r"(?i)_?(?:t|tier)(\d+)$", code)
    tier = int(m.group(1)) if m else 0
    base = re.sub(r"(?i)_?(?:t|tier)\d+$", "", code)
    return base.lower(), tier

rap = open(BASE + r"\lote_decals_rapport.jsonl", "a", encoding="utf-8")
rows = list(csv.DictReader(open(MINIA + r"\Index des voitures.csv", encoding="utf-8-sig")))
if codes: rows = [r for r in rows if r["Code"] in codes]
for r in rows:
    code, nom = r["Code"], (r["Nom"] or "(sans nom) " + r["Code"])
    label = re.sub(r'[<>:"/\\|?*]', "", "%s (%s)" % (nom, code)).replace("[", "(").replace("]", ")")
    dossier = os.path.join(sortie, label); blend = os.path.join(dossier, label + ".blend"); ddec = os.path.join(dossier, "decals")
    st = {"code": code, "nom": nom, "t": time.strftime("%H:%M:%S")}; t0 = time.time()
    try:
        if not os.path.exists(blend) and not AVANT: continue                      # la voiture n'est pas construite
        if os.path.exists(os.path.join(ddec, "decals.json")) and not force: st["etat"] = "deja fait"
        else:
            base, tier = base_et_tier(code)
            pk = {f for f in skins_all if f.lower().startswith("skin_%s_" % base)}
            pk |= {dispo[p + "_sf.upk"] for p in par_voiture.get(nom.lower(), []) if (p + "_sf.upk") in dispo and "_t_sf" not in p}
            pk = sorted(pk, key=str.lower)
            if not pk: st["etat"] = "aucun skin"
            else:
                a_decrypter = [p for p in pk if not os.path.exists(os.path.join(DEC, p))]
                for i in range(0, len(a_decrypter), 120):
                    run([PY, "-I", BASE + r"\scripts\unpack_rl.py"] + a_decrypter[i:i + 120], env=dict(os.environ, RL_OUT=DEC, RL_TOOLS=BASE, RL_COOKED=RL))
                exports, sans_cle = [], 0
                for p in pk:
                    if not os.path.exists(os.path.join(DEC, p)): sans_cle += 1; continue
                    ed = os.path.join(EXP, os.path.splitext(p)[0])
                    if not os.path.isdir(os.path.join(ed, "MaterialInstanceConstant")) and not os.path.isdir(os.path.join(ed, "Texture2D")):
                        run([BASE + r"\umodel\umodel_64.exe", "-game=rocketleague", "-path=" + DEC, "-out=" + EXP, "-export", "-nomesh", "-nostat", "-noanim", "-nolightmap", p])
                    if os.path.isdir(ed): exports.append(ed)
                # icones officielles du jeu : skin_x_T_SF.upk -> *_TThumbnail.tga
                icones = {}
                t_pk = [(p, p.replace("_SF.upk", "_T_SF.upk")) for p in pk]
                t_pk = [(p, dispo[t.lower()]) for p, t in t_pk if t.lower() in dispo]
                a_dec_t = [t for p, t in t_pk if not os.path.exists(os.path.join(DEC, t))]
                for i in range(0, len(a_dec_t), 120):
                    run([PY, "-I", BASE + r"\scripts\unpack_rl.py"] + a_dec_t[i:i + 120], env=dict(os.environ, RL_OUT=DEC, RL_TOOLS=BASE, RL_COOKED=RL))
                for p, t in t_pk:
                    if not os.path.exists(os.path.join(DEC, t)): continue
                    et = os.path.join(EXP_ICO, os.path.splitext(t)[0])
                    if not os.path.isdir(et):
                        run([BASE + r"\umodel\umodel_64.exe", "-game=rocketleague", "-path=" + DEC, "-out=" + EXP_ICO, "-export", "-nomesh", "-nostat", "-noanim", "-nolightmap", t])
                    tg = [f for f in (os.listdir(os.path.join(et, "Texture2D")) if os.path.isdir(os.path.join(et, "Texture2D")) else []) if "thumb" in f.lower() and f.lower().endswith(".tga")]
                    tg.sort(key=lambda f: (0 if "tthumbnail" in f.lower() else 1, f.lower()))
                    if tg: icones[os.path.splitext(p)[0]] = os.path.join(et, "Texture2D", tg[0])
                idx, ign = decals_voiture.fabriquer(code, tier, ddec, exports, 1024, noms_decal, icones)
                import shutil as _shutil                                   # mode léger (2026-11-24) : exports et paquets déchiffrés des skins supprimés
                for ed_ in exports: _shutil.rmtree(ed_, ignore_errors=True)
                for p_ in pk:
                    try: os.remove(os.path.join(DEC, p_))
                    except OSError: pass
                st.update(etat="ok", paquets=len(pk), sans_cle=sans_cle, decals=len(idx), ignores=len(ign))
                if idx and not AVANT:                                              # reconstruire le .blend avec l'emplacement de decalcomanie
                    run([PY, "-I", BASE + r"\scripts\lote.py", sortie, "--force", code])
    except Exception as e:
        st["etat"] = "exception: %s" % str(e)[:150]
    st["sec"] = round(time.time() - t0, 1)
    rap.write(json.dumps(st, ensure_ascii=False) + "\n"); rap.flush()
    print(label, "->", st.get("etat"), st.get("decals", ""), "(%ss)" % st["sec"], flush=True)
