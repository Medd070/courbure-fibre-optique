# Surveillance des courbures excessives des câbles à fibre optique

**Elmehdi ATIFI et Ikram AILALI**

Master ISERT · Vision par ordinateur · FST de Mohammedia · 2026–2027

L’application mesure le rayon de courbure d’un ou de plusieurs câbles à partir d’une image, d’une vidéo ou d’une webcam. Après calibration, elle affiche le rayon minimal en millimètres et marque en rouge les zones où le câble est trop courbé.

[Rapport (PDF)](livrables/rapport.pdf) · [Démonstration (MP4, 2 min 56 s)](livrables/demonstration.mp4) · [Arcs à imprimer (A4)](exemples/arcs-a-imprimer.pdf)

![Alerte sur un câble réel. La portion en rouge correspond à la courbure excessive.](exemples/tableau-de-bord.jpg)

## Installation sous Windows

Nous avons testé l’application avec Python 3.12 (64 bits) et Tkinter. Si vous avez téléchargé le projet en ZIP, extrayez-le avant de commencer. Ouvrez PowerShell dans le dossier qui contient `main.py` et exécutez les deux commandes suivantes.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Premier essai sans caméra

```powershell
.\.venv\Scripts\python.exe main.py --image exemples/deux-arcs.png --reference-mm 100 --limit-mm 50
```

1. Cliquez sur **Calibrer** ou appuyez sur **C**. L’image se fige.
2. Dans la grande vue à gauche, cliquez au centre de chacun des deux points noirs situés sous les arcs. La distance entre ces repères représente **100 mm**.
3. Observez le tracé. L’arc de gauche a un rayon de **40 mm** et déclenche une alerte. Celui de droite a un rayon de **60 mm** et reste vert. Les valeurs mesurées peuvent varier légèrement selon la précision des clics.

Pour vérifier le rôle du seuil, passez **Rayon limite (mm)** de 50 à 30 et validez avec **Entrée**. Les deux arcs doivent alors apparaître en vert.

## Mesure avec la webcam

```powershell
.\.venv\Scripts\python.exe main.py
```

1. Fixez la caméra au-dessus d’un fond clair et uni. Placez le câble et une règle dans le même plan.
2. Dans **Référence (mm)**, saisissez la distance entre deux graduations, par exemple 100 mm, puis validez avec **Entrée**.
3. Cliquez sur **Calibrer**, puis sur les deux graduations dans la grande vue. Retirez la règle sans déplacer la caméra.
4. Réglez **Rayon limite (mm)** en fonction du câble étudié. Par défaut, le programme utilise 30 mm, soit 10 fois le diamètre de 3 mm choisi pour l’exemple.

Recommencez la calibration si vous déplacez la caméra, changez le zoom ou modifiez le plan de mesure. **Échap** annule la calibration en cours. **Q** ferme l’application lorsque le curseur est hors des champs de saisie.

Utilisez `--camera 1` pour essayer une autre caméra ou `--video "chemin/vers/cable.mp4"` pour analyser une vidéo du câble. La [vidéo de démonstration](livrables/demonstration.mp4) est un enregistrement du tableau de bord.

## Lecture des mesures

Le programme extrait la ligne médiane de chaque câble. Pour chaque point disposant de suffisamment de voisins de part et d’autre, il calcule le rayon du cercle passant par trois points. La calibration permet de convertir ce rayon en millimètres.

Le tableau de bord affiche le plus petit rayon mesuré. Une valeur isolée peut donc modifier le minimum sans déclencher d’alerte. L’alerte exige trois points consécutifs sous le seuil, avec une tolérance d’un demi-pixel convertie en millimètres.

| Réglage | Utilisation |
| --- | --- |
| Marge adaptative | Ajuster la séparation du câble et du fond en observant la vue **Masque**. |
| Aire minimale | Éliminer les petites régions parasites. |
| Morphologie | Régler la taille du noyau utilisé pour l’ouverture et la fermeture. |
| Fenêtre | Choisir la longueur du tracé utilisée pour calculer le rayon. Une fenêtre courte est plus sensible aux irrégularités du tracé. Une fenêtre trop longue peut atténuer une courbure locale. |

Deux câbles qui se touchent ou se croisent peuvent être détectés comme un seul objet. Les ombres marquées peuvent aussi perturber la segmentation.

## Essais

Les [six gabarits](exemples/arcs-a-imprimer.pdf) correspondent à des rayons de 20, 30, 40, 50, 60 et 80 mm. Imprimez-les en A4 à 100 % et vérifiez à la règle les 100 mm entre les centres des repères.

Les captures des essais du rapport sont regroupées par thème dans les dossiers [Précision](exemples/captures/precision), [Éclairage](exemples/captures/eclairage) et [Détection de plusieurs câbles](exemples/captures/detection-multiple).

Pour tester le calcul du rayon, la détection des alertes et l’analyse de l’image de synthèse sans ouvrir l’interface, lancez la commande suivante.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Organisation du code

| Fichier | Rôle |
| --- | --- |
| [main.py](main.py) | Calibration, segmentation et enchaînement des traitements. |
| [skeleton.py](skeleton.py) | Extraction et mise en ordre des points de la ligne médiane. |
| [vision.py](vision.py) | Séparation des câbles, rééchantillonnage, calcul des rayons et détection des zones critiques. |
| [interface.py](interface.py) | Acquisition des images, réglages et affichage du tableau de bord. |
