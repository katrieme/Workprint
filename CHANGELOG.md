# Journal des versions

## Non publié

- Démo : le profil par défaut est une freelance tech qui code avec Claude (VS Code, ChatGPT, Notion, Gmail,
  Linear, Stripe, Pennylane, X, LinkedIn, Figma, Slack) ; « comptable » reste disponible (`demo comptable`).
- Catalogue : outils d'IA (catégorie « IA / Assistants »), de développement, de design et d'admin de freelance ;
  X reconnu par la fin du titre de l'onglet, même sans l'adresse des pages.
- Passage type : la frappe apparaît à sa place (coller dans Claude, taper le prompt, puis recopier la
  réponse), et non toujours à la fin.
- « Tapé à la main » ne montre plus un outil à « 0 min ».
- Masquage : numéro d'assurance sociale canadien (NAS), après son libellé, dans une colonne « NAS » ou « SIN »,
  ou écrit avec des tirets. Un SIREN, qui a la même forme, reste intact s'il n'est pas écrit comme un NAS.
  Les relevés déjà notés ne sont pas masqués après coup.
- Masquage : un numéro est aussi reconnu dans une adresse de page où les espaces sont codés (`%20`).

## 2.0.0 (2026-12-20)

Workprint devient un programme pour un seul PC : la personne qui l'utilise mesure son propre travail.

- Un seul exécutable, `Workprint.exe` : collecte, base SQLite locale et tableau de bord sur
  127.0.0.1 avec une clé locale. Plus de serveur central, de mot de passe admin ni de jeton d'enrôlement.
- L'audit commence au clic sur « Lancer l'audit », et les journées sont mesurées sur 24 h.
- Pause sans fin, jusqu'à « Reprendre ». L'icône près de l'horloge reprend le logo, animé pendant
  que Workprint note (fixe si Windows coupe les animations).
- Dans un navigateur, Workprint nomme l'outil (Gmail, Google Sheets, un portail…) et non le
  navigateur. L'icône d'un site est lue dans le cache du navigateur, sur le PC, sans rien télécharger.
- Exclusion : on coche un logiciel ou un site déjà vu sur le PC ; un nom jamais vu est refusé.
- Démo à plusieurs profils fictifs (`demo --liste`) : comptable, tout dans Chrome, peu de répétition,
  niveau Essentiel, premier jour, audit arrêté après 3 mois. Chacun est vérifié par les tests.
- Moins d'une heure s'écrit en minutes (« 42 min », jamais « 0,0 h ») ; sur un audit de plusieurs
  mois, chaque semaine dit ses dates.
- Trois niveaux de collecte au choix (Essentiel, Détaillé par défaut, Complet), modifiables à tout
  moment ; en baissant le niveau, on peut effacer ce qui avait été noté en plus.
- Nouvelles mesures : temps passé à taper et corrections juste après un collage (sans le texte,
  sauf au niveau Complet), collages, texte copié, adresse des pages et captures au niveau Complet.
- Protections fixes : jamais les champs de mot de passe, la navigation privée, les logiciels exclus ;
  IBAN, cartes et numéros de sécurité sociale masqués avant écriture.
- Nouveau tableau de bord : Aujourd'hui, Jour par jour, Vue d'ensemble, Données, Paramètres,
  écran de démarrage ; rapport résumé ou complet à imprimer, export CSV et JSON.
- Analyse par passages et trajets (copie, collage, lecture, frappe) au lieu des séquences d'outils.
- Retirés : mode équipe, modes A/B, écran d'accord tkinter, scripts de déploiement sur un parc, Docker.
- Sécurité : ticket d'ouverture à usage unique et cookie de session (la clé ne sert plus de cookie),
  tableau de bord sur la seule adresse `127.0.0.1`, session propre à chaque ouverture et qui expire,
  politique CSP et en-têtes de sécurité sur toutes les réponses ; navigation privée de Chrome, Edge et Brave reconnue ;
  mot de passe vérifié à chaque touche ; masquage étendu (minuscules, tirets, points, tabulations) ;
  effacement définitif (journal SQLite vidé) ; exclure un site efface tout ce qui y a été noté ;
  adresses enregistrées sans leurs paramètres ; dépendances et actions de CI figées.
- Fiabilité : rien n'est réécrit après « Tout effacer », un arrêt ou une exclusion ; texte gardé
  seulement dans un champ de saisie vérifié (jamais dans un terminal, un bureau à distance, une
  application Java ni un gestionnaire de mots de passe) ; masquage des cartes dans les lignes de
  tableau ; icône vérifiée avant toute collecte ; plantages notés dans `workprint.log` ;
  exécutable vérifié à la construction.
- Mesure : le recopiage sans copier-coller n'est compté que si la frappe est courte et suit tout
  de suite la lecture (plus de faux recopiage en écrivant un mail ou au retour de pause) ;
  « Jour par jour » rapide même sur 6 mois ; accessibilité au clavier et contrastes revus.

## 1.0.0 (2026-12-19)

Première version publique.

- Agent Windows : fenêtre active, inactivité, verrouillage, connexions réseau par application,
  évènements de copie (sans contenu), clics décrits via UI Automation (option).
- Minimisation sur le poste : titres expurgés, fenêtres privées et gestionnaires de mots de
  passe ignorés, applications exclues.
- Accord explicite de chaque salarié, pause, retrait avec effacement, arrêt automatique en fin
  d'audit ; modes pseudonymisé (A) et nominatif (B).
- Serveur : ingestion, étiquetage (catalogue + manuel), analyses (temps par outil, SaaS,
  séquences répétitives, flux de copier-coller, procédures de clics, rythmes).
- Dashboard sombre / clair, rapport d'audit imprimable, export CSV.
- Scripts d'installation serveur / agent, déploiement sur un parc, essai sur un seul poste.
