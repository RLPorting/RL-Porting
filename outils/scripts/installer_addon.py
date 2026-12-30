"""blender -b --python installer_addon.py -- <rl_porting_bridge.py> : copie l'addon dans le dossier d'addons de l'utilisateur et l'active.
NE PAS utiliser --factory-startup : on enregistre les preferences, donc il faut charger celles de l'utilisateur."""
import bpy, sys, os, shutil, addon_utils
src = sys.argv[sys.argv.index("--") + 1]
dossier = bpy.utils.user_resource("SCRIPTS", path="addons", create=True)
dst = os.path.join(dossier, "rl_porting_bridge.py")
shutil.copyfile(src, dst)
for voisin in ("rl_porting_rig.py", "rl_porting_panneau.py", "rl_porting_studio.py", "rl_porting_camera.py", "rl_porting_match.py", "rl_porting_langue.py", "rl_fiches_voitures.json", "rl_studio_vagues.png", "rl_studio_ue6_video.jpg", "rl_studio_ue6_joueurs.jpg", "rl_studio_sombre.jpg"):          # squelette des voitures et panneau N > Voiture, importés par le pont
    f = os.path.join(os.path.dirname(src), voisin)
    if os.path.isfile(f):
        shutil.copyfile(f, os.path.join(dossier, voisin))
bpy.utils.refresh_script_paths()          # Blender neuf : le dossier « addons » vient d'être créé, Python ne le connaît pas encore (2026-12-23)
addon_utils.modules_refresh()
addon_utils.enable("rl_porting_bridge", default_set=True, persistent=True)
bpy.ops.wm.save_userpref()
print("ADDON_OK" if addon_utils.check("rl_porting_bridge")[1] else "ADDON_NON_ACTIVE", dst)
