# Rocket League → Blender : la chaîne de fabrication

Tout part des fichiers du jeu (`.upk` chiffrés) et finit dans Blender, avec l'application **RL Porting** (la racine du depot) comme interface.

```
jeu (.upk chiffrés)
  └─ unpack_rl.py ──────────► decrypte_<catégorie>\        fichiers déchiffrés
       └─ UModel (umodel\) ──► export_<catégorie>\          meshes .psk/.pskx, textures .tga, propriétés .props.txt
            └─ construire_*.py (dans Blender) ──► <depot>\<catégorie>\<élément>\<élément>.blend
                 └─ application RL Porting : catalogue, envoi vers Blender, rig, tenues
```

## Commandes courantes

Un seul point d'entrée : `python pipeline.py <commande>` (détail dans le fichier).

| Commande | Ce qu'elle fait |
| --- | --- |
| `voitures [code …]` | extrait et construit les voitures (toutes, ou celles données), puis leur donne leurs roues propres |
| `roues` | redonne leurs roues propres aux voitures qui en ont (à relancer si une voiture est refaite) |
| `decals [code …]` | extrait les décalcomanies des voitures (long, facultatif) et reconstruit les voitures concernées |
| `sockets` | écrit les points d'accroche d'antenne et de topper dans les voitures déjà construites |
| `verifier` | audit des matières + test du rig sur toutes les voitures ; rapports dans `journaux\` |
| `etat` | résumé : nombre de voitures, de roues, etc. |

## Les scripts (`scripts\`)

**Déchiffrement et lecture** : `unpack_rl.py` (déchiffre un `.upk`), `inspecter_upk.py` (lit tables et propriétés), `lire_particules.py`.

**Voitures** : `lote.py` (pilote : déchiffre → exporte → construit → aperçu), `construire_voiture.py` (le .blend d'une voiture), `rl_voiture_auto.py` (classement des matières, groupes de shader), `rl_shader_groups.py`, `rl_bmw_materials.py` et `rl_bmw_panneaux.py` (groupes de base), `decals_voiture.py` et `lote_decals.py` (décalcomanies), `roues_propres.py` et `roues_propres_lot.py` (roue dédiée d'une voiture), `sockets_voitures.py` (points d'accroche).

**Autres catégories** : `lote_roues.py`, `construire_roues.py`, `export_roues.py`, `lote_balles.py`, `construire_balles.py`, `lote_objets.py` + `construire_objets.py` + `extraire_objet.py` (toppers, antennes, bannières, bordures), `construire_images.py`, `icones_objets.py`, `make_icones.py`.

**Maps** : rien n'est préparé d'avance, chaque map est fabriquée au moment de l'envoi puis effacée du disque.
`maps_jeu.py` (pilote : ouvre les paquets de la map, en sort les images, les modèles et la lumière cuite, puis lance le montage),
`maps_donnees.py` (couleurs, lumière cuite et reflets lus dans les paquets), `maps_animaux.py` (requins et raie d'AquaDome), `maps_montage.py` (le .blend, dans Blender 5 ou plus),
`ouvrir_map.py`, avec les lecteurs `upklib.py`, `matiere.py` et `pskx.py`. `shaders_maps.zip` contient les calculs des shaders, les réglages, le plan de chaque niveau et de petites vues floues rendues dans Blender pour les reflets ; aucune image ni aucun modèle du jeu.

**Application et Blender** : `installer_addon.py`, `bib_prefs.py`, `maj_catalogue.py`, `apercu_voiture.py`, `apercu_roues.py`.

**Vérification** : `verifier_voitures.py` (matières et shaders), `verifier_rig.py` (rig).

`scripts\_anciens\` garde les essais abandonnés (rien n'y est utilisé).

## Conventions

- Unités : 1 unité du jeu = 0,01 m. Le Y est inversé à l'import (le jeu est main gauche) : **la droite d'une voiture est −Y**, l'avant est +X.
- Les noms `Roue_BL` / `Roue_BR` des voitures sont inversés par rapport à la position réelle : le rig classe les roues par leur position.
- Chaque voiture est un dossier `<Nom> (<code>)\<Nom> (<code>).blend` avec sa collection du même nom. La collection porte `socket_antenne` et `socket_chapeau` (position en mètres et inclinaison en radians).
- Matières : `RL Carrosserie (peinture)` (groupe avec « Couleur peinture », « Métal », « Vernis » et le noeud « Décal »), `RL Châssis` (phares et feux), `RL Jante`, `RL Pneu`, `RL Vitres`.

## Dossiers de travail

- `decrypte_*`, `export_*` : caches volumineux, refaits à la demande. On peut les supprimer, tout se reconstruit.
- `journaux\` : sorties et rapports des anciens lots.
- `lote_*_rapport.jsonl` : mémoire des lots (la liste des voitures « faites » en dépend).
- `pylibs\`, `umodel\`, `telechargements\` : outils et données d'appoint.
