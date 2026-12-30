// SPDX-License-Identifier: AGPL-3.0-or-later
/* ==========================================================================
   kisk — langue de l'interface (français / anglais) et formats localisés.
   Chargé avant noyau.js, socle/ et app.js. Choix par navigateur (socle/prefs.js, chargé dans <head>) : localStorage
   « kisk.lang » ('fr' | 'en'), par défaut la langue du navigateur ; l'ancienne clé 1.x « kisk.langue » est reprise
   une fois. Changer de langue (menu utilisateur du socle) = enregistrer le choix puis recharger à la même ancre.

   t(texte, params) : la clé EST le texte français (lisible dans le code) ; le dictionnaire EN ci-dessous
   donne la traduction anglaise. Paramètres {nom} remplacés dans les deux langues. Une clé absente du
   dictionnaire reste en français : tests/test_i18n.py vérifie que chaque t()/tp()/plural() de app.js
   et index.html a sa traduction, et que chaque message d'erreur de main.py (detail des réponses HTTP, en
   français) est couvert par ERREURS_EN, traduit ici côté client. Écrans d'administration communs : clés
   'x.y' de socle/i18n.js et noyau.js (les erreurs du socle arrivent déjà traduites, en-tête X-Langue).
   ========================================================================== */
'use strict';
(() => {
const LANGUES = [{ code: 'fr', nom: 'Français' }, { code: 'en', nom: 'English' }];

function langueChoisie() {
  try {   // 1.x : « kisk.langue » -> « kisk.lang » (clé commune du socle)
    const ancien = localStorage.getItem('kisk.langue');
    if (ancien && !localStorage.getItem('kisk.lang') && (ancien === 'fr' || ancien === 'en')) localStorage.setItem('kisk.lang', ancien);
    localStorage.removeItem('kisk.langue');
  } catch { /* stockage interdit : langue du navigateur */ }
  return window.kyLangue.actuelle();
}
const LANGUE = langueChoisie();
const LOCALE = LANGUE === 'en' ? 'en-GB' : 'fr-FR';
const TZ = 'Europe/Paris';
document.documentElement.lang = LANGUE;

/* ------------------------------------------------------------------ dictionnaire anglais (JSON strict, lu par les tests) */
const EN = /*<en>*/{
 "Aide": "Help",
 "Code source": "Source code",
 "Données des ports absentes (ports-data.js).": "Port data missing (ports-data.js).",
 "et": "and",
 "Licence AGPL : le code source de ce service est disponible pour tous ses utilisateurs.": "AGPL license: the source code of this service is available to all its users.",
 "Ports": "Ports",
 "Ports et flux réseau": "Ports and network flows",
 "  ({min} à {max}, défaut {def})": "  ({min} to {max}, default {def})",
 " (adaptez le nom du conteneur). Il se trouve aussi dans le fichier ": " (adjust the container name). It is also in the file ",
 " (et une adresse en https://)": " (and an https:// address)",
 " (installée : {a})": " (installed: {a})",
 " (rouleau standard)": " (standard roll)",
 " : ": ": ",
 " du conteneur).": " of the container).",
 " du dossier de données.": " in the data folder.",
 " et l’index de ses {fichiers} seront effacés de kisk.": " and the index of its {fichiers} will be erased from kisk.",
 " modifications non enregistrées": " unsaved changes",
 " pour les étiquettes": " for labels",
 " utilisés sur {cap}": " used of {cap}",
 " · ex. {n}": " · copy {n}",
 " · tâche {x}": " · task {x}",
 " · tête {n} px": " · head {n} px",
 ". Firefox, Safari et iPhone/iPad ne gèrent pas Web Bluetooth : utilisez alors « Télécharger PNG » et l’appli Niimbot du téléphone.": ". Firefox, Safari and iPhone/iPad do not support Web Bluetooth: use \"Download PNG\" and the Niimbot phone app instead.",
 "10 caractères, majuscules et chiffres.": "10 characters, capital letters and digits.",
 "12 caractères minimum": "12 characters minimum",
 "20 derniers": "last 20",
 "<JETON>": "<TOKEN>",
 "accepté": "accepted",
 "Accès": "Access",
 "Accès par portail SSO actif : si kisk est publié derrière votre portail, ouvrez-le par l’adresse du portail.": "SSO portal access is active: if kisk is published behind your portal, open it through the portal address.",
 "Accès refusé : {d}.": "Access denied: {d}.",
 "Accès refusé par le navigateur (la page doit être en https://).": "Access denied by the browser (the page must use https://).",
 "actif": "active",
 "Action": "Action",
 "Active Directory enregistré (inactif).": "Active Directory saved (inactive).",
 "Active Directory enregistré et actif.": "Active Directory saved and active.",
 "Activer la connexion par Keycloak": "Enable Keycloak sign-in",
 "Activer la connexion par l’annuaire": "Enable directory sign-in",
 "Administrateur": "Administrator",
 "Administration": "Administration",
 "Adresse du serveur kisk": "kisk server address",
 "Afficher plus ({n} restant)": "Show more ({n} remaining)",
 "Afficher plus ({n} restants)": "Show more ({n} remaining)",
 "Ajout impossible": "Cannot add",
 "Ajouter / retirer de la sélection d’étiquettes": "Add to / remove from the label selection",
 "Ajouter un compte local": "Add a local account",
 "Ajouter un compte local de secours": "Add a local fallback account",
 "Ajouter un tag": "Add a tag",
 "Ajouter un tag + Entrée": "Add a tag + Enter",
 "Ajoutez un compte en scannant ce QR code.": "Add an account by scanning this QR code.",
 "Aller à la connexion": "Go to sign-in",
 "Annuler": "Cancel",
 "Aperçu": "Overview",
 "Aperçu Niimbot (pixels réels)": "Niimbot preview (actual pixels)",
 "Aperçu à l’échelle": "Preview to scale",
 "Appairage : ": "Pairing: ",
 "Application d’authentification": "Authenticator app",
 "Application TOTP": "TOTP app",
 "Archives": "Archives",
 "Assistant de premier démarrage": "First-start wizard",
 "Attribut utilisateur": "User attribute",
 "Aucun": "None",
 "aucun": "none",
 "aucun : connexion refusée (aucun groupe autorisé)": "none: sign-in refused (no allowed group)",
 "Aucun compte local": "No local account",
 "Aucun compte local.": "No local account.",
 "Aucun disque": "No disks",
 "Aucun disque ne correspond": "No matching disk",
 "Aucun disque pour l’instant.": "No disks yet.",
 "Aucun résultat pour « {q} »": "No results for \"{q}\"",
 "Aucun scan": "No scans",
 "aucun scan": "no scans",
 "Aucun élément ne correspond au filtre": "No item matches the filter",
 "aucune": "none",
 "Aucune couleur": "No colour",
 "Aucune donnée": "No data",
 "Aucune imprimante choisie (sélection annulée).": "No printer chosen (selection cancelled).",
 "Aucune méthode de connexion n’est active : passez par le portail SSO qui publie kisk.": "No sign-in method is enabled: go through the SSO portal that publishes kisk.",
 "Aucune méthode de connexion n’est active.": "No sign-in method is enabled.",
 "Aucune partition": "No partitions",
 "Aucune partition indexée": "No indexed partition",
 "aucune étiquette": "no labels",
 "Aucune étiquette à imprimer.": "Nothing to print.",
 "Auteurs": "Authors",
 "Autorisation": "Authorization",
 "Autre": "Other",
 "Autre couleur": "Custom colour",
 "Autre couleur…": "Custom colour…",
 "Autres": "Other",
 "Bande de couleur": "Colour band",
 "Bibliothèque Niimbot non chargée (vendor/niimbluelib). Rechargez la page.": "Niimbot library not loaded (vendor/niimbluelib). Reload the page.",
 "Bibliothèque Niimbot non chargée.": "Niimbot library not loaded.",
 "Bluetooth désactivé ou absent sur cet appareil.": "Bluetooth is off or missing on this device.",
 "Bluetooth indisponible : utilisez Chrome ou Edge sur PC/Android.": "Bluetooth unavailable: use Chrome or Edge on PC/Android.",
 "Bluetooth indisponible dans ce navigateur. ": "Bluetooth is unavailable in this browser. ",
 "Bouton « Se connecter avec Keycloak » ; rôle selon les groupes du jeton.": "\"Sign in with Keycloak\" button; role from the token groups.",
 "Brancher": "Plug in",
 "Branchez un disque USB ou une carte SD et lancez le scanner : le disque apparaîtra ici avec son code KD-xxxx et tout son contenu.": "Plug in a USB drive or an SD card and run the scanner: the disk will show up here with its KD-xxxx code and all its content.",
 "Capacité": "Capacity",
 "Capacité + type": "Capacity + type",
 "Carte SD": "SD card",
 "Carte SD (MMC)": "SD card (MMC)",
 "Cartes": "Cards",
 "Case déjà utilisée": "Slot already used",
 "Catégorie": "Category",
 "Ce code prouve que vous administrez le serveur qui héberge kisk.": "This code proves that you administer the server hosting kisk.",
 "Certificat de l’autorité (PEM, facultatif)": "Authority certificate (PEM, optional)",
 "Cette clé n’est montrée qu’ici et reste valable 15 minutes, le temps de terminer l’assistant.": "This key is only shown here and stays valid for 15 minutes, long enough to finish the wizard.",
 "Chargement impossible": "Loading failed",
 "Chargement…": "Loading…",
 "Chrome ou Edge sur PC ou Android requis. Sinon : « Télécharger PNG » et impression depuis l’appli Niimbot.": "Chrome or Edge on PC or Android required. Otherwise: \"Download PNG\" and print from the Niimbot app.",
 "Claim de l’utilisateur": "User claim",
 "Claim des groupes": "Groups claim",
 "Client confidentiel (Client authentication activé), flux standard, PKCE S256 ; mapper « Group Membership » vers le claim des groupes.": "Confidential client (Client authentication on), standard flow, PKCE S256; \"Group Membership\" mapper to the groups claim.",
 "Cliquez la première case libre de la planche ; les cases hachurées sont déjà utilisées.": "Click the first free slot on the sheet; hatched slots are already used.",
 "Clé secrète": "Secret key",
 "Clé USB": "USB stick",
 "cn ou sAMAccountName ; groupes imbriqués pris en compte": "cn or sAMAccountName; nested groups included",
 "Cochez des disques pour imprimer leurs étiquettes": "Tick disks to print their labels",
 "Cochez des disques pour imprimer leurs étiquettes en une fois.": "Tick disks to print all their labels at once.",
 "Code d’installation": "Installation code",
 "Code d’installation invalide : vérifiez-le dans les journaux du conteneur (docker logs kisk).": "Invalid installation code: check it in the container logs (docker logs kisk).",
 "Code KD-xxxx": "KD-xxxx code",
 "Code TOTP": "TOTP code",
 "Code TOTP incorrect : saisissez le code affiché maintenant (vérifiez aussi l’heure du téléphone).": "Wrong TOTP code: enter the code shown right now (also check the phone's clock).",
 "Code, nom, modèle, série, emplacement…": "Code, name, model, serial, location…",
 "Collez le jeton pour l’insérer dans les commandes": "Paste the token to insert it into the commands",
 "Commencer à la case {n}": "Start at slot {n}",
 "Compte": "Account",
 "Compte administrateur": "Administrator account",
 "Compte ajouté dans l’application — continuer": "Account added in the app — continue",
 "Compte de liaison": "Bind account",
 "Compte local": "Local account",
 "compte local": "local account",
 "Compte local de secours : il reste utilisable même si Keycloak ou l’annuaire sont indisponibles.": "Local fallback account: it keeps working even if Keycloak or the directory is down.",
 "Compte local « {nom} » créé.": "Local account \"{nom}\" created.",
 "Compte local « {nom} » supprimé.": "Local account \"{nom}\" deleted.",
 "Compte local, ou compte de l’annuaire (DOMAINE\\nom, nom ou nom@domaine)": "Local account, or directory account (DOMAIN\\name, name or name@domain)",
 "Compte « {nom} » créé : bienvenue dans kisk.": "Account \"{nom}\" created: welcome to kisk.",
 "Comptes locaux": "Local accounts",
 "Comptes locaux de secours": "Local fallback accounts",
 "Confirmation du mot de passe": "Confirm password",
 "Confirmer": "Confirm",
 "Connecter (Bluetooth)": "Connect (Bluetooth)",
 "Connecter (USB)": "Connect (USB)",
 "Connectez d’abord l’imprimante : « Connecter (Bluetooth) » ou « Connecter (USB) ».": "Connect the printer first: \"Connect (Bluetooth)\" or \"Connect (USB)\".",
 "Connecté : {u}": "Signed in: {u}",
 "Connexion": "Sign in",
 "Connexion Keycloak refusée : {e}": "Keycloak sign-in refused: {e}",
 "Connexion Niimbot impossible": "Cannot connect to the Niimbot",
 "Connexion refusée : {d}.": "Sign-in refused: {d}.",
 "Connexion…": "Connecting…",
 "consultation seule": "read only",
 "consultation seule, sans édition ni Réglages": "read only, no editing and no Settings",
 "Contenu": "Content",
 "Contenu : ": "Content: ",
 "Contenu de chaque disque": "Content of every disk",
 "Contenu de l’étiquette": "Label content",
 "Contenu principal": "Main content",
 "Contenu principal indisponible": "Main content unavailable",
 "Contenu, provenance, état…": "Content, origin, condition…",
 "Continuer": "Continue",
 "Copie impossible : sélectionnez la commande et copiez-la à la main.": "Copy failed: select the command and copy it by hand.",
 "Copie impossible : sélectionnez le texte et copiez-le à la main.": "Copy failed: select the text and copy it by hand.",
 "Copier": "Copy",
 "Copier la commande": "Copy the command",
 "Copié": "Copied",
 "Couleur": "Colour",
 "Couleur d’étiquette": "Label colour",
 "création du compte administrateur local": "creating the local administrator account",
 "Créer le compte": "Create the account",
 "Créer le compte et entrer": "Create the account and enter",
 "Créé le": "Created",
 "Câble USB (Web Serial)": "USB cable (Web Serial)",
 "C’est le compte de votre session actuelle.": "This is the account of your current session.",
 "c’est le navigateur qui affiche les imprimantes Niimbot proches (ex. D110-xxxx), choisissez la vôtre. En câble : « Connecter (USB) » puis le port série. ": "the browser lists the nearby Niimbot printers (e.g. D110-xxxx), pick yours. With a cable: \"Connect (USB)\" then the serial port. ",
 "Dans le pilote de l’imprimante d’étiquettes, choisissez le même format de rouleau ; chaque étiquette sort sur sa propre page.": "In the label printer driver, choose the same roll size; each label prints on its own page.",
 "Dans PowerShell, depuis le dossier du fichier téléchargé": "In PowerShell, from the folder of the downloaded file",
 "Date": "Date",
 "Date du dernier scan": "Last scan date",
 "Densité (noirceur) : ": "Density (darkness): ",
 "dernier": "latest",
 "Dernier scan": "Last scan",
 "Derniers scans": "Recent scans",
 "Dernière connexion": "Last sign-in",
 "Dernière vérification : {d}": "Last check: {d}",
 "Disque": "Disk",
 "disque": "disk",
 "Disque dur": "Hard drive",
 "Disques": "Disks",
 "disques": "disks",
 "Disques et cartes SD répertoriés": "Catalogued disks and SD cards",
 "Disques répertoriés": "Catalogued disks",
 "DK-11202 · rouleau QL, étiquette expédition": "DK-11202 · QL roll, shipping label",
 "DK-11209 · rouleau QL, étiquette adresse": "DK-11209 · QL roll, address label",
 "Documents": "Documents",
 "DOMAINE\\nom ou nom@domaine": "DOMAIN\\name or name@domain",
 "DOMAINE\\nom, nom ou nom@domaine": "DOMAIN\\name, name or name@domain",
 "Dossier": "Folder",
 "dossier": "folder",
 "Dossier illisible": "Unreadable folder",
 "Dossier parent": "Parent folder",
 "Dossier vide": "Empty folder",
 "dossiers": "folders",
 "Durée": "Duration",
 "Déconnecter": "Disconnect",
 "Déconnexion impossible": "Cannot sign out",
 "Découverte de l’émetteur…": "Discovering the issuer…",
 "défini": "set",
 "Dépôt": "Repository",
 "développement": "development",
 "Efface la fiche, ses partitions et l’index de ses {fichiers}. Le contenu du disque lui-même n’est pas touché ; un nouveau scan le répertoriera à nouveau.": "Erases the record, its partitions and the index of its {fichiers}. The disk content itself is not touched; a new scan will catalogue it again.",
 "Effacer le secret enregistré": "Erase the stored secret",
 "Effacer les filtres": "Clear filters",
 "Emplacement": "Location",
 "Emplacement : ": "Location: ",
 "En cas de panne de Keycloak, de l’annuaire ou du portail, plus personne ne pourra entrer.": "If Keycloak, the directory or the portal fails, nobody will be able to get in.",
 "Encore un caractère…": "One more character…",
 "Enregistrement impossible": "Cannot save",
 "Enregistrement refusé : {e}": "Save refused: {e}",
 "Enregistrer": "Save",
 "Entrée pour ajouter un groupe": "Enter to add a group",
 "Envoi à l’imprimante…": "Sending to the printer…",
 "Erreur": "Error",
 "erreur inconnue": "unknown error",
 "Erreur inconnue.": "Unknown error.",
 "Erreurs": "Errors",
 "Essayés dans l’ordre ; ldaps://hôte:636, ou ldap://hôte:389 avec StartTLS.": "Tried in order; ldaps://host:636, or ldap://host:389 with StartTLS.",
 "Ex. 2 : une étiquette sur le disque, une sur sa boîte.": "E.g. 2: one label on the disk, one on its box.",
 "ex. kisk-admins + Entrée": "e.g. kisk-admins + Enter",
 "ex. kisk-lecture + Entrée": "e.g. kisk-lecture + Enter",
 "Ex. tiroir du bureau, boîte 2…": "E.g. desk drawer, box 2…",
 "Exemplaires et planche": "Copies and sheet",
 "Exemples": "Examples",
 "Export PNG impossible pour {code}.": "PNG export failed for {code}.",
 "Exécutables": "Executables",
 "Facultatif : il reste dans cette page, rien n’est enregistré. Sinon, remplacez <JETON> à la main.": "Optional: it stays in this page, nothing is stored. Otherwise, replace <TOKEN> by hand.",
 "Fermer": "Close",
 "Fermer (Échap)": "Close (Esc)",
 "Fiche {code} enregistrée.": "{code} saved.",
 "fichier": "file",
 "Fichiers": "Files",
 "fichiers": "files",
 "Fichiers indexés": "Indexed files",
 "Filtrer ce dossier…": "Filter this folder…",
 "Filtrer les disques": "Filter disks",
 "Fin d’impression Niimbot": "End of Niimbot printing",
 "Format": "Format",
 "gamme B": "B series",
 "Gamme B (B1, B21, B3S…)": "B series (B1, B21, B3S…)",
 "Groupes administrateurs": "Administrator groups",
 "Groupes lecture": "Read-only groups",
 "Groupes trouvés": "Groups found",
 "Historique des scans": "Scan history",
 "Hôte": "Host",
 "Hôte du scan": "Scan host",
 "Identifiant": "Username",
 "Identifiant : minuscules, chiffres, . _ -, 3 à 32 caractères, commençant par une lettre.": "Username: lower case, digits, . _ -, 3 to 32 characters, starting with a letter.",
 "Identifiant du compte local": "Local account username",
 "Identifiant et mot de passe de l’annuaire ({n} serveur) ; rôle selon les groupes.": "Directory username and password ({n} server); role from groups.",
 "Identifiant et mot de passe de l’annuaire ({n} serveurs) ; rôle selon les groupes.": "Directory username and password ({n} servers); role from groups.",
 "Identifiez-vous : vous arriverez ensuite sur le disque du QR code.": "Sign in: you will then land on the disk of the QR code.",
 "Identifiez-vous pour accéder à kisk.": "Sign in to access kisk.",
 "il y a {n} h": "{n} h ago",
 "il y a {n} jour": "{n} day ago",
 "il y a {n} jours": "{n} days ago",
 "il y a {n} min": "{n} min ago",
 "Images disque": "Disk images",
 "Impossible de charger la page": "Cannot load the page",
 "Impression Niimbot interrompue": "Niimbot printing interrupted",
 "Impression thermique noir et blanc : pas de couleur": "Black-and-white thermal printing: no colour",
 "Imprimante connectée (modèle non reconnu).": "Printer connected (unrecognised model).",
 "Imprimante connectée : {modele}.": "Printer connected: {modele}.",
 "Imprimante Niimbot — impression directe": "Niimbot printer — direct printing",
 "Imprimer": "Print",
 "Imprimer les étiquettes": "Print labels",
 "Imprimer sur la Niimbot": "Print on the Niimbot",
 "Imprimez d’abord une page test sur papier ordinaire et superposez-la à la planche pour vérifier l’alignement.": "First print a test page on plain paper and lay it over the sheet to check alignment.",
 "Imprimé sur l’étiquette.": "Printed on the label.",
 "inactif": "inactive",
 "Inactif : aucune clé de passerelle définie (variable ": "Inactive: no gateway key set (variable ",
 "Indiquez le code d’installation.": "Enter the installation code.",
 "Indiquez votre identifiant.": "Enter your username.",
 "Indiquez votre mot de passe.": "Enter your password.",
 "Interrogation de GitHub…": "Querying GitHub…",
 "Interrogation de l’annuaire…": "Querying the directory…",
 "Interroge la découverte OIDC de l’émetteur enregistré": "Queries the OIDC discovery of the saved issuer",
 "Inventaire": "Inventory",
 "Inventaire des disques USB et cartes SD, étiquettes à QR code.": "Inventory of USB drives and SD cards, QR code labels.",
 "jamais": "never",
 "Jeton d’ingestion (KISK_TOKEN)": "Ingestion token (KISK_TOKEN)",
 "kisk a été écrit avec l'aide d'une IA : malgré tous ses talents, elle se trompe parfois, exactement comme les humains. Vérifiez vos sauvegardes 😊": "kisk was written with the help of an AI: for all its talents, it sometimes gets things wrong, exactly like humans do. Check your backups 😊",
 "kisk est à jour (dernière release : {v}).": "kisk is up to date (latest release: {v}).",
 "kisk est à jour.": "kisk is up to date.",
 "kisk injoignable": "kisk unreachable",
 "kisk {v} est disponible (installée : {a}). Cliquez pour les détails.": "kisk {v} is available (installed: {a}). Click for details.",
 "kisk — tableau de bord": "kisk — dashboard",
 "Keycloak enregistré (inactif).": "Keycloak saved (inactive).",
 "Keycloak enregistré et actif.": "Keycloak saved and active.",
 "Keycloak et Active Directory se configurent ensuite dans Réglages › Accès.": "Keycloak and Active Directory are configured afterwards in Settings › Access.",
 "la commande avec l’adresse du serveur et le jeton.": "the command with the server address and the token.",
 "La confirmation ne correspond pas au mot de passe.": "The confirmation does not match the password.",
 "la Niimbot": "the Niimbot",
 "La tête de l’imprimante fait {tete} px ({mm} mm) pour une étiquette de {cross} px : le bord hors tête ne sera pas imprimé.": "The printer head is {tete} px ({mm} mm) wide for a {cross} px label: the edge outside the head will not be printed.",
 "LabelWriter, grande adresse": "LabelWriter, large address",
 "LabelWriter, multi-usage": "LabelWriter, multipurpose",
 "Lancer": "Run",
 "Lancer le scanner": "Run the scanner",
 "Langue": "Language",
 "Thème": "Theme",
 "Auto (système)": "Auto (system)",
 "Clair": "Light",
 "Sombre": "Dark",
 "ldaps://dc01.exemple.lan:636 + Entrée": "ldaps://dc01.example.lan:636 + Enter",
 "Le code est écrit dans les journaux du conteneur au premier démarrage, ligne « Code d’installation » : ": "The code is written in the container logs at first start, line \"Installation code\": ",
 "Le code TOTP compte 6 chiffres (ou laissez-le vide pour un compte de l’annuaire).": "The TOTP code has 6 digits (or leave it empty for a directory account).",
 "Le code TOTP compte 6 chiffres.": "The TOTP code has 6 digits.",
 "Le compte local est protégé par un mot de passe et un code à usage unique (TOTP).": "The local account is protected by a password and a one-time code (TOTP).",
 "Le dernier scan n’a remonté aucune partition lisible.": "The last scan found no readable partition.",
 "Le disque ": "Disk ",
 "le disque apparaît avec son code KD-xxxx : imprimez son étiquette.": "the disk shows up with its KD-xxxx code: print its label.",
 "le disque USB, la clé ou la carte SD sur le PC.": "the USB drive, stick or SD card into the PC.",
 "Le mot de passe doit compter au moins 12 caractères.": "The password must be at least 12 characters long.",
 "Le reverse-proxy SSO pose l’en-tête secret convenu : ses utilisateurs entrent en administrateur, la déconnexion se fait sur le portail.": "The SSO reverse proxy sets the agreed secret header: its users enter as administrators, sign-out happens on the portal.",
 "le scanner (Linux ou Windows) ci-dessous.": "the scanner (Linux or Windows) below.",
 "Le test porte sur la configuration enregistrée : enregistrez d’abord vos modifications.": "The test uses the saved configuration: save your changes first.",
 "le {date}": "on {date}",
 "Lecture": "Read-only",
 "Lecture du dossier…": "Reading the folder…",
 "les 6 chiffres affichés maintenant par l’application": "the 6 digits shown right now by the app",
 "Les 6 chiffres de l’application d’authentification ; laisser vide pour un compte de l’annuaire.": "The 6 digits from the authenticator app; leave empty for a directory account.",
 "Les 6 chiffres de l’application d’authentification.": "The 6 digits from the authenticator app.",
 "Les données présentes sur le disque ne sont pas touchées.": "Data on the disk itself is not touched.",
 "Liaison perdue avec l’imprimante (éteinte, trop loin ou déjà connectée ailleurs). ": "Lost link with the printer (off, too far or already connected elsewhere). ",
 "Libellé": "Label",
 "Licence": "License",
 "Lien otpauth://": "otpauth:// link",
 "Liste des disques indisponible": "Disk list unavailable",
 "liste les disques USB / SD détectés, sans rien envoyer": "lists the detected USB / SD disks, without sending anything",
 "L’adresse du realm, sans /.well-known/openid-configuration.": "The realm address, without /.well-known/openid-configuration.",
 "L’adresse « #{p} » ne correspond à aucun écran.": "The address \"#{p}\" does not match any screen.",
 "L’imprimante connectée ({modele}) n’est pas de la famille de ce format ({famille}). Choisissez un format de sa gamme.": "The connected printer ({modele}) is not in this format's family ({famille}). Choose a format from its range.",
 "L’imprimante ne répond pas (délai dépassé). Vérifiez rouleau et couvercle. ": "The printer does not answer (timeout). Check the roll and the lid. ",
 "L’inventaire de vos disques USB et cartes SD : contenu, recherche, étiquettes à QR code.": "The inventory of your USB drives and SD cards: content, search, QR code labels.",
 "Menu": "Menu",
 "Mettre à jour (sur le serveur Docker, dans le dossier deploiement de kisk ; les données sont conservées) :": "Update (on the Docker host, in the kisk deploiement folder; data is kept):",
 "minuscules, chiffres, . _ - ; 3 à 32 caractères, commence par une lettre": "lower case, digits, . _ -; 3 to 32 characters, starts with a letter",
 "Mise à jour {v}": "Update {v}",
 "Mises à jour": "Updates",
 "Mode développement : pas de session à fermer.": "Development mode: no session to close.",
 "Modifiez la recherche ou les filtres.": "Change the search or the filters.",
 "Modifié le": "Modified",
 "Modèle inconnu": "Unknown model",
 "Mot de passe": "Password",
 "Mot de passe (facultatif)": "Password (optional)",
 "mot de passe + TOTP, rôle administrateur": "password + TOTP, administrator role",
 "Mot de passe de liaison": "Bind password",
 "Méthodes d’accès": "Access methods",
 "Navigation principale": "Main navigation",
 "ne passez pas par les réglages Bluetooth de Windows ou d’Android. Allumez l’imprimante, cliquez « Connecter (Bluetooth) » : ": "do not go through the Windows or Android Bluetooth settings. Turn the printer on, click \"Connect (Bluetooth)\": ",
 "ne scanne que ce disque (nom du périphérique, voir --list)": "scans only this disk (device name, see --list)",
 "Niimbot D110 / D11 / D101 (impression directe Bluetooth)": "Niimbot D110 / D11 / D101 (direct Bluetooth printing)",
 "Niimbot gamme B (impression directe Bluetooth)": "Niimbot B series (direct Bluetooth printing)",
 "Nom": "Name",
 "Nom ou chemin de fichier : vacances, .iso, DCIM/2019…": "File name or path: holidays, .iso, DCIM/2019…",
 "non configuré": "not configured",
 "Non connectée": "Not connected",
 "Non disponible sur la petite étiquette 40 × 15 mm": "Not available on the small 40 × 15 mm label",
 "non défini": "not set",
 "Notes": "Notes",
 "Nouveau compte local administrateur, avec la clé TOTP de l’étape précédente.": "New local administrator account, with the TOTP key from the previous step.",
 "N°": "No.",
 "octet": "byte",
 "octets": "bytes",
 "ou compte local de secours": "or local fallback account",
 "ou identifiant et mot de passe": "or username and password",
 "Outils": "Tools",
 "Ouvrez une application d’authentification sur votre téléphone (FreeOTP, Aegis, Google ou Microsoft Authenticator…).": "Open an authenticator app on your phone (FreeOTP, Aegis, Google or Microsoft Authenticator…).",
 "page": "page",
 "Page introuvable": "Page not found",
 "Page {p} / {n}": "Page {p} / {n}",
 "pages": "pages",
 "papier {taille}, marges « Aucune », échelle 100 % (pas « Ajuster à la page »), sans en-têtes ni pieds de page. ": "paper {taille}, margins \"None\", scale 100% (not \"Fit to page\"), no headers or footers. ",
 "Paramétrez et activez ci-dessous.": "Configure and enable below.",
 "Parcourir": "Browse",
 "Partition": "Partition",
 "partition {n}": "partition {n}",
 "Partitions": "Partitions",
 "Pas encore de fichier indexé.": "No indexed file yet.",
 "Pas encore vérifié.": "Not checked yet.",
 "Petite étiquette : code + QR seulement": "Small label: code + QR only",
 "Photos": "Photos",
 "Pixels réels de l’imprimante agrandis ×{z}": "Actual printer pixels enlarged ×{z}",
 "planche": "sheet",
 "Planche A4, 2 × 7 = 14 étiquettes": "A4 sheet, 2 × 7 = 14 labels",
 "Planche A4, 3 × 7 = 21 étiquettes": "A4 sheet, 3 × 7 = 21 labels",
 "Planche entamée : case de départ {n} / {total}": "Used sheet: start slot {n} / {total}",
 "Planche neuve (case 1)": "New sheet (slot 1)",
 "Planche {n} / {total}": "Sheet {n} / {total}",
 "planches": "sheets",
 "Planches A4": "A4 sheets",
 "Port USB inaccessible (déjà utilisé par une autre appli ?). ": "USB port unavailable (already used by another app?). ",
 "Portail SSO (passerelle)": "SSO portal (gateway)",
 "portail SSO (passerelle)": "SSO portal (gateway)",
 "Portées": "Scopes",
 "PowerShell 5 ou plus": "PowerShell 5 or later",
 "Premier démarrage": "First start",
 "premier démarrage": "first start",
 "Propriétés": "Properties",
 "Précédent": "Previous",
 "Préparation de la clé TOTP…": "Preparing the TOTP key…",
 "Préparation de l’image impossible": "Cannot prepare the image",
 "Préparation des étiquettes…": "Preparing labels…",
 "Python 3, bibliothèque standard uniquement": "Python 3, standard library only",
 "Périphérique": "Device",
 "QR : SVG invalide": "QR: invalid SVG",
 "QR code (ouvre la fiche)": "QR code (opens the record)",
 "QR code indisponible : saisissez la clé.": "QR code unavailable: type the key.",
 "QR code vers la liste des fichiers": "QR code to the file list",
 "QR code à scanner avec l’application d’authentification": "QR code to scan with the authenticator app",
 "QR illisible (taille {n})": "Unreadable QR (size {n})",
 "QR indisponible ({s})": "QR unavailable ({s})",
 "QR vide": "Empty QR",
 "Que cherchez-vous ?": "What are you looking for?",
 "Qui peut ouvrir une session dans kisk, et comment. Les scanners utilisent leur jeton (KISK_TOKEN), indépendant de ces réglages.": "Who can sign in to kisk, and how. Scanners use their own token (KISK_TOKEN), independent of these settings.",
 "qui peut ouvrir une session, et comment": "who can sign in, and how",
 "Racine": "Root",
 "Racine de la partition": "Partition root",
 "Rafraîchissement impossible": "Cannot refresh",
 "Recherche": "Search",
 "Recherche de fichiers": "File search",
 "Recherche impossible": "Search failed",
 "Recherche sur tous les disques": "Search across all disks",
 "Rechercher": "Search",
 "Rechercher un fichier": "Search for a file",
 "Recherche…": "Searching…",
 "Recommencer": "Start over",
 "Relancez le scanner sur ce disque.": "Run the scanner again on this disk.",
 "Remplissage": "Usage",
 "Retirer": "Remove",
 "Retirer {x}": "Remove {x}",
 "Retirer « {x} »": "Remove \"{x}\"",
 "Revoir le QR code": "Show the QR code again",
 "Rouleaux (une étiquette par page)": "Rolls (one label per page)",
 "Réessayer": "Retry",
 "Réglages": "Settings",
 "Réglages d’impression : ": "Print settings: ",
 "Réglages › Accès": "Settings › Access",
 "Répartition par catégorie": "Breakdown by category",
 "Réservé aux administrateurs": "Administrators only",
 "Résultats": "Results",
 "Rôle obtenu": "Resulting role",
 "Sans accès Internet (cas du réseau de prod), consultez la page des releases depuis un poste connecté.": "Without Internet access (as on the production network), check the releases page from a connected computer.",
 "Sans appareil photo : saisissez la clé ci-dessous (type « basé sur le temps », 6 chiffres, 30 s).": "Without a camera: type the key below (\"time-based\", 6 digits, 30 s).",
 "Sans utilisateur : liaison du compte de service seulement. Avec : authentification, groupes trouvés et rôle obtenu.": "Without a user: service account bind only. With one: authentication, groups found and resulting role.",
 "Scan {date}": "Scan {date}",
 "Scan {quand}": "Scanned {quand}",
 "Scanner": "Scanner",
 "Scanner tous les disques USB / SD branchés": "Scan every plugged-in USB / SD disk",
 "Scanner un disque": "Scan a disk",
 "Scanné le {date}": "Scanned on {date}",
 "Se connecter": "Sign in",
 "Se connecter avec Keycloak": "Sign in with Keycloak",
 "Se déconnecter": "Sign out",
 "Secret du client": "Client secret",
 "Serveur": "Server",
 "Serveur ": "Server ",
 "Serveur et jeton": "Server and token",
 "Serveur kisk injoignable ({e})": "kisk server unreachable ({e})",
 "Serveurs": "Servers",
 "Session expirée : reconnectez-vous, vous reviendrez sur la page où vous étiez.": "Session expired: sign in again, you will return to the page you were on.",
 "Session expirée : reconnectez-vous.": "Session expired: please sign in again.",
 "Session ouverte par le portail SSO : la déconnexion se fait depuis le portail.": "Session opened by the SSO portal: sign out from the portal.",
 "Son mot de passe et sa clé TOTP seront effacés.": "Its password and TOTP key will be erased.",
 "StartTLS (serveurs ldap://)": "StartTLS (ldap:// servers)",
 "Suivant": "Next",
 "Suppression impossible": "Cannot delete",
 "Suppression refusée": "Deletion refused",
 "Supprimer": "Delete",
 "Supprimer ce disque de l’inventaire": "Remove this disk from the inventory",
 "Supprimer définitivement": "Delete permanently",
 "Supprimer le compte local « {nom} » ?": "Delete the local account \"{nom}\"?",
 "Supprimer {code} ?": "Delete {code}?",
 "svc-kisk@exemple.lan ou CN=…,DC=exemple,DC=lan": "svc-kisk@example.lan or CN=…,DC=example,DC=lan",
 "Système": "File system",
 "Sélectionner": "Select",
 "Sélectionner pour les étiquettes": "Select for labels",
 "Sélectionné": "Selected",
 "Tableau": "Table",
 "Tableau de bord": "Dashboard",
 "Taille": "Size",
 "Taille réelle (écran 96 ppp)": "Actual size (96 dpi screen)",
 "Terminé : {n}.": "Done: {n}.",
 "Tester": "Test",
 "Tester la configuration enregistrée": "Test the saved configuration",
 "Tous": "All",
 "Tous les disques": "All disks",
 "Tout désélectionner": "Deselect all",
 "Tout sélectionner": "Select all",
 "Tout sélectionner ({n})": "Select all ({n})",
 "Toutes les catégories": "All categories",
 "Toutes les étiquettes (tags)": "All tags",
 "Trop de tentatives : {d}.": "Too many attempts: {d}.",
 "Type": "Type",
 "Télécharger": "Download",
 "Télécharger PNG": "Download PNG",
 "Télécharger {f}": "Download {f}",
 "Un PNG par étiquette, à la résolution de l’imprimante (8 px/mm), pour l’appli Niimbot du téléphone": "One PNG per label, at the printer resolution (8 px/mm), for the Niimbot phone app",
 "UPN ou DN d’un compte de service en lecture.": "UPN or DN of a read-only service account.",
 "URL de l’émetteur (realm)": "Issuer URL (realm)",
 "URL publique de kisk (facultative)": "kisk public URL (optional)",
 "USB (Web Serial) indisponible : utilisez Chrome ou Edge sur PC.": "USB (Web Serial) unavailable: use Chrome or Edge on PC.",
 "Utilisateur": "User",
 "utilisateur": "user",
 "Utilisateur (facultatif)": "User (optional)",
 "Utilisateur connecté": "Signed-in user",
 "Utilisez Chrome ou Edge sur PC/Android": "Use Chrome or Edge on PC/Android",
 "Utilisé": "Used",
 "Version": "Version",
 "Version {v} disponible": "Version {v} available",
 "Versions publiées": "Releases",
 "Vide = adresse vue par le serveur (en-têtes X-Forwarded-* du reverse-proxy).": "Empty = address seen by the server (X-Forwarded-* headers of the reverse proxy).",
 "vide = conserver le secret enregistré": "empty = keep the stored secret",
 "Vide = magasin de certificats du système.": "Empty = system certificate store.",
 "Vider la sélection": "Clear selection",
 "Vidéos": "Videos",
 "Voir la release": "View the release",
 "Voir les disques": "View disks",
 "Volume": "Volume",
 "Volume indexé / capacité": "Indexed size / capacity",
 "vous": "you",
 "vu la 1re fois le {date}": "first seen on {date}",
 "Vérification désactivée (variable KISK_DEPOT_MAJ vide ou invalide).": "Checking disabled (KISK_DEPOT_MAJ variable empty or invalid).",
 "Vérification impossible : {e}": "Check failed: {e}",
 "Vérifier le certificat du serveur": "Verify the server certificate",
 "Vérifier les mises à jour": "Check for updates",
 "Web Serial indisponible : Chrome ou Edge sur PC": "Web Serial unavailable: Chrome or Edge on PC",
 "Zone de danger": "Danger zone",
 "{cap} de capacité · {used} utilisés": "{cap} capacity · {used} used",
 "{code} supprimé de l’inventaire.": "{code} removed from the inventory.",
 "{de}–{a} sur {total}": "{de}–{a} of {total}",
 "{n} / 12 caractères minimum": "{n} / 12 characters minimum",
 "{n} caractères ✓": "{n} characters ✓",
 "{n} compte de secours, mot de passe + TOTP.": "{n} fallback account, password + TOTP.",
 "{n} comptes de secours, mot de passe + TOTP.": "{n} fallback accounts, password + TOTP.",
 "{n} sur {imprimante}.": "{n} on {imprimante}.",
 "{p} de la capacité totale": "{p} of total capacity",
 "{w} × {h} px à 203 dpi": "{w} × {h} px at 203 dpi",
 "« -ExecutionPolicy Bypass » ne s’applique qu’à cette exécution : la stratégie du poste n’est pas modifiée.": "\"-ExecutionPolicy Bypass\" only applies to this run: the computer's policy is not changed.",
 "L'intelligence artificielle est formidable, ne lui faites pas confiance.": "Artificial intelligence is amazing — don't trust it.",
 "« {nom} »": "\"{nom}\"",
 "À déclarer dans le client Keycloak": "To declare in the Keycloak client",
 "à l’instant": "just now",
 "À propos de kisk": "About kisk",
 "À propos indisponible": "About unavailable",
 "à saisir": "to be entered",
 "Échec du test": "Test failed",
 "Écran Disques": "Disks screen",
 "élément affiché": "item shown",
 "élément trouvé": "item found",
 "Éléments": "Items",
 "éléments affichés": "items shown",
 "éléments trouvés": "items found",
 "Émetteur": "Issuer",
 "Étiqueter": "Label",
 "Étiquette": "Label",
 "étiquette": "label",
 "étiquette imprimée": "label printed",
 "Étiquette {n} / {total} ({code})…": "Label {n} / {total} ({code})…",
 "Étiquette {n} / {total} · impression {p} · avance {a}": "Label {n} / {total} · printing {p} · feed {a}",
 "Étiquettes": "Labels",
 "étiquettes": "labels",
 "étiquettes imprimées": "labels printed",
 "Étiquettes Niimbot, Brother, Avery": "Niimbot, Brother, Avery labels",
 " : les partages cochés sont relus à cette heure.": ": the ticked shares are read again at that time.",
 " : limite atteinte ({l}).": ": limit reached ({l}).",
 ", ses {partages}, l’index de ses {fichiers} et son mot de passe seront effacés de kisk.": ", its {partages}, the index of its {fichiers} and its password will be erased from kisk.",
 ". Cochez les partages à inventorier.": ". Tick the shares to inventory.",
 "50 lignes de 200 caractères au plus.": "At most 50 lines of 200 characters.",
 "Accès invité : ni signature ni chiffrement.": "Guest access: neither signed nor encrypted.",
 "Actions": "Actions",
 "Adresse": "Address",
 "Ajouter": "Add",
 "Ajouter un NAS": "Add a NAS",
 "Ajoutez un NAS : kisk liste ses partages SMB et NFS, puis inventorie ceux que vous cochez. Rien n’est jamais écrit sur le NAS.": "Add a NAS: kisk lists its SMB and NFS shares, then inventories the ones you tick. Nothing is ever written to the NAS.",
 "Annulation impossible": "Could not cancel",
 "Annuler les relevés": "Cancel the scans",
 "Approbation impossible": "Could not approve",
 "Approuver et lister les partages": "Approve and list shares",
 "Approuver la nouvelle identité": "Approve the new identity",
 "Approuver la nouvelle identité…": "Approve the new identity…",
 "Approuver une identité différente ?": "Approve a different identity?",
 "Attention : l’identité du serveur a changé": "Warning: the server identity has changed",
 "Aucun NAS": "No NAS",
 "Aucun partage connu": "No known share",
 "Aucun partage ne correspond": "No matching share",
 "Aucun partage trouvé": "No share found",
 "Aucune étiquette choisie": "No label chosen",
 "Autre type de disque": "Other disk type",
 "Bande de couleur imprimée sur l’étiquette, pour repérer le support d’un coup d’œil.": "Colour band printed on the label, to spot the device at a glance.",
 "Chaque jour": "Every day",
 "Chaque jour à {h}": "Every day at {h}",
 "Chaque semaine": "Every week",
 "Chaque {j} à {h}": "Every {j} at {h}",
 "Chemin UNC ou lecteur réseau, lu avec les droits de la session Windows": "UNC path or network drive, read with the rights of the Windows session",
 "Chiffré dans kisk, jamais affiché ensuite.": "Encrypted in kisk, never shown afterwards.",
 "Choisir le partage {x}": "Choose share {x}",
 "Choisissez au moins un protocole.": "Choose at least one protocol.",
 "Cochez au moins un partage": "Tick at least one share",
 "Cochez les supports dans la liste « Disques, NAS et partages », ou sélectionnez-les depuis leur page.": "Tick the devices in the “Disks, NAS and shares” list, or select them from their page.",
 "Cochez les supports dans la liste « Disques, NAS et partages ».": "Tick the devices in the “Disks, NAS and shares” list.",
 "Contenu de {x}": "Content of {x}",
 "Continuez seulement si {x} vient d’être remplacé ou réinstallé.": "Continue only if {x} has just been replaced or reinstalled.",
 "Copie impossible : {lien}": "Could not copy: {lien}",
 "Copier le lien": "Copy link",
 "De 1 000 à 5 000 000. Au-delà, le relevé s’arrête et est marqué incomplet.": "From 1,000 to 5,000,000. Beyond that, the scan stops and is marked incomplete.",
 "De 1 à 1 440.": "From 1 to 1,440.",
 "De 1 à 64.": "From 1 to 64.",
 "Dernier relevé": "Last scan",
 "Disques et cartes (sans les NAS)": "Disks and cards (without NAS)",
 "Disques, NAS et partages": "Disks, NAS and shares",
 "Disques, cartes SD et NAS": "Disks, SD cards and NAS",
 "Domaine": "Domain",
 "Dossier où le partage SMB ou NFS est monté": "Folder where the SMB or NFS share is mounted",
 "Dossiers et fichiers ignorés": "Ignored folders and files",
 "Durée par partage (minutes)": "Time per share (minutes)",
 "En erreur": "Error",
 "En ordre": "All good",
 "Enregistrement de l’inventaire…": "Saving the inventory…",
 "Enregistrer et lister les partages": "Save and list shares",
 "Enregistré et chiffré. Laisser vide pour le garder.": "Saved and encrypted. Leave empty to keep it.",
 "Espace": "Space",
 "Espace inconnu": "Unknown space",
 "Est-ce bien votre NAS ?": "Is this really your NAS?",
 "Ex. NAS du bureau": "E.g. office NAS",
 "Ex. baie du bureau": "E.g. office rack",
 "Exemplaires par support": "Copies per device",
 "Fichiers et dossiers par partage": "Files and folders per share",
 "Filtrer les partages…": "Filter shares…",
 "Fréquence": "Frequency",
 "Heure": "Time",
 "Heure attendue, par exemple 03:00.": "A time is expected, for example 03:00.",
 "Heure de Paris.": "Paris time.",
 "Historique des relevés": "Scan history",
 "Identification": "Identification",
 "Identité approuvée": "Approved identity",
 "Identité approuvée.": "Identity approved.",
 "Identité changée": "Identity changed",
 "Identité du serveur": "Server identity",
 "Identité du serveur à approuver.": "Server identity to approve.",
 "Identité reçue maintenant": "Identity received now",
 "Identité à approuver": "Identity to approve",
 "Imprimer les étiquettes sélectionnées": "Print the selected labels",
 "Imprimé sur l’étiquette. Vide : l’adresse.": "Printed on the label. Empty: the address.",
 "Indiquez un nom DNS ou une adresse IP, sans « http:// » ni chemin.": "Enter a DNS name or an IP address, without “http://” or path.",
 "Inventaire des disques USB, SSD, clés, cartes SD et partages de NAS, et de leur contenu.": "Inventory of USB disks, SSDs, sticks, SD cards and NAS shares, and of their content.",
 "Inventaire gardé : {d}": "Inventory kept: {d}",
 "Inventaire impossible": "Could not inventory",
 "Inventaire incomplet": "Incomplete inventory",
 "Inventorier": "Inventory",
 "Inventorier les partages cochés": "Inventory the ticked shares",
 "Inventorier {x}": "Inventory {x}",
 "Inventorié par le scanner, pas par le serveur kisk.": "Inventoried by the scanner, not by the kisk server.",
 "Jour": "Day",
 "La liste sera lue après l’approbation de l’identité.": "The list will be read once the identity is approved.",
 "Le NAS ": "The NAS ",
 "Le NAS est reconnu à son adresse, ou créé s’il est inconnu. Seul le partage envoyé est remplacé ; le réglage de la connexion ne change jamais.": "The NAS is recognised by its address, or created if unknown. Only the share sent is replaced; the connection settings never change.",
 "Le NAS ne l’annonce plus ; son inventaire est gardé.": "The NAS no longer announces it; its inventory is kept.",
 "Le mot de passe est à ressaisir.": "The password must be entered again.",
 "Le plus simple est de déclarer le NAS dans « NAS et partages » : kisk lit alors ses partages tout seul. Le scanner sert quand ce n’est pas possible :": "The simplest way is to add the NAS under “NAS and shares”: kisk then reads its shares on its own. Use the scanner when that is not possible:",
 "Le scanner tourne sur le PC où le disque est branché ou le partage monté, lit l’arborescence (sans rien modifier) et envoie l’index à kisk.": "The scanner runs on the PC where the disk is plugged in or the share is mounted, reads the tree (without changing anything) and sends the index to kisk.",
 "Le serveur qui répond à {x} n’est plus celui que vous aviez approuvé.": "The server answering at {x} is no longer the one you approved.",
 "Lecture des partages en cours…": "Reading the shares…",
 "Lecture des partages impossible": "Could not read the shares",
 "Lecture des partages… (2 minutes au plus)": "Reading the shares… (2 minutes at most)",
 "Lecture partielle": "Partly read",
 "Lecture…": "Reading…",
 "Les échanges ne peuvent pas être modifiés en route, mais ils peuvent être lus.": "Traffic cannot be altered on the way, but it can be read.",
 "Lettres, chiffres, point, tiret et souligné seulement.": "Letters, digits, dot, hyphen and underscore only.",
 "Lister les partages": "List shares",
 "Listez les partages de ce NAS, puis inventoriez ceux qui vous intéressent.": "List the shares of this NAS, then inventory the ones you want.",
 "L’adresse, le port ou le compte change : ressaisissez le mot de passe. L’identité du serveur sera à approuver de nouveau.": "The address, port or account changes: enter the password again. The server identity will have to be approved again.",
 "Masquer les partages administratifs (noms en $)": "Hide administrative shares (names ending in $)",
 "Modifier": "Edit",
 "Modifier {code}": "Edit {code}",
 "Modèle et n° de série, adresse d’un NAS": "Model and serial number, NAS address",
 "NAS et partages": "NAS and shares",
 "NAS répertoriés": "Known NAS",
 "Nom DNS ou adresse IP, sans « http:// » ni chemin.": "DNS name or IP address, without “http://” or path.",
 "Nombre entier de {min} à {max}.": "Whole number from {min} to {max}.",
 "Options avancées": "Advanced options",
 "Partage": "Share",
 "Partage de NAS déjà monté": "NAS share already mounted",
 "Partage envoyé par le scanner : c’est lui qui l’inventorie.": "Share sent by the scanner: the scanner inventories it.",
 "Partage pas encore inventorié": "Share not inventoried yet",
 "Partage réservé à l’administration du NAS (nom en $).": "Share reserved for NAS administration (name ending in $).",
 "Partages": "Shares",
 "Partages SMB et NFS lus par le serveur kisk, en lecture seule.": "SMB and NFS shares read by the kisk server, read-only.",
 "Partages pas encore lus": "Shares not read yet",
 "Pas de relevé planifié": "No scheduled scan",
 "Port NFS": "NFS port",
 "Port SMB": "SMB port",
 "Port mountd (NFS v3)": "mountd port (NFS v3)",
 "Prochain relevé": "Next scan",
 "Profondeur (dossiers)": "Depth (folders)",
 "Protocoles": "Protocols",
 "Protocoles et compte": "Protocols and account",
 "Recherche sur le nom et le chemin, insensible à la casse, dans l’index de tous les disques (même débranchés) et partages de NAS (même éteints).": "Searches names and paths, case-insensitive, in the index of every disk (even unplugged) and NAS share (even switched off).",
 "Rechercher un fichier partout…": "Search for a file everywhere…",
 "Relevé de {x} annulé.": "Scan of {x} cancelled.",
 "Relevé de {x} en échec.": "Scan of {x} failed.",
 "Relevé de {x} terminé.": "Scan of {x} finished.",
 "Relevé {quand}": "Scanned {quand}",
 "Relevés annulés : l’inventaire précédent est gardé.": "Scans cancelled: the previous inventory is kept.",
 "Relevés planifiés": "Scheduled scans",
 "Relire automatiquement les partages cochés": "Read the ticked shares again automatically",
 "Rien n’est supprimé sur le NAS lui-même.": "Nothing is deleted on the NAS itself.",
 "Réglages de {code} enregistrés.": "Settings of {code} saved.",
 "Réseau": "Network",
 "Rétablir la liste par défaut": "Restore the default list",
 "SMB chiffré": "SMB encrypted",
 "SMB sans protection": "SMB unprotected",
 "SMB signé, non chiffré": "SMB signed, not encrypted",
 "Sans espace, « : », « / » ni « \\ ».": "No space, “:”, “/” or “\\”.",
 "Scanner un disque ou un partage": "Scan a disk or a share",
 "Seulement pour un compte Active Directory.": "Only for an Active Directory account.",
 "Son contenu apparaîtra ici après son premier relevé.": "Its content will appear here after its first scan.",
 "Support": "Device",
 "Supports les plus remplis": "Fullest devices",
 "Sélection non enregistrée": "Selection not saved",
 "Sélectionner {x} pour les étiquettes": "Select {x} for labels",
 "Tapez au moins 2 caractères. Exemples : « .mkv », « facture 2023 », « DCIM ». Chaque résultat indique le disque ou le partage de NAS (code KD-xxxx) qui contient le fichier.": "Type at least 2 characters. Examples: “.mkv”, “invoice 2023”, “DCIM”. Each result shows the disk or NAS share (KD-xxxx code) that holds the file.",
 "Tous les supports": "All devices",
 "Tous les types de support": "All device types",
 "Tout cocher": "Tick all",
 "Type de support": "Device type",
 "Un administrateur doit approuver cette identité.": "An administrator must approve this identity.",
 "Un administrateur peut déclarer un NAS ici ; ses partages et leur contenu apparaîtront ensuite.": "An administrator can add a NAS here; its shares and their content will then appear.",
 "Un autre appareil répond peut-être à la place de votre NAS.": "Another machine may be answering instead of your NAS.",
 "Un mot de passe est saisi : indiquez le compte.": "A password is entered: enter the account.",
 "Un opérateur doit d’abord lister les partages.": "An operator must list the shares first.",
 "Un par ligne, 50 au plus. « * » et « ? » acceptés ; avec un « / », le motif porte sur le chemin entier.": "One per line, 50 at most. “*” and “?” accepted; with a “/”, the pattern applies to the whole path.",
 "Utiliser le scanner": "Use the scanner",
 "Voir les partages": "See the shares",
 "Volume des fichiers indexés, tous supports confondus.": "Volume of indexed files, all devices together.",
 "Vérifiez les protocoles choisis et les droits du compte sur le NAS.": "Check the chosen protocols and the account rights on the NAS.",
 "Vérifiez l’orthographe ou retirez les filtres type, support et catégorie.": "Check the spelling or remove the type, device and category filters.",
 "absent de la dernière liste": "missing from the last list",
 "accessible": "accessible",
 "administratif": "administrative",
 "NOM": "NAME",
 "adresse du NAS telle que déclarée dans kisk, si le montage en utilise une autre": "NAS address as declared in kisk, if the mount uses another one",
 "annulé le {d}": "cancelled on {d}",
 "automatique": "automatic",
 "choisissez SMB ou NFS dans ses réglages": "choose SMB or NFS in its settings",
 "dimanche": "Sunday",
 "dossier ou fichier à ignorer, répétable ; remplace la liste par défaut": "folder or file to ignore, repeatable; replaces the default list",
 "durée maximale": "maximum time",
 "en attente": "queued",
 "en cours": "running",
 "erreur": "error",
 "exports NFS v3 et v4 ; kisk doit être autorisé sur chaque export": "NFS v3 and v4 exports; kisk must be allowed on each export",
 "inventorié": "inventoried",
 "inventoriés": "inventoried",
 "jamais inventorié": "never inventoried",
 "jeudi": "Thursday",
 "kisk lit les partages en lecture seule : il n’écrit rien sur le NAS.": "kisk reads the shares read-only: it writes nothing to the NAS.",
 "le serveur kisk ne joint pas le NAS (autre réseau, pare-feu) ;": "the kisk server cannot reach the NAS (other network, firewall);",
 "lecteur réseau déjà connecté": "network drive already connected",
 "lien ou élément spécial ignoré": "link or special item skipped",
 "liens ou éléments spéciaux ignorés": "links or special items skipped",
 "liste jamais lue": "list never read",
 "liste lue {quand}": "list read {quand}",
 "lundi": "Monday",
 "l’export NFS exige un port source inférieur à 1024 et ne peut pas être réglé autrement.": "the NFS export requires a source port below 1024 and cannot be set otherwise.",
 "mardi": "Tuesday",
 "mercredi": "Wednesday",
 "nombre maximal de fichiers": "maximum number of files",
 "nouvel essai le {d}": "next attempt on {d}",
 "partage": "share",
 "partages": "shares",
 "partages Windows, Samba, NAS (SMB 2 et 3)": "Windows, Samba and NAS shares (SMB 2 and 3)",
 "pas examiné": "not checked",
 "profondeur maximale": "maximum depth",
 "refusé": "denied",
 "samedi": "Saturday",
 "scanner": "scanner",
 "scanner sur {h}": "scanner on {h}",
 "support sélectionné": "device selected",
 "supports sélectionnés": "devices selected",
 "vendredi": "Friday",
 "volumes des partages, sans doublon": "volumes of the shares, counted once",
 "{code} ajouté.": "{code} added.",
 "{libre} libres sur {total}": "{libre} free of {total}",
 "{n} partage connu.": "{n} known share.",
 "{n} partages connus.": "{n} known shares.",
 "{n} relevé en attente": "{n} scan queued",
 "{n} relevés en attente": "{n} scans queued",
 "{n} relevé en cours": "{n} scan running",
 "{n} relevés en cours": "{n} scans running",
 "{n} relevé en file.": "{n} scan queued.",
 "{n} relevés en file.": "{n} scans queued.",
 "{n} relevé en échec": "{n} failed scan",
 "{n} relevés en échec": "{n} failed scans",
 "« Lister les partages » demande au NAS ce qu’il propose, sans rien lire de leur contenu.": "“List shares” asks the NAS what it offers, without reading any content.",
 "À fixer si un pare-feu sépare kisk du NAS.": "Set it if a firewall sits between kisk and the NAS.",
 "À ressaisir : l’ancien n’est jamais envoyé à un autre serveur.": "Enter it again: the previous one is never sent to another server.",
 "Étiquette de {x}": "Label of {x}",
 "Étiquettes à coller sur les disques et les NAS : code KD-xxxx, QR code vers le contenu. Aperçu à l’échelle, impression à la taille exacte.": "Labels to stick on disks and NAS: KD-xxxx code, QR code to the content. Preview to scale, printed at the exact size.",
 "échec le {d}": "failed on {d}",
 "élément exclu": "item excluded",
 "éléments exclus": "items excluded",
 "élément illisible": "unreadable item",
 "éléments illisibles": "unreadable items",
 "étiquette choisie": "label chosen",
 "étiquettes choisies": "labels chosen",
 "Ajouté par un scanner, à déclarer": "Added by a scanner, not declared yet",
 "Ajouté par un scanner, à déclarer.": "Added by a scanner, not declared yet.",
 "Compte SMB refusé": "SMB account denied",
 "Dans ce cas il recevra une preuve dérivée du mot de passe (NTLMv2), qu’il pourra essayer de casser.": "If so, it will receive a proof derived from the password (NTLMv2), which it can try to crack.",
 "Un NAS remplacé ou réinstallé l’explique ; sinon, un autre appareil se fait peut-être passer pour lui. Rien n’a encore été envoyé du compte SMB.": "A replaced or reinstalled NAS explains it; otherwise, another machine may be impersonating it. Nothing about the SMB account has been sent yet.",
 "kisk contacte {x} pour la première fois. Voici l’identifiant que ce serveur annonce : kisk le retient et s’arrête s’il change. Rien n’a encore été envoyé du compte SMB.": "kisk is contacting {x} for the first time. This is the identifier the server announces: kisk remembers it and stops if it changes. Nothing about the SMB account has been sent yet.",
 "Ce contrôle repère un serveur remplacé ou une erreur d’adresse. Ce n’est pas une authentification : cet identifiant est public, et un faux serveur qui le recopie peut recevoir une preuve dérivée du mot de passe (NTLMv2), jamais le mot de passe en clair.": "This check spots a replaced server or a wrong address. It is not authentication: this identifier is public, and a fake server that copies it can receive a proof derived from the password (NTLMv2), never the clear-text password.",
 "Vérifiez l’adresse, et utilisez un compte réservé à kisk, en lecture seule, avec un mot de passe long et unique.": "Check the address, and use a read-only account reserved for kisk, with a long and unique password.",
 "Son adresse vient du scanner : personne ne l’a vérifiée. Pour que kisk lise lui-même ses partages, vérifiez-la puis ": "Its address comes from the scanner: nobody has checked it. For kisk to read its shares itself, check it, then ",
 "Le NAS a refusé le compte SMB.": "The NAS denied the SMB account.",
 "Les relevés planifiés sont suspendus, pour ne pas verrouiller le compte, jusqu’à une nouvelle saisie du mot de passe. ": "Scheduled scans are suspended, so as not to lock the account, until the password is entered again. ",
 "Ressaisir le mot de passe": "Enter the password again",
 "Un administrateur doit le ressaisir.": "An administrator must enter it again.",
 "demandez à un administrateur de choisir SMB ou NFS dans ses réglages": "ask an administrator to choose SMB or NFS in its settings",
 "Facultatif. Vide : accès invité.": "Optional. Empty: guest access.",
 "Créez sur le NAS un compte réservé à kisk, en lecture seule, avec un mot de passe long et unique : un faux serveur placé à cette adresse pourrait recevoir une preuve dérivée de ce mot de passe (NTLMv2), jamais le mot de passe en clair.": "On the NAS, create a read-only account reserved for kisk, with a long and unique password: a fake server at this address could receive a proof derived from that password (NTLMv2), never the clear-text password.",
 "Ressaisissez le mot de passe pour reprendre les relevés planifiés.": "Enter the password again to resume scheduled scans.",
 "NAS ajouté par un scanner : son adresse n’a été vérifiée par personne. Contrôlez-la avant de choisir un protocole et d’indiquer un compte.": "NAS added by a scanner: nobody has checked its address. Check it before choosing a protocol and entering an account.",
 "{n} élément lu sur {tout}": "{n} item read out of {tout}",
 "{n} éléments lus sur {tout}": "{n} items read out of {tout}",
 " : le tri et le filtre portent sur ceux-ci": ": sorting and filtering apply to these",
 "Afficher la suite ({n} restant)": "Show more ({n} left)",
 "Afficher la suite ({n} restants)": "Show more ({n} left)"
}/*</en>*/;

/* ------------------------------------------------------------------ messages d'erreur du backend → anglais
   [expression régulière (ancrée début/fin), traduction avec $1, $2…]. Le backend répond en français ;
   en anglais, le message affiché est traduit ici. */
const ERREURS_EN = /*<erreurs>*/[
 [
  "corps JSON \\{alerte_scan_jours : entier\\} attendu",
  "JSON body {alerte_scan_jours: integer} expected"
 ],
 [
  "alerte_scan_jours : entier de 0 à 3650",
  "alerte_scan_jours: integer from 0 to 3650"
 ],
 [
  "non authentifié",
  "not authenticated"
 ],
 [
  "droit insuffisant \\(rôle administrateur requis\\)",
  "insufficient rights (administrator role required)"
 ],
 [
  "en-tête X-Requested-With: kisk requis",
  "X-Requested-With: kisk header required"
 ],
 [
  "disque inconnu",
  "unknown disk"
 ],
 [
  "partition inconnue",
  "unknown partition"
 ],
 [
  "dossier introuvable",
  "folder not found"
 ],
 [
  "route inconnue",
  "unknown route"
 ],
 [
  "inconnu",
  "unknown"
 ],
 [
  "type invalide \\(attendu : (.*)\\)",
  "invalid type (expected: $1)"
 ],
 [
  "le type NAS ne se choisit pas et ne se change pas",
  "the NAS type cannot be chosen or changed"
 ],
 [
  "couleur invalide \\(#rrggbb\\)",
  "invalid colour (#rrggbb)"
 ],
 [
  "étiquette invalide : (.*)",
  "invalid tag: $1"
 ],
 [
  "nom vide",
  "empty name"
 ],
 [
  "import désactivé : KISK_TOKEN non défini",
  "import disabled: KISK_TOKEN not set"
 ],
 [
  "jeton invalide",
  "invalid token"
 ],
 [
  "rapport trop gros",
  "report too large"
 ],
 [
  "rapport reçu trop lentement",
  "report received too slowly"
 ],
 [
  "rapport décompressé trop gros",
  "decompressed report too large"
 ],
 [
  "rapport gzip tronqué",
  "truncated gzip report"
 ],
 [
  "un autre import est en cours, réessayer plus tard",
  "another import is in progress, try again later"
 ],
 [
  "Content-Length invalide",
  "invalid Content-Length"
 ],
 [
  "scanner absent de l'image",
  "scanner missing from the image"
 ],
 [
  "corps JSON attendu",
  "JSON body expected"
 ],
 [
  "objet JSON attendu",
  "JSON object expected"
 ],
 [
  "dernier moyen d'accès : activer Keycloak ou l'AD avant de supprimer ce compte",
  "last way in: enable Keycloak or AD before deleting this account"
 ],
 [
  "groupes : liste de 50 noms au plus",
  "groups: list of 50 names at most"
 ],
 [
  "nom de groupe invalide : (.*)",
  "invalid group name: $1"
 ],
 [
  "actif : booléen",
  "actif: boolean"
 ],
 [
  "(.+) : booléen",
  "$1: boolean"
 ],
 [
  "(.+) : texte de (.+) caractères au plus",
  "$1: text of $2 characters at most"
 ],
 [
  "(.+) : URL http\\(s\\) attendue",
  "$1: http(s) URL expected"
 ],
 [
  "émetteur et client_id obligatoires pour activer Keycloak",
  "issuer and client_id required to enable Keycloak"
 ],
 [
  "au moins un groupe autorisé \\(admin ou lecture\\)",
  "at least one allowed group (admin or read-only)"
 ],
 [
  "secret : texte",
  "secret: text"
 ],
 [
  "secret du client Keycloak manquant",
  "Keycloak client secret missing"
 ],
 [
  "secret du client Keycloak absent",
  "Keycloak client secret missing"
 ],
 [
  "serveurs : liste \\(10 au plus\\)",
  "servers: list (10 at most)"
 ],
 [
  "serveur invalide : (.*) \\(ldaps://dc01\\.exemple\\.lan:636\\)",
  "invalid server: $1 (ldaps://dc01.example.lan:636)"
 ],
 [
  "attribut_utilisateur : sAMAccountName, userPrincipalName, uid ou mail",
  "attribut_utilisateur: sAMAccountName, userPrincipalName, uid or mail"
 ],
 [
  "ca_pem : certificat PEM attendu",
  "ca_pem: PEM certificate expected"
 ],
 [
  "mot_de_passe : texte",
  "mot_de_passe: text"
 ],
 [
  "serveur, base DN et compte de liaison obligatoires pour activer l'AD",
  "server, base DN and bind account required to enable AD"
 ],
 [
  "mot de passe du compte de liaison manquant",
  "bind account password missing"
 ],
 [
  "mot de passe du compte de liaison AD absent",
  "AD bind account password missing"
 ],
 [
  "mot de passe du compte de liaison non enregistré",
  "bind account password not saved"
 ],
 [
  "trop d'échecs : réessayer dans 5 minutes",
  "too many failures: try again in 5 minutes"
 ],
 [
  "kisk est déjà installé : se connecter",
  "kisk is already installed: sign in"
 ],
 [
  "code d'installation invalide \\(journaux du conteneur : docker logs kisk\\)",
  "invalid installation code (container logs: docker logs kisk)"
 ],
 [
  "assistant expiré : recommencer",
  "wizard expired: start over"
 ],
 [
  "identifiant : minuscules, chiffres, \\. _ -, 3 à 32 caractères, commence par une lettre",
  "username: lower case, digits, . _ -, 3 to 32 characters, starts with a letter"
 ],
 [
  "mot de passe : 12 caractères minimum",
  "password: 12 characters minimum"
 ],
 [
  "ce compte local existe déjà",
  "this local account already exists"
 ],
 [
  "code TOTP incorrect : vérifier l'heure du téléphone",
  "wrong TOTP code: check the phone's clock"
 ],
 [
  "compte local inconnu",
  "unknown local account"
 ],
 [
  "identifiant et mot de passe requis",
  "username and password required"
 ],
 [
  "identifiants ou code TOTP invalides",
  "invalid credentials or TOTP code"
 ],
 [
  "identifiants invalides",
  "invalid credentials"
 ],
 [
  "mot de passe requis",
  "password required"
 ],
 [
  "aucun groupe AD autorisé pour kisk \\((.*)\\)",
  "no AD group allowed for kisk ($1)"
 ],
 [
  "aucun groupe Keycloak autorisé pour kisk \\((.*)\\)",
  "no Keycloak group allowed for kisk ($1)"
 ],
 [
  "annuaire injoignable : (.*)",
  "directory unreachable: $1"
 ],
 [
  "compte de liaison AD refusé par l'annuaire",
  "AD bind account rejected by the directory"
 ],
 [
  "compte de liaison refusé par l'annuaire \\(DN/UPN ou mot de passe\\)",
  "bind account rejected by the directory (DN/UPN or password)"
 ],
 [
  "renseigner serveur, base DN et compte de liaison puis enregistrer",
  "fill in server, base DN and bind account, then save"
 ],
 [
  "renseigner l'émetteur puis enregistrer",
  "fill in the issuer, then save"
 ],
 [
  "Keycloak n'est pas activé",
  "Keycloak is not enabled"
 ],
 [
  "Keycloak injoignable : (.*)",
  "Keycloak unreachable: $1"
 ],
 [
  "émetteur annoncé différent : (.*)",
  "announced issuer differs: $1"
 ],
 [
  "trop de connexions en cours",
  "too many sign-ins in progress"
 ],
 [
  "retour Keycloak invalide ou expiré : recommencer",
  "invalid or expired Keycloak return: start over"
 ],
 [
  "échange du code refusé par Keycloak \\(HTTP (.*)\\)",
  "code exchange refused by Keycloak (HTTP $1)"
 ],
 [
  "id_token refusé : (.*)",
  "id_token rejected: $1"
 ],
 [
  "Keycloak : (.*)",
  "Keycloak: $1"
 ],
 [
  "aucune release publiée sur ce dépôt",
  "no release published on this repository"
 ],
 [
  "réponse GitHub invalide",
  "invalid GitHub response"
 ],
 [
  "moteur du système immuable injoignable : (.*)",
  "immutable system engine unreachable: $1"
 ],
 [
  "réponse illisible du moteur du système immuable",
  "unreadable answer from the immutable system engine"
 ],
 [
  "refusé",
  "rejected"
 ],
 [
  "couche : socle ou appli",
  "layer: socle or appli"
 ],
 [
  "appliance immuable seulement",
  "immutable appliance only"
 ],
 [
  "nom de fichier inattendu pour une mise à jour",
  "unexpected file name for an update"
 ],
 [
  "(\\d+) fichiers au plus : vider les fichiers envoyés",
  "$1 files at most: clear the uploaded files"
 ],
 [
  "fichier trop grand ou disque de données plein",
  "file too large, or data disk full"
 ],
 [
  "minutes : nombre entier attendu",
  "minutes: integer expected"
 ],
 [
  "action invalide",
  "invalid action"
 ],
 [
  "action inconnue",
  "unknown action"
 ]
]/*</erreurs>*/;

/* ------------------------------------------------------------------ traduction */
const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
function t(texte, p) {
  let s = LANGUE === 'en' && own(EN, texte) ? EN[texte] : texte;
  if (p) s = s.replace(/\{(\w+)\}/g, (m, k) => (own(p, k) && p[k] != null ? String(p[k]) : m));
  return s;
}
const REGLES = new Intl.PluralRules(LOCALE);
const NF = new Intl.NumberFormat(LOCALE);
function nfmt(n) { return n == null || isNaN(n) ? '—' : NF.format(n); }
/* singulier / pluriel selon la langue (fr : 0 et 1 au singulier ; en : 1 seul) ; {n} = nombre formaté */
function tp(n, un, plusieurs, p) { return t(REGLES.select(Number(n) || 0) === 'one' ? un : plusieurs, Object.assign({ n: nfmt(n) }, p || {})); }
function plural(n, un, plusieurs) { return nfmt(n) + ' ' + t(REGLES.select(Number(n) || 0) === 'one' ? un : plusieurs); }

const ERREURS_RE = ERREURS_EN.map(([re, en]) => [new RegExp('^(?:' + re + ')$'), en]);
function trErr(msg) {
  if (LANGUE !== 'en' || msg == null) return msg;
  const s = String(msg);
  for (const [re, en] of ERREURS_RE) {
    const m = re.exec(s);
    if (m) return en.replace(/\$(\d)/g, (x, i) => (m[Number(i)] == null ? '' : m[Number(i)]));
  }
  return s;
}

/* ------------------------------------------------------------------ formats (base 1000, fuseau Europe/Paris) */
function fmtNum(v, max = 1) { return v == null || isNaN(v) ? '—' : Number(v).toLocaleString(LOCALE, { maximumFractionDigits: max }); }
const UNITES = LANGUE === 'en' ? ['B', 'kB', 'MB', 'GB', 'TB', 'PB'] : ['o', 'Ko', 'Mo', 'Go', 'To', 'Po'];
// formateurs gardés : en créer un par cellule fige un dossier de quelques milliers de lignes
const F_TAILLE = [0, 1, 2].map((d) => new Intl.NumberFormat(LOCALE, { maximumFractionDigits: d }));
const F_DATE = new Intl.DateTimeFormat(LOCALE, { timeZone: TZ, day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });
function fmtBytes(b) {
  if (b == null || isNaN(b)) return '—';
  let v = Number(b), i = 0;
  while (v >= 1000 && i < UNITES.length - 1) { v /= 1000; i++; }
  const d = i === 0 ? 0 : v < 10 ? 2 : v < 100 ? 1 : 0;
  return F_TAILLE[d].format(v) + ' ' + UNITES[i];
}
function fmtCap(b) { // capacité « commerciale » : 2 To, 64 Go, 128 Go
  if (!b) return '—';
  let v = Number(b), i = 0;
  while (v >= 1000 && i < UNITES.length - 1) { v /= 1000; i++; }
  return (v >= 100 ? Math.round(v) : Math.round(v * 10) / 10).toLocaleString(LOCALE) + ' ' + UNITES[i];
}
function toDate(iso) { if (!iso) return null; const d = new Date(iso); return isNaN(d) ? null : d; }
function fmtDate(iso) { const d = toDate(iso); return d ? F_DATE.format(d) : '—'; }
function fmtDay(iso) { const d = toDate(iso); return d ? d.toLocaleDateString(LOCALE, { timeZone: TZ, day: '2-digit', month: '2-digit', year: 'numeric' }) : '—'; }
function fmtAgo(iso) {
  const d = toDate(iso); if (!d) return t('jamais');
  const sec = (Date.now() - d.getTime()) / 1000;
  if (sec < 60) return t('à l’instant');
  if (sec < 3600) return t('il y a {n} min', { n: Math.floor(sec / 60) });
  if (sec < 86400) return t('il y a {n} h', { n: Math.floor(sec / 3600) });
  if (sec < 86400 * 30) return tp(Math.floor(sec / 86400), 'il y a {n} jour', 'il y a {n} jours');
  return t('le {date}', { date: fmtDay(iso) });
}
function fmtDur(sec) {
  if (sec == null) return '—';
  if (sec < 1) return '< 1 s';
  if (sec < 60) return Math.round(sec) + ' s';
  const m = Math.floor(sec / 60), r = Math.round(sec % 60);
  if (m < 60) return m + ' min' + (r ? ' ' + r + ' s' : '');
  return Math.floor(m / 60) + ' h ' + (m % 60) + ' min';
}
function fmtPct(p) {
  if (p == null || isNaN(p)) return '—';
  return new Intl.NumberFormat(LOCALE, { style: 'percent', maximumFractionDigits: p < 10 ? 1 : 0 }).format(p / 100);
}

/* textes fixes de index.html : data-i18n (texte de l'élément = clé), data-i18n-attr = liste d'attributs à traduire */
function traduireDom(racine = document) {
  if (LANGUE === 'fr') return;
  racine.querySelectorAll('[data-i18n]').forEach((el) => { el.textContent = t(el.textContent.trim()); });
  racine.querySelectorAll('[data-i18n-attr]').forEach((el) => {
    for (const a of el.dataset.i18nAttr.split(/\s+/).filter(Boolean)) { const v = el.getAttribute(a); if (v) el.setAttribute(a, t(v)); }
  });
}

traduireDom();   // chargé en fin de <body> : le squelette de index.html est déjà là

window.KISK_I18N = { LANGUE, LOCALE, LANGUES, TZ, t, tp, plural, trErr, nfmt, fmtNum, fmtBytes, fmtCap, fmtDate, fmtDay, fmtAgo, fmtDur, fmtPct,
  traduireDom };
})();
