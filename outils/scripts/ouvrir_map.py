"""blender --python ouvrir_map.py -- <map.blend> : ouvre une map validée comme un projet neuf, sans nom (2026-12-24).
Ctrl+S demande donc où enregistrer : la map de la bibliothèque n'est jamais écrasée par erreur. Toutes ses textures sont dans le fichier."""
import bpy, os, sys
F = sys.argv[sys.argv.index("--") + 1]
def ouvrir():
    if os.path.isfile(F): bpy.ops.wm.read_homefile(filepath=F, load_ui=True)
    return None
bpy.app.timers.register(ouvrir, first_interval=0.2)
