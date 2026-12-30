# RL Porting (bêta)

*The app and its Blender panel are also available in English: Réglages → Langue → English.*

![Lamborghini Huracán STO de Rocket League, rendue dans Blender](docs/images/rendu_sto.jpg)

*Lamborghini Huracán STO envoyée par RL Porting, rendue avec Cycles.*

Envoie des voitures, roues, antennes, toppers et **maps** de **Rocket League** dans **Blender**, déjà prêts à rendre :
chaque voiture arrive avec son rig (braquage, roues, suspension, freins), les **shaders du jeu** traduits en nœuds Blender et réglables (peinture, phares,
décalcomanies) et, si tu veux, sa roue dédiée, une antenne et un topper posés au bon endroit. Un onglet **Tenue** assemble tout et l'envoie en un clic. Un onglet **Sons** fait écouter
et enregistrer moteurs, hymnes, boosts et autres sons du jeu.

> **Important.** Ce dépôt ne contient aucun fichier du jeu : ni modèles, ni textures, ni miniatures, ni sons, ni clés.
> Tout est extrait de **ta propre copie** de Rocket League, sur ta machine. Rocket League, ses voitures et leurs marques appartiennent à leurs propriétaires ;
> les contenus extraits servent à un usage personnel et ne doivent pas être redistribués.
> Pour les maps, il contient les calculs, les réglages, le plan de chaque niveau et de petites vues floues rendues dans Blender pour les reflets ; les modèles et les images viennent de ton jeu.

## Installation (2 minutes)

1. Télécharge **`RL-Porting-win64.zip`** dans l'onglet **Releases** de cette page, et dézippe-le où tu veux.
2. Double-clique sur **RL Porting.exe**. Rien d'autre à installer : l'application contient tout ce qu'il lui faut.
3. Ouvre **Réglages** et suis les voyants :
   - **Rocket League** et **Blender** (4.2 ou plus) sont trouvés tout seuls ;
   - **UModel** (outil d'export gratuit de Gildor) : clique sur *Télécharger*, laisse le zip dans tes Téléchargements, l'application l'installe toute seule ;
   - **Lien avec Blender** : Blender fermé, clique sur *Installer l'addon*, puis rouvre Blender.
4. Toujours dans Réglages : **Mettre à jour le catalogue**. C'est long la première fois (de quelques minutes à un peu plus d'une heure), puis c'est fait.

Il faut une connexion internet au premier lancement (liste des clés de la communauté et noms des objets).
À chaque lancement, l'application regarde sur cette page s'il existe une version plus récente et te le dit ; elle n'envoie rien sur toi et ne télécharge rien toute seule.

## Utilisation

- Clique sur un objet, choisis sa décalcomanie dans le panneau de droite, puis **Envoyer dans Blender**.
- Onglet **Maps** : choisis une map et son ambiance, puis **Envoyer dans Blender**. L'application la fabrique avec ton jeu (une à trois minutes) et l'ajoute à ton projet
  dans sa propre scène, avec son ciel, ses lumières et ses matériaux ; les voitures envoyées ensuite arrivent dessus.
- Onglet **Tenue** : voiture, roues, antenne, topper, décal et peinture, puis *Envoyer la tenue dans Blender*.
- Ce qui n'est pas encore extrait du jeu l'est automatiquement avant l'envoi (suivi en bas de la page).
- **Mode jeu** (Réglages) : une seule extraction à la fois, pour garder le PC libre quand tu joues.
- Tout est rangé dans **un seul dossier de destination** (Réglages), avec un sous-dossier par catégorie.

## Les clés de déchiffrement

Les fichiers du jeu sont chiffrés. Ce dépôt ne fournit pas de clé : au premier besoin, l'application télécharge la liste tenue à jour par la communauté dans le dépôt public
[CrunchyRL/RLUPKTools](https://github.com/CrunchyRL/RLUPKTools). Rien n'est à faire de ton côté.

## Dans Blender

Après l'envoi, clique sur la voiture et ouvre le panneau **Voiture** (touche `N`) :

- **Apparence** : couleurs (peinture, garnitures, carbone), décalcomanie, couleur et force des lumières, roues et vitres.
- **Conduite** : bouton **Conduire** pour piloter la voiture à la manette ou aux flèches du clavier, avec quatre modes (Arcade, Rocket League, Drift, Tournage), et *Enregistrer en animation* pour en garder les images clés.
  En mode Rocket League : sauts, flips, boost en l'air, murs, plafond et **balle** ; dans les maps de l'application, la voiture reste dans l'arène.
  Avec une courbe dans **Suivre**, la voiture reste sur la route : il ne reste que les gaz et le frein.
- **Replay** : une caméra BakkesMod, un enregistrement Cinematics Buddy ou un replay de match (`.replay`) devient une scène animée, avec la caméra, la balle et les voitures. Plusieurs fichiers se posent à la suite.
- **Coup d'envoi** : la balle au centre et tes voitures aux places de départ de la map, en un clic.
- **Studio photo** : trois studios prêts à rendre autour de ta voiture, en un clic.
- **Rig** : braquage, rotation des roues, roulis, tangage, suspension, capteurs de sol.

![Voiture en plein drift dans Blender, avec fumée et traces de pneus](docs/images/conduite_drift.jpg)

*Conduite en direct dans la vue de Blender, avec la fumée et les traces de pneus (circuit non fourni).*

## Signaler un problème

Ouvre une *Issue* sur cette page avec : la voiture ou l'objet concerné, ce que tu as fait et ce que tu attendais.
Si quelque chose a échoué, ajoute la fin du fichier `erreurs.log` : appuie sur `Windows + R`, colle `%LOCALAPPDATA%\RL Porting`, valide, et ouvre-le. Il ne contient aucun nom d'utilisateur.

## Pour les développeurs

```bash
python setup.py     # modules Python, UModel s'il est dans Téléchargements, vgmstream, vérification du jeu et de Blender
python app.py
```

- [Les étapes de la chaîne de fabrication et les scripts](docs/PIPELINE.md)
- `python outils/pipeline.py` : la chaîne en ligne de commande, sans ouvrir l'application

## Limites connues

- Quelques voitures n'ont pas de peinture réglable ou de décalcomanie, faute de données exploitables dans les fichiers du jeu (Homer's Car, The Mystery Machine…).
- Maps : il faut Blender 5 ou plus. Le décor est figé : pas de pluie ni de neige qui tombe, pas de particules, un public immobile.
- Si l'application et Rocket League sont sur deux disques différents, un dossier « RL Porting (travail) » est créé à la racine du disque du jeu ; tu peux le supprimer si tu désinstalles l'application.
- Testé avec Blender 5.2 ; Windows seulement. Avec la 5.3, prends plutôt la 5.3.1.

## Licence

Le code est publié sous licence MIT (voir `LICENSE`). Elle ne couvre pas le contenu de Rocket League.
Composants fournis dans le zip de l'application, chacun sous sa propre licence : Python (PSF), Pillow, cryptography, vgmstream (voir `outils/vgmstream/COPYING`).
