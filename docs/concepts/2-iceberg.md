# Iceberg et le catalogue

Avec Glue et des fichiers Parquet « classiques », une table est un **dossier** : tout fichier
posé dedans en fait partie. D'où des soucis connus : lectures pendant une écriture, partitions
à déclarer, `UPDATE` impossible.

Avec **Iceberg**, une table est une **liste de fichiers**, elle-même écrite dans des fichiers :

    catalogue  ->  metadata.json  ->  liste de manifests  ->  manifests  ->  fichiers Parquet
    (pointeur)     (schéma,           (un snapshot)          (fichiers et
                    snapshots)                                statistiques)

Écrire, c'est ajouter des fichiers, puis demander au catalogue de **déplacer un pointeur** en
une seule opération. De là vient tout le reste :

- **Tout ou rien.** Si la requête échoue avant la fin, le pointeur ne bouge pas. typelake
  s'en sert : ses contrôles font échouer la requête, et la table reste intacte.
- **Historique.** Les anciens snapshots restent lisibles.
- **Évolution du schéma.** Ajouter une colonne ne réécrit aucun fichier.
- **Partitions cachées.** `partitioning=["year(day)"]` suffit. Un filtre sur `day` évite les
  fichiers inutiles, sans colonne `year` à gérer.

Le catalogue est donc petit, mais essentiel : le perdre, c'est perdre le pointeur vers l'état
courant de chaque table.

## À essayer

    SELECT * FROM lake.marts."daily_revenue$snapshots";
    SELECT file_path, record_count FROM lake.marts."daily_revenue$files";
    SELECT count(*) FROM lake.marts.daily_revenue FOR VERSION AS OF <snapshot_id>;

Relance `typelake run` : un snapshot de plus apparaît.

## Entretien

Chaque écriture laisse des fichiers. Sur une vraie table, on lance régulièrement :

    ALTER TABLE t EXECUTE optimize;                                     -- regroupe les petits fichiers
    ALTER TABLE t EXECUTE expire_snapshots(retention_threshold => '7d'); -- oublie l'ancien historique
