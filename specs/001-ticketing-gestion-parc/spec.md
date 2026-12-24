# Feature Specification: Gestion de maintenance (ticketing) et gestion de parc

**Feature Branch**: `001-ticketing-gestion-parc`

**Created**: 2026-10-20

**Status**: Draft

**Input**: User description: "Gestion de maintenance : synchronisé avec Entra (utilisateurs) et
Intune (matériel) ; catégorisation des tickets sur 3 niveaux ; incident / demande ; outils ;
gestion de compétences par outil pour l'affectation automatique, groupes si pas de compétence
unique ; ticket affecté à un utilisateur et une filiale ; notes internes et externes avec
résolution ; priorité haute/normale/basse ; création de ticket par mail ; historisation avec base
de résolution ; mail automatique à la création ; statuts (créé, pris en compte, en attente de
réponse, en attente, résolu, fermé) ; rappel si pas de réponse ; temps passé par ticket ; délai
de prise en compte ; outil de prise en main à distance. Gestion de parc : parc existant sur
Intune ; ajout du matériel absent d'Intune (PC, écran, imprimante, télévision, caméra, licences,
téléphone) ; emplacement (site) et statut (stock ou en utilisation)."

## Clarifications

### Session 2026-10-21

- Q: Quel volume l'ITSM doit-il absorber ? → A: Petit : jusqu'à ~500 utilisateurs, ~1 000
  équipements, ~300 tickets/mois, 10 techniciens au plus.
- Q: Les techniciens voient-ils toutes les filiales ou seulement les leurs ? → A: Toutes les
  filiales (équipe IT unique, pas de cloisonnement).
- Q: Combien de temps conserver les données personnelles des tickets fermés ? → A: 3 ans après
  fermeture, puis anonymisation.
- Q: Quels changements de statut déclenchent un e-mail au demandeur ? → A: Aucun en dehors des
  e-mails déjà prévus (accusé de réception, notes externes, rappels, résolution).
- Q: Quels délais cibles de prise en compte par priorité ? → A: Haute 1 h, normale 4 h, basse
  1 jour ouvré (en heures ouvrées).
- Q: Un technicien peut-il créer un ticket depuis l'application ? → A: Oui, pour le compte d'un
  utilisateur choisi dans l'annuaire ; le ticket se comporte ensuite exactement comme un ticket
  créé par e-mail (accusé de réception, échanges par e-mail avec le demandeur).
- Q: Quelle identité visuelle pour l'interface ? → A: Celle d'Armosa Digital : logo fourni à la
  racine du dépôt et design system « Armosa ».
- Q: Quel outil de prise en main à distance, et comment l'intégrer ? → A: TeamViewer, utilisé en
  dehors de l'application (pas d'intégration ni de lancement depuis l'ITSM) ; l'ITSM conserve
  l'identifiant TeamViewer des appareils et la trace des interventions déclarées.

### Session 2026-10-21 (retours sur le MVP)

- Q: Comment appeler la filiale dans l'interface ? → A: « Entité » (même notion : attribut
  société d'Entra) ; chaque ticket porte aussi le site du demandeur.
- Q: Comment choisir le demandeur à la création manuelle ? → A: Recherche tant qu'aucun
  demandeur n'est choisi, puis une carte (nom, e-mail, entité, site) remplace le champ, avec
  « Changer ».
- Q: Faut-il une page d'accueil ? → A: Oui : accueil unique après connexion, avec une section
  de tableau de bord par module (tickets, parc…).
- Q: Comment séparer les tickets ? → A: Onglets « À traiter » (créés), « En cours » (pris en
  compte, en attente de réponse, en attente), « Traités » (résolus, fermés), « Tous ».
- Q: La connexion de démonstration est-elle acceptable ? → A: Uniquement en mode
  développement, jamais en production ; un bandeau signale ce mode.

### Session 2026-10-30 (retour : images dans le texte)

- Q: Comment illustrer une demande ? → A: Images insérées dans le texte de la description (à la
  création) et des notes, par collage (Ctrl+V), glisser-déposer ou bouton « Insérer une
  image » ; affichées à leur place sur la fiche ; une note externe part avec ses images
  intégrées dans l'e-mail au demandeur.

### Session 2026-10-30 (retour : refonte de la fiche ticket)

- Q: Que revoir sur la fiche d'un ticket créé ? → A: Une mise en page orientée action, d'après la
  maquette fournie : en-tête (référence, titre, pastilles de statut, priorité, type, catégorie ;
  temps de traitement, ouvert depuis ou résolu en), bandeau de statut avec frise en quatre
  étapes (Nouveau, En cours, Résolu, Fermé ; les attentes sont des sous-états de « En cours »)
  et l'action suivante mise en avant, fil de conversation (messages du demandeur, réponses,
  notes internes distinctes ; événements regroupés), zone de réponse « Répondre au demandeur »
  / « Note interne » (note interne par défaut), et colonne latérale (affectation,
  qualification, demandeur, équipements, prise en main, temps, résolutions similaires, dates).
- Q: Quel design system ? → A: La mise à jour du design system Armosa (v2) sur tout le site :
  Roboto, palette Tiber / Armosa / Hunter / Norway / Mercury / Teddy, angles droits, aplats
  sans ombre, un seul bouton principal par écran.

### Session 2026-10-30 (retour : catégories et outils depuis la qualification)

- Q: Comment ajouter une catégorie ou un outil manquant ? → A: Directement sous la liste
  déroulante, à la création comme à la qualification (« Nouvelle catégorie », « Nouvel
  outil ») ; l'administration n'est plus nécessaire pour ce cas courant.

### Session 2026-10-30 (retour : temps de traitement automatique)

- Q: Le chronomètre reste-t-il utile ? → A: Non : la prise en compte, la mise en attente et la
  reprise suffisent. « Mon temps » devient « Temps de traitement » : le temps passé par ce
  ticket au statut « Pris en compte », mis à jour en direct (HH:MM:SS), figé pendant les
  attentes. « Ouvert depuis » est aussi en direct. Les deux ne comptent que les heures ouvrées.

### Session 2026-12-09 (retour : renouvellement du parc PC et téléphones)

- Q: Quel matériel planifier ? → A: Les PC et les téléphones, comme le fichier Excel de suivi
  du parc : un profil PC et un besoin de téléphone par personne, un renouvellement et un
  budget. Les autres équipements restent au parc, sans planification.
- Q: Quelles personnes ? → A: Celles de l'annuaire Entra uniquement ; un nouvel arrivant a le
  profil « À vérifier », l'IT le choisit.
- Q: Quel cycle ? → A: Il dépend du matériel : un cycle par profil PC et par type de
  téléphone, 3 ans par défaut.
- Q: À partir de quelle date ? → A: La « date de mise en service », égale par défaut à la
  « mise en service Intune » (date d'inscription), corrigeable à la main dans un champ
  prérempli avec cette date.
- Q: Que faire d'un PC dont personne n'a besoin ? → A: Statut « À vendre », réservé aux PC non
  rattachés, posé depuis la liste des appareils non rattachés ou la fiche de l'appareil.
- Q: Quel budget ? → A: Prix de référence par profil PC et par type de téléphone pour le
  prévisionnel ; prix d'achat réel facultatif sur l'appareil, pour information.
- Q: Appareils personnels (BYOD) ? → A: Suivis mais hors renouvellement et hors budget. La
  propriété Intune n'est pas reprise (les téléphones société y sont inscrits en « personnel ») :
  un appareil est de la société sauf s'il est marqué « personnel » dans l'ITSM (2026-12-10).
- Q: Plusieurs PC pour une personne ? → A: Seul le plus récent compte ; les autres sont
  signalés « à récupérer ».
- Q: Qui y a accès ? → A: Tous les techniciens consultent ; prix et cycle réservés aux
  administrateurs.
- Q: Reprise de l'existant ? → A: Import unique du fichier Excel (rapprochement par e-mail des
  personnes et par numéro de série ou IMEI des appareils), puis l'ITSM devient la référence.
- Q: Comment importer en production ? → A: Depuis une page de l'ITSM réservée aux
  administrateurs (envoi du fichier, aperçu, confirmation), sans manipulation sur le serveur.
  Un appareil de l'Excel absent de l'ITSM est seulement signalé.

### Session 2026-12-01 (retour : licences Microsoft 365)

- Q: Comment peupler les licences Microsoft sans ressaisir un fichier Excel ? → A: Les licences
  Microsoft 365 sont synchronisées depuis le tenant (Graph, lecture seule, toutes les heures) :
  une licence par produit souscrit, postes achetés et personnes attribuées suivent Entra ; nom,
  expiration, entité, équipements et notes restent modifiables dans l'ITSM. Nouvelle
  autorisation d'application : `Organization.Read.All`.
- Q: Comment distinguer les tickets envoyés par l'agent Copilot Studio ? → A: Nouveau canal
  « Agent », reconnu à la signature que l'agent ajoute en fin d'e-mail (paramétrable dans
  l'administration) ou à l'en-tête `X-ITSM-Canal: agent`.
- Q: Comment voir l'occupation d'une licence par entité ? → A: La fiche licence affiche les
  postes occupés par entité, filtrables, avec recherche ; une personne sans entité est comptée
  dans « Invités ».
- Q: Comment ajouter des personnes à une licence quand l'annuaire est long ? → A: Depuis le
  tableau des personnes, seul endroit où on les gère (création et fiche) : recherche au fil de
  la frappe, ajout et retrait en direct ; plus de liste des utilisateurs dans le formulaire.

### Session 2026-12-01 (retour : coller une description Atera)

- Q: Les images d'une description copiée depuis Atera ne se collent pas (le navigateur n'a pas
  le droit de les lire), alors que Teams y arrive : que faire ? → A: Comme Teams, le serveur
  télécharge l'image à partir de son adresse publique, avec des garde-fous (adresses publiques
  seulement, taille et délai bornés, images PNG, JPEG, GIF, WebP uniquement). Une image qui
  exige une connexion reste signalée.

### Session 2026-11-30 (retour : coller un texte qui contient des images)

- Q: Un texte copié avec ses images (page web, e-mail, autre ticket) perd ses images au
  collage : que faire ? → A: Le collage reprend le texte sans mise en forme (paragraphes et
  retours à la ligne conservés) et intègre chaque image à sa place. Une image que le
  navigateur ne peut pas lire (site externe protégé, fichier local Word/Outlook) est remplacée
  par l'image fournie à part par le presse-papiers s'il y en a une, sinon signalée.

### Session 2026-11-30 (retour : supprimer un ticket)

- Q: Peut-on supprimer un ticket comme s'il n'avait jamais été créé ? → A: Oui : tout
  technicien, quel que soit le statut, après confirmation sur la fiche. Suppression définitive
  et sans trace (pas d'entrée au journal d'audit) ; le numéro n'est pas réattribué.

### Session 2026-11-13 (retour : catégorie et outil trop indépendants)

- Q: Comment éviter un ticket classé « Logiciel › X3 » avec l'outil X3, ou un outil sans
  rapport avec sa catégorie ? → A: La catégorie décrit le domaine, l'outil le produit précis.
  Chaque outil appartient à une seule catégorie (facultative le temps de la reprise) ; la liste
  des outils se réduit à la branche de la catégorie choisie, choisir un outil complète la
  catégorie, et une combinaison d'une autre branche est refusée. Les doublons existants
  (catégories portant le nom d'un outil) sont nettoyés à la main dans l'administration.

### Session 2026-11-09 (retour : images dans la résolution)

- Q: La résolution peut-elle contenir des captures, comme les notes ? → A: Oui : même éditeur
  (collage, glisser-déposer, bouton), images affichées dans la résolution de la fiche et
  intégrées à l'e-mail de résolution envoyé au demandeur. Un texte reste obligatoire (base de
  résolution, recherche).

### Session 2026-11-02 (retour : mentionner un collègue dans une note interne)

- Q: Qui peut-on mentionner avec « @ » ? → A: Les techniciens et administrateurs actifs
  seulement ; le contenu d'une note interne ne sort pas de l'équipe.
- Q: Comment le collègue est-il prévenu ? → A: Par un e-mail de la boîte support (extrait et
  lien vers le ticket) et par une pastille « Mentions » dans l'en-tête de l'application ; pas de
  message Teams (une application ne peut pas écrire en 1:1 sans app Teams dédiée).
- Q: Peut-il répondre sans ouvrir l'ITSM ? → A: Non : il répond par une note interne sur la
  fiche, qui peut à son tour mentionner quelqu'un.

### Session 2026-10-21 (temps passé par ticket)

- Q: Comment mesurer le temps passé sur un ticket ? → A: En plus de la saisie manuelle, un
  chronomètre Démarrer/Arrêter sur la fiche ; l'arrêt crée une saisie de temps corrigeable.
- Q: Quelle information afficher par ticket ? → A: « Mon temps » et le temps total, sur la
  fiche, dans la liste et dans l'export, et le délai de résolution (création → résolution, en
  heures ouvrées).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Créer et traiter un ticket de bout en bout (Priority: P1)

Un collaborateur envoie un e-mail à l'adresse du support. Un ticket est créé automatiquement,
rattaché au collaborateur (identifié via son adresse e-mail) et à sa filiale, et le collaborateur
reçoit un accusé de réception avec le numéro du ticket. Un technicien qualifie le ticket (type
incident ou demande, catégorie sur 3 niveaux, priorité), le prend en compte, échange avec le
demandeur via des notes externes, consigne ses constats dans des notes internes, saisit le temps
passé, puis le résout en renseignant une résolution. Le ticket est ensuite fermé.

**Why this priority**: c'est le cœur du service desk et la condition minimale pour pouvoir
basculer le support hors d'Atera.

**Independent Test**: envoyer un e-mail au support, vérifier la création du ticket et
l'accusé de réception, puis faire passer le ticket par tous les statuts jusqu'à « fermé » en
ajoutant notes, temps passé et résolution.

**Acceptance Scenarios**:

1. **Given** un collaborateur connu de l'annuaire, **When** il envoie un e-mail à l'adresse du
   support, **Then** un ticket au statut « créé » est généré avec l'objet comme titre, le corps
   comme description, les pièces jointes, le demandeur et sa filiale renseignés, et un e-mail
   d'accusé de réception contenant le numéro du ticket lui est envoyé.
2. **Given** un ticket ouvert, **When** le demandeur répond à un e-mail du ticket, **Then** sa
   réponse est ajoutée au ticket comme note externe et aucun nouveau ticket n'est créé.
3. **Given** un ticket « créé », **When** un technicien le passe à « pris en compte », **Then**
   la date de prise en compte est enregistrée et le délai de prise en compte est calculé.
4. **Given** un ticket en cours, **When** le technicien ajoute une note interne, **Then** la
   note est visible des seuls techniciens et n'est jamais envoyée au demandeur.
5. **Given** un ticket en cours, **When** le technicien ajoute une note externe, **Then** la
   note est envoyée par e-mail au demandeur et visible dans l'historique du ticket.
6. **Given** un ticket en cours, **When** le technicien le passe à « résolu », **Then** une
   résolution est obligatoire, elle est communiquée au demandeur et le ticket est fermé
   automatiquement après le délai de fermeture si le demandeur ne le rouvre pas.
7. **Given** un ticket « résolu », **When** le demandeur répond pour signaler que le problème
   persiste, **Then** le ticket revient au statut « pris en compte ».
8. **Given** un technicien connecté à l'application (par exemple après un appel téléphonique),
   **When** il crée un ticket en choisissant un utilisateur de l'annuaire comme demandeur,
   **Then** le ticket est rattaché à cet utilisateur et à sa filiale, le demandeur reçoit le même
   accusé de réception qu'un ticket créé par e-mail, et la suite des échanges (notes externes
   envoyées par e-mail, réponses du demandeur rattachées au ticket) est identique.
9. **Given** un ticket créé manuellement, **When** on consulte son historique, **Then** le
   canal de création (« application ») et le technicien créateur sont indiqués.

---

### User Story 2 - Affectation automatique selon les compétences (Priority: P2)

L'administrateur définit les outils (logiciels, matériels, services) et déclare, pour chaque
technicien, les outils sur lesquels il est compétent. Il crée des groupes de techniciens
lorsqu'aucune personne seule ne couvre un sujet. Lorsqu'un ticket est qualifié avec un outil,
il est affecté automatiquement au technicien compétent, ou au groupe compétent.

**Why this priority**: réduit le temps de dispatch manuel et le délai de prise en compte,
mais le service desk reste utilisable avec une affectation manuelle.

**Independent Test**: configurer deux outils avec des compétences différentes, créer un ticket
pour chacun et vérifier l'affectation obtenue.

**Acceptance Scenarios**:

1. **Given** un outil pour lequel un seul technicien est compétent, **When** un ticket est
   qualifié avec cet outil, **Then** le ticket est affecté à ce technicien.
2. **Given** un outil associé à un groupe de techniciens, **When** un ticket est qualifié avec
   cet outil, **Then** le ticket est affecté au groupe et visible de tous ses membres, jusqu'à
   ce que l'un d'eux le prenne en charge.
3. **Given** un outil sans aucune compétence déclarée, **When** un ticket est qualifié avec cet
   outil, **Then** le ticket reste non affecté et apparaît dans la file de dispatch.
4. **Given** un ticket affecté automatiquement, **When** un technicien le réaffecte
   manuellement, **Then** la réaffectation est enregistrée dans l'historique.

---

### User Story 3 - Suivi des délais, rappels et priorités (Priority: P2)

Les responsables suivent le délai de prise en compte des tickets selon leur priorité et le
temps passé. Les tickets en attente de réponse du demandeur font l'objet de rappels
automatiques.

**Why this priority**: garantit la qualité de service et évite les tickets oubliés, mais
dépend du cycle de vie de base (US1).

**Independent Test**: créer des tickets de chaque priorité, laisser expirer les délais et
vérifier les alertes ; passer un ticket « en attente de réponse » et vérifier les rappels.

**Acceptance Scenarios**:

1. **Given** un ticket de priorité haute non pris en compte, **When** son délai cible de prise
   en compte est dépassé, **Then** le ticket est signalé comme en dépassement et le technicien
   ou groupe affecté est alerté.
2. **Given** un ticket « en attente de réponse », **When** le demandeur n'a pas répondu après le
   délai de rappel, **Then** un e-mail de rappel lui est envoyé automatiquement.
3. **Given** un ticket ayant atteint le nombre maximal de rappels sans réponse, **When** le
   dernier délai expire, **Then** le ticket passe à « résolu » avec une résolution
   « sans réponse du demandeur », et le demandeur en est informé.
4. **Given** un ticket au statut « en attente » (dépendance externe), **When** le temps
   s'écoule, **Then** aucun rappel n'est envoyé au demandeur.
5. **Given** plusieurs saisies de temps sur un ticket, **When** on consulte le ticket, **Then**
   le temps total passé est affiché, ventilé par technicien.

---

### User Story 4 - Inventaire du parc synchronisé et complété (Priority: P2)

Le parc géré dans Intune est importé et tenu à jour automatiquement. Les techniciens ajoutent
manuellement le matériel et les licences absents d'Intune (nouveau PC, écran, imprimante,
télévision, caméra, licence, téléphone), avec leur site et leur statut (stock ou en utilisation),
et les rattachent éventuellement à un utilisateur.

**Why this priority**: remplace la partie inventaire d'Atera et alimente le contexte des
tickets ; indépendant du ticketing.

**Independent Test**: lancer une synchronisation et comparer le nombre d'appareils avec Intune ;
créer un écran en stock sur un site, puis l'affecter à un utilisateur.

**Acceptance Scenarios**:

1. **Given** des appareils gérés dans Intune, **When** la synchronisation s'exécute, **Then**
   chaque appareil existe dans le parc avec ses informations d'inventaire et son utilisateur
   principal, marqué comme provenant d'Intune.
2. **Given** un appareil synchronisé depuis Intune, **When** un technicien consulte sa fiche,
   **Then** les champs issus d'Intune sont en lecture seule, et les champs propres à l'ITSM
   (site, statut, commentaires) restent modifiables.
3. **Given** un équipement absent d'Intune, **When** un technicien le crée en choisissant son
   type, son site et son statut « stock », **Then** il apparaît dans l'inventaire du site.
4. **Given** un équipement en stock, **When** un technicien l'affecte à un utilisateur, **Then**
   son statut passe à « en utilisation » et l'historique conserve l'affectation.
5. **Given** un PC créé manuellement, **When** il est ensuite enrôlé dans Intune avec le même
   numéro de série, **Then** la synchronisation rapproche les deux fiches au lieu de créer un
   doublon.
6. **Given** une licence, **When** elle est créée, **Then** on peut renseigner son nombre de
   postes, sa date d'expiration et les utilisateurs ou appareils qui la consomment.

---

### User Story 5 - Annuaire utilisateurs synchronisé avec Entra (Priority: P1)

Les utilisateurs (nom, e-mail, filiale, site, service, responsable) sont importés depuis Entra et
tenus à jour, pour que tout ticket et tout équipement soit rattaché à une personne et une
filiale fiables.

**Why this priority**: prérequis à l'identification des demandeurs dans US1 et au rattachement
du matériel dans US4.

**Independent Test**: lancer la synchronisation et vérifier qu'un utilisateur créé, modifié puis
désactivé dans Entra est reflété dans l'ITSM.

**Acceptance Scenarios**:

1. **Given** un utilisateur présent dans Entra, **When** la synchronisation s'exécute, **Then**
   il existe dans l'ITSM avec sa filiale et ses attributs à jour.
2. **Given** un utilisateur désactivé dans Entra, **When** la synchronisation s'exécute, **Then**
   il est marqué inactif dans l'ITSM, ses tickets et équipements restent consultables, et les
   techniciens sont alertés des équipements encore affectés à cet utilisateur.

---

### User Story 6 - Base de résolution et historique (Priority: P3)

Tout l'historique d'un ticket (changements de statut, affectations, notes, temps, résolution)
est conservé. Les résolutions des tickets fermés forment une base consultable ; lorsqu'un
technicien traite un ticket, il retrouve les résolutions de tickets similaires (même catégorie,
même outil, mots-clés).

**Why this priority**: accélère la résolution et capitalise le savoir ; prépare les futures
fonctionnalités d'IA, mais n'est pas bloquant pour la bascule.

**Independent Test**: fermer plusieurs tickets d'une même catégorie avec résolution, puis
ouvrir un nouveau ticket de cette catégorie et vérifier les suggestions proposées.

**Acceptance Scenarios**:

1. **Given** un ticket, **When** on consulte son historique, **Then** chaque événement apparaît
   avec sa date, son auteur et l'ancienne et la nouvelle valeur.
2. **Given** des tickets fermés avec résolution, **When** un technicien recherche par mot-clé,
   catégorie ou outil, **Then** il obtient les tickets et résolutions correspondants.

---

### User Story 7 - Prise en main à distance avec TeamViewer (Priority: P3)

Les interventions à distance se font avec TeamViewer, en dehors de l'application. Depuis un
ticket ou la fiche d'un appareil, le technicien retrouve l'identifiant TeamViewer du poste
concerné, puis déclare dans le ticket l'intervention réalisée, qui reste ainsi tracée.

**Why this priority**: fonctionnalité très utilisée sous Atera, mais pouvant être assurée
temporairement par l'outil existant en dehors de l'ITSM.

**Independent Test**: renseigner l'identifiant TeamViewer d'un poste, l'afficher depuis un
ticket lié, déclarer une intervention et vérifier sa présence dans l'historique.

**Acceptance Scenarios**:

1. **Given** un ticket lié à un appareil dont l'identifiant TeamViewer est renseigné, **When**
   le technicien consulte le ticket, **Then** l'identifiant TeamViewer est affiché et copiable
   en un clic, sans avoir à ouvrir la fiche de l'appareil.
2. **Given** une intervention TeamViewer réalisée, **When** le technicien la déclare dans le
   ticket (appareil, début, fin), **Then** le ticket conserve la trace de l'intervention
   (technicien, appareil, date de début et de fin) et elle apparaît dans l'historique.
3. **Given** l'application, **When** on cherche à lancer TeamViewer depuis l'ITSM, **Then**
   aucun lancement n'est proposé : TeamViewer reste un outil externe.

### User Story 8 - Arrivées et départs d'employés (Priority: P2)

Les RH déclarent dans l'ITSM l'arrivée d'un nouvel employé ou le départ d'un employé. Chaque
déclaration devient un dossier pour les techniciens : une checklist des actions à mener
(compte, licences, matériel…), avec une échéance, que les techniciens cochent au fur et à
mesure. Les RH n'ont accès qu'à cet onglet et y suivent l'avancement.

**Why this priority**: les arrivées et départs passaient par e-mail sans suivi ; un oubli
(licence non retirée, matériel non récupéré) coûte et expose.

**Independent Test**: un compte RH déclare une arrivée ; un technicien voit le dossier sur son
accueil, coche les étapes ; le dossier passe « terminé ». Un départ déclaré reprend le
matériel et les licences du parc et ne se coche qu'à partir de la fin du contrat.

**Acceptance Scenarios**:

1. **Given** un compte RH, **When** il se connecte, **Then** il ne voit que l'onglet
   « Arrivées/départs » et toute autre page lui est refusée.
2. **Given** le formulaire d'arrivée, **When** un champ obligatoire manque (prénom, nom,
   fonction, département, société, N+1, site, PC portable, écran, téléphone, date d'entrée),
   **Then** la déclaration est refusée et le champ signalé.
3. **Given** une arrivée déclarée avec un PC portable et deux licences, **When** un technicien
   ouvre le dossier, **Then** la checklist contient la préparation du PC et une étape par
   licence, et l'échéance est la date d'entrée en fonction.
4. **Given** un départ dont le contrat finit dans trois jours, **When** un technicien veut
   cocher une étape, **Then** c'est refusé jusqu'à la date de fin ; le matériel et les
   licences de l'employé dans le parc figurent dans la checklist.
5. **Given** toutes les étapes cochées, **When** la dernière l'est, **Then** le dossier est
   « terminé » ; décocher une étape le rouvre.

---

### Edge Cases

- E-mail reçu d'un expéditeur inconnu de l'annuaire : le ticket est créé avec un demandeur
  « non identifié » et signalé pour qualification ; aucune donnée n'est rejetée.
- E-mails automatiques (réponses d'absence, notifications, boucles) : ils ne créent pas de
  ticket et ne déclenchent pas d'accusé de réception.
- Réponse à un ticket déjà fermé : un nouveau ticket est créé et lié au ticket fermé.
- Utilisateur appartenant à plusieurs filiales ou sans filiale renseignée dans Entra : la
  filiale peut être corrigée manuellement sur le ticket.
- Indisponibilité d'Entra ou d'Intune pendant une synchronisation : les données existantes sont
  conservées, l'échec est signalé aux administrateurs et la synchronisation suivante reprend.
- Appareil supprimé d'Intune : la fiche n'est pas supprimée ; elle est marquée « retiré
  d'Intune » pour décision d'un technicien.
- Ticket prioritaire arrivé en dehors des heures ouvrées : le délai de prise en compte est
  calculé sur les heures ouvrées.
- Technicien absent ou inactif détenant des tickets : ses tickets peuvent être réaffectés en
  masse.
- Membre d'un groupe qui quitte l'entreprise : il est retiré des groupes et compétences lors de
  la synchronisation Entra.

## Requirements *(mandatory)*

### Functional Requirements

**Synchronisations**

- **FR-001**: Le système DOIT importer et mettre à jour périodiquement (au moins une fois par
  heure) les utilisateurs depuis Entra : identité, e-mail, filiale, site, service, responsable,
  état actif/inactif.
- **FR-002**: Le système DOIT importer et mettre à jour périodiquement (au moins une fois par
  heure) les appareils gérés dans Intune avec leurs informations d'inventaire (nom, type,
  fabricant, modèle, numéro de série, système d'exploitation, utilisateur principal, dernière
  synchronisation).
- **FR-003**: Le système DOIT rapprocher les équipements créés manuellement des appareils Intune
  par numéro de série pour éviter les doublons. Un numéro de série (non générique) n'est
  qu'une fois dans le parc : la saisie d'un numéro déjà présent est refusée. Un équipement
  saisi en stock, sans utilisateur, et repris par Intune est affecté à l'utilisateur principal
  Intune ; sa référence X3 est gardée.
- **FR-004**: Le système NE DOIT PAS modifier les données dans Entra ou Intune (synchronisation
  en lecture seule).
- **FR-005**: Les administrateurs DOIVENT pouvoir consulter l'état et l'historique des
  synchronisations, y compris les erreurs.

**Tickets : création et qualification**

- **FR-010**: Le système DOIT créer un ticket à partir de chaque e-mail reçu sur la ou les
  adresses du support, en conservant objet, corps et pièces jointes.
- **FR-011**: Le système DOIT identifier le demandeur à partir de l'adresse e-mail de
  l'expéditeur et renseigner automatiquement sa filiale.
- **FR-012**: Le système DOIT envoyer automatiquement un accusé de réception au demandeur à la
  création du ticket, contenant le numéro et le titre du ticket.
- **FR-013**: Le système DOIT rattacher au ticket existant toute réponse e-mail portant la
  référence de ce ticket.
- **FR-014**: Les techniciens DOIVENT pouvoir créer un ticket depuis l'application pour le
  compte d'un utilisateur choisi dans l'annuaire (recherche par nom ou e-mail). Le ticket est
  rattaché à cet utilisateur et à sa filiale, déclenche le même accusé de réception (FR-012) et
  les échanges ultérieurs passent par e-mail avec le demandeur exactement comme pour un ticket
  créé par e-mail (FR-013, FR-031). Le technicien peut saisir dès la création la description,
  le type, la catégorie, l'outil, la priorité et les équipements liés.
- **FR-014c**: La description d'un ticket créé dans l'application et le message d'une note
  (interne ou externe) DOIVENT accepter des images insérées dans le texte, par collage,
  glisser-déposer ou bouton dédié (PNG, JPEG, GIF, WebP ; 10 Mo par image, 20 images au plus) ;
  les images sont conservées comme pièces jointes protégées du ticket et affichées à leur
  place sur la fiche ; une note externe est envoyée avec ses images intégrées au corps de
  l'e-mail. Le contenu est assaini côté serveur (aucun script, aucune image SVG). Un contenu
  collé qui mêle texte et images garde son texte, sans mise en forme mais avec ses retours à la
  ligne, et ses images à leur place ; une image d'un autre site que le navigateur ne peut pas
  lire est téléchargée par le serveur (http(s) sur ports standard, hôte résolu uniquement vers
  des adresses publiques et revérifié à la connexion, 3 redirections au plus, 10 s, 10 Mo,
  image valide uniquement, son format étant reconnu au contenu et non au type annoncé — Atera
  stocke ses images sur Azure Blob, qui les sert en `application/octet-stream`). Une image
  impossible à récupérer est signalée à l'utilisateur, qui
  peut la coller seule ou l'insérer par le bouton.
- **FR-014d**: Une note interne DOIT pouvoir interpeller un ou plusieurs techniciens en les
  citant par « @ » : en tapant « @ », la zone de saisie propose les techniciens et
  administrateurs actifs (hors soi-même) ; « @Prénom Nom », « @partie-locale-de-l'e-mail » et
  « @Prénom » (si un seul technicien porte ce prénom) sont reconnus, sans tenir compte de la
  casse ni des accents. Chaque technicien cité reçoit un e-mail depuis la boîte support (extrait
  de la note, lien vers le ticket) et voit sa mention dans la pastille « Mentions » de l'en-tête
  et la page « Mes mentions » ; ouvrir le ticket marque ses mentions comme lues. La fiche met en
  évidence les noms cités et indique sous la note qui a été notifié et s'il a lu. Une note
  externe ne déclenche aucune mention ; on ne se notifie pas soi-même.
- **FR-014e**: Un technicien DOIT pouvoir supprimer définitivement un ticket, quel que soit son
  statut, depuis sa fiche après une confirmation qui rappelle ce qui sera perdu. Le ticket
  disparaît avec ses notes, pièces jointes (fichiers compris), temps passé, mentions, historique,
  e-mails et sessions de prise en main ; ses équipements sont déliés et un ticket de suite perd
  son lien. Aucune trace n'est conservée (pas d'entrée au journal d'audit, par décision
  explicite) ; les e-mails déjà envoyés ne sont pas rappelés et le numéro n'est pas réattribué.
- **FR-014f**: Un administrateur DOIT pouvoir supprimer en une fois tous les tickets (fin de la
  période de test) par une commande d'exploitation qui affiche d'abord un aperçu et n'agit
  qu'avec une confirmation explicite. Les tickets partent avec tout ce qui en dépend (comme
  FR-014e) ainsi que le journal des e-mails ; aucun e-mail n'est envoyé, et un envoi encore en
  file est abandonné. Annuaire, parc, licences, catalogue, réglages et journal d'audit sont
  conservés ; une entrée d'audit résume la purge (nombres seulement). La numérotation continue.
- **FR-014a**: Le système DOIT enregistrer le canal de création de chaque ticket (e-mail ou
  application) et, pour un ticket créé dans l'application, le technicien créateur.
- **FR-014g**: Un ticket créé par un e-mail que l'agent Copilot Studio a rédigé et envoyé depuis la
  boîte de l'utilisateur DOIT être enregistré avec le canal « Agent ». L'agent se reconnaît à
  sa signature en fin d'e-mail (texte paramétrable, « Demande rédigée avec l'assistant IT
  Armosa » par défaut) ou à l'en-tête `X-ITSM-Canal: agent`. Les statistiques par canal
  distinguent ces tickets.
- **FR-014h**: Une réponse au demandeur DOIT pouvoir mettre jusqu'à 10 personnes en copie
  (Cc) : choisies dans l'annuaire ou saisies telles quelles (adresse hors annuaire). Le
  demandeur et les boîtes support ne sont jamais en copie. La copie est affichée sur la
  réponse dans le fil et reprise par défaut pour la réponse suivante du même ticket. Une
  réponse d'une personne en copie (« Répondre à tous ») est rattachée au ticket par sa
  référence comme toute réponse. Les autres e-mails au demandeur (accusé, rappels,
  résolution) ne mettent personne en copie.
- **FR-014i**: Le technicien DOIT pouvoir changer le demandeur d'un ticket (recherche dans
  l'annuaire), notamment quand un collègue a transféré à la boîte support l'e-mail d'un
  utilisateur. L'entité et le site suivent le nouveau demandeur quand ils sont renseignés ;
  les réponses suivantes lui sont envoyées ; un accusé de réception peut lui être envoyé (case
  cochée par défaut, ticket ouvert seulement). Pour un e-mail transféré (objet `TR:`, `Fwd:`…),
  l'expéditeur d'origine indiqué dans le transfert (« De : Nom <adresse> », ou le nom seul
  s'il est unique dans l'annuaire) est proposé en un clic.
- **FR-014j**: Un ticket créé par un e-mail transféré à la boîte support (objet `TR:`, `Fwd:`…)
  DOIT avoir pour demandeur l'auteur du premier e-mail de la conversation transférée, et non
  le collègue qui l'a transféré : le dernier en-tête « De : » cité (adresse, ou nom unique dans
  l'annuaire, « Prénom Nom » ou « NOM Prénom »), en remontant jusqu'à une personne active de
  l'annuaire. L'entité, le site et l'accusé de réception suivent ce demandeur ; l'historique
  et la carte « Demandeur » indiquent qui a transféré. Sans personne reconnue, le demandeur
  reste l'expéditeur. Ne s'applique ni aux réponses (`RE:`), ni au canal agent, ni à la
  réouverture d'un ticket fermé (règle 6).
- **FR-014b**: L'e-mail est le seul canal côté demandeur : aucun portail demandeur n'est prévu
  dans cette version.
- **FR-015**: Chaque ticket DOIT avoir un type : incident ou demande.
- **FR-016**: Chaque ticket DOIT pouvoir être classé dans une arborescence de catégories à
  3 niveaux (catégorie, sous-catégorie, sous-sous-catégorie), administrable.
- **FR-017**: Chaque ticket DOIT pouvoir être associé à un outil du référentiel d'outils et à un
  ou plusieurs équipements du parc.
- **FR-017a**: Chaque outil PEUT être rattaché à une seule catégorie, son domaine (ex. X3 →
  « Logiciels › Métier »). Un outil convient à une catégorie de la même branche : la sienne,
  une de ses parentes ou une de ses sous-catégories ; un outil sans catégorie, ou dont la
  catégorie est désactivée, convient partout. À la création et à la qualification, la liste des
  outils se réduit à ceux qui conviennent à la catégorie choisie ; choisir un outil renseigne
  sa catégorie si la catégorie est vide, plus large ou d'une autre branche. Le système DOIT
  refuser d'enregistrer une catégorie et un outil qui ne conviennent pas ; un ticket déjà
  incohérent n'est contrôlé que lorsque sa catégorie ou son outil change. Les filtres de la
  liste des tickets réduisent aussi les outils, sans compléter la catégorie.
- **FR-018**: Chaque ticket DOIT avoir une priorité parmi haute, normale et basse ; la priorité
  par défaut est normale.
- **FR-019**: Un ticket DOIT être rattaché à un demandeur et à une entité (filiale) pour pouvoir
  être pris en compte ; il porte aussi le site du demandeur, repris à la création et modifiable.
  Entité et site sont affichés dans la liste, la fiche, la création et l'export. Le demandeur peut rester vide uniquement pour un expéditeur non identifié (jusqu'à
  sa qualification) ou après anonymisation (FR-072).
- **FR-019a**: Lors de la création ou de la qualification d'un ticket, un technicien DOIT
  pouvoir créer une catégorie (nom et catégorie parente, 3 niveaux au plus, nom unique sous un
  même parent) ou un outil (nom unique, groupe compétent et catégorie facultatifs, la
  catégorie du ticket étant proposée) directement depuis la
  liste correspondante, sans passer par l'administration ; l'élément créé est sélectionné et
  la création est tracée dans le journal d'audit. Désactivation, renommage et réorganisation
  restent dans l'administration.

**Tickets : affectation et compétences**

- **FR-020**: Les administrateurs DOIVENT pouvoir gérer le référentiel d'outils, les compétences
  des techniciens par outil et les groupes de techniciens.
- **FR-021**: À la qualification d'un ticket avec un outil, le système DOIT l'affecter
  automatiquement : au technicien compétent s'il est seul, au groupe associé à l'outil sinon ;
  s'il n'existe ni technicien ni groupe compétent, le ticket reste dans la file de dispatch.
- **FR-022**: Lorsqu'un outil a plusieurs techniciens compétents sans groupe défini, le système
  DOIT affecter le ticket au technicien compétent ayant le moins de tickets ouverts.
- **FR-023**: Un ticket affecté à un groupe DOIT pouvoir être pris en charge par n'importe quel
  membre du groupe, qui en devient le technicien responsable.
- **FR-024**: Les techniciens DOIVENT pouvoir réaffecter manuellement un ticket à un technicien
  ou à un groupe.
- **FR-024a**: Le technicien à qui un ticket ouvert est affecté (réaffectation manuelle ou
  affectation automatique) DOIT recevoir un e-mail : référence, titre, demandeur et entité,
  priorité, statut, début de la description, auteur de l'affectation (ou règle automatique) et
  lien vers le ticket. Aucun e-mail quand il s'affecte lui-même (« Prendre », prise en compte,
  qualification qui le désigne), quand il était déjà affecté, pour un changement de groupe seul
  ou un ticket résolu ou fermé. Une réaffectation en masse envoie un seul récapitulatif.

**Tickets : cycle de vie, notes et temps**

- **FR-030**: Le système DOIT gérer les statuts : créé, pris en compte, en attente de réponse,
  en attente, résolu, fermé, avec les transitions décrites dans les scénarios.
- **FR-031**: Les techniciens DOIVENT pouvoir ajouter des notes internes (visibles des seuls
  techniciens) et des notes externes (envoyées au demandeur par e-mail).
- **FR-032**: Le passage au statut « résolu » DOIT exiger la saisie d'une résolution, transmise
  au demandeur.
- **FR-032a**: La résolution DOIT accepter des images insérées dans le texte, comme une note
  (FR-014c : collage, glisser-déposer ou bouton ; mêmes formats et limites) ; un texte reste
  obligatoire. Les images sont des pièces jointes protégées de la résolution, affichées à leur
  place dans la résolution de la fiche (jamais parmi les pièces jointes de la demande) et
  intégrées au corps de l'e-mail de résolution. Après une réouverture, l'éditeur reprend la
  résolution précédente, images comprises ; une image retirée du texte est supprimée. La
  résolution automatique « sans réponse du demandeur » est en texte seul ; l'anonymisation
  (FR-072) supprime les images et ne conserve que le texte masqué.
- **FR-033**: Un ticket résolu DOIT passer automatiquement à « fermé » après 5 jours ouvrés sans
  contestation du demandeur ; une réponse du demandeur avant ce délai le rouvre.
- **FR-033a**: Les réponses du technicien au demandeur et les rappels DOIVENT comporter un bouton
  « Ma demande est résolue ». Il ouvre, sans connexion, une page de confirmation (lien signé
  propre au ticket, valable 6 mois ; l'ouverture seule ne change rien, car les antivirus de
  messagerie ouvrent les liens). À la confirmation, le ticket est fermé sans délai de
  contestation : un ticket ouvert passe à « résolu » (type « confirmée par le demandeur »,
  résolution = dernière réponse du support, sans e-mail de résolution) puis à « fermé » ; un
  ticket déjà résolu est fermé. Le technicien affecté est prévenu par e-mail ; l'historique
  trace la clôture par le demandeur.
- **FR-034**: Le système DOIT envoyer un rappel au demandeur lorsqu'un ticket est « en attente
  de réponse » depuis 2 jours ouvrés, jusqu'à 3 rappels ; après le 3e rappel sans réponse, le
  ticket passe à « résolu » avec la résolution « sans réponse du demandeur ». Ces valeurs DOIVENT
  être paramétrables.
- **FR-035**: Les techniciens DOIVENT pouvoir saisir le temps passé sur un ticket (durée,
  date, technicien) ; le système DOIT afficher le cumul par ticket et par technicien.
- **FR-035a**: Une saisie de temps DOIT pouvoir être modifiée ou supprimée par son auteur,
  avec historique. *(Le chronomètre Démarrer/Arrêter du 2026-10-21 est retiré le 2026-10-30,
  remplacé par le temps de traitement de FR-035c ; les chronomètres actifs à la migration
  deviennent des saisies.)*
- **FR-035b**: Pour chaque ticket, le système DOIT afficher le temps saisi par le technicien
  connecté et le temps saisi total dans la liste (colonne dédiée, tous les onglets) et dans
  l'export CSV, et le cumul par technicien sur la fiche ; la liste DOIT pouvoir être filtrée
  sur les tickets où le technicien a saisi du temps.
- **FR-035c**: La fiche DOIT afficher en direct, au format HH:MM:SS et en heures ouvrées
  seulement, le **temps de traitement** (temps passé par le ticket au statut « Pris en
  compte » : il démarre à la prise en compte, se fige pendant les attentes et à la résolution,
  reprend à la réouverture) et le temps **depuis l'ouverture** (création → maintenant, figé à
  la résolution : « Résolu en »).
- **FR-036**: Le système DOIT enregistrer la date de prise en compte et calculer le délai de
  prise en compte en heures ouvrées.
- **FR-037**: Le système DOIT permettre de définir un délai cible de prise en compte par
  priorité, en heures ouvrées : haute 1 h, normale 4 h, basse 1 jour ouvré (valeurs
  paramétrables), signaler les tickets en dépassement et alerter le technicien ou le groupe affecté.
- **FR-037a**: Le technicien DOIT pouvoir modifier l'échéance de prise en compte d'un ticket
  ouvert (date et heure, carte « Dates »). Le dépassement est recalculé : avant la prise en
  compte, une échéance future l'efface et réarme l'alerte ; après, il compare la date de prise
  en compte à la nouvelle échéance. La modification est tracée dans l'historique. Un
  changement de priorité ultérieur recalcule l'échéance.
- **FR-037a**: Le système DOIT calculer le délai de résolution de chaque ticket (de la création
  à la résolution, en heures ouvrées), le recalculer si le ticket est rouvert puis résolu à
  nouveau, et l'afficher sur la fiche, dans l'onglet « Traités », dans l'export et en moyenne
  par priorité sur la vue de suivi.
- **FR-037b**: La vue de suivi DOIT présenter des statistiques sur une période choisie (7, 30,
  90 jours ou 12 mois) : tickets créés (et évolution par rapport à la période précédente, à
  partir de 10 tickets), résolus (dont sans réponse du demandeur), ouverts en ce moment (non
  affectés, en attente), délais moyens et médians de prise en compte et de résolution en temps
  ouvré, taux de prise en compte dans les délais, taux de réouverture ; l'activité (créés et
  résolus par jour, semaine ou mois, avec les chiffres consultables) ; par technicien : tickets
  affectés, résolus et part des résolutions, en cours, délais moyens, temps saisi ; la
  répartition des tickets créés par catégorie principale, entité, outil, type et canal (au-delà
  de 8 groupes, « Autres ») et les demandeurs les plus actifs.
- **FR-038**: Le demandeur NE DOIT recevoir d'e-mail que dans les cas suivants : accusé de
  réception à la création, note externe, rappel en attente de réponse, résolution (y compris
  résolution automatique « sans réponse du demandeur »). Les autres changements de statut
  (pris en compte, en attente, fermé, réaffectation) ne déclenchent aucun e-mail au demandeur.

**Historique et base de résolution**

- **FR-040**: Le système DOIT historiser tous les événements d'un ticket (création, changements
  de statut, de priorité, de catégorie, d'affectation, notes, temps, résolution) avec date et
  auteur.
- **FR-041**: Les techniciens DOIVENT pouvoir rechercher dans les tickets fermés et leurs
  résolutions par mot-clé, catégorie, outil, filiale et période.
- **FR-042**: Lors du traitement d'un ticket, le système DOIT proposer les résolutions de
  tickets fermés de même catégorie ou même outil.

**Prise en main à distance**

- **FR-050**: Chaque équipement DOIT pouvoir porter un identifiant TeamViewer, affiché et
  copiable depuis sa fiche et depuis les tickets qui lui sont liés. Les techniciens DOIVENT
  pouvoir déclarer dans un ticket une intervention à distance réalisée (appareil, début, fin),
  tracée avec le technicien et l'horodatage. L'application ne lance ni ne pilote TeamViewer.

**Gestion de parc**

- **FR-060**: Les techniciens DOIVENT pouvoir créer manuellement des équipements des types :
  PC, écran, imprimante, télévision, caméra, téléphone, et des licences ; la liste des types
  DOIT être extensible par un administrateur.
- **FR-061**: Chaque équipement DOIT avoir un site (emplacement) et un statut « stock » ou
  « en utilisation », et peut être affecté à un utilisateur. La saisie d'un équipement demande
  sa référence X3 (obligatoire, elle le nomme tant qu'Intune ne l'a pas repris), sans IMEI, ni
  propriété, ni fin de garantie, qui se complètent sur la fiche. Un technicien peut supprimer
  un équipement depuis sa fiche (journal d'audit), sauf s'il a servi à une prise en main à
  distance.
- **FR-062**: Les champs issus d'Intune DOIVENT être en lecture seule dans l'ITSM ; site, statut
  et informations complémentaires restent modifiables.
- **FR-063**: Le système DOIT historiser les changements d'affectation, de site et de statut de
  chaque équipement.
- **FR-064**: Chaque licence DOIT pouvoir porter un nombre de postes, une date d'expiration et
  la liste des utilisateurs ou appareils qui la consomment ; le système DOIT signaler les
  licences expirant dans les 30 jours et les dépassements de postes.
- **FR-064a**: Les licences Microsoft 365 DOIVENT être synchronisées depuis le tenant, en
  lecture seule et toutes les heures (et à la demande depuis l'administration) : une licence
  par produit souscrit attribuable aux personnes, avec pour postes les unités actives et en
  période de grâce, et pour utilisateurs les personnes de l'annuaire qui ont ce produit dans
  Entra. Le nom (repris du nom commercial à la création), l'expiration, l'entité, les
  équipements et les notes restent modifiables ; éditeur, postes et utilisateurs ne le sont
  pas. Un produit qui n'est plus souscrit est retiré, seulement après une synchronisation
  complète réussie ; les licences saisies à la main ne sont jamais modifiées.
- **FR-064b**: La fiche d'une licence DOIT montrer le nombre de postes occupés par entité (entité
  de la personne dans l'annuaire ; une personne sans entité est comptée dans « Invités ») et
  permettre de filtrer la liste des personnes par entité et de la chercher par nom ou e-mail ;
  les comptes désactivés y sont signalés (poste à récupérer).
- **FR-064c**: Les personnes d'une licence DOIVENT se gérer uniquement depuis son tableau, à la
  création comme sur la fiche : ajout par recherche (nom ou e-mail, personnes actives) et
  retrait ligne par ligne, avec mise à jour immédiate du tableau, des compteurs par entité et
  du nombre de postes. Sur une licence existante, chaque ajout ou retrait est enregistré tout
  de suite et historisé ; à la création, la liste est enregistrée avec la licence. Les
  équipements se choisissent par recherche (nom ou numéro de série) dans le formulaire.
- **FR-065**: Les techniciens DOIVENT pouvoir filtrer l'inventaire par type, site, statut,
  filiale et utilisateur, et consulter depuis une fiche utilisateur ses équipements et tickets.
- **FR-066**: Chaque personne de l'annuaire DOIT porter son équipement prévu : un profil PC
  (référentiel administrable avec prix de référence : Standard 16", Commercial 14" tactile,
  Puissant (direction), MAC, À vérifier, Pas de PC), un besoin de téléphone (Oui, Non, À
  vérifier), un type de téléphone (référentiel avec prix de référence) et des remarques. Par
  défaut : « À vérifier ». Modifiable par les techniciens depuis la fiche de la personne. Une
  personne peut être marquée « hors parc » (compte partagé, salle, service) : elle sort du
  renouvellement et ses appareils apparaissent dans les appareils non rattachés.
- **FR-066a**: Chaque équipement DOIT porter sa propriété (société par défaut, personnel si
  saisi dans l'ITSM ; la propriété Intune est affichée mais pas reprise), sa date de mise en service (par défaut la « mise en service
  Intune », c'est-à-dire l'inscription, sinon la date d'achat ; corrigeable dans un champ
  prérempli), un prix d'achat réel facultatif et, pour un téléphone, son IMEI. Le formulaire
  d'un équipement est découpé en sections aux champs côte à côte. Chaque entité porte son
  pays.
- **FR-066b**: Le renouvellement DOIT être calculé avec le cycle du profil PC de la personne
  (PC) ou du type de téléphone (prévu, sinon reconnu au fabricant), 3 ans par défaut :
  année de renouvellement = année de mise en service + cycle. Priorité d'un appareil société :
  « 1 - Urgent » (année atteinte), « 2 - Année prochaine », « 3 - À compléter » (date
  manquante), « 4 - OK ». Pour une personne : priorité PC selon son PC société le plus récent
  (les autres sont « à récupérer ») ou « À compléter » si son profil prévoit un PC qu'elle n'a
  pas ; même règle pour le téléphone ; priorité globale = la plus urgente. Les appareils
  personnels sont hors calcul. Le budget utilise les prix de référence.
- **FR-066c**: L'onglet Parc DOIT s'ouvrir sur la page « Suivi des utilisateurs » (une ligne par personne,
  filtrable par pays, entité, site, priorité, priorité PC et profil, triable, exportable en CSV), une page
  « Synthèse » (compteurs par priorité, budget par priorité et profil, plan par année, par pays
  et par entité) et une page « Appareils non rattachés » (sans utilisateur, compte désactivé,
  compte partagé ou compte sans fonction). Seuls les salariés sont suivis : comptes actifs de
  l'annuaire avec une fonction et un e-mail, hors comptes « hors parc » ; les comptes
  d'administration et de service (sans fonction) ne le sont pas.
- **FR-066e**: Un PC non rattaché (stock, compte désactivé, compte hors parc ou sans fonction) DOIT pouvoir être
  marqué « À vendre », statut qui remplace sa priorité de renouvellement ; un PC rattaché ne
  peut pas l'être, et un PC réaffecté à une personne suivie n'est plus à vendre.
- **FR-066d**: Une page d'import réservée aux administrateurs DOIT reprendre une fois le fichier
  Excel de suivi du parc (onglet « Parc par utilisateur ») : équipement prévu des personnes
  (rapprochées par e-mail, sinon par nom unique), année de mise en route des PC et téléphones
  (rapprochés par numéro de série ou IMEI ; devient la date retenue quand elle diffère de la mise
  en service connue), comptes partagés ou de service (« hors parc »), pays des entités. Aperçu
  sans écriture (personnes et appareils introuvables, valeurs non reconnues), puis import
  confirmé, journalisé et relançable sans doublon. Les appareils introuvables sont seulement
  signalés ; le fichier n'est pas conservé.

**Sécurité et données**

- **FR-070**: L'accès à l'application DOIT se faire par authentification unique avec les
  comptes de l'entreprise ; les rôles minimaux sont technicien et administrateur.
- **FR-071**: Les actions sensibles DOIVENT être journalisées dans un journal d'audit non
  modifiable : déclaration de prise en main à distance, changement de rôle d'un compte (constaté
  à la connexion, les rôles étant attribués dans Entra), modification des compétences, des
  groupes et des paramètres, toute suppression de données (y compris via l'administration),
  export et anonymisation de données personnelles.
- **FR-072**: Les tickets fermés et leurs données personnelles DOIVENT être conservés selon une
  durée de 3 ans après fermeture (paramétrable), puis anonymisés ; la base de résolution
  conserve les résolutions anonymisées.
- **FR-073**: Tout technicien DOIT avoir accès aux tickets et au parc de toutes les filiales ;
  aucun cloisonnement par filiale n'est appliqué. Les listes DOIVENT pouvoir être filtrées par
  filiale.
- **FR-074**: Données personnelles traitées (registre des traitements, constitution III) :
  finalité unique : support informatique interne et gestion du parc des collaborateurs de
  l'entreprise et de ses filiales. Le système NE DOIT traiter que les catégories suivantes, avec
  ces durées de conservation (paramétrables) :

  | Catégorie | Données | Conservation |
  |---|---|---|
  | Annuaire | nom, prénom, e-mail, identifiant Entra, filiale, site, service, fonction, responsable, état du compte | tant que le compte est actif dans Entra ; anonymisé 3 ans après sa désactivation s'il n'est plus référencé par un ticket ou un équipement non anonymisé |
  | Échanges de support | contenu des tickets, notes, e-mails reçus et envoyés, pièces jointes, adresse de l'expéditeur | 3 ans après la fermeture du ticket, puis anonymisation (FR-072) |
  | Parc | équipements et licences affectés à une personne, identifiant TeamViewer, historique d'affectation | tant que l'équipement est suivi ; l'affectation suit l'anonymisation de la personne |
  | Activité des techniciens | temps saisis, interventions déclarées, historique des actions | comme le ticket concerné |
  | Journal d'audit | auteur, action, objet, date, adresse IP | 3 ans, puis purge |

  Aucune autre donnée personnelle (notamment donnée sensible au sens du RGPD) n'est collectée
  volontairement ; les techniciens sont invités à n'en saisir aucune dans les résolutions.
- **FR-075**: Les administrateurs DOIVENT pouvoir, sans intervention en base de données,
  exporter (format JSON) toutes les données d'une personne et anonymiser ses données de façon
  anticipée sur demande ; chaque opération est journalisée (FR-071). La rectification se fait
  dans Entra, source de vérité de l'annuaire.
- **FR-076**: Les listes de tickets et d'équipements DOIVENT être exportables en CSV avec les
  filtres appliqués (format ouvert, constitution V).

**Accueil et navigation**

- **FR-081**: Après connexion, le technicien DOIT arriver sur une page d'accueil présentant une
  section de tableau de bord par module (tickets ; parc à partir de US4) : indicateurs clés
  cliquables vers les listes filtrées et listes courtes (derniers tickets reçus à traiter, du
  plus récent au plus ancien ; mes tickets).
- **FR-082**: La liste des tickets DOIT séparer les tickets « À traiter » (créés), « En cours »
  (pris en compte, en attente de réponse, en attente) et « Traités » (résolus, fermés), avec un
  onglet « Tous » ; chaque onglet affiche son nombre de tickets selon les filtres actifs.
- **FR-083**: La connexion par compte de démonstration NE DOIT exister qu'en mode
  développement ; la configuration de production refuse de démarrer sans les paramètres de
  connexion Entra.
- **FR-084**: Chaque page de l'ITSM DOIT alerter le technicien de l'arrivée d'un nouveau ticket
  reçu par e-mail ou par l'agent (pas d'un ticket saisi dans l'application) : un son et une
  notification système (référence, titre, demandeur ; un clic ouvre le ticket ; au-delà de trois
  tickets, une notification unique avec le total renvoie vers « À traiter »). Le navigateur
  interroge le serveur toutes les 30 s, un seul onglet à la fois ; un interrupteur du centre de
  notifications (FR-084a) coupe ou rétablit les alertes (préférence propre au navigateur) et
  demande l'autorisation des notifications. Après plus de 5 minutes sans relevé, les tickets
  arrivés entre-temps ne sont pas rejoués.
- **FR-084a**: Le bouton « Notifications » de l'en-tête DOIT ouvrir un centre de notifications
  pour retrouver une alerte entendue : les 15 derniers tickets reçus par e-mail ou par l'agent,
  du plus récent au plus ancien (référence, titre, demandeur, heure de réception, canal, statut,
  technicien affecté ; un clic ouvre le ticket), un lien vers « À traiter » et l'interrupteur des
  alertes. Une pastille indique le nombre de tickets non lus, propre à chaque technicien et
  limité aux 7 derniers jours ; ouvrir le panneau marque comme lus les tickets affichés, qui
  restent signalés « nouveau » jusqu'à sa fermeture. La pastille suit les relevés (FR-084) et se
  met à jour dans tous les onglets ouverts ; Échap ou un clic ailleurs ferme le panneau.
- **FR-085**: Les listes des tickets et du parc DOIVENT pouvoir être triées par un clic sur
  l'en-tête d'une colonne : premier clic ascendant, second descendant ; la colonne triée et le
  sens sont signalés (flèche, `aria-sort`). Les valeurs vides restent en fin de liste ; les
  textes sont triés à la française (accents et casse ignorés) ; la priorité va de haute à
  basse, le statut suit le cycle de vie. Le tri est conservé dans l'URL, par les filtres, les
  onglets, la pagination et l'export CSV. La liste des tickets affiche la date et l'heure de
  création et de dernière modification ; la dernière modification est le dernier événement
  de l'historique du ticket (statut, affectation, note, réponse du demandeur…), sans les
  rappels ni les alertes automatiques.
- **FR-086**: La fiche ticket DOIT proposer, dès que la page a défilé d'environ un écran, un
  bouton « Haut de page » fixe en bas à droite (icône seule sur petit écran) qui remonte en
  haut de la fiche ; le défilement est instantané si l'utilisateur a demandé à réduire les
  animations.
- **FR-087**: Un retour arrière vers une page de l'ITSM (liste de tickets ou du parc, filtrée
  ou non) DOIT afficher son état à jour (affectation, statut…), sans recharger à la main : les
  pages d'un utilisateur connecté ne sont pas conservées par le navigateur (`Cache-Control:
  no-store, private`), HTMX ne garde pas de copie d'historique, et une page restaurée de la
  mémoire du navigateur est rechargée.

**Arrivées et départs (US8)**

- **FR-090**: L'ITSM DOIT connaître un rôle RH (rôle d'application Entra `ITSM.RH`). Un
  compte RH n'accède qu'à l'onglet « Arrivées/départs » (et à la recherche de personnes de
  l'annuaire pour y choisir un N+1 ou un employé) ; l'accueil le redirige vers cet onglet.
  Les techniciens et administrateurs y accèdent aussi.
- **FR-091**: La déclaration d'une arrivée DOIT demander, obligatoirement : prénom, nom,
  fonction, département (suggestions de l'annuaire), société (entité), N+1 (personne de
  l'annuaire), site de rattachement, besoin d'un PC portable et d'un écran en plus (oui ou
  non) et d'un téléphone portable (non, Apple ou Android), sans valeur par défaut, date
  d'entrée en fonction ; et en
  option : téléphone et e-mail personnels, licences (choix multiple dans une liste fixe :
  Microsoft (suite Office), Claude, Power BI Pro, Exchange Online, Sage X3, Censhare,
  DocuWare, Silae, Notilus, Adobe Acrobat Pro, Adobe Creative Cloud ; Microsoft et Claude
  cochés d'office sur une nouvelle arrivée), boîtes mails génériques à affecter, identifiants
  de paie Chorus et X3, commentaires.
- **FR-092**: La déclaration d'un départ DOIT demander l'employé (annuaire) et la date de fin
  du contrat, avec un commentaire facultatif ; un seul départ en cours par employé.
- **FR-093**: Chaque dossier DOIT porter une checklist tirée d'un modèle d'étapes modifiable
  par un administrateur (intitulé, ordre, active ou non, condition : toujours, si PC portable,
  écran, téléphone, identifiant Chorus ou X3 renseigné, boîtes génériques indiquées, une étape
  par licence — sauf la suite Microsoft, attribuée avec la création du compte —, une étape par
  matériel attribué dans le parc ; délai en mois : l'étape ne se coche qu'à partir de la date
  du dossier plus ce délai, ex. supprimer la boîte partagée à M+3). Par défaut : arrivée —
  compte Active Directory (en renseignant la fonction, le N+1 et le site de rattachement,
  repris du dossier), compte Microsoft 365, licences, matériel, accès Chorus et X3,
  groupes, boîtes génériques, remise ; départ — blocage, boîte partagée, délégation au N+1,
  réponse automatique, licences, matériel, accès, désactivation, suppression de la boîte
  partagée à M+3. Un technicien peut ajouter ou retirer une étape ponctuelle.
  Modifier le dossier aligne la checklist (étapes ajoutées ; étapes devenues sans objet et non
  faites retirées) ; ouvrir le dossier ajoute seulement les étapes nouvelles.
- **FR-094**: Seul un technicien coche ou décoche une étape (auteur et date conservés) ;
  cocher une étape d'un dossier non affecté le lui affecte. Le dossier est terminé quand
  toutes les étapes sont faites ; il peut être affecté à un technicien, modifié ou annulé
  (RH ou technicien) tant qu'il est en cours.
- **FR-095**: L'échéance d'une arrivée DOIT être la date d'entrée en fonction. Un départ est
  visible dès sa déclaration mais ses étapes ne se cochent qu'à partir de la date de fin du
  contrat ; son échéance est le lendemain. Quand il ne reste que des étapes différées, le
  dossier est « en attente » jusqu'à la date de la prochaine, qui devient son échéance. Un
  dossier ouvert dont l'échéance est passée est « en retard ».
- **FR-096**: Les techniciens DOIVENT voir sur leur accueil les dossiers en cours dont
  l'échéance tombe dans les 14 jours (ou est dépassée) et, dans le centre de notifications
  (FR-084a), les dossiers déclarés par quelqu'un d'autre, non lus jusqu'à l'ouverture du
  panneau.
- **FR-098**: Les techniciens DOIVENT être prévenus, par e-mail depuis la boîte support et
  par le son et la notification Windows de l'ITSM (FR-084, même interrupteur) : à la
  déclaration d'un dossier (tous les techniciens actifs, sauf le déclarant ; résumé et lien) ;
  le jour de la fin du contrat d'un départ ; et, pour une arrivée dont la checklist n'est pas
  terminée, un nombre de jours ouvrés paramétrable (3 par défaut) avant l'entrée en fonction.
  Le jour où une étape différée devient faisable, une alerte la signale. Ces rappels vont au
  technicien du dossier, ou à tous s'il n'est pas affecté.
  Chaque alerte n'est envoyée qu'une fois par dossier ; un dossier déclaré déjà à échéance
  n'en reçoit qu'une ; changer la date relance le rappel. Les RH ne reçoivent aucun e-mail.
- **FR-097**: La liste des dossiers DOIT proposer les onglets « En cours », « Terminés » et
  « Annulés », un filtre arrivées/départs, et pour chaque dossier : type, personne, société et
  site, date, état, avancement de la checklist et technicien.

**Identité visuelle**

- **FR-080**: L'interface de l'application et les e-mails envoyés aux demandeurs DOIVENT
  reprendre l'identité visuelle d'Armosa Digital : le logo officiel et le design system
  « Armosa » dans sa version 2 (couleurs, typographie Roboto, espacements, angles droits,
  composants et règles d'usage).

### Key Entities *(include if feature involves data)*

- **Utilisateur** : personne de l'annuaire Entra (demandeur ou technicien) ; filiale, site,
  service, responsable, état actif.
- **Entité** (filiale) : entité juridique/organisationnelle à laquelle sont rattachés
  utilisateurs, tickets et équipements ; libellée « Entité » dans l'interface.
- **Site** : emplacement physique où se trouve un équipement.
- **Technicien** : utilisateur ayant un rôle de support ; possède des compétences et appartient
  à des groupes.
- **Groupe de techniciens** : ensemble de techniciens couvrant un sujet commun.
- **Outil** : logiciel, matériel ou service supporté ; associé à des compétences et
  éventuellement à un groupe.
- **Compétence** : lien entre un technicien et un outil.
- **Arrivée / départ** : dossier déclaré par les RH pour un employé qui arrive ou part, avec
  une date (entrée en fonction ou fin de contrat), une échéance, un technicien et une
  checklist ; les étapes viennent d'un modèle d'étapes modifiable.
- **Catégorie** : nœud d'une arborescence à 3 niveaux.
- **Ticket** : canal de création (e-mail ou application), type, catégorie, outil, priorité,
  statut, demandeur, entité, site, affectation (technicien et/ou groupe), équipements liés, dates
  de création, de prise en compte, de résolution et de fermeture.
- **Note** : message interne ou externe rattaché à un ticket, avec auteur et date.
- **Saisie de temps** : durée passée par un technicien sur un ticket.
- **Événement d'historique** : trace datée d'un changement sur un ticket ou un équipement.
- **Résolution** : texte de résolution d'un ticket, indexé pour la recherche.
- **Équipement** : élément du parc (PC, écran, imprimante, télévision, caméra, téléphone…),
  source (Intune ou manuel), numéro de série, site, statut, utilisateur affecté.
- **Licence** : droit d'usage logiciel avec nombre de postes, expiration et consommateurs.
- **Session de prise en main** : intervention TeamViewer déclarée par un technicien sur un
  appareil (début, fin, ticket).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100 % des e-mails reçus par le support (hors e-mails automatiques) donnent lieu à
  un ticket ou à une note sur un ticket existant, et l'accusé de réception parvient au demandeur
  en moins de 5 minutes.
- **SC-002**: Au moins 80 % des tickets qualifiés avec un outil sont affectés automatiquement
  sans intervention manuelle.
- **SC-003**: Au moins 90 % des tickets de priorité haute sont pris en compte dans leur délai
  cible.
- **SC-004**: Après synchronisation, le nombre d'appareils et d'utilisateurs actifs dans l'ITSM
  correspond à 100 % à celui d'Entra et d'Intune, sans doublon.
- **SC-005**: Un technicien qualifie et prend en compte un nouveau ticket en moins de 2 minutes.
- **SC-006**: Un technicien retrouve un équipement ou un ticket historique en moins de
  30 secondes.
- **SC-007**: Aucun ticket ne reste « en attente de réponse » plus de 10 jours ouvrés sans
  action du système ou d'un technicien.
- **SC-008**: L'équipe support peut cesser d'utiliser Atera pour le ticketing et l'inventaire
  dans les 3 mois suivant la mise en service, sans interruption du support.
- **SC-009**: Le système supporte la volumétrie cible (500 utilisateurs, 1 000 équipements,
  300 tickets/mois, 10 techniciens simultanés) avec un affichage des listes et fiches en moins de
  2 secondes, et une capacité de croissance d'un facteur 2 sans dégradation perceptible.

## Assumptions

- Volumétrie cible : environ 500 utilisateurs, 1 000 équipements, 300 tickets par mois et
  10 techniciens au plus.
- Les demandeurs sont les collaborateurs de l'entreprise et de ses filiales présents dans
  Entra ; le ticket est « affecté à un utilisateur et une filiale » au sens du demandeur et de
  sa filiale, l'affectation au support se faisant vers un technicien ou un groupe.
- La prise en main à distance se fait avec TeamViewer, en dehors de l'application : l'ITSM
  stocke l'identifiant TeamViewer des appareils et la trace des interventions déclarées, sans
  intégration ni lancement. Une intégration pourra faire l'objet d'une fonctionnalité ultérieure.
- Aucun portail demandeur n'est prévu : les collaborateurs créent et suivent leurs tickets par
  e-mail uniquement (un portail pourra faire l'objet d'une fonctionnalité ultérieure).
- Les techniciens forment une équipe IT interne unique et transverse (voir FR-073).
- La filiale est déduite d'un attribut Entra (société ou département) ; les sites proviennent
  d'Entra ou sont administrés dans l'ITSM.
- La qualification (type, catégorie, outil, priorité) est faite par un technicien ;
  l'auto-qualification par IA est hors périmètre de cette fonctionnalité.
- Les heures ouvrées sont du lundi au vendredi, 9 h – 18 h, heure de Paris, hors jours fériés
  français ; elles sont paramétrables.
- L'identité visuelle s'appuie sur le design system « Armosa »
  (https://claude.ai/artifact/TpiLP3RLTVE5tpVmBcxAsG) et sur le logo Armosa Digital rangé dans
  `src/core/static/img/`. Ce design system ne définit pas encore de couleurs d'état (erreur,
  avertissement, succès) ni de thème sombre : les couleurs d'état nécessaires à l'ITSM
  (priorités, dépassements de délai, échecs de synchronisation) seront à y ajouter lors de la
  conception de l'interface.
- Les e-mails sont envoyés et reçus via la messagerie de l'entreprise (une ou plusieurs boîtes
  support dédiées).
- La migration des tickets et de l'inventaire historiques d'Atera fera l'objet d'une
  fonctionnalité distincte.
- Le rapportage avancé (tableaux de bord, statistiques par filiale) est hors périmètre ;
  seules les vues de suivi des délais et du temps passé sont incluses.
- Les accès Entra et Intune en lecture sont accordés au projet par l'administrateur Microsoft
  365.
