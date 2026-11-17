"""blender -b --python bib_prefs.py -- <dossier_voitures> : ajoute le dossier aux bibliotheques d'assets de Blender (import par ajout).
NE PAS utiliser --factory-startup ici : on enregistre les preferences, donc il faut charger celles de l'utilisateur."""
import bpy, sys, os
dossier = sys.argv[sys.argv.index("--") + 1]
libs = bpy.context.preferences.filepaths.asset_libraries
if not any(os.path.normcase(l.path) == os.path.normcase(dossier) for l in libs):
    lib = libs.new(name="Voitures Rocket League", directory=dossier)
    try: lib.import_method = "APPEND"
    except Exception: pass
bpy.ops.wm.save_userpref()
print("BIB_OK")
