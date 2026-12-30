# typelake : infra locale et lib Python (étape 1)

Statut : **validé le 2026-12-30**
Versions vérifiées le 2026-12-30.

## Intention

Étudier, en le construisant, un équivalent portable de S3 + Glue + Athena, et
pouvoir écrire de l'ETL en Python sans dépendre d'un hébergeur. Le projet doit
aussi montrer ce qu'il faut scaler pour de très grosses requêtes.

## Étapes

1. **Local + lib Python** (ce document)
2. AWS : bucket et catalogue permanents, cluster Trino jetable sur VM
3. Scaleway : même chose, avec les mêmes réglages

4. Exports depuis le lac : PostgreSQL, puis OpenSearch / Elasticsearch

Chaque étape suivante aura son propre design.

### Ce que l'étape 1 prépare pour les exports

Le modèle Pydantic reste la seule définition du schéma ; le SQL Trino en est
une traduction parmi d'autres. Le code qui lit le modèle est donc séparé de
celui qui produit les types Trino. Rien d'autre n'est construit d'avance.

- PostgreSQL : Trino sait y écrire avec son connecteur.
- OpenSearch / Elasticsearch : les connecteurs Trino sont en lecture seule. Il
  faudra écrire depuis Python (API bulk), avec une clé pour éviter les doublons.
- Certaines informations sont propres à la cible (`text` ou `keyword`, index
  PostgreSQL) : elles seront des annotations facultatives sur les champs.

## Objectifs

- `docker compose up` démarre 1 coordinator + 2 workers (nombre réglable).
- Une table est une classe Pydantic ; son alimentation est une requête SQL sur
  d'autres tables.
- La lib ne connaît qu'une adresse Trino : aucun code propre à un hébergeur.
- Chaque concept rencontré est expliqué dans `docs/concepts/`.
- Requêtes composables en Python et variables typées.
- Un Getting Started de quelques minutes qui montre à lui seul l'intérêt du projet.
- Dépôt GitHub open source.

## Hors périmètre de l'étape 1

Cloud, authentification, orchestrateur (Airflow, Dagster), ingestion de
fichiers externes, environnements dev/prod, autoscaling.

## Ce qui serait un échec

- Une lib qui cache le SQL : on doit toujours pouvoir afficher ce qui est exécuté.
- Relancer un traitement et obtenir des doublons.
- Une suppression de colonne ou de données déclenchée sans demande explicite.

## Approches envisagées

**Lib** : (a) petite lib maison, **choisie par l'utilisateur** : API exacte et
mécanismes visibles, mais à maintenir ; (b) couche sur SQLMesh : plus de
fonctions fournies, plus de concepts imposés.

**Cloud (étape 2)** : (a) VM + OpenTofu, **recommandé** ; (b) Kubernetes + Helm ;
(c) VM + Pulumi en Python. À confirmer au design de l'étape 2 ; aucun effet sur
l'étape 1.

## Arborescence

    infra/
      trino/        config partagée par toutes les cibles (coordinator, worker, catalogues)
      local/        compose.yaml, .env.example
      aws/          étape 2
      scaleway/     étape 3
    lib/            package Python `typelake` + tests
    examples/tpch/  tables et transformations de démonstration
    docs/concepts/  explications pédagogiques

La config Trino lit adresses et secrets dans l'environnement (`${ENV:...}`) :
les mêmes fichiers serviront sur les VM.

## Infra locale

| Service | Choix | Raison |
|---|---|---|
| Moteur | Trino 484, 1 coordinator + 2 workers | Le coordinator n'exécute pas de tâches, comme sur un vrai cluster |
| Catalogue | Lakekeeper 0.15 + Postgres | API REST Iceberg, en Rust, donc plus léger que Polaris (JVM) |
| Stockage | SeaweedFS 4 | API S3, Apache-2.0. Le dépôt MinIO est archivé |
| Éditeur SQL | CloudBeaver, profil optionnel `ui` | Économise la RAM quand on ne s'en sert pas |
| Données | Catalogue `tpch` intégré à Trino | Génère des données de quelques Mo à plusieurs To, sans téléchargement |

- Nombre de workers et mémoire JVM réglables dans `.env`. Départ : 1 Go par
  nœud Trino, à ajuster (la machine a environ 4,7 Go disponibles).
- Ports ouverts sur `127.0.0.1` uniquement, car il n'y a pas d'authentification.
- Trino utilise des clés S3 statiques en local. La délégation d'accès par le
  catalogue sera étudiée à l'étape 2.
- Versions d'images figées, données dans des volumes Docker.

## Lib Python

Python >= 3.15, uv, Pydantic 2, client `trino`, `sqlglot`.

    class Orders(Source, catalog="tpch", schema="tiny", name="orders"):
        orderkey: int
        orderdate: date
        totalprice: float

    class DailyRevenue(Table, schema="marts", partitioning=["month(day)"]):
        day: date
        revenue: Annotated[Decimal, Precision(18, 2)]
        orders: int

    @transform(DailyRevenue, strategy=Merge(key=["day"]))
    def daily_revenue(since: date = date(1992, 1, 1)):
        recent = t"SELECT * FROM {Orders} WHERE {Orders.orderdate} >= {since}"
        return t"""
            SELECT orderdate AS day, sum(totalprice) AS revenue, count(*) AS orders
            FROM ({recent})
            GROUP BY orderdate
        """

- **`Source`** : table lue mais jamais créée ni modifiée. **`Table`** : table gérée.
- **t-strings** (Python 3.14+) : `{Orders}` reste un objet, pas du texte. La lib
  en tire le nom complet *et* la dépendance. Une valeur ordinaire devient un
  littéral SQL échappé.
- **Variables** : ce sont les paramètres de la fonction, validés par Pydantic.
  `typelake run --var since=1995-01-01` les remplace. Pas de Jinja : Python sert
  de langage de template.
- **Composition** : une t-string peut en contenir une autre. Conditions et
  boucles Python permettent de construire une requête. `{Orders.orderdate}`
  désigne une colonne ; une faute de frappe échoue en Python, avant Trino.
- **Pas de query builder** (`select().where()`) : il faudrait recouvrir tout le
  SQL de Trino, et il masquerait ce qui est exécuté.
- **Garde-fou** : `sqlglot` relit le SQL ; une table écrite en dur, donc absente
  du graphe, provoque une erreur.
- **Types** : `int`→`bigint`, `str`→`varchar`, `float`→`double`, `bool`, `date`,
  `datetime`→`timestamp(6)`, `Decimal` avec précision obligatoire ;
  `X | None` → colonne nullable. Tout autre type est refusé clairement.

### Stratégies d'écriture

| Stratégie | SQL | Usage |
|---|---|---|
| `Replace` (défaut) | `CREATE OR REPLACE TABLE ... AS SELECT` | Tout recalculer |
| `Merge(key)` | `MERGE INTO` | Mettre à jour ou insérer par clé ; ne supprime pas les lignes disparues |

Pas d'`Append` : le relancer créerait des doublons.

La lib convertit les colonnes vers les types du modèle. `CREATE TABLE AS` ne
conserve pas `NOT NULL`, et `MERGE` insère sans broncher deux lignes de même clé
au premier chargement. La lib insère donc ces contrôles dans la requête
d'écriture (fonction `fail()` de Trino) : en cas d'erreur, rien n'est écrit et
les tables en aval ne sont pas exécutées.

### Commandes

| Commande | Effet |
|---|---|
| `init <dossier>` | Crée un projet d'exemple, compose local compris |
| `up` / `down` | Démarre / arrête le cluster local ; `down` conserve les données |
| `show <table>` | Affiche les premières lignes |
| `plan` | Affiche les différences modèles / catalogue et le SQL, sans rien modifier |
| `apply` | Crée schémas et tables, ajoute les colonnes nullables. Refuse suppressions et changements de type |
| `run [table]` | Exécute dans l'ordre des dépendances ; avec une table, inclut ses parents |
| `graph` | Affiche le graphe |

Un cycle est une erreur. Si une table échoue, celles qui en dépendent sont
sautées, les autres continuent, et le code de sortie est non nul. Avant
l'écriture, les colonnes de la requête sont comparées à celles du modèle.

## Getting Started (contrat du README)

    uvx typelake init demo && cd demo
    uv run typelake up
    uv run typelake run
    uv run typelake show DailyRevenue

Le README montre ensuite le seul fichier utile, `tables.py` (l'exemple
ci-dessus), et invite à changer `since` puis à relancer. Prérequis : Docker et
uv. Avant la publication sur PyPI, il donne la variante depuis un clone Git.
`run` applique d'abord les créations de tables manquantes.

## Vérification

- Les commandes du Getting Started sont exécutées telles quelles en CI.

- Tests unitaires : types, SQL généré, graphe, erreurs. Sans Docker.
- Tests d'intégration sur le vrai cluster : `apply`, puis `run` deux fois avec
  un résultat identique, ajout de colonne, refus d'une suppression.
- Preuve de distribution : une requête TPC-H dont les tâches apparaissent sur
  les deux workers.
- GitHub Actions : lint, typage, tests unitaires, intégration.

## Validé par l'utilisateur

Lib maison, licence Apache-2.0, dépôt public sous le compte `dcram` une fois
l'étape 1 fonctionnelle, commits avec l'adresse `noreply` de GitHub.

## Choix faits par Claude, à corriger si besoin

- Commandes `init`, `up`, `down` et `show`, ajoutées pour le Getting Started.
- Code et README en anglais ; `docs/concepts/` en français.
- Lakekeeper, SeaweedFS et CloudBeaver.
- Python 3.15 minimum, sans compatibilité avec les versions antérieures.

## Laissé au développeur

Organisation interne du package, bibliothèque CLI, format d'affichage de `plan`,
réglages mémoire précis.
