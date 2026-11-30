# Raccourci iOS « Lis-moi » (bouton Partager)

iOS n'autorise pas une web app à apparaître dans le menu Partager. Un raccourci de l'app **Raccourcis** fait le lien : il reçoit le fichier partagé et l'envoie au serveur. Comptez cinq minutes.

## Informations nécessaires

Dans l'appli Lis-moi → Réglages → « Raccourci iOS » :

- l'adresse d'envoi, de la forme `https://VOTRE_DOMAINE/api/documents` ;
- le **jeton** (bouton « Copier le jeton »).

## Création du raccourci

1. Ouvrez **Raccourcis** → `+` (nouveau raccourci). Nommez-le « Lis-moi ».
2. Touchez l'icône d'infos (ⓘ) en bas → activez **Afficher dans la feuille de partage**. Types acceptés : Fichiers, Images, PDF, Texte, URL, Articles Safari.
3. Ajoutez l'action **Recevoir … depuis Feuille de partage** (elle s'ajoute automatiquement en haut). Dans « Si aucune entrée » choisissez « Demander ».
4. Ajoutez l'action **Obtenir le contenu de l'URL** :
   - URL : l'adresse d'envoi ci-dessus ;
   - Méthode : **POST** ;
   - En-têtes : ajoutez `Authorization` avec la valeur `Bearer VOTRE_JETON` (le mot Bearer, un espace, puis le jeton) ;
   - Corps de la requête : **Formulaire** ;
   - Ajoutez un champ : clé `file`, type **Fichier**, valeur = la variable « Entrée du raccourci ».
5. (Facultatif) Ajoutez **Afficher la notification** avec le texte « Document envoyé à Lis-moi », ou **Ouvrir les URL** avec la variable `url` du résultat (« Obtenir la valeur du dictionnaire » → clé `url`) pour ouvrir l'appli directement sur le document.
6. Enregistrez.

## Variante pour les liens et le texte

Le champ `file` convient aux fichiers et images. Pour envoyer une page web ou un texte sélectionné, créez un second raccourci identique mais avec le champ de formulaire :

- clé `url`, type Texte, valeur « Entrée du raccourci » pour une page web (partagée depuis Safari) ;
- clé `text`, type Texte, valeur « Entrée du raccourci » pour un texte sélectionné.

Vous pouvez aussi, dans un seul raccourci, ajouter une action **Si** sur le type de l'entrée (« Entrée du raccourci » est une URL → champ `url`, sinon → champ `file`).

## Utilisation

Depuis Mail, Fichiers, Photos, Safari, WhatsApp… : Partager → **Lis-moi**. Quelques secondes à quelques minutes plus tard (selon la longueur), le document apparaît dans la bibliothèque, prêt à être écouté.

## Si ça ne marche pas

- Réponse `401` : le jeton est faux ou le mot de passe du serveur a changé (le jeton change avec lui). Recopiez-le depuis Réglages.
- Réponse `415` : format non pris en charge. Les PDF, Word, images, textes et pages web sont acceptés.
- Réponse `413` : fichier trop gros (limite `MAX_UPLOAD_MB`, 100 Mo par défaut).
