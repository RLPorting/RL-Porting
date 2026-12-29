"""Décalcomanies des voitures (mode léger : rien n'est exporté d'avance).
    python -I lote_decals.py <dossier_voitures> [code ...]             liste des décals de chaque voiture (decals.json) et leurs vignettes officielles ; --force : refaite même si elle est à jour
    python -I lote_decals.py <dossier_voitures> --decal=N <code>       l'image du décal choisi (decal_000N.png), au moment de l'envoi
    python -I lote_decals.py <dossier_voitures> --equipes              seulement la liste des décals d'équipes, communs à toutes les voitures
Rattachement : paquets « skin_<code sans tier>_*_SF.upk » + décals de items.json dont le nom commence par « <Nom de la voiture>: »."""
import concurrent.futures as cf, csv, json, os, re, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chaine, decals_sans_cle, decals_universelles, decals_voiture
BASE = os.environ.get("RL_TOOLS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RL = os.environ.get("RL_COOKED", r"C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole")
MINIA = os.environ.get("RL_MINIATURES", os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "Miniatures"))
DEC, EXP, EXP_ICO = BASE + r"\decrypte_decals", BASE + r"\export_decals", BASE + r"\export_decals_icones"
BELOW = 0x00004000

args = sys.argv[1:]; sortie = args.pop(0); force = "--force" in args; codes = [a for a in args if not a.startswith("--")]
DECAL_N = int(next((a.split("=", 1)[1] for a in args if a.startswith("--decal=")), "0") or 0)     # seulement ce décal
os.makedirs(EXP, exist_ok=True); os.makedirs(EXP_ICO, exist_ok=True)

def run(cmd, env=None, timeout=1800, cwd=None):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, cwd=cwd, creationflags=BELOW, encoding="utf-8", errors="replace")

dispo = {f.lower(): f for f in os.listdir(RL)}
skins_all = [f for f in dispo.values() if f.lower().startswith("skin_") and f.lower().endswith("_sf.upk") and not f.lower().endswith("_t_sf.upk")]
with open(BASE + r"\telechargements\items.json", encoding="utf-8-sig") as _f: items = json.load(_f)["Items"]
noms_decal = {i["AssetPackage"].lower().replace("_sf.upk", ""): {"nom": i["Product"], "qualite": i.get("Quality", "")} for i in items if i.get("Slot") == "Decal"}
par_voiture = {}
for pk, info in noms_decal.items():
    if ": " in info["nom"]: par_voiture.setdefault(info["nom"].split(": ", 1)[0].strip().lower(), []).append(pk)
chaine.lier_tfc(DEC)

def liste_equipes():
    """décals d'équipes, communs à toutes les voitures (2026-12-28) : liste et vignettes refaites seulement si le jeu ou les clés ont changé"""
    try: return decals_universelles.assurer(BASE, RL, run, DEC, EXP_ICO)
    except Exception as e: print("décals d'équipes : liste impossible (%s)" % e, flush=True); return 0
EQUIPE = DECAL_N >= decals_universelles.PREMIER
if not DECAL_N or EQUIPE: nb_eq = liste_equipes()
if "--equipes" in args: print("décals d'équipes : %d" % nb_eq, flush=True); sys.exit(0)

def base_et_tier(code):
    m = re.search(r"(?i)_?(?:tier|t)_?(\d+)$", code)          # 2026-12-24 : « Melon_Tier_02 » (Mudcat G1, GXT) n'était pas reconnu : aucun décal
    tier = int(m.group(1)) if m else 0
    base = re.sub(r"(?i)_?(?:tier|t)_?\d+$", "", code)
    return base.lower(), tier

def version_liste(ddec):
    """0 = pas de liste ; 1 = ancienne (seulement les décals déjà fabriqués) ; 2 = tous les skins + vignettes (mode léger)"""
    try: return int(json.load(open(os.path.join(ddec, "decals.json"), encoding="utf-8")).get("version", 1))
    except Exception: return 0

def paquets_de(code, nom, base):
    """paquets du jeu qui sont des décals de cette voiture"""
    pk = {f for f in skins_all if f.lower().startswith(("skin_%s_" % base, "skin_%s_" % code.lower()))}      # code entier : « skin_ryzarevt1_… » (2026-12-24)
    return sorted(pk | {dispo[p + "_sf.upk"] for p in par_voiture.get(nom.lower(), []) if (p + "_sf.upk") in dispo and "_t_sf" not in p}, key=str.lower)
def numeros(ddec):
    """{paquet: numéro} de la liste déjà faite (version 2), sinon {}"""
    try: d = json.load(open(os.path.join(ddec, "decals.json"), encoding="utf-8")); return {x["paquet"].lower(): int(x["n"]) for x in d["decals"]} if int(d.get("version", 1)) >= 2 else {}
    except Exception: return {}
def a_ajouter(ddec, code, nom):
    """vrai si le jeu a de nouveaux décals pour cette voiture depuis sa liste"""
    n = numeros(ddec); return any(os.path.splitext(p)[0].lower() not in n for p in paquets_de(code, nom, base_et_tier(code)[0]))

def un_decal(code, ddec, st):
    """l'image d'un seul décal, celui demandé à l'envoi (2026-11-24) -> état"""
    dj = {"decals": decals_universelles.liste(BASE)} if EQUIPE else json.load(open(os.path.join(ddec, "decals.json"), encoding="utf-8"))
    place = decals_universelles.connaitre(BASE, RL, code, run, DEC) if EQUIPE else None
    e_ = next((x for x in dj.get("decals", []) if int(x["n"]) == DECAL_N), None)
    if e_ is None: return "decal %d inconnu" % DECAL_N
    if EQUIPE and not (place and place[6]): return "le jeu n'accepte pas ce décal sur cette voiture"
    pq = dispo.get((e_["paquet"] + ".upk").lower())
    if not pq: return "paquet absent du jeu"
    ed = os.path.join(EXP, os.path.splitext(pq)[0])
    with chaine.Seul("decals"):                                                     # une voiture qui se fabrique en même temps emprunte parfois ce même skin (Lightning McQueen, 2026-12-29)
        try:
            chaine.effacer(ed); rate = chaine.ouvrir(DEC, [pq]).get(pq)
            if rate: return rate
            for _ in (1, 2):
                if chaine.umodel(DEC, EXP, pq, *chaine.IMAGES): break
            if not os.path.isdir(ed): return "export impossible"
            if EQUIPE: kind, raison = decals_universelles.fabriquer(BASE, code, DECAL_N, ddec, ed, place)
            else: kind, raison = decals_voiture.fabriquer_un(base_et_tier(code)[1], ddec, ed, DECAL_N)
        finally: chaine.effacer(ed); chaine.effacer(os.path.join(DEC, pq))
    st.update(decal=DECAL_N, type=kind); return "ok" if kind else "pas de dessin : %s" % raison

def ecrire_liste(ddec, code, tier, decals): chaine.ecrire_json(os.path.join(ddec, "decals.json"), {"code": code, "tier": tier, "taille": 1024, "version": 2, "decals": decals, "ignores": []})

def vignettes_du_jeu(paquets):
    """icône officielle de chaque skin (skin_x_T_SF.upk -> *_TThumbnail.tga, petite, gardée en cache) -> {paquet sans .upk: chemin}"""
    t_pk = [(p, dispo[p.lower().replace("_sf.upk", "_t_sf.upk")]) for p in paquets if p.lower().replace("_sf.upk", "_t_sf.upk") in dispo]
    faire = [t for _, t in t_pk if not os.path.isdir(os.path.join(EXP_ICO, os.path.splitext(t)[0]))]
    try:
        rates = chaine.ouvrir_lots(DEC, faire)
        chaine.exporter_lots(DEC, EXP_ICO, [t for t in faire if t not in rates], *chaine.IMAGES)
    finally:
        for t in faire: chaine.effacer(os.path.join(DEC, t))                        # icônes sorties : les paquets ouverts ne servent plus
    icones = {}
    for p, t in t_pk:
        d = os.path.join(EXP_ICO, os.path.splitext(t)[0], "Texture2D")
        tg = [f for f in (os.listdir(d) if os.path.isdir(d) else []) if "thumb" in f.lower() and f.lower().endswith(".tga")]
        if tg: icones[os.path.splitext(p)[0]] = os.path.join(d, min(tg, key=lambda f: ("tthumbnail" not in f.lower(), f.lower())))
    return icones

def _mini(t):
    ico, dest = t
    if ico:
        try: decals_voiture.icone_vers_mini(ico, dest); return True
        except Exception: pass
    decals_voiture.Image.new("RGB", (160, 160), (26, 29, 36)).save(dest); return False

def faire_liste(code, nom, ddec, st):
    """liste + vignettes : aucun skin exporté -> état"""
    base, tier = base_et_tier(code); pk = paquets_de(code, nom, base); avant = numeros(ddec)      # les décals déjà numérotés gardent leur numéro, les nouveaux du jeu suivent (2026-12-28)
    pk.sort(key=lambda p: avant.get(os.path.splitext(p)[0].lower(), 10 ** 6))
    place = decals_universelles.connaitre(BASE, RL, code, run, DEC)                 # voiture sortie après la table : lue une fois
    if not pk:                                                                      # rien à elle, mais elle accepte les décals d'équipes : liste vide, pour que Blender la connaisse
        if place and place[6]: os.makedirs(ddec, exist_ok=True); ecrire_liste(ddec, code, tier, [])
        return "aucun skin"
    icones = vignettes_du_jeu(pk); os.makedirs(os.path.join(ddec, "mini"), exist_ok=True)
    for f_ in os.listdir(ddec):
        if re.match(r"decal_[0-8]\d+\.png$", f_): os.remove(os.path.join(ddec, f_))
    numero = [avant.get(os.path.splitext(p)[0].lower()) for p in pk]; k_ = max([x for x in numero if x] + [0]); index = []; minis = []
    for i_, x in enumerate(numero):
        if not x: k_ += 1; numero[i_] = k_
    for n_, p in zip(numero, pk):
        pq = os.path.splitext(p)[0]; info = noms_decal.get(pq.lower().replace("_sf", ""))
        ql = info.get("qualite", "") if info else ""
        minis.append((icones.get(pq), os.path.join(ddec, "mini", "decal_%04d.png" % n_)))
        index.append({"n": n_, "nom": info["nom"] if info else pq.replace("_SF", ""), "qualite": decals_voiture.QUALITE.get(ql, ql), "paquet": pq, "type": "", "icone": False})
    oks = [_mini(minis[0])]                                                         # la première seule, pour que PIL charge ses modules une fois ; les autres en parallèle (2026-12-05)
    with cf.ThreadPoolExecutor(2 if os.environ.get("RL_WORKERS") == "1" else 4) as ex: oks += list(ex.map(_mini, minis[1:]))
    for e_, ok_ in zip(index, oks): e_["icone"] = ok_
    try: decals_sans_cle.marquer(index, None, code)                                 # jamais sortis / animés masqués, noms de code rendus lisibles (2026-12-06)
    except Exception as e: print("tri des décals impossible :", e, flush=True)
    ecrire_liste(ddec, code, tier, index); st.update(paquets=len(pk), decals=len(index)); return "ok"

rap = open(BASE + r"\lote_decals_rapport.jsonl", "a", encoding="utf-8")
with open(MINIA + r"\Index des voitures.csv", encoding="utf-8-sig") as _f: rows = list(csv.DictReader(_f))
if codes: rows = [r for r in rows if r["Code"] in codes]
for r in rows:
    code, nom = r["Code"], (r["Nom"] or "(sans nom) " + r["Code"])
    label = re.sub(r'[<>:"/\\|?*]', "", "%s (%s)" % (nom, code)).replace("[", "(").replace("]", ")")
    ddec = os.path.join(sortie, label, "decals"); st = {"code": code, "nom": nom, "t": time.strftime("%H:%M:%S")}; t0 = time.time()
    try:
        if DECAL_N: st["etat"] = un_decal(code, ddec, st)
        elif not force and version_liste(ddec) >= 2 and not a_ajouter(ddec, code, nom): st["etat"] = "deja fait"
        else: st["etat"] = faire_liste(code, nom, ddec, st)
    except subprocess.TimeoutExpired: st["etat"] = "trop long"
    except Exception as e: st["etat"] = "exception: %s" % " ".join(str(e).split())[:150]
    st["sec"] = round(time.time() - t0, 1)
    rap.write(json.dumps(st, ensure_ascii=False) + "\n"); rap.flush()
    print(label, "->", st.get("etat"), st.get("decals", ""), "(%ss)" % st["sec"], flush=True)
rap.close()
