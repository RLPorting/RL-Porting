"""blender -b --factory-startup --python freins_groupes.py -- <voiture.blend> <dossier export du paquet> : ajoute le groupe « RL_Freins » (disques + etriers) a la caisse
d'une voiture DEJA construite, sans la reconstruire (les sommets du .blend suivent l'ordre des points du PSK)."""
import bpy, os, sys
SC = os.path.dirname(os.path.abspath(__file__))
exec(open(os.path.join(SC, "rl_voiture_auto.py"), encoding="utf-8").read())
blend, exp = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.open_mainfile(filepath=blend)
sk_dir = os.path.join(exp, "SkeletalMesh3")
cands = [f[:-4] for f in os.listdir(sk_dir) if f.endswith(".psk")]
def cle(s):
    mats = materiaux_du_sk(os.path.join(sk_dir, s + ".props.txt"))
    return (0 if mats else 1, 1 if "premium" in s.lower() else 0, s)
cands.sort(key=cle)
coll = next(c for c in bpy.data.collections if c.asset_data is not None)
body = next(o for o in coll.objects if o.type == "MESH" and not o.name.startswith("Roue_"))
P = lire_psk(os.path.join(sk_dir, cands[0] + ".psk"))[0]
if len(P) != len(body.data.vertices):
    print("FREINS_KO nombre de sommets different", len(P), len(body.data.vertices)); sys.exit(0)
n = marquer_freins(body, os.path.join(sk_dir, cands[0] + ".psk"))
bpy.ops.wm.save_mainfile()
print("FREINS_OK", n)
