"""blender -b --factory-startup --python roues_placement.py -- <voiture.blend> <paquet .upk décrypté> [--essai]
Place les roues comme le jeu : taille UNIFORME (le rayon du jeu, sans étirement en largeur) et face INTÉRIEURE de la roue
sur l'os de roue (+ WheelMeshOffsetSide), la roue partant vers l'extérieur. Avec l'ancien centrage, disques et étriers
(qui sont dans la moitié extérieure de la roue dans le jeu) traversaient les rayons, et les jantes paraissaient trop larges.
Une seule fois par voiture (propriété « roues_placees » de la collection)."""
import bpy, os, sys
SC = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SC)
from inspecter_upk import Pkg

args = sys.argv[sys.argv.index("--") + 1:]
blend, upk = args[0], args[1]
essai = "--essai" in args
ECH = 0.01

axes = {"avant": {}, "arriere": {}}
pk = Pkg(upk)
for e in pk.exports:
    if e["classe"] == "ProductAsset_Body_TA":
        pr = {n: v for n, t, v in pk.props(e)}
        for cle, nom in (("FrontAxle", "avant"), ("BackAxle", "arriere")):
            if isinstance(pr.get(cle), list):
                axes[nom] = {n: v for n, t, v in pr[cle]}
        break

bpy.ops.wm.open_mainfile(filepath=blend)
coll = next(c for c in bpy.data.collections if c.asset_data is not None)
if coll.get("roues_placees"):
    print("PLACEMENT_DEJA"); sys.exit(0)
roues = [o for o in coll.objects if o.type == "MESH" and o.name.startswith("Roue_")]
if len(roues) != 4:
    print("PLACEMENT_KO pas 4 roues"); sys.exit(0)
xm = sum(o.location.x for o in roues) / 4
notes = []
for o in roues:
    A = axes["avant"] if o.location.x > xm else axes["arriere"]
    dec = float(A.get("WheelMeshOffsetSide") or 0.0) * ECH
    s = 1.0 if o.location.y > 0 else -1.0
    os_roue = abs(o.location.y) - dec                     # position de l'os de roue (la construction avait centré la roue sur os + décalage)
    ancien = (o.scale.y, abs(o.location.y))
    o.scale.y = o.scale.x                                 # taille uniforme, comme le jeu
    interieur = min(abs(o.location.y + o.scale.y * v.co.y) for v in o.data.vertices)
    o.location.y += s * ((os_roue + dec) - interieur)     # face intérieure sur l'os (+ décalage du jeu)
    notes.append("%s echY %.3f->%.3f centreY %.3f->%.3f" % (o.name, ancien[0], o.scale.y, ancien[1], abs(o.location.y)))
coll["roues_placees"] = True
print("PLACEMENT " + " | ".join(notes))
if not essai:
    bpy.ops.wm.save_mainfile()
print("PLACEMENT_OK")
