"""blender -b --factory-startup --python sockets_voitures.py -- <dossier Voitures> <dossier export_voitures>
Pour chaque voiture : lit AntennaSocket et HatSocket du mesh squelettique (export UModel), les convertit en coordonnees Blender
(x*0.01, -y*0.01, z*0.01 ; le chassis est a l'origine, sans rotation) et les inscrit dans la collection de la voiture :
  coll["socket_antenne"] = [x, y, z, rx, ry, rz]   coll["socket_chapeau"] = [x, y, z, rx, ry, rz]   (metres, radians, Euler ZYX)"""
import bpy, sys, os, re, glob, math
racine, expd = sys.argv[sys.argv.index("--") + 1:][:2]
ECH = 0.01
UNITE = math.tau / 65536.0

def lire_sockets(props):
    soc = {}; cur = None
    for l in open(props, encoding="utf-8", errors="replace").read().splitlines():
        l = l.strip()
        m = re.match(r"SocketName = (\w+)", l)
        if m: cur = soc.setdefault(m.group(1), {}); continue
        if cur is None: continue
        m = re.match(r"RelativeLocation = \{ X=([-\d.eE]+), Y=([-\d.eE]+), Z=([-\d.eE]+) \}", l)
        if m: cur["loc"] = tuple(float(v) for v in m.groups())
        m = re.match(r"RelativeRotation = \{ Yaw=([-\d]+), Pitch=([-\d]+), Roll=([-\d]+) \}", l)
        if m: cur["rot"] = tuple(int(v) for v in m.groups())
        m = re.match(r"BoneName = (\w+)", l)
        if m: cur["bone"] = m.group(1)
    return soc

def convertir(s):
    x, y, z = s["loc"]; yaw, pitch, roll = s.get("rot", (0, 0, 0))
    return [x * ECH, -y * ECH, z * ECH, -roll * UNITE, -pitch * UNITE, -yaw * UNITE]

ok = ko = 0
for blend in sorted(glob.glob(os.path.join(racine, "*", "*.blend"))):
    d = os.path.basename(os.path.dirname(blend))
    if os.path.basename(blend) != d + ".blend": continue
    code = re.search(r"\(([^()]*)\)$", d).group(1).lower()
    ed = next((p for p in glob.glob(os.path.join(expd, "body_*_SF")) if os.path.basename(p).lower() == "body_%s_sf" % code), None)
    if not ed: print("KOS", d, "pas d'export"); ko += 1; continue
    sk = os.path.join(ed, "SkeletalMesh3")
    props = sorted(glob.glob(os.path.join(sk, "*.props.txt")), key=lambda p: (0 if "Sockets[" in open(p, encoding="utf-8", errors="replace").read() else 1, "premium" in p.lower()))
    soc = {}
    for p in props:
        soc = lire_sockets(p)
        if "AntennaSocket" in soc: break
    if "AntennaSocket" not in soc and "HatSocket" not in soc: print("KOS", d, "pas de socket"); ko += 1; continue
    bpy.ops.wm.open_mainfile(filepath=blend)
    coll = next(c for c in bpy.data.collections if c.name != "Collection")
    bons = {k: v.get("bone") for k, v in soc.items() if k in ("AntennaSocket", "HatSocket")}
    if "AntennaSocket" in soc: coll["socket_antenne"] = convertir(soc["AntennaSocket"])
    if "HatSocket" in soc: coll["socket_chapeau"] = convertir(soc["HatSocket"])
    bpy.ops.wm.save_mainfile(); ok += 1
    print("OKS", d, {k: [round(v, 3) for v in coll[k]] for k in ("socket_antenne", "socket_chapeau") if k in coll}, bons, flush=True)
print("SOCKETS_FIN ok", ok, "ko", ko)
