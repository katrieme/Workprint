# Sécurité

Workprint collecte des données d'usage sur les postes de travail : une faille peut exposer des
informations sur des salariés. Les signalements sont pris au sérieux.

## Signaler une vulnérabilité

**N'ouvrez pas d'issue publique.** Utilisez le signalement privé de GitHub : onglet
**Security → Report a vulnerability** de ce dépôt. Indiquez la version, les étapes pour
reproduire et l'impact (fuite de données, contournement de l'accord, exécution de code…).

Vous recevrez une réponse sous 7 jours. Une fois le correctif publié, le signalement est
mentionné dans les notes de version, avec votre nom si vous le souhaitez.

## Périmètre utile

- Contournement de la minimisation : données envoyées au serveur alors qu'elles devraient être
  expurgées ou ignorées (titres, fenêtres privées, applications exclues, libellés de champs).
- Collecte sans accord, ou poursuite de la collecte après un retrait ou la fin de l'audit.
- Accès au dashboard ou à l'API sans authentification, injection dans le dashboard ou le rapport.
- Usurpation d'un agent, lecture des données d'un autre poste.

## Bonnes pratiques de déploiement

- Servez le dashboard en **HTTPS** (`ssl_certfile` / `ssl_keyfile` dans `server.json`) dès qu'il
  est joignable depuis le réseau.
- Gardez le dossier `data` du serveur réservé à SYSTEM et aux administrateurs (le script
  d'installation le fait) : il contient la base, le mot de passe haché, le jeton et le sel.
- Signez `WorkprintAgent.exe` avec un certificat de signature de code avant de le déployer.
- Supprimez les données une fois l'audit livré.
