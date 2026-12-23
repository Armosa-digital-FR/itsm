# Contrat — Messagerie entrante et sortante

L'ITSM échange avec les demandeurs uniquement par e-mail (FR-014b), via une ou plusieurs
boîtes support Exchange Online (paramètre `support_mailboxes`).

## Référence de ticket

- Format : `T-` + numéro sur 5 chiffres minimum (`T-00042`, `T-123456`).
- Tout e-mail sortant lié à un ticket a un objet de la forme `[T-00042] <titre du ticket>`.
- Reconnaissance en entrée : expression `\[T-(\d{5,})\]` n'importe où dans l'objet.

## Entrant — règles de traitement (ordre d'évaluation)

| # | Condition | Résultat (`processing`) | Effets |
|---|---|---|---|
| 1 | `internet_message_id` déjà connu | — | ignoré silencieusement (idempotence) |
| 2 | expéditeur = une boîte support | `ignore_boucle` | déplacé dans « ITSM/Ignorés » |
| 3 | e-mail automatique : `Auto-Submitted` ≠ `no`, `X-Auto-Response-Suppress` présent, `Precedence` ∈ {bulk, junk, list}, `List-Id` présent, expéditeur `noreply`/`no-reply`/`mailer-daemon`/`postmaster` | `ignore_automatique` | déplacé dans « ITSM/Ignorés » ; aucun accusé |
| 4 | plus de 20 messages de cet expéditeur dans l'heure | `ignore_limite` | déplacé dans « ITSM/Ignorés » ; alerte administrateurs (une par heure) |
| 5 | référence `[T-n]` d'un ticket existant non fermé, ou `In-Reply-To`/`References` d'un message sortant connu, ou `conversation_id` connu | `note_ajoutee` | note externe entrante ; effets de statut selon la machine à états ([data-model.md](../data-model.md)) |
| 6 | comme 5 mais ticket `ferme` | `ticket_cree` | nouveau ticket, `related_ticket` = ancien ; accusé de réception |
| 7 | sinon | `ticket_cree` | nouveau ticket `channel = email`, ou `agent` si l'e-mail vient de l'agent Copilot Studio (voir ci-dessous) ; accusé de réception (voir ci-dessous) |

Pour un nouveau ticket : titre = objet (sans préfixes `RE:`, `TR:`, `FW:`), description = corps
texte, `description_html` = corps HTML assaini, pièces jointes conservées (≤ 25 Mo chacune ; au-
delà, la pièce est remplacée par une mention dans la description), demandeur = utilisateur
d'annuaire dont l'e-mail correspond (insensible à la casse), filiale = filiale du demandeur.

**E-mail transféré** (FR-014j, règle 7, canal `email`) : si l'objet commence par `TR:`, `Fwd:`,
`FW:` ou `WG:` (éventuellement après des `RE:`), le demandeur est l'auteur du premier e-mail
de la conversation : on parcourt les en-têtes « De : » / « From: » cités du dernier au premier
et on retient la première personne active de l'annuaire (par adresse, sinon par nom unique).
`requester_email`, filiale, site et accusé de réception suivent ce demandeur ; un événement
`demandeur` (ancien = expéditeur, `data.forwarded_by` = adresse de l'expéditeur) est tracé.

**Expéditeur inconnu** : ticket créé, `requester` vide, `requester_email` conservé, signalé
« non identifié » dans la liste. Accusé envoyé seulement si le domaine de l'expéditeur figure
dans `internal_domains`.

**Destinataires en copie** : ignorés à la création (le demandeur est l'expéditeur, ou l'auteur
d'origine d'un e-mail transféré). Une personne
mise en copie d'une réponse (FR-014h) qui répond à son tour est traitée par la règle 5 : sa
réponse devient une note entrante du ticket, à son nom.

**Canal « Agent »** (FR-014g) : l'agent Copilot Studio envoie la demande depuis la boîte de
l'utilisateur. Le ticket créé par la règle 7 prend `channel = agent` si l'e-mail porte l'en-tête
`X-ITSM-Canal: agent` ou si son corps contient la signature `Settings.agent_signature`
(« Demande rédigée avec l'assistant IT Armosa » par défaut ; comparaison insensible à la casse,
aux espaces et aux apostrophes typographiques ; signature vide = désactivé). Les règles 5 et 6
(réponses) ne changent jamais le canal.

## Sortant — liste fermée des e-mails au demandeur (FR-038)

| `kind` | Déclencheur | Destinataire | Contenu minimal |
|---|---|---|---|
| `accuse_reception` | création d'un ticket (e-mail ou application) ; changement de demandeur si le technicien le demande (FR-014i) | demandeur | numéro, titre, rappel « répondez à cet e-mail pour compléter votre demande » |
| `note_externe` | note externe d'un technicien | demandeur, + copie choisie par le technicien (FR-014h, `cc_addresses`, ≤ 10, sans le demandeur ni les boîtes support) | texte de la note, prénom du technicien, pièces jointes de la note ; bouton « Ma demande est résolue » si le ticket est ouvert (FR-033a) |
| `rappel` | tâche de rappel (FR-034) | demandeur | rang du rappel (1/3…), dernière note externe, date de résolution automatique prévue ; bouton « Ma demande est résolue » (FR-033a) |
| `resolution` | passage à `resolu` (technicien ou automatique) | demandeur | résolution ; « répondez sous 5 jours ouvrés si le problème persiste » |

Aucun autre événement (prise en compte, en attente, fermeture, réaffectation, changement de
priorité) n'envoie d'e-mail au demandeur. Un test automatisé vérifie que l'ensemble des
`kind` émis vers un demandeur est exactement celui-ci.

## Sortant — alertes aux techniciens

| `kind` | Déclencheur | Destinataire |
|---|---|---|
| `alerte_technicien` | dépassement d'échéance de prise en compte (une fois par ticket) | assigné, sinon `email` du groupe, sinon membres du groupe, sinon administrateurs |
| `alerte_technicien` | ticket affecté à un technicien par quelqu'un d'autre ou par la règle automatique (FR-024a) ; réaffectation en masse = un récapitulatif | technicien affecté |
| `alerte_technicien` | demandeur qui clôture sa demande depuis le bouton des e-mails (FR-033a) | technicien affecté (rien si aucun) |
| `alerte_technicien` | arrivée ou départ déclaré (FR-098) : résumé et lien vers le dossier | tous les techniciens actifs, sauf le déclarant |
| `alerte_technicien` | jour de la fin du contrat d'un départ ; rappel N jours ouvrés avant une arrivée non terminée ; jour où une étape différée devient faisable (FR-098) | technicien du dossier, sinon tous les techniciens |
| `alerte_technicien` | utilisateur désactivé ayant encore des équipements ou tickets ouverts | administrateurs |
| `alerte_technicien` | 3 échecs consécutifs d'une synchronisation ou relève | administrateurs |
| `alerte_technicien` | licences expirant sous 30 jours ou en dépassement (récapitulatif hebdomadaire) | administrateurs |

## Format des e-mails sortants

- Expéditeur : la boîte support qui a reçu le ticket (sinon la première boîte paramétrée).
- HTML aux styles en ligne conforme au design system Armosa (fond `canvas`, texte `ink`,
  titres EB Garamond avec repli Georgia, aucun bouton coloré `brand`) + partie texte.
- Logo : `src/core/static/img/logo.png` (824×113) en pièce jointe inline `cid:logo`, affiché à
  200 px de large, texte alternatif « Armosa Digital ».
- Les notes internes, le nom des groupes et les informations d'autres demandeurs ne figurent
  jamais dans un e-mail au demandeur.
- Langue : français.
