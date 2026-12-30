# Qui fait quoi dans un data lake

Dans une base classique comme PostgreSQL, un seul logiciel stocke les données, sait quelles
tables existent et exécute les requêtes. Un data lake sépare ces trois rôles.

| Rôle | Sur AWS | Ici | Si on l'éteint |
|---|---|---|---|
| **Calcul** : exécute le SQL | Athena | Trino | Rien n'est perdu |
| **Catalogue** : sait quelles tables existent | Glue | Lakekeeper + Postgres | Les tables sont introuvables |
| **Stockage** : garde les fichiers | S3 | SeaweedFS | Les données sont inaccessibles |

C'est ce qui rend le cluster **jetable** : on allume du calcul pour travailler, puis on le
détruit. Seuls le catalogue et le stockage doivent durer.

## Dans Trino : un coordinator, des workers

- Le **coordinator** lit le SQL, prépare un plan et distribue le travail. Il ne traite pas
  de données.
- Les **workers** lisent les fichiers, filtrent, joignent, agrègent, et s'échangent des
  données entre eux.

Un worker ne connaît que l'adresse du coordinator et s'y inscrit au démarrage. Ajouter de la
puissance, c'est démarrer une machine identique de plus. Compare les deux fichiers dans
`infra/trino/` : une seule ligne utile les distingue vraiment, `coordinator`.

## À essayer

Lance `typelake up`, puis ouvre <http://localhost:8080> (n'importe quel nom d'utilisateur).
Lance `typelake run` et clique sur la requête : l'onglet *Stages* montre les étapes et les
workers qui les ont exécutées.

Pour écrire du SQL à la main :

    docker compose -f infra/local/compose.yaml exec coordinator trino

## Parcourir le catalogue et écrire du SQL

`typelake up --ui` ajoute un éditeur SQL sur <http://localhost:8978>. La connexion Trino y est
déjà prête, sans compte à créer. Déplie *Trino* : tu y vois les catalogues (`lake`, `tpch`,
`system`), puis leurs schémas et leurs tables. C'est l'équivalent de la console Athena.
