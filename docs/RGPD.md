# Workprint et le RGPD : check-list avant déploiement

> Ce document est une aide pratique, pas un avis juridique. Pour un déploiement chez un client,
> faites valider le dispositif par son DPO ou son conseil.

## Pourquoi c'est encadré

Mesurer l'activité des salariés sur leur poste est un **traitement de données personnelles**,
même en mode pseudonymisé. Le RGPD et le Code du travail exigent :

| Exigence | Ce que Workprint fait | Ce que l'entreprise doit faire |
|---|---|---|
| **Finalité déterminée** (art. 5 RGPD) | Finalité affichée sur chaque poste | La formuler précisément (« préparer l'audit de transformation numérique »), sans l'élargir à l'évaluation individuelle |
| **Minimisation** | Pas de frappe clavier, de contenu, de capture d'écran ; titres expurgés ; libellés de clics limités aux boutons, menus et onglets | Ne pas activer les options inutiles (titres complets, clics) |
| **Durée limitée** | Période d'audit, arrêt automatique, purge serveur (`retention_days`, 120 j par défaut) | Fixer des dates courtes (2 à 4 semaines suffisent) et désinstaller à la fin |
| **Information individuelle** (art. 13 RGPD, L1222-4 C. trav.) | Écran d'information au premier lancement, menu « Ce qui est collecté » | Envoyer aussi la note d'information ci-dessous **avant** l'installation |
| **Consultation du CSE** (L2312-38 C. trav., entreprises de 50 salariés et plus) | — | Informer et consulter le CSE avant la mise en œuvre |
| **Base légale** | — | En pratique l'**intérêt légitime** de l'employeur. Le consentement d'un salarié est rarement considéré comme libre : l'écran « J'accepte » est un **accord de participation** qui rend le refus possible sans conséquence, ce qui renforce la proportionnalité, mais ne remplace pas la base légale |
| **Registre des traitements** (art. 30) | — | Ajouter le traitement au registre |
| **AIPD** (art. 35) | — | Recommandée, et quasi obligatoire en mode nominatif ou avec la capture des clics : la CNIL liste la surveillance de l'activité des salariés parmi les traitements qui exigent une analyse d'impact |
| **Droits des personnes** | Pause, retrait de l'accord avec effacement automatique, bouton « Effacer » côté admin, export CSV | Désigner un contact et répondre sous un mois |
| **Sécurité** (art. 32) | Jeton d'enrôlement, mot de passe admin haché, HTTPS possible, données dans un dossier réservé aux administrateurs | Activer HTTPS si le réseau n'est pas de confiance ; limiter l'accès au dashboard |

## Mode A (pseudonymisé) ou mode B (nominatif) ?

- **Mode A, par défaut** : suffit pour un audit d'outils et de processus. Les noms ne quittent jamais
  le poste : le serveur ne reçoit qu'un identifiant calculé avec un sel secret, et les services de
  moins de 3 personnes sont regroupés dans les vues par service. Attention : la pseudonymisation
  n'est pas l'anonymat. Dans une petite équipe, on peut parfois deviner qui est qui.
- **Mode B** : à réserver au cas où l'on veut préparer des entretiens individuels (« je vois que vous
  ressaisissez les commandes de l'e-mail dans Divalto, montrez-moi »). Il demande une information
  renforcée et une AIPD. Passer de A à B redemande l'accord de chaque salarié.

## Ce qui est volontairement exclu

- **Frappes clavier** : la CNIL considère les keyloggers comme illicites hors impératif de sécurité exceptionnel.
- **Captures d'écran**, même floutées : jugées disproportionnées, et l'anonymisation automatique d'images n'est pas fiable.
- **Contenu du presse-papiers, des champs, des fichiers et des e-mails.**
- **Navigation privée, gestionnaires de mots de passe**, applications exclues par l'administrateur.

## Modèle de note d'information aux salariés

> **Objet : audit des usages informatiques du [date] au [date]**
>
> Dans le cadre de [projet : modernisation des outils, choix d'un ERP…], [Entreprise] réalise un
> audit de ses usages informatiques. Son but est d'identifier les outils réellement utilisés et les tâches
> répétitives qui pourraient être simplifiées ou automatisées. **Il ne sert pas à évaluer votre
> travail ni votre performance.**
>
> Un logiciel (Workprint) sera installé sur votre poste du [date] au [date]. Il mesure :
> l'application utilisée et sa durée, le titre des fenêtres sans e-mails, numéros ni montants, les
> périodes d'inactivité, les services en ligne utilisés, le fait qu'une copie a eu lieu
> [et le type des éléments cliqués, avec le libellé des boutons et menus].
> Il ne mesure **jamais** ce que vous tapez, le contenu de vos documents, e-mails ou du
> presse-papiers, et ne prend aucune capture d'écran.
>
> Les données sont [pseudonymisées : votre nom n'est pas transmis / nominatives]. Elles sont
> conservées au maximum [120] jours, sur un serveur interne accessible à [personnes]. Base légale :
> intérêt légitime de l'entreprise à améliorer ses outils.
>
> Au premier démarrage, vous pouvez accepter ou refuser de participer, sans aucune conséquence.
> À tout moment, depuis l'icône Workprint près de l'horloge, vous pouvez mettre la collecte en
> pause ou retirer votre accord : vos données sont alors effacées. Vous disposez aussi d'un droit
> d'accès, de rectification, d'opposition et d'effacement auprès de [contact / DPO], et du droit
> d'introduire une réclamation auprès de la CNIL.
