# Workprint et la vie privée

> Ce document est une aide pratique, pas un avis juridique. En cas de doute, demandez à un DPO ou
> à un conseil.

## Le principe

Workprint tourne sur **un seul PC** et mesure le travail de **la personne qui l'utilise**. C'est
elle qui l'installe, choisit ce qui est noté et lance l'audit. Tout reste sur l'ordinateur : pas de
serveur, pas de compte, pas d'envoi sur internet. Le tableau de bord n'est joignable que depuis ce
PC (127.0.0.1, avec une clé locale tirée au hasard). Seule exception : pour nommer les sites, Workprint
demande leur nom au serveur DNS habituel du PC, comme le fait déjà le navigateur.

## Les trois niveaux

| Niveau | Ce qui est noté |
|---|---|
| **Essentiel** | logiciels utilisés et temps passé, passages d'un logiciel à l'autre, nombre de copier-coller, temps passé à taper (sans le texte), corrections juste après un collage |
| **Détaillé** (par défaut) | Essentiel, plus : titre des fenêtres et fichiers ouverts, sites visités, boutons cliqués |
| **Complet** | Détaillé, plus : texte copié, texte tapé, adresse des pages (sans ce qui suit le `?`, où se trouvent souvent des jetons), une capture de la seule fenêtre concernée quand un copier-coller entre les deux mêmes logiciels revient pour la 3e fois de la journée (au plus une toutes les 10 minutes pour ce copier-coller) |

Pour appliquer les exclusions de sites, l'adresse de la page est lue à tous les niveaux, mais
gardée en mémoire seulement : elle n'est écrite qu'au niveau Complet.

Le niveau se change à tout moment dans Paramètres. En baissant le niveau, on peut effacer ce qui
avait été noté en plus (titres, textes, adresses, captures). Le niveau est appliqué deux fois :
par la collecte, puis au moment d'écrire dans la base.

## Ce qui n'est jamais noté, à aucun niveau

- ce qui est tapé dans un **champ de mot de passe**. Le texte n'est gardé que dans un champ de
  saisie reconnu comme tel par UI Automation, vérifié à chaque touche ; si le champ ne peut pas être
  vérifié, ou s'il a changé entre la frappe et la vérification, le texte n'est pas gardé. Jamais de
  texte non plus dans une console ou un terminal, un bureau à distance ou une machine virtuelle, ni
  une application Java ;
- la **navigation privée** (Edge InPrivate, Chrome, Brave et Firefox en navigation privée) ; si
  Workprint ne peut pas savoir si une fenêtre Chrome ou Edge est privée, il ne note rien ;
- les **logiciels et sites exclus** dans Paramètres, et les gestionnaires de mots de passe (logiciels,
  extensions de navigateur et coffres en ligne) ;
- le texte copié depuis un logiciel qui le marque comme privé (les gestionnaires de mots de passe
  le font). Une copie est rattachée à la fenêtre d'où elle vient, pas à celle au premier plan, et
  n'est pas gardée si cette fenêtre est privée ou exclue ;
- le nom d'un bouton cliqué dans une fenêtre privée ou exclue, ou qui ressemble à un nom de fichier ;
- le tableau de bord de Workprint lui-même.

Les **IBAN**, **numéros de carte** et **numéros de sécurité sociale** sont remplacés par `[IBAN]`,
`[CARTE]` et `[N° SÉCU]` avant d'être écrits. Seuls les numéros dont la clé de contrôle est
valide sont masqués, pour ne pas toucher aux numéros de facture ou de commande. Les chiffres peuvent
être séparés par des espaces, des points, des tirets ou des tabulations, et l'IBAN écrit en
minuscules ou collé à un mot. Dans une ligne de tableau, chaque cellule est examinée à part. La date
d'expiration et le code qui suivent une carte sont masqués avec elle. Un n° de sécurité sociale
saisi sans sa clé est aussi masqué. Dans une adresse de page, les espaces codés (`%20`) sont décodés
avant la recherche.

Le **numéro d'assurance sociale** canadien (NAS), temporaire ou non, est remplacé par `[NAS]` dans
trois cas :

- il suit son libellé (« NAS », « SIN », « numéro d'assurance sociale », « social insurance number »),
  quelle que soit la ponctuation entre les deux, sauf `/`, `\` et `>`, qui séparent les dossiers d'un
  chemin (`\\NAS\123456789`). Les numéros qui suivent sur la même ligne, séparés par de la ponctuation
  ou par « et », sont masqués aussi ;
- il est dans une colonne de tableau dont l'en-tête ne contient que ce libellé (cellules séparées par
  une tabulation, `;`, `,` ou `|`), jusqu'à la première ligne vide (une ligne qui ne contient que des
  séparateurs ne compte pas). Si le libellé est seul sur sa ligne, les numéros placés dessous sont
  masqués jusqu'à un nombre de moins de 8 chiffres ;
- il est écrit avec des tirets (`123-456-789`), même après une année, une date (`2025-04-30`) ou un
  formulaire fiscal (`T1`, `TP-1`, `RL-1`) dans un nom de fichier.

Dans tous les autres cas, un NAS reste **lisible** : par exemple écrit sans libellé ni tirets, séparé
de son libellé par d'autres mots (« NAS du conjoint : 123 456 789 »), dans une balise (`<nas>`) ou après
une flèche, dont les chiffres ne vont pas par trois (« NAS : 1 2 3 4 5 6 7 8 9 »), pris dans une
référence plus longue (`123-456-789-01`, `F2025-123-456-789`), ou placé au début de la ligne qui suit
« Nom, NAS » : cette ligne est lue comme celle d'un tableau. Dans la plupart de ces cas,
rien ne le distingue d'une référence ou d'un numéro SIREN, qui a la même longueur et la même clé de
contrôle. À l'inverse, un SIREN écrit comme un NAS est masqué.

Le masquage se fait au moment d'écrire. Un NAS noté par la version 2.0.0, qui ne le masquait pas, reste
donc lisible jusqu'à l'effacement des relevés.

Limite : une **capture d'écran** (niveau Complet) montre la fenêtre telle qu'elle est ; un IBAN
affiché n'y est pas masqué.

**Icônes des sites.** Pour afficher l'icône d'un site déjà noté (Gmail, un portail…), le tableau de
bord la lit dans le cache d'icônes que le navigateur garde sur le PC (Chrome, Edge, Brave, Vivaldi,
Firefox), en lecture seule. Il n'y lit que les sites que Workprint a déjà notés, jamais
l'historique ni autre chose. Rien n'est téléchargé et l'icône n'est pas écrite dans la base : elle
est gardée en mémoire tant que le tableau de bord tourne. Au niveau Essentiel, sans sites, et pour
un site exclu, il n'y a pas d'icône.

## Durée et effacement

- L'audit commence au clic sur « Lancer l'audit » : ce jour-là est le Jour 1, même un week-end ou le
  soir. Il dure 5 ou 10 jours, 1 ou 6 mois ; après le Jour 1, les week-ends et jours fériés ne
  comptent pas. Puis la collecte s'arrête seule, à minuit après le dernier jour. Les jours de
  l'audit, la collecte tourne sur 24 h. Rien n'est écrit avant le clic, pendant une pause, après la
  fin ou après un arrêt, même ce que Workprint avait encore en mémoire.
- La pause se prend depuis l'icône ou Paramètres : 15 minutes (Paramètres), 1 heure, jusqu'à demain
  (reprise à minuit, au prochain jour de l'audit) ou jusqu'à ce que tu cliques sur « Reprendre ».
- On exclut un logiciel ou un site en le cochant parmi ceux déjà vus sur le PC (un nom jamais vu
  n'exclurait rien). Exclure un logiciel ou un site efface aussi ce qui y avait déjà été noté : temps, frappe, copies,
  collages, clics, captures. Pour un site, Workprint retrouve les moments passés dessus par le titre
  des fenêtres, l'adresse ou les connexions notées ; au niveau Essentiel, sans titres ni sites, ce
  qui a été fait sur ce site avant l'exclusion ne peut pas être retrouvé.
- « Effacer à la fin », activé par défaut, supprime tous les relevés 30 jours après la fin (au
  prochain lancement de Workprint si le PC était éteint ce jour-là).
- « Tout effacer maintenant », dans Paramètres, supprime tout tout de suite. L'effacement est
  définitif : la base est réécrite et son journal vidé, les captures et le journal de Workprint
  supprimés, et ce que Workprint avait encore en mémoire est jeté. Les captures sont supprimées
  comme des fichiers ordinaires : un outil de récupération de disque pourrait encore les retrouver.
- L'export (CSV ou JSON, page Données) contient les relevés notés : fenêtres, copies, collages,
  frappe, clics et sites. Il ne contient ni les captures ni les périodes d'inactivité.
- Désinstaller : `.\deploy\try-on-this-pc.ps1 -Uninstall -PurgeData`.

## Si le PC n'est pas le tien

Workprint est fait pour mesurer **son propre travail**. Si un employeur souhaite l'utiliser sur
le poste d'un salarié, c'est un traitement de données personnelles encadré par le RGPD et le Code
du travail :

- le salarié doit être informé **avant** (art. 13 RGPD, L1222-4 C. trav.) et c'est lui qui
  remplit l'écran de démarrage ; l'icône reste visible ;
- dans les entreprises de 50 salariés et plus, le CSE doit être informé et consulté (L2312-38) ;
- le traitement va au registre (art. 30) ; une analyse d'impact (AIPD, art. 35) est recommandée ;
- les résultats ne doivent pas servir à évaluer ou sanctionner la personne ;
- le niveau **Complet n'est pas adapté** à ce cas : la CNIL considère l'enregistrement des frappes
  et les captures d'écran régulières comme disproportionnés pour surveiller un salarié. S'en tenir
  à Essentiel ou Détaillé.
