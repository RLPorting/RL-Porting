"""blender -b --python installer_addon.py -- <rl_porting_bridge.py> : copie l'addon dans le dossier d'addons de l'utilisateur et l'active.
NE PAS utiliser --factory-startup : on enregistre les preferences, donc il faut charger celles de l'utilisateur."""
import bpy, sys, os, shutil, addon_utils
src = sys.argv[sys.argv.index("--") + 1]
dossier = bpy.utils.user_resource("SCRIPTS", path="addons", create=True)
dst = os.path.join(dossier, "rl_porting_bridge.py")
shutil.copyfile(src, dst)
rig = os.path.join(os.path.dirname(src), "rl_porting_rig.py")          # rig des voitures, importé par le pont
if os.path.isfile(rig):
    shutil.copyfile(rig, os.path.join(dossier, "rl_porting_rig.py"))
addon_utils.modules_refresh()
addon_utils.enable("rl_porting_bridge", default_set=True, persistent=True)
bpy.ops.wm.save_userpref()
print("ADDON_OK", dst)
