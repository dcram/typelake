# Que scaler pour une très grosse requête

Athena choisit les machines à ta place. Avec Trino, c'est à toi de le faire.

| Brique | Comment elle grossit |
|---|---|
| Workers | **On en ajoute** |
| Coordinator | Un seul par cluster : machine plus grosse si beaucoup de requêtes simultanées |
| Stockage objet | Rien à faire chez un hébergeur |
| Catalogue | Presque rien : il ne voit que des métadonnées |

## Trouver ce qui sature

| Requête | Ce qui sature | Remède |
|---|---|---|
| Lire et filtrer beaucoup | CPU et réseau | Plus de workers |
| Agréger avec beaucoup de groupes, joindre deux grosses tables | RAM totale | Plus de workers |
| Une clé porte l'essentiel des lignes | RAM d'**un seul** worker | Des workers plus gros, ou une autre requête |
| Joindre une grosse table à une petite | RAM de chaque worker : la petite y est copiée | Des workers plus gros |

Le premier remède ne coûte rien : **lire moins**. Bon partitionnement, colonnes utiles
seulement, fichiers ni trop petits ni trop gros.

## Doubler les machines ne double pas toujours le prix

Si la requête se parallélise bien, deux fois plus de workers pendant deux fois moins de temps
coûtent à peu près pareil. C'est l'intérêt des machines à la demande. Ce n'est plus vrai quand
une étape ne se répartit pas : tri final, clé déséquilibrée, trop peu de fichiers à lire.

## Quand la RAM ne suffit pas

Par défaut, Trino garde les échanges en mémoire, et la perte d'un worker fait échouer la
requête. Son mode *fault-tolerant* (`retry-policy=TASK`) écrit les échanges sur le stockage
objet : plus lent, mais une tâche perdue est simplement relancée. Il convient aux gros ETL et
aux machines « spot ». Nous l'activerons à l'étape AWS.

## À essayer

    typelake up --workers 3

    SELECT l.returnflag, count(*), sum(o.totalprice)
    FROM tpch.sf1.lineitem l JOIN tpch.sf1.orders o ON l.orderkey = o.orderkey
    GROUP BY l.returnflag;

    SELECT node_id, count(*) AS tasks, sum(split_cpu_time_ms) AS cpu_ms
    FROM system.runtime.tasks WHERE query_id = '<id affiché dans l''interface>'
    GROUP BY node_id;

Le CPU se répartit entre les workers. **La requête ne va pas forcément plus vite** : ils
partagent les cœurs de ta machine. Pour gagner du temps, il faut de vraies machines en plus.

Passe ensuite de `sf1` à `sf10`, puis `sf100` : le schéma `tpch` génère les données à la
volée. À un moment, la requête échoue avec `Query exceeded per-node memory limit`. C'est
exactement la limite que tu devras dimensionner dans le cloud.
