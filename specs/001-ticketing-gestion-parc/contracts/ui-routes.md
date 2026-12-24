# Contrat — Écrans et routes de l'application

Application web rendue côté serveur ; les actions partielles sont des requêtes HTMX qui
renvoient un fragment HTML. Toutes les routes exigent une session OIDC valide ; sans rôle
`technicien` ou `administrateur` → **403** (le rôle `rh` n'ouvre que les routes marquées RH).
Toute requête modifiante exige le jeton CSRF.

Légende des rôles : **T** = technicien (et administrateur), **A** = administrateur seul,
**RH** = rôle RH (`ITSM.RH`), limité aux arrivées et départs et à la recherche de personnes.

## Authentification

| Méthode | Route | Rôle | Comportement |
|---|---|---|---|
| GET | `/oidc/authenticate/` | public | redirection vers Entra ID |
| GET | `/oidc/callback/` | public | création/mise à jour du compte, rôles recopiés du jeton |
| POST | `/logout/` | connecté | fin de session |
| GET | `/healthz` | public | `200` si base joignable et dernière relève mail < 5 min, sinon `503` ; aucune donnée métier |
| GET, POST | `/demande/cloturer/<jeton>/` | public (lien signé) | FR-033a : GET = page de confirmation, sans effet ; POST = clôture du ticket par le demandeur ; jeton invalide ou expiré → `404` |

## Accueil

| Méthode | Route | Rôle | Exigences | Comportement |
|---|---|---|---|---|
| GET | `/` | T | FR-081 | tableau de bord par module (tickets : indicateurs à traiter, en cours, non affectés ; listes prochaines échéances et mes tickets) ; anonyme → `/connexion/` |
| GET | `/connexion/` | public | FR-083 | bouton Microsoft si l'application Entra est configurée ; lien de démonstration en mode développement uniquement |

## Tickets

| Méthode | Route | Rôle | Exigences | Comportement |
|---|---|---|---|---|
| GET | `/tickets/` | T | FR-073, FR-082, SC-006 | onglets `onglet` = `a_traiter` (défaut), `en_cours`, `traites`, `tous`, avec compteurs ; liste filtrable : priorité, entité, site, assigné (dont « moi », « non affecté »), groupe, filiale, catégorie, outil, dépassement, texte ; tri par échéance par défaut, ou `tri` = clé de colonne (`numero`, `titre`, `statut`, `priorite`, `demandeur`, `entite`, `assigne`, `cree`, `modifie`, `echeance` / `resolu`, `temps`), préfixe `-` pour descendant (FR-085) ; l'export CSV suit le même tri ; pagination 50 |
| GET | `/tickets/?view=dispatch` | T | FR-021 | tickets sans assigné ni groupe |
| GET | `/tickets/alertes/?apres=<id>&dossiers_apres=<id>` | T | FR-084, FR-098 | JSON des nouveaux tickets reçus par e-mail ou par l'agent depuis `apres` (3 au plus, avec le total) et des alertes d'arrivées et départs depuis `dossiers_apres` (`dossiers` : titre, référence, lien ; celles du technicien seulement) ; sans curseur, seulement les derniers identifiants (`last`, `dossiers_last`) ; `unread` : nombre de notifications non lues du technicien (FR-084a) |
| GET | `/notifications/` | T | FR-084a | fragment du centre de notifications : 15 derniers tickets reçus par e-mail ou par l'agent, non lus signalés, statut et technicien affecté |
| POST | `/notifications/lues/` | T | FR-084a | corps : `jusqu_a` (dernier ticket affiché) → marque comme lus les tickets jusqu'à celui-ci ; JSON `{"unread": n}` |
| GET | `/tickets/export.csv` | T | principe V | export CSV des tickets filtrés |
| GET | `/tickets/new/` | T | FR-014 | formulaire de création manuelle |
| POST | `/tickets/new/` | T | FR-014, FR-014a | crée le ticket (`channel = app`), envoie l'accusé, déclenche l'affectation si outil → redirige vers la fiche |
| GET | `/directory/search/?q=` | T | FR-014 | fragment : 10 utilisateurs actifs max par nom ou e-mail (≥ 2 caractères) |
| GET | `/directory/search/?target=cc&cc_q=` | T | FR-014h | fragment : suggestions pour la copie d'une réponse (utilisateurs actifs avec e-mail, plus l'adresse tapée si elle est hors annuaire) |
| GET | `/tickets/<number>/` | T | US1 | fiche : en-tête, qualification, fil chronologique (notes, e-mails, événements), temps, équipements liés, suggestions de résolution (FR-042) ; marque la réponse et les mentions de l'utilisateur comme lues |
| POST | `/tickets/<number>/qualify/` | T | FR-015 à FR-019 | met à jour type, catégorie, outil, priorité, filiale ; recalcul de l'échéance ; affectation auto |
| POST | `/tickets/<number>/status/` | T | FR-030, FR-032, FR-032a | corps : `status`, et pour `resolu` : `resolution` (texte) et `resolution_html` (éditeur enrichi, images `data:` converties en pièces jointes) ; transition refusée → fragment d'erreur `422`, saisie réaffichée |
| POST | `/tickets/<number>/take/` | T | FR-023 | l'utilisateur courant devient assigné ; passe en `pris_en_compte` si `cree` |
| POST | `/tickets/<number>/supprimer/` | T | FR-014e | suppression définitive et sans trace ; redirige vers la liste |
| POST | `/editeur/image-distante/` | T | FR-014c | `url` d'une image collée → `{"data_url"}` ou 422 `{"error"}` ; garde-fous SSRF |
| POST | `/tickets/<number>/assign/` | T | FR-024 | corps : `assignee` et/ou `group` ; `assignment_mode = manuel` |
| POST | `/tickets/bulk-assign/` | T | cas limite | réaffectation en masse des tickets d'un technicien vers un autre/groupe |
| POST | `/tickets/<number>/echeance/` | T | FR-037a | corps : `ack_due_at` (`AAAA-MM-JJTHH:MM`, heure de Paris) ; ticket ouvert seulement (sinon `422`) ; dépassement recalculé, événement `echeance` |
| POST | `/tickets/<number>/demandeur/` | T | FR-014i | corps : `requester`, `acknowledge` ; change le demandeur (entité et site suivent), accusé de réception optionnel |
| POST | `/tickets/<number>/notes/` | T | FR-031, FR-014d, FR-014h | corps : `visibility`, `body`, `cc` (copie, réponse seulement), pièces jointes ; note externe → e-mail au demandeur et aux personnes en copie ; note interne → mentions « @ » enregistrées et e-mail à chaque technicien cité |
| GET | `/mentions/` | T | FR-014d | « Mes mentions » : non lues d'abord, 100 dernières, lien vers la note (`#note-<id>`) |
| POST | `/mentions/` | T | FR-014d | marque toutes les mentions de l'utilisateur comme lues → redirige vers `/mentions/` |
| POST | `/tickets/<number>/time/` | T | FR-035 | corps : `date`, `minutes`, `comment` |
| POST | `/time-entries/<id>/` · `/time-entries/<id>/delete/` | T (auteur) | FR-035a | correction ou suppression d'une saisie ; 403 pour un autre technicien |
| POST | `/tickets/<number>/equipment/` | T | FR-017 | lier / délier un équipement |
| POST | `/quick-create/<category|tool>/` | T | FR-019a | corps : `new_category_name`, `new_category_parent` ou `new_tool_name`, `new_tool_group` ; renvoie la liste à jour avec l'élément créé sélectionné (422 + erreurs sinon) ; audit `category.create` / `tool.create` |
| POST | `/tickets/<number>/remote/` | T | FR-050 | corps : `equipment`, `started_at`, `ended_at`, `comment` ; déclare une intervention TeamViewer réalisée, événement + audit (aucun lancement de TeamViewer) |
| GET | `/attachments/<id>/` | T | | téléchargement via URL signée courte durée du stockage |

## Suivi des délais et du temps (US3)

| Méthode | Route | Rôle | Comportement |
|---|---|---|---|
| GET | `/tracking/?jours=7\|30\|90\|365` | T | statistiques de la période (FR-037b) : vue d'ensemble, activité, par technicien (dont temps saisi), répartition, demandeurs les plus actifs ; taux de respect par priorité (SC-003) |

## Base de résolution (US6)

| Méthode | Route | Rôle | Comportement |
|---|---|---|---|
| GET | `/knowledge/?q=&category=&tool=&subsidiary=&from=&to=` | T | recherche plein texte dans les tickets fermés et leurs résolutions, classée par pertinence (FR-041) |

## Parc

| Méthode | Route | Rôle | Exigences | Comportement |
|---|---|---|---|---|
| GET | `/inventory/` | T | FR-065 | liste filtrable : type, site, statut, filiale, utilisateur, source, « retiré d'Intune » ; `tri` = `nom`, `type`, `statut`, `entite`, `affecte`, `serie`, `source` (préfixe `-` : descendant, FR-085) |
| GET | `/inventory/renouvellement/` | T | FR-066c | « Suivi des utilisateurs », premier onglet du parc (lien « Parc » de la navigation) : une ligne par personne suivie : profil, PC et téléphone retenus, priorités ; filtres `q`, `country`, `subsidiary`, `site`, `profile`, `priority`, `pc_priority` (`1` à `4` ou `aucun`) ; `tri` = `personne`, `entite`, `profil`, `pc`, `prio_pc`, `telephone`, `prio_tel`, `priorite` (défaut : priorité globale) |
| GET | `/inventory/renouvellement/export.csv` | T | FR-066c | export CSV de la page Renouvellement (mêmes filtres et tri) |
| GET | `/inventory/renouvellement/synthese/` | T | FR-066c | compteurs et budget par priorité, plan par année, budget PC par profil, par pays et par entité |
| GET, POST | `/inventory/renouvellement/import/` | A | FR-066d | import du fichier Excel de suivi du parc : `fichier` + `action=analyser` (aperçu, rien d'écrit), `action=importer` (enregistre l'aperçu gardé en session), `action=annuler` |
| GET | `/inventory/renouvellement/non-rattaches/` | T | FR-066c | PC et téléphones société sans personne suivie : stock, compte désactivé, compte hors parc |
| POST | `/inventory/<pk>/a-vendre/` | T | FR-066e | `for_sale` = 1 ou 0 : met ou retire « À vendre » (PC non rattaché seulement) ; retour à la liste des non rattachés |
| POST | `/inventory/personnes/<entra_id>/equipement-prevu/` | T | FR-066 | `pc_profile`, `phone_need`, `phone_type`, `notes`, `excluded` ; retour à la fiche personne |
| GET | `/inventory/export.csv` | T | principe V | export CSV |
| GET/POST | `/inventory/new/` | T | FR-060, FR-061, FR-003 | création manuelle (type, référence X3, site, statut obligatoires) ; numéro de série déjà dans le parc refusé |
| GET | `/inventory/<id>/` | T | US4-2 | fiche ; champs Intune affichés en lecture seule ; historique ; tickets liés ; identifiant TeamViewer avec bouton de copie |
| POST | `/inventory/<id>/` | T | FR-062 | modification des seuls champs ITSM ; champs Intune ignorés côté serveur |
| POST | `/inventory/<id>/assign/` | T | US4-4 | affectation / désaffectation à un utilisateur |
| POST | `/inventory/<id>/supprimer/` | T | FR-061 | supprime l'équipement et son historique (audit `equipment.delete`) ; refusé s'il a servi à une prise en main à distance |
| GET | `/licences/` · `/licences/<id>/` | T | FR-064, FR-064b | liste avec badges d'expiration et de dépassement ; fiche avec consommateurs et postes par entité (`?entite=<id>` ou `invites`, `?q=` ; HTMX : fragment de la section) |
| POST | `/licences/<id>/personnes/` · `/licences/new/personnes/` | T | FR-064c | `action=add` ou `remove`, `person=<id>` ; fiche : enregistré et historisé ; création : renvoie la liste (champs cachés `assigned_users`) ; HTMX : section + compteur et historique hors bande |
| GET | `/licences/personnes/recherche/?q=&licence=` | T | FR-064c | 10 personnes actives au plus, absentes de la licence (ou de `assigned_users`) |
| GET/POST | `/licences/new/` | T | FR-064 | création |
| GET | `/people/<entra_id>/` | T | FR-065 | fiche utilisateur : équipements, licences, tickets |

## Arrivées et départs (US8)

| Méthode | Route | Rôle | Exigences | Comportement |
|---|---|---|---|---|
| GET | `/arrivees-departs/` | RH, T | FR-097 | liste : onglets `?onglet=en_cours\|termines\|annules`, filtre `?type=arrivee\|depart`, avancement de la checklist |
| GET/POST | `/arrivees-departs/arrivee/` | RH, T | FR-091 | formulaire d'arrivée ; POST valide → dossier et checklist, redirection vers la fiche ; `422` si un champ obligatoire manque |
| GET/POST | `/arrivees-departs/depart/` | RH, T | FR-092 | formulaire de départ ; `422` si un départ est déjà en cours pour l'employé |
| GET | `/arrivees-departs/<id>/` | RH, T | FR-093 à FR-095 | fiche : informations, checklist (lecture seule pour les RH), suivi ; ajoute les étapes nouvelles du modèle ou du parc |
| GET/POST | `/arrivees-departs/<id>/modifier/` | RH, T | FR-093 | modification d'un dossier en cours ; la checklist suit |
| POST | `/arrivees-departs/<id>/annuler/` | RH, T | FR-094 | annule un dossier en cours |
| POST | `/arrivees-departs/<id>/affecter/` | T | FR-094 | `technicien` = `moi`, identifiant d'un technicien ou vide |
| POST | `/arrivees-departs/<id>/etapes/` | T | FR-093 | ajoute une étape ponctuelle (`label`) ; HTMX : fragment de la checklist, `422` si vide |
| POST | `/arrivees-departs/<id>/etapes/<step>/` | T | FR-094, FR-095 | `fait=1\|0` ; `422` avant la fin du contrat d'un départ |
| POST | `/arrivees-departs/<id>/etapes/<step>/supprimer/` | T | FR-093 | retire une étape ajoutée à la main |

Les routes `/notifications/` et `/notifications/lues/` (FR-084a) incluent les dossiers :
`dossiers_jusqu_a` marque comme lus les dossiers affichés.

## Administration (admin Django thémée Armosa)

| Route | Rôle | Contenu |
|---|---|---|
| `/admin/` | A | catégories (3 niveaux), outils, compétences, groupes, types d'équipement, filiales, sites et correspondances Entra, paramètres, jours de fermeture, exécutions de synchronisation (FR-005), journal d'audit (lecture seule) |
| `/admin/gdpr/<entra_id>/export/` | A | export JSON de toutes les données d'une personne (audité) |
| `/admin/gdpr/<entra_id>/anonymize/` | A | anonymisation anticipée, confirmation obligatoire (auditée) |
| `/admin/sync/<kind>/run/` | A | déclenchement manuel d'une synchronisation |
| `/admin/onboarding/steptemplate/` | A | modèle des checklists d'arrivée et de départ (FR-093) |

Toute modification de compétences, de groupes, de paramètres et toute suppression via l'admin
crée une entrée d'audit (FR-071).

## Règles transverses

- Codes de réponse : `200` page ou fragment ; `302` après POST classique ; `403` rôle
  insuffisant ; `404` objet inconnu ; `422` validation métier refusée (fragment d'erreur
  lisible en français).
- Identité visuelle : toutes les pages utilisent la feuille de tokens Armosa ; un seul bouton
  principal (`action`) par écran ; aucune ombre hors menus flottants ; textes ≥ 14 px.
- Accessibilité : navigation clavier complète, anneau de focus `focus`, libellés de formulaire
  explicites, statut et priorité jamais portés par la seule couleur.
