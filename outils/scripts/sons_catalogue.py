"""Catalogue des sons de Rocket League (moteurs, hymnes) : relie les objets du jeu (items.json) à leurs banques Wwise (.bnk).
    python -I sons_catalogue.py <CookedPCConsole> <items.json> <sortie.json>
Moteurs : « EngineAudio_<X>_SF » -> SFX_Motor_<X> ou SFX_REV_<X> (suffixes _OE / _REV retirés).
Boosts  : « Boost_<X>_SF » -> SFX_Boost_<X>.
Explosions de but : « Explosion_<X>_SF » -> SFX_GoalExplosion_<X>.
Tout le reste : Musiques (MX_), Ambiances & voix (SFX_AMB/BG, VO_), Effets de jeu (autres SFX_).
Hymnes  : « ...Anthem_<titre> » -> MX_Anthem_<titre>.
Les banques sans objet correspondant sont gardées sous leur propre nom (rien n'est perdu). Utilisé par l'app RL Porting."""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sons_bnk import lire_bnk, disponible


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def construire(jeu, items_json):
    banques = {}
    for f in os.listdir(jeu):
        if f.lower().endswith(".bnk"):
            banques[norm(f[:-4])] = f[:-4]
    try:
        items = json.load(open(items_json, encoding="utf-8-sig"))["Items"]
    except Exception:
        items = []
    out = {"moteurs": [], "hymnes": [], "boosts": [], "explosions": [], "musiques": [], "ambiances": [], "effets": []}
    pris = set()

    def ajouter(cat, banque, nom, qualite):
        if banque in pris:
            return
        if not nom or nom.startswith("?"):                    # nom non traduit dans items.json (« ?INT?Products... ») : nom de la banque
            nom = re.sub(r"^(SFX_(Motor|REV|Boost|GoalExplosio?in|GoalExplosion|AMB|Amb|BG)_|MX_Anthem_|MX_|VO_|SFX_)", "", banque, flags=re.I).replace("_", " ")
        try:
            info = lire_bnk(os.path.join(jeu, banque + ".bnk"))
        except Exception:
            return
        n = sum(1 for w in info["sons"] if disponible(info, w, jeu))
        if not n:
            return
        pris.add(banque)
        out[cat].append({"code": banque, "nom": nom, "qualite": qualite, "n": n})

    for it in items:
        slot = it.get("Slot")
        if slot == "Engine Audio":
            x = re.sub(r"^EngineAudio_|_SF\.upk$|\.upk$", "", it.get("AssetPackage", ""), flags=re.I)
            base = re.sub(r"_(OE|REV)$", "", x, flags=re.I)
            for c in ("SFX_Motor_" + base, "SFX_REV_" + base, "SFX_Motor_" + x, "SFX_REV_" + x):
                b = banques.get(norm(c))
                if b:
                    ajouter("moteurs", b, it.get("Product") or base, it.get("Quality", "")); break
        elif slot == "Rocket Boost":                        # « Boost_<X>_SF » -> SFX_Boost_<X>
            x = re.sub(r"^Boost_|_SF\.upk$|\.upk$", "", it.get("AssetPackage", ""), flags=re.I)
            b = banques.get(norm("SFX_Boost_" + x))
            if b:
                ajouter("boosts", b, it.get("Product") or x, it.get("Quality", ""))
        elif slot == "Goal Explosion":                      # « Explosion_<X>_SF » -> SFX_GoalExplosion_<X> (parfois « Explosioin »)
            x = re.sub(r"^Explosion_|_SF\.upk$|\.upk$", "", it.get("AssetPackage", ""), flags=re.I)
            b = banques.get(norm("SFX_GoalExplosion_" + x)) or banques.get(norm("SFX_GoalExplosioin_" + x))
            if b:
                ajouter("explosions", b, it.get("Product") or x, it.get("Quality", ""))
        elif slot == "Player Anthem":
            t = it.get("AssetPath", "").split(".")[-1]
            t = re.sub(r"^Anthem_", "", t, flags=re.I)
            b = banques.get(norm("MX_Anthem_" + t))
            if b:
                ajouter("hymnes", b, it.get("Product") or t, it.get("Quality", ""))
    for k, b in sorted(banques.items()):                       # banques sans objet : sous leur nom
        if b in pris:
            continue
        if b.lower().startswith("mx_anthem_"):
            ajouter("hymnes", b, re.sub(r"_", " ", b[10:]), "")
        elif b.lower().startswith("sfx_boost_"):
            ajouter("boosts", b, "", "")
        elif re.match(r"sfx_(motor|rev)_", b, re.I):
            ajouter("moteurs", b, "", "")
        elif re.match(r"sfx_goalexplosi", b, re.I):
            ajouter("explosions", b, "", "")
        elif re.match(r"mx_", b, re.I):                       # bandes-son, musiques des maps, menus
            ajouter("musiques", b, "", "")
        elif re.match(r"(sfx_(amb|bg)|vo_)", b, re.I):        # ambiances des stades, foules, commentateur
            ajouter("ambiances", b, "", "")
        else:                                                 # balle, voiture, impacts, modes de jeu, interface...
            ajouter("effets", b, "", "")
    for cat in out:
        out[cat].sort(key=lambda e: e["nom"].lower())
    return out


if __name__ == "__main__":
    jeu, items_json, sortie = sys.argv[1:4]
    c = construire(jeu, items_json)
    json.dump(c, open(sortie, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print("SONS_OK " + " ".join("%s %d" % (k, len(v)) for k, v in c.items()))
