"""Langue du panneau de Blender (2026-12-29). Le code reste en français ; quand l'appli est réglée sur English, seul l'affichage est traduit ici.
Les noms internes (réglages des matières, propriétés, os) ne changent jamais : l'appli et les voitures déjà envoyées s'en servent."""
import bpy, json, os, re

def _langue():
    try:
        with open(os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "RL Porting", "pont.json"), encoding="utf-8") as f: return json.load(f).get("langue", "fr")
    except Exception: return "fr"

ANGLAIS = _langue() == "en"
MANQUES = set()                                    # textes sans traduction (pour les essais)
D = {
"Coup d'envoi": "Kickoff", "Placer la balle et les voitures": "Place Ball and Cars", "Pose la balle au centre et chaque voiture à sa place du coup d'envoi. Ce qui est déjà animé n'est pas touché": "Puts the ball at center field and each car on its kickoff spot. Anything already animated is left alone", "Changer d'équipe": "Switch Team", "Change l'équipe de cette voiture": "Switches this car's team", "Bleu": "Blue", "Orange": "Orange", "Diagonale": "Diagonal", "Départ en diagonale": "Diagonal spawn", "Décalé": "Off-Center", "Départ un peu à côté de l'axe du but": "Spawn slightly off the goal line axis", "Au but": "Goal", "Départ juste devant son but": "Spawn right in front of your goal", "Départ": "Spawn", "Place des premières voitures ; les suivantes prennent les autres places": "Spot of the first cars; the next ones take the other spots", "Pas de coup d'envoi sur cette map": "No kickoff on this map", "Coup d'envoi prêt": "Kickoff ready", "Envoie des voitures depuis RL Porting": "Send cars from RL Porting", 
"Replay": "Replay", "Voiture de la scène à mettre à cet endroit (vide : choisie toute seule)": "Scene car to put here (empty: picked automatically)", "Met ici la voiture sélectionnée dans la vue": "Puts the car selected in the viewport here", "Mettre ici la voiture sélectionnée": "Put Selected Car Here",
"Montre où est cette voiture dans la scène": "Shows where this car is in the scene", "Où est-elle ?": "Where Is It?", "Clique d'abord sur Créer": "Click Create first", "Clique sur Créer pour appliquer": "Click Create to apply",
"Créer": "Create", "Ajouter à la suite": "Add After the Last Shot", "Pose ce fichier après le dernier plan : sa caméra, et la balle et les voitures s'il en contient": "Places this file after the last shot: its camera, plus the ball and cars if it has any",
"Refaire ce plan": "Redo This Shot", "Repose ce plan à la même place, avec les voitures choisies ; ta caméra est gardée avec tes retouches": "Places this shot again at the same spot, with the chosen cars; your camera and its edits are kept", "Va au début de ce plan": "Goes to the start of this shot", "Aller à ce plan": "Go to This Shot",
"Enlève ce plan : sa caméra et ses mouvements. Les autres plans ne bougent pas": "Removes this shot: its camera and its motion. The other shots do not move", "Enlever ce plan": "Remove This Shot", "Plans de la scène": "Shots in the scene", "Clique sur Refaire ce plan pour appliquer": "Click Redo This Shot to apply", "Retrouve le fichier de ce plan": "Find this shot's file",
"Ajoute d'abord ce fichier à la suite": "Add this file first", "Envoie des voitures, puis Refaire ce plan": "Send cars, then Redo This Shot", "Ce plan n'a plus la même durée : enlève-le, puis ajoute-le à la suite": "This shot no longer has the same length: remove it, then add it again", "Caméra": "Camera", "Voitures": "Cars", "Fichier": "File", "Fichier de ta cinématique": "Your cinematic file", "Voir par cette caméra": "Look through This Camera", "Fichier illisible": "Cannot read the file", "Choisis d'abord un fichier": "Pick a file first", "fichier abîmé": "damaged file",
"Ce fichier n'est pas une caméra de replay": "This file is not a replay camera", "Pas de caméra dans ce fichier": "No camera in this file", "Envoie des voitures, puis Créer à nouveau": "Send cars, then Create again", "Repasse d'abord en mode Objet": "Switch to Object Mode first",
"Chemin de caméra BakkesMod (dossier campaths), enregistrement Cinematics Buddy (.txt) ou replay de match (.replay)": "BakkesMod camera path (campaths folder), Cinematics Buddy recording (.txt) or match replay (.replay)", "Match entier": "Full match", "Caméra de": "Camera of", "Ce replay de match n'est pas lisible": "This match replay cannot be read", "But": "Goal", "Poser la caméra du replay": "Add the replay camera", "Animer la balle de la scène, ou une balle simple": "Animate the ball in the scene, or a simple ball", "Animer les voitures de la scène ; un repère remplace celles qui manquent": "Animate the cars in the scene; a marker stands in for missing ones",
"Pose la caméra animée du fichier choisi, et avec un enregistrement Cinematics Buddy la balle et les voitures": "Adds the animated camera from the chosen file, plus the ball and cars from a Cinematics Buddy recording", "Regarde la scène par cette caméra (elle devient la caméra active)": "Looks at the scene through this camera (it becomes the active camera)",
"Voiture": "Car", "Apparence": "Appearance", "Studio photo": "Photo Studio", "Conduite": "Driving", "Sol": "Ground", "Suivre": "Follow", "Balle": "Ball", "Mode": "Mode", "Page": "Page",
"Rechercher": "Search", "Rechercher un décal": "Search decals", "Page de décals (tape un numéro ou fais glisser)": "Decal page (type a number or drag)", "Poser ce décal": "Apply this decal",
"Pose ce décal sur la voiture (quelques secondes la première fois)": "Applies this decal to the car (a few seconds the first time)", "Un rendu est en cours, attends qu'il soit fini": "A render is running, wait until it is done", "Décal non posé": "Decal not applied", "Changer de page": "Change page",
"Pas d'emplacement de décal ici": "No decal slot here", "Pas de décal pour cette voiture :": "No decal for this body:", "Aucun décal à ce nom": "No decal with that name", "Envoie-la depuis RL Porting pour ses décals": "Send it from RL Porting to get its decals", "Changer sa couleur": "Change its color", "Suivre le squelette (frein, boost)": "Follow the rig (brake, boost)",
"Clique sur une voiture": "Click a car", "Carrosserie, roue ou rig": "Body, wheel or rig", "Couleurs fixes sur cette voiture": "Fixed colors on this body", "Vitres": "Windows", "Décal": "Decal", "Décals": "Decals", "Peinture": "Paint", "Couleur": "Color", "Couleurs": "Colors", "Roues": "Wheels", "Pneu": "Tire", "Pneus": "Tires", "Jante": "Rim", "Jantes": "Rims", "Feux": "Lights", "Phares": "Headlights", "Frein": "Brake", "Boost": "Boost", "Aucun décal": "No Decal", "D'origine": "Default", "Décal d'origine": "Default Decal", "Aucun": "None",
"Conduire": "Drive", "Conduire la voiture à la manette (ou aux flèches du clavier s'il n'y a pas de manette)": "Drive the car with a controller (or the arrow keys if there is none)", "Crée d'abord le rig (bouton « Créer le rig »)": "Create the rig first (“Create Rig” button)", "Conduire façon Rocket League": "Drive like Rocket League", "Vitesses, virages, sauts, doubles sauts et flips de Rocket League, à la manette ou au clavier": "Rocket League speeds, turns, jumps, double jumps and flips, with a controller or keyboard",
"Gravité": "Gravity", "Force du saut": "Jump Strength", "Force du boost": "Boost Strength", "1 = comme dans le jeu": "1 = same as in the game", "1 = comme dans le jeu, plus bas = elle flotte": "1 = same as in the game, lower = floaty", "Angle (degrés)": "Angle (degrees)", "À quel point la voiture se met en travers, stick à fond": "How far the car goes sideways at full stick", "Facilité": "Assist", "1 = elle se rattrape toute seule, 0 = elle glisse longtemps": "1 = recovers by itself, 0 = keeps sliding", "Vitesse max (km/h)": "Max Speed (km/h)", "Vitesse fixe (km/h)": "Fixed Speed (km/h)", "Vitesse tenue toute seule : Carré (ou Espace) pour la lancer": "Speed held automatically: Square (or Space) to start it", "Douceur": "Smoothness", "Virages et changements de vitesse plus ou moins progressifs": "How gradual turns and speed changes are", "Penché de caisse": "Body Roll", "0 = la caisse reste droite": "0 = the body stays level",
"Ajouter une balle": "Add a Ball", "Balle simple à la taille du jeu. Pour une vraie balle de Rocket League, envoie-la depuis l'appli (onglet Balles) : elle est choisie toute seule": "Simple ball at the game's size. For a real Rocket League ball, send it from the app (Balls tab): it is selected automatically", "Arrêter la conduite": "Stop Driving", "Caméra 3e personne (jeu)": "Third-Person Camera (game)", "Créer le rig": "Create Rig", "Remettre la voiture à l'origine": "Reset Car to Origin", "Placer au début de la courbe": "Place at Curve Start", "Pose la voiture sur le premier point de la courbe, dans le sens de la route": "Places the car on the first point of the curve, facing along it", "Il faut une voiture avec son rig, et une courbe choisie": "A car with its rig and a selected curve are needed", "Cette courbe est vide": "This curve is empty",
"Course au ras des ailes": "Travel up to the Fenders", "La caisse peut descendre jusqu'à ce que chaque roue, avant et arrière, arrive juste sous son aile": "The body can drop until each wheel, front and rear, sits right under its fender", "Place dans les ailes introuvable sur cette voiture": "Fender clearance not found on this car", "Suspension": "Suspension", "Hauteur de la caisse": "Body Height", "Amplitude avant": "Front Travel", "Amplitude arrière": "Rear Travel", "Assiette du jeu": "Game Stance", "Souplesse de caisse": "Body Softness", "Volets de boost": "Boost Flaps", "Capteurs de sol": "Ground Sensors", "Capteurs actifs": "Sensors Enabled", "Sauts (0 = collé au sol)": "Jumps (0 = glued to the ground)", "Au sol": "On the ground", "En l'air": "In the air",
"Objet sur lequel les 4 roues « touchent » le terrain (inclinaison et hauteur automatiques)": "Object the 4 wheels rest on (automatic tilt and height)", "Courbe que la voiture suit toute seule : il ne reste que les gaz et le frein. Vide = tu conduis au stick": "Curve the car follows by itself: you only handle throttle and brake. Empty = you steer", "Façon de conduire la voiture": "How the car drives", "Balle à pousser avec la voiture en mode Rocket League. Elle prend la taille du jeu": "Ball to hit with the car in Rocket League mode. It takes the game's size", "Pose des images clés pendant que tu conduis (temps réel)": "Sets keyframes while you drive (real time)", "Enregistrer en animation": "Record as Animation",
"Arcade": "Arcade", "Rouler facilement, drift au bouton": "Easy driving, drift on a button", "Vitesses, sauts et flips du jeu": "The game's speeds, jumps and flips", "Drift": "Drift", "Elle part en glisse dès qu'on tourne en accélérant": "Slides as soon as you turn while accelerating", "Tournage": "Filming", "Vitesse fixe et virages doux, pour filmer": "Fixed speed and smooth turns, for filming",
"Pas de manette : conduite aux flèches du clavier": "No controller: drive with the arrow keys", "BUT !": "GOAL!",
"Poser ce studio": "Set Up This Studio", "Clique d'abord sur une voiture": "Click a car first", "Retirer le studio": "Remove Studio", "Caméra du studio": "Studio Camera", "Caméras du studio": "Studio Cameras", "Suivre la peinture de la voiture": "Follow the Car's Paint", "Clique sur une voiture qui a une peinture réglable": "Click a car with adjustable paint", "Un clic : le studio se pose sous la voiture": "One click: the studio is set up under the car", "Recaler": "Realign", "Retirer": "Remove", "Mur": "Wall", "Côté": "Side", "Plongée": "High Angle", "Phare": "Headlight", "Profil": "Profile",
"Adhérence": "Grip", "Angle braquage": "Steering Angle", "Conduire en mode Drift": "Drive in Drift Mode", "Conduire en mode Tournage": "Drive in Filming Mode", "Couleur accent": "Accent Color", "Couleur boost": "Boost Color", "Couleur carbone": "Carbon Color", "Couleur décal": "Decal Color", "Couleur décal (0/1)": "Decal Color (0/1)", "Couleur feux arrière": "Taillight Color", "Couleur garniture": "Trim Color", "Couleur lumière 1": "Light Color 1", "Couleur lumière 2": "Light Color 2", "Couleur lumière 3": "Light Color 3", "Couleur peinture": "Primary Color", "Couleur phares": "Headlight Color", "Couleur équipe": "Team Color", "Courbe du drift": "Drift Curve", "Direction": "Steering", "Direction lourde": "Heavy Steering", "Douceur gâchettes": "Trigger Smoothness", "Force feux arrière": "Taillight Strength", "Force lumières": "Light Strength", "Force lumières déco": "Accent Light Strength", "Force paillettes": "Flake Strength", "Force phares": "Headlight Strength", "La voiture part en glisse dès qu'on tourne en accélérant": "The car slides as soon as you turn while accelerating", "Lumière du mur": "Wall Light", "Lumière voiture": "Car Light", "Lumières automatiques (rig)": "Automatic Lights (rig)", "Métal": "Metallic", "Métal peinture": "Paint Metallic", "Opacité": "Opacity", "Puissance (kW)": "Power (kW)", "Rotation roues": "Wheel Spin", "Roulis": "Roll", "Rugosité": "Roughness", "Rugosité peinture": "Paint Roughness", "Sombre": "Dark", "Taille des paillettes": "Flake Size", "Tangage": "Pitch", "Teinte": "Hue", "Teinte du décal": "Decal Hue", "UE6 néon": "UE6 Neon", "Vagues": "Waves", "Vernis": "Clearcoat", "Vernis peinture": "Paint Clearcoat", "Décalcomanie": "Decal", "Lumières": "Lights", "Garnitures": "Trim", "Garniture": "Trim", "Feux arrière": "Taillights", "Toutes": "All", "Finition de la peinture": "Paint Finish", "Roues et vitres": "Wheels and Windows", "Accent": "Accent", "Carbone": "Carbon", "Équipe": "Team",
"Force boost": "Boost Strength", "La voiture n'est plus dans la scène": "The car is no longer in the scene",
}
A = [("(lâche R2 ou remets le stick au centre pour ressortir)", "(release R2 or center the stick to exit)"), ("(lâche RT ou remets le stick au centre pour ressortir)", "(release RT or center the stick to exit)"), ("(stick = angle, lâche pour ressortir)", "(stick = angle, release to exit)"), ("(lâche pour ressortir)", "(release to exit)"), ("(lâche tout pour ressortir)", "(release everything to exit)"),
     ("(la voiture tourne toute seule ; stick à fond : reprendre la main)", "(the car steers itself; full stick: take over)"), ("(la voiture tourne toute seule ; gauche et droite : reprendre la main)", "(the car steers itself; left and right: take over)"), ("(2 fois : double saut, avec le stick : flip)", "(twice: double jump, with the stick: flip)"), ("(2 fois : double saut, avec une flèche : flip)", "(twice: double jump, with an arrow: flip)"),
     ("Flèches rouler et tourner : elle glisse toute seule en accélérant", "Arrows drive and steer: it slides by itself while accelerating"), ("Flèches haut et bas : accélérer, freiner", "Up and down arrows: throttle, brake"), ("Flèches rouler et tourner en douceur", "Arrows drive and steer smoothly"), ("Flèches rouler et tourner", "Arrows drive and steer"), ("Stick : tourner, puis régler l'angle", "Stick: steer, then set the angle"), ("Stick tourner en douceur", "Stick steer smoothly"), ("Stick droit regarder", "Right stick look around"),
     ("dérapage au sol, tonneau en l'air", "powerslide on the ground, air roll in the air"), ("tenir la vitesse fixe / la lâcher", "hold the fixed speed / release it"), ("freiner puis reculer", "brake then reverse"), ("avancer, reculer", "throttle, reverse"), ("accélérer", "throttle"), ("freiner", "brake"), ("à la main", "manually"),
     ("Retour arrière : retour au départ", "Backspace: back to start"), ("Retour arrière : départ", "Backspace: back to start"), ("Triangle retour au départ", "Triangle back to start"), ("Y retour au départ", "Y back to start"), ("Triangle départ", "Triangle back to start"), ("Y départ", "Y back to start"), ("Rond ou Échap arrêter", "Circle or Esc stop"), ("Options ou Échap arrêter", "Options or Esc stop"), ("B ou Échap arrêter", "B or Esc stop"), ("Menu ou Échap arrêter", "Menu or Esc stop"), ("Échap arrêter", "Esc stop"),
     ("Carré ou L1 TENU", "HOLD Square or L1"), ("X ou LB TENU", "HOLD X or LB"), ("Espace TENU", "HOLD Space"), ("Carré ou L1", "Square or L1"), ("X ou LB", "X or LB"), ("Croix sauter", "Cross jump"), ("A sauter", "A jump"), ("Espace sauter", "Space jump"), ("Croix boost", "Cross boost"), ("Rond boost", "Circle boost"), ("Maj boost", "Shift boost"), ("Carré :", "Square:"), ("Espace :", "Space:"), ("BUT !", "GOAL!"), (" : ", ": ")]
R = [(re.compile("^" + a + "$", re.S), b) for a, b in (
    (r"Déjà animés, pas déplacés : (\d+)", r"Already animated, not moved: \1"), (r"Plus de place dans l'équipe : (\d+)", r"No spot left on the team: \1"), (r"Voitures sans rig, pas placées : (\d+)", r"Cars without a rig, not placed: \1"), (r"Map : (.+)", r"Map: \1"), (r"Ira à partir de l'image (\d+)", r"Will start at frame \1"), (r"(.+) · (\d+) à (\d+)", r"\1 · \2 to \3"), (r"Images (\d+) à (\d+)", r"Frames \1 to \2"), (r"Replay posé : images (\d+) à (\d+)", r"Replay added: frames \1 to \2"), (r"Voitures animées : (\d+)", r"Cars animated: \1"), (r"Repères sans voiture : (\d+)", r"Markers without a car: \1"),
    (r"Page \(sur (\d+)\)", r"Page (of \1)"), (r"Préparation de « (.*) »\.\.\.", r"Preparing “\1”..."), (r"Hauteur (.*) m  Roulis (.*)°  Tangage (.*)°", r"Height \1 m  Roll \2°  Pitch \3°"), (r"La courbe est à (.*) m de la voiture : .*", r"The curve is \1 m from the car: it will join it (or click “Place at Curve Start”)"),
    (r"Conduite arrêtée : (.*)", r"Driving stopped: \1"), (r"Conduite enregistrée : images (\d+) à (\d+)", r"Drive recorded: frames \1 to \2"), (r"(.*) : c'est parti", r"\1: let's go"), (r"Course avant (.*) cm, arrière (.*) cm", r"Front travel \1 cm, rear \2 cm"), (r"Pas de manette : conduite aux flèches du clavier(.+)", r"No controller: drive with the arrow keys\1"), (r"Décal non posé : (.*)", r"Decal not applied: \1"), (r"Pneu (\d+)", r"Tire \1"), (r"Jante (\d+)", r"Rim \1"))]


def _t(s):
    if not isinstance(s, str) or not s: return s
    c = s.strip(); r = D.get(c)
    if r is None:
        for x, b in R:
            if x.match(c): r = x.sub(b, c); break
    if r is None and ("km/h  " in c or "   " in c):
        r = c
        for a, b in A: r = r.replace(a, b)
    if r is None: MANQUES.add(c); return s
    i = s.index(c); return s[:i] + r + s[i + len(c):]


class _Boite:
    """la mise en page de Blender, avec les textes traduits au passage"""
    __slots__ = ("_l",)
    def __init__(s, l): object.__setattr__(s, "_l", l)
    def __setattr__(s, k, v): setattr(s._l, k, v)
    def __getattr__(s, k):
        f = getattr(s._l, k)
        if not callable(f): return f
        def appel(*a, **kw):
            for c in ("text", "placeholder", "heading"):
                if c in kw: kw[c] = _t(kw[c])
            r = f(*a, **kw); 
            if isinstance(r, tuple): return tuple(_Boite(x) if isinstance(x, bpy.types.UILayout) else x for x in r)          # panel() : entête et contenu
            return _Boite(r) if isinstance(r, bpy.types.UILayout) else r
        return appel


class _Props:
    """bpy.props, avec les noms et les explications traduits"""
    def __getattr__(s, k):
        f = getattr(bpy.props, k)
        def appel(*a, **kw):
            for c in ("name", "description"):
                if c in kw: kw[c] = _t(kw[c])
            if isinstance(kw.get("items"), (tuple, list)): kw["items"] = [(i[0], _t(i[1]), _t(i[2]), *i[3:]) for i in kw["items"]]
            return f(*a, **kw)
        return appel


def _poser(c):
    for k in ("bl_label", "bl_description", "bl_category"):
        v = c.__dict__.get(k)
        if isinstance(v, str): setattr(c, k, _t(v))
    bpy.utils.register_class(c)


if ANGLAIS:
    def TRAD(s): return _t(s)
    TRAD.ui, TRAD.props, TRAD.poser = _Boite, _Props(), _poser
else:
    def TRAD(s): return s
    TRAD.ui, TRAD.props, TRAD.poser = (lambda l: l), bpy.props, bpy.utils.register_class
