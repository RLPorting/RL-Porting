"""Enregistrement des .blend fabriqués : chemins relatifs (le dossier peut être déplacé), sans la copie « .blend1 » que Blender laisse à côté (deux fois la place, 2026-12-29)."""
import os
import bpy


def enregistrer(cible):
    bpy.ops.wm.save_as_mainfile(filepath=cible)
    try: bpy.ops.file.make_paths_relative()
    except Exception: pass
    bpy.ops.wm.save_mainfile()
    if os.path.isfile(cible + "1"): os.remove(cible + "1")
