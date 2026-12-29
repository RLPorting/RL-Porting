"""blender -b --factory-startup --python maps_montage.py -- <dossier de travail> <paquets ouverts> <sortie.blend>
Assemble une map (appelé par maps_jeu.py) : données lues dans le jeu, matières, lumières, effets, puis un fichier unique, textures comprises."""
import bpy, sys, os, json, lzma, runpy, struct, time, zlib, numpy as np
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass
ICI = os.path.dirname(os.path.abspath(__file__)); W, DEC, SO = (os.path.abspath(x) for x in sys.argv[sys.argv.index("--") + 1:][:3]); T0 = time.time(); os.environ["RL_SCRIPTS"] = ICI; sys.dont_write_bytecode = True
if bpy.app.version < (5, 0, 0): print("[souci] les maps demandent Blender 5 ou plus (ici : %s)" % bpy.app.version_string, flush=True); sys.exit(1)
dit = lambda *a: print("OK %5.1f s" % (time.time() - T0), *a, flush=True)


def reflets(f):
    """panoramas de reflet de la map (petites vues floues, nombres à virgule sur 16 bits) -> env_*.npy"""
    d = lzma.decompress(open(f, "rb").read()); n = struct.unpack_from("<I", d)[0]; o = 4 + n
    for nom, h, l, c in json.loads(d[4:4 + n].decode("utf-8")):
        k = h * l * c; q = np.frombuffer(d, np.uint8, 2 * k, o).reshape(2, k).astype(np.uint16); o += 2 * k; u = np.cumsum((q[0] << 8 | q[1]).reshape(h, l, c), axis=1, dtype=np.uint16); np.save(os.path.join(W, nom + ".npy"), (u << 4).astype(np.uint16).view(np.float16).astype(np.float32))


def joue(script, *a):
    """un script du montage, comme s'il était lancé seul"""
    sys.argv = ["blender", "--python", os.path.join(W, script), "--", *a]; os.chdir(W); runpy.run_path(os.path.join(W, script), run_name="__main__")


def abimees():
    """images du fichier final dont les octets ne sont plus bons : chaque bloc d'un PNG porte sa somme de contrôle"""
    L = []
    for i in bpy.data.images:
        if i.source != "FILE": continue
        d = bytes(i.packed_file.data) if i.packed_file else b""; ok = bool(d); o = 8
        while ok and d[:4] == b"\x89PNG" and o < len(d): n = int.from_bytes(d[o:o + 4], "big"); ok = o + 12 + n <= len(d) and zlib.crc32(d[o + 4:o + 8 + n]) == int.from_bytes(d[o + 8 + n:o + 12 + n], "big"); o += 12 + n
        if not ok: L.append(i.name)
    return L


sys.path[:0] = [W, ICI]; import maps_donnees
src = json.load(open(os.path.join(W, "sources.json"), encoding="utf-8")); maps_donnees.calculer(W, {f[:-4]: os.path.join(DEC, f) for f in os.listdir(DEC) if f.lower().endswith(".upk")}, src, dit); reflets(os.path.join(W, "reflets.bin"))
park = os.path.join(W, "park.blend"); joue("carte.py", park); dit("montage")
t = time.time()
while not os.path.exists(os.path.join(W, "tex_png", "fini")) and time.time() - t < 600: time.sleep(.2)      # images converties pendant ce temps par maps_jeu.py
bpy.ops.wm.open_mainfile(filepath=park); joue("final.py", os.path.join(W, "tex_png"), SO, os.path.join(W, "off.txt"))
if os.path.isfile(os.path.join(W, "neige_usee.py")):                         # Beckwith Park - Neige (2026-12-29) : neige usée par plaques, curseur de scène, grain sans carreaux
    import neige_usee; bpy.ops.wm.open_mainfile(filepath=SO); neige_usee.appliquer(bpy.context.scene, W); bpy.ops.wm.save_mainfile(compress=True); os.path.isfile(SO + "1") and os.remove(SO + "1"); dit("neige usée")
pb = abimees()
if pb: print("[souci] %d image(s) abîmée(s) : %s" % (len(pb), ", ".join(pb[:4])), flush=True)
else: dit("MONTAGE FINI")
