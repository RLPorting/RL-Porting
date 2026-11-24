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
AVANT = "--avant-construction" in args
DECAL_N = int(next((a.split("=", 1)[1] for a in args if a.startswith("--decal=")), "0") or 0)     # mode léger : seulement ce décal      # appelé par lote.py juste avant de construire la voiture : elle n'existe pas encore, et lote.py la construit ensuite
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

def version_liste(ddec):
    """1 = ancienne liste (seulement les décals déjà fabriqués) ; 2 = liste de tous les skins + vignettes (mode léger)"""
    try: return int(json.load(open(os.path.join(ddec, "decals.json"), encoding="utf-8")).get("version", 1))
    except Exception: return 0

rap = open(BASE + r"\lote_decals_rapport.jsonl", "a", encoding="utf-8")
rows = list(csv.DictReader(open(MINIA + r"\Index des voitures.csv", encoding="utf-8-sig")))
if codes: rows = [r for r in rows if r["Code"] in codes]
for r in rows:
    code, nom = r["Code"], (r["Nom"] or "(sans nom) " + r["Code"])
    label = re.sub(r'[<>:"/\\|?*]', "", "%s (%s)" % (nom, code)).replace("[", "(").replace("]", ")")
    dossier = os.path.join(sortie, label); blend = os.path.join(dossier, label + ".blend"); ddec = os.path.join(dossier, "decals")
    st = {"code": code, "nom": nom, "t": time.strftime("%H:%M:%S")}; t0 = time.time()
    try:
        if DECAL_N:                                                                # un seul décal, celui demandé à l'envoi (mode léger, 2026-11-24)
            dj = json.load(open(os.path.join(ddec, "decals.json"), encoding="utf-8"))
            e_ = next((x for x in dj.get("decals", []) if int(x["n"]) == DECAL_N), None)
            if e_ is None: st["etat"] = "decal %d inconnu" % DECAL_N
            else:
                pq = dispo.get((e_["paquet"] + ".upk").lower())
                if not pq: st["etat"] = "paquet absent du jeu"
                else:
                    if not os.path.exists(os.path.join(DEC, pq)):
                        run([PY, "-I", BASE + r"\scripts\unpack_rl.py", pq], env=dict(os.environ, RL_OUT=DEC, RL_TOOLS=BASE, RL_COOKED=RL))
                    ed = os.path.join(EXP, os.path.splitext(pq)[0])
                    if os.path.exists(os.path.join(DEC, pq)) and not os.path.isdir(ed):
                        run([BASE + r"\umodel\umodel_64.exe", "-game=rocketleague", "-path=" + DEC, "-out=" + EXP, "-export", "-nomesh", "-nostat", "-noanim", "-nolightmap", pq])
                    base, tier = base_et_tier(code)
                    kind, raison = decals_voiture.fabriquer_un(tier, ddec, ed, DECAL_N) if os.path.isdir(ed) else (None, "export impossible (cle ?)")
                    import shutil as _shutil
                    _shutil.rmtree(ed, ignore_errors=True)
                    try: os.remove(os.path.join(DEC, pq))
                    except OSError: pass
                    st.update(etat="ok" if kind else "pas de dessin : %s" % raison, decal=DECAL_N, type=kind)
        elif os.path.exists(os.path.join(ddec, "decals.json")) and not force and version_liste(ddec) >= 2: st["etat"] = "deja fait"
        else:                                                                       # liste + vignettes seulement : aucun skin exporté
            base, tier = base_et_tier(code)
            pk = {f for f in skins_all if f.lower().startswith("skin_%s_" % base)}
            pk |= {dispo[p + "_sf.upk"] for p in par_voiture.get(nom.lower(), []) if (p + "_sf.upk") in dispo and "_t_sf" not in p}
            pk = sorted(pk, key=str.lower)
            if not pk: st["etat"] = "aucun skin"
            else:
                # icônes officielles du jeu : skin_x_T_SF.upk -> *_TThumbnail.tga (petites, gardées en cache)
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
                os.makedirs(os.path.join(ddec, "mini"), exist_ok=True)
                for f_ in os.listdir(ddec):
                    if re.match(r"decal_\d+\.png$", f_): os.remove(os.path.join(ddec, f_))
                index = []
                for n_, p in enumerate(pk, 1):
                    pq = os.path.splitext(p)[0]
                    info = noms_decal.get(pq.lower().replace("_sf", ""), pq.replace("_SF", ""))
                    nom_aff = info["nom"] if isinstance(info, dict) else info
                    ql = decals_voiture.QUALITE.get(info.get("qualite", ""), info.get("qualite", "")) if isinstance(info, dict) else ""
                    dest = os.path.join(ddec, "mini", "decal_%04d.png" % n_); ico = icones.get(pq)
                    ok_ico = False
                    if ico:
                        try: decals_voiture.icone_vers_mini(ico, dest); ok_ico = True
                        except Exception: pass
                    if not ok_ico:
                        decals_voiture.Image.new("RGB", (160, 160), (26, 29, 36)).save(dest)
                    index.append({"n": n_, "nom": nom_aff, "qualite": ql, "paquet": pq, "type": "", "icone": ok_ico})
                json.dump({"code": code, "tier": tier, "taille": 1024, "version": 2, "decals": index, "ignores": []},
                          open(os.path.join(ddec, "decals.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                st.update(etat="ok", paquets=len(pk), decals=len(index))
    except Exception as e:
        st["etat"] = "exception: %s" % str(e)[:150]
    st["sec"] = round(time.time() - t0, 1)
    rap.write(json.dumps(st, ensure_ascii=False) + "\n"); rap.flush()
    print(label, "->", st.get("etat"), st.get("decals", ""), "(%ss)" % st["sec"], flush=True)
