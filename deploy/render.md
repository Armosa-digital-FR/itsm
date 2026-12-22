# Déployer la recette sur Render (Francfort)

Environnement de **recette** décrit par [`render.yaml`](../render.yaml) : un service web
(gunicorn), un worker (Procrastinate : relève mail, synchros, rappels, délais, RGPD) et
PostgreSQL 16, tous dans la région `frankfurt` (UE, constitution III). La production reste
prévue sur Azure ([README.md](./README.md)).

Différences avec Azure :

- pas d'identité managée : Microsoft Graph utilise le **certificat** d'une inscription
  d'application Entra, fourni à Render comme fichier secret ;
- pas de stockage objet : les pièces jointes sont stockées **dans PostgreSQL**
  (`ITSM_ATTACHMENT_STORAGE=database`, `core.storage.DatabaseStorage`), seul espace partagé
  par le web et le worker. Elles sont incluses dans les sauvegardes de la base ; surveiller
  l'espace disque de la base.

## 1. Côté Entra

Pour la recette, **une seule** inscription d'application sert à la connexion des techniciens
(secret client) et à Graph (certificat) : `AZURE_CLIENT_ID` = `OIDC_RP_CLIENT_ID`.

1. Inscription « ITSM (recette) » selon
   [`docs/configuration-entra.md`](../docs/configuration-entra.md) : secret client, rôles
   `ITSM.Technicien` / `ITSM.Administrateur` / `ITSM.RH`, affectation requise. L'URI de redirection
   `https://<service>.onrender.com/oidc/callback/` s'ajoute **après** le premier déploiement,
   une fois l'adresse Render connue.
2. Certificat (clé privée + certificat dans un seul fichier PEM, hors du dépôt) :
   `openssl req -x509 -newkey rsa:2048 -nodes -keyout itsm-graph.key -out itsm-graph.crt -days 730 -subj "/CN=ITSM recette Graph"`
   puis `cat itsm-graph.key itsm-graph.crt > itsm-graph.pem`. Charger `itsm-graph.crt` dans
   **Certificats & secrets › Certificats**.
3. **Autorisations d'API** (type *Application*) : `User.Read.All`,
   `DeviceManagementManagedDevices.Read.All`, `Organization.Read.All` (licences Microsoft 365),
   puis consentement administrateur. Pas de
   `Mail.*` ici : la messagerie est accordée par le RBAC Exchange, limité aux boîtes support
   ([README.md §5](./README.md#5-limiter-la-messagerie-aux-seules-boîtes-support-rbac-exchange),
   avec l'ID d'application et l'ID d'objet de l'application d'entreprise).

## 2. Côté Render

1. **New › Blueprint**, choisir le dépôt et la branche ; Render lit `render.yaml`.
2. Render ne demande pas les variables `sync: false` d'un groupe d'environnement : les
   ajouter à la main dans **Environment Groups › itsm-config** : `ITSM_BASE_URL`,
   `AZURE_TENANT_ID`, `OIDC_RP_CLIENT_ID`, `OIDC_RP_CLIENT_SECRET`, `AZURE_CLIENT_ID`.
3. Dans le même groupe, ajouter le **fichier secret** `itsm-graph.pem` : il est monté dans
   `/etc/secrets/itsm-graph.pem` pour le web et le worker.
4. Le premier déploiement échoue tant que ces valeurs manquent ; relancer ensuite
   **Manual Deploy** sur le web et le worker. Les migrations s'exécutent avant chaque
   déploiement (`preDeployCommand`).

`ALLOWED_HOSTS` et `CSRF_TRUSTED_ORIGINS` reçoivent automatiquement le nom d'hôte Render
(`RENDER_EXTERNAL_HOSTNAME`). Pour un domaine personnalisé, les compléter dans `itsm-config`.

Aucune vérification de santé HTTP n'est configurée : `/healthz` répond 503 tant que la relève
mail n'a pas réussi depuis 5 minutes, ce qui bloquerait le premier déploiement.

## 3. Après le premier déploiement

1. Ajouter l'URI de redirection dans Entra et corriger `ITSM_BASE_URL` si l'adresse diffère.
2. Se connecter avec un compte Administrateur, lancer les synchros Entra et Intune depuis
   l'admin, puis dérouler la recette T103
   ([recette.md](../specs/001-ticketing-gestion-parc/recette.md)).

## 4. Repartir d'une base sans ticket (fin de la période de test)

Les tickets de test se suppriment en une fois, sans envoyer d'e-mail (FR-014f). Dans Render,
service **itsm-web** › **Shell** :

```sh
python manage.py purge_tickets            # aperçu : ce qui serait supprimé, rien ne bouge
python manage.py purge_tickets --confirm  # suppression définitive
```

- Supprimés : tickets, notes, pièces jointes (fichiers compris), temps, historique, sessions
  TeamViewer, mentions et journal des e-mails (reçus, ignorés, envoyés).
- Conservés : annuaire, parc, licences, catalogue (catégories, outils, groupes), réglages,
  boîtes support et journal d'audit (une entrée « tickets.purge » résume la purge).
- Aucun e-mail ne part ; une réponse encore en file d'envoi est abandonnée. Inutile d'arrêter
  le worker.
- Les e-mails déjà traités ont quitté la boîte de réception : la relève ne les réimporte pas.
  En revanche, un demandeur qui répond plus tard à un ancien ticket crée un nouveau ticket (et
  reçoit l'accusé de réception habituel).
- La numérotation continue (le prochain ticket n'est pas T-00001) : une ancienne référence
  citée en réponse ne peut pas tomber sur un nouveau ticket.
- Faire une sauvegarde avant si besoin : onglet Recovery de itsm-db si le plan le propose, ou
  `pg_dump`.

## 5. Agent Copilot Studio : canal « Agent »

Les tickets envoyés par l'agent sont classés dans le canal « Agent » (statistiques du Suivi,
fiche du ticket) s'ils portent sa marque (FR-014g) :

- **Signature (recommandé)** : dans le flux qui envoie l'e-mail (action « Envoyer un e-mail
  (V2) »), terminer le corps par la ligne « Demande rédigée avec l'assistant IT Armosa ». Le
  texte est réglable dans Administration › Paramètres › Messagerie ; il doit être identique des
  deux côtés (majuscules, espaces et apostrophe typographique indifférents).
- **En-tête (facultatif)** : si l'envoi passe par l'API Graph (action « Envoyer une requête HTTP »
  vers `/me/sendMail`), ajouter `"internetMessageHeaders": [{"name": "X-ITSM-Canal", "value":
  "agent"}]` au message.

## 6. Reprendre le fichier Excel de suivi du parc (une fois)

Après le déploiement du renouvellement du parc (FR-066) :

1. Attendre une synchronisation Intune (toutes les heures, ou « Lancer » dans l'administration,
   Exécutions de synchronisation) : les PC et téléphones sont alors en base avec leur numéro de
   série, leur IMEI et leur propriété (société ou personnel).
2. Vérifier les prix de référence et les cycles de renouvellement (3 ans par défaut) :
   Administration › Profils PC et Types de téléphone.
3. Dans l'ITSM, avec un compte administrateur : Parc › Suivi des utilisateurs › « Importer le fichier
   Excel ». Choisir le classeur (onglet « Parc par utilisateur », avec une colonne « E-mail »),
   puis « Analyser ».
4. Lire l'aperçu (rien n'est encore enregistré) : personnes introuvables, rapprochées par le
   nom, appareils introuvables dans l'ITSM, valeurs non reconnues, entités inconnues.
5. « Importer ». L'opération est journalisée (`parc.import`). Elle peut être relancée après
   correction du fichier : les mêmes personnes sont mises à jour, sans doublon.

Le fichier n'est pas conservé sur le serveur. Ensuite, l'ITSM est la référence : le fichier
Excel n'est plus tenu à jour.
