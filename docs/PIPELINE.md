# Rocket League → Blender : la chaîne de fabrication

Tout part des fichiers du jeu installé sur le PC (`.upk` chiffrés) et finit dans Blender. L'application **RL Porting** sert d'interface.

```
jeu (.upk chiffrés)
  └─ unpack_rl.py ──────────► outils\decrypte_<catégorie>\    paquets lisibles
       └─ UModel (umodel\) ──► outils\export_<catégorie>\      modèles .psk/.pskx, images .tga, propriétés .props.txt
            └─ construire_*.py (dans Blender) ──► <destination>\<catégorie>\<Nom (code)>\<Nom (code)>.blend
                 └─ envoi dans le Blender ouvert (addon), puis ménage
```

**Rien ne reste après un envoi** : les paquets ouverts, les exports et le `.blend` fabriqué sont effacés dès que l'objet est dans Blender. Restent seulement la roue de base (OEM+),
quelques images communes à toutes les voitures (`export_commun\`), les listes et les vignettes.

## En ligne de commande

`python pipeline.py <commande>`, avec les mêmes réglages que l'application (`config.json`) :

| Commande | Ce qu'elle fait |
| --- | --- |
| `voitures [--force] [code …]` | fabrique ces voitures (sans code : toutes) |
| `decals [code …]` | liste et vignettes des décalcomanies de ces voitures |
| `objets <catégorie> <code …>` | roues, toppers, antennes, bannieres ou bordures |
| `balles` | toutes les balles |
| `maps <code …>` | ces maps (Blender 5 ou plus) |
| `catalogue` | comme « Mettre à jour le catalogue » dans les Réglages |
| `etat` | ce qui est déjà fabriqué |

## Les scripts (`scripts\`)

**Commun à tous** : `chaine.py` (ouvrir un paquet, lancer UModel avec un délai maximum, textures pleine résolution, verrous, écritures sûres, listes publiques), `unpack_rl.py` (déchiffre un `.upk`),
`inspecter_upk.py` (tables et propriétés d'un paquet), `enregistrer_blend.py`, `png_rapide.py`, `rl_calcul.py`, `asset_json.py` (fiche de chaque voiture).

**Voitures** : `lote.py` (pilote), `construire_voiture.py` (le .blend), `rl_voiture_auto.py` (classement des matières), `shaders_jeu.py` et `shaders_voitures.zip` (matériaux du jeu traduits en nœuds),
`pieces_voiture.py` et `shaders_pieces.zip` (ailerons, kits, hologrammes), `rig_os_du_jeu.py` (rig), `preparer_commun.py` (images rangées dans `Startup.upk`), `rl_shader_groups.py`, `rl_bmw_materials.py`,
`rl_bmw_panneaux.py` et `Groupes RL simplifiés.blend` (matières sans recette du jeu). Réglages : `recettes_voitures.json`, `familles_voitures.json`, `regles_materiaux_rl.json`, `roues_voitures.json`.

**Décalcomanies** : `lote_decals.py` (listes, vignettes, décal choisi), `decals_voiture.py` (fabrication), `decals_universelles.py` et son `.json` (décals d'équipes), `decals_sans_cle.py` (skins pas encore sortis ou animés).

**Roues, toppers, antennes, bannières, bordures** : `extraire_objet.py` (pilote), `construire_roues.py`, `shaders_roues.py` et `shaders_roues.zip`, `construire_objets.py`, `construire_images.py`,
`roues_corr.json`, `roues_cotes_inverses.txt`. **Balles** : `lote_balles.py`, `construire_balles.py`, `apercu_balles.py`.

**Maps** : rien n'est préparé d'avance, chaque map est fabriquée au moment de l'envoi puis effacée du disque.
`maps_jeu.py` (pilote : ouvre les paquets de la map, en sort les images, les modèles et la lumière cuite, puis lance le montage),
`maps_donnees.py` (couleurs, lumière cuite et reflets lus dans les paquets), `maps_animaux.py` (requins et raie d'AquaDome), `maps_montage.py` (le .blend, dans Blender 5 ou plus),
`ouvrir_map.py`, avec les lecteurs `upklib.py`, `matiere.py`, `pskx.py` et `lire_particules.py`. `shaders_maps.zip` contient les calculs des shaders, les réglages, le plan de chaque niveau
et de petites vues floues rendues dans Blender pour les reflets ; aucune image ni aucun modèle du jeu.

**Catalogue** : `maj_tout.py` → `maj_catalogue.py` (voitures, puis `make_icones.py` et les listes de décals) → `generer_catalogue.py` (les autres catégories). `noms_ajoutes.py` et son `.json` : objets sortis
après la liste publique des noms, et objets que l'application ne sait pas refaire (cachés). `detourage.py` : fond des miniatures.

**Sons** : `sons_catalogue.py`, `sons_bnk.py`. **Application et Blender** : `installer_addon.py`, `bib_prefs.py`, `style_jeu.py` (images des menus du jeu), `blender_tache.py` et `travailleur_blender.py` (Blender de travail gardés ouverts).

## Conventions

- Échelle : 1 unité du jeu = 0,03 unité Blender (3 cm). Le Y est inversé à l'import (le jeu est main gauche) : **la droite d'une voiture est −Y**, l'avant est +X.
- Un objet = un dossier `<Nom> (<code>)\<Nom> (<code>).blend` avec sa collection du même nom. Celle d'une voiture porte `socket_antenne` et `socket_chapeau` (position et inclinaison des accroches).
- Chaque pilote écrit une ligne `Nom (code) -> état (durée)` par objet, et `[etape] …` pour la progression : l'application lit ces lignes.
- Un script Python lancé par l'application ou par un autre script tourne avec `python -I` : pour importer un voisin, il ajoute d'abord son propre dossier à `sys.path`.

## Dossiers de travail

- `decrypte_*`, `export_*` : on peut les supprimer quand rien ne tourne, tout se refait à la demande. Les `Textures*.tfc` qu'ils contiennent sont des liens vers ceux du jeu (aucune place prise).
- `lote_rapport.jsonl`, `lote_decals_rapport.jsonl` : résultat des dernières fabrications (la liste des voitures en dépend).
- `pylibs\`, `umodel\`, `telechargements\`, `vgmstream\` : outils et listes d'appoint.
- Une tâche qui a échoué laisse ses détails dans `%LOCALAPPDATA%\RL Porting\erreurs.log`.
