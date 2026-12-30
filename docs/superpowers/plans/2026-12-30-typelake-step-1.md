# typelake step 1 Implementation Plan

> **For agentic workers:** execute with superpowers:executing-plans (native execution chosen).

**Goal:** a local Trino/Iceberg cluster plus a Python library that defines tables as Pydantic models and fills them with SQL t-strings.

**Architecture:** the model reader (`schema.py`) knows nothing about Trino; `trino_types.py` and `statements.py` translate it. Templates render to SQL plus dependencies; the runner executes them in graph order. The only link to an environment is a Trino URL.

**Tech Stack:** Python 3.15, uv, Pydantic 2, `trino`, `sqlglot`, pytest, ruff, Docker Compose, Trino 484, Lakekeeper 0.15, Postgres 17, SeaweedFS 4.

**Spec:** `docs/superpowers/specs/2026-12-30-typelake-local-et-lib-design.md`

## Global Constraints

- `requires-python = ">=3.15"`; licence Apache-2.0; image versions pinned.
- Ports bound to `127.0.0.1` only. No provider-specific code in the library.
- Code and README in English, `docs/concepts/` in French.
- No column or data removal without an explicit request. Reruns never duplicate rows.
- Commits use the GitHub noreply address, set for this repository only.

## Review Focus

1. A value interpolated inside quotes (`'{name}'`): clear error, never injection (Task 2).
2. `run` on a `Replace` table whose model lost a column: refused, table untouched (Tasks 4, 5).
3. Duplicate or null merge keys on first load: the run fails, nothing is written (Tasks 4, 5).
4. Trino not started: one-line message pointing to `typelake up`, no traceback (Task 5).
5. A transform reading its own target: allowed, not reported as a cycle (Task 3).

### Task 1: Local cluster

**Files:** `infra/trino/{coordinator,worker}/config.properties`, `infra/trino/catalog/{lake,tpch}.properties`, `infra/local/{compose.yaml,.env.example,warehouse.json}`

**Produces:** Trino on `http://localhost:8080`; catalogs `lake` (Iceberg) and `tpch`; services `coordinator`, `worker`; variables `WORKERS`, `TRINO_MEMORY`; profile `ui`.

- [x] Write the config; the JVM heap follows the container memory limit.
- [x] `docker compose up -d --wait`; `system.runtime.nodes` lists 1 coordinator and 2 workers.
- [x] Create, fill, merge and read an Iceberg table; data survives `down` then `up`.
- [x] A TPC-H join has tasks on both workers (`system.runtime.tasks`). Commit.

### Task 2: Models and SQL templates

**Files:** `lib/typelake/{schema,trino_types,model,sql}.py`; tests `tests/unit/test_{model,sql}.py`

**Produces:** `Precision(precision, scale)`; `Column(name, python_type, nullable, precision)`; `columns_of(model) -> tuple[Column, ...]`; `trino_type(column) -> str`; `Source`, `Table` with `.qualified_name()`; `render(template) -> Rendered(sql, dependencies)`; `literal(value) -> str`.

- [x] Tests: every type in the spec's table; `Decimal` without precision and unknown types refused; default name in snake_case; `Orders.orderdate` renders `"orderdate"`; typo raises `AttributeError`; string quotes escaped; nested templates merge dependencies; interpolation inside quotes or comments refused; hard-coded table refused; CTE names accepted.
- [x] Implement, run, commit.

### Task 3: Transforms and graph

**Files:** `lib/typelake/{transform,project}.py`; test `tests/unit/test_project.py`

**Produces:** `Replace()`, `Merge(key)`, `@transform(target, strategy)`, `Transform.render(variables)`, `Project.load(path)`, `Project.ordered(variables, only=None)`.

- [x] Tests: variables coerced (`"1995-01-01"` to `date`) and invalid ones refused; unknown variable refused; parents first; `only` includes parents; cycle and duplicate target refused; self-read allowed; merge key must exist and be non-nullable.
- [x] Implement, run, commit.

### Task 4: Statements and diff

**Files:** `lib/typelake/statements.py`; test `tests/unit/test_statements.py`

**Produces:** `create_schema`, `create_table`, `add_column`, `write(transform, rendered) -> str`, `diff(table, existing) -> Diff(added, removed, changed)`.

- [x] Tests: exact SQL for each statement; null and duplicate-key guards present; diff for each case.
- [x] Implement, run, commit.

### Task 5: Runner and CLI

**Files:** `lib/typelake/{client,runner,cli}.py`, `examples/tpch/tables.py`; tests `tests/unit/test_cli.py`, `tests/integration/test_cluster.py`

**Produces:** commands `init up down plan apply run show graph`; settings `TYPELAKE_TRINO_URL`, `TYPELAKE_TRINO_USER`.

- [x] Integration tests: `run` twice gives the same rows; nullable column added; removal refused with table untouched; null and duplicate keys write nothing; failed parent skips children while others continue; exit code non-zero.
- [x] Unit tests: `init` refuses a non-empty folder; Trino down gives a one-line error.
- [x] Implement, run, commit.

### Task 6: Getting Started, concepts, CI

**Files:** `README.md`, `docs/concepts/*.md`, `.github/workflows/ci.yml`, `LICENSE`

- [x] Build the wheel, then run the README commands from it in an empty folder.
- [x] CI: lint, unit, integration, Getting Started. Commit.
