# Sécurité

Workprint note l'activité d'une personne sur son PC, parfois jusqu'au texte tapé : une faille peut
exposer des informations très personnelles. Les signalements sont pris au sérieux.

## Signaler une vulnérabilité

**N'ouvrez pas d'issue publique.** Utilisez le signalement privé de GitHub : onglet
**Security → Report a vulnerability** de ce dépôt. Indiquez la version, les étapes pour
reproduire et l'impact (fuite de données, accès au tableau de bord sans la clé, exécution de code…).

Vous recevrez une réponse sous 7 jours. Une fois le correctif publié, le signalement est
mentionné dans les notes de version, avec votre nom si vous le souhaitez.

## Périmètre utile

- Une protection fixe contournée : texte d'un champ de mot de passe, navigation privée, logiciel
  exclu, IBAN ou carte enregistré en clair.
- Une donnée écrite au-dessus du niveau choisi, ou non effacée en baissant le niveau.
- Collecte avant le lancement de l'audit, pendant une pause ou après la fin.
- Accès au tableau de bord sans la clé locale, depuis une autre machine ou un autre site
  (hôte, origine), injection dans le tableau de bord ou le rapport.

## Bonnes pratiques

- Ne partagez pas le contenu de `%LOCALAPPDATA%\Workprint` : il contient la base, les captures et
  la clé locale (`cle-locale.txt`).
- Signez `Workprint.exe` avec un certificat de signature de code avant de le distribuer.
- Effacez les données une fois l'audit terminé (Paramètres → Tout effacer maintenant).
