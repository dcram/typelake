"""The only link between typelake and an environment: a Trino URL."""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any
from urllib.parse import unquote, urlsplit

import requests
import trino
from trino.auth import BasicAuthentication

from typelake.errors import ClusterError
from typelake.model import Table, quote
from typelake.sql import literal

DEFAULT_URL = "http://localhost:8080"


class Unreachable(ClusterError):
    """Trino does not answer: no point in trying the next table."""


class Client:
    def __init__(self, url: str | None = None, user: str | None = None) -> None:
        self.url = url or os.environ.get("TYPELAKE_TRINO_URL", DEFAULT_URL)
        parts = urlsplit(self.url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ClusterError("TYPELAKE_TRINO_URL must look like http://host:8080")
        secure = parts.scheme == "https"
        name = user or unquote(parts.username or "") or os.environ.get("TYPELAKE_TRINO_USER")
        name = name or "typelake"
        if parts.password and not secure:
            raise ClusterError("A Trino password needs an https URL")
        port = parts.port or (443 if secure else 8080)
        self.address = f"{parts.scheme}://{parts.hostname}:{port}"
        self._connection = trino.dbapi.connect(  # type: ignore[no-untyped-call]
            host=parts.hostname,
            port=port,
            user=name,
            http_scheme=parts.scheme,
            auth=BasicAuthentication(name, unquote(parts.password)) if parts.password else None,
            source="typelake",
        )

    def execute(self, sql: str) -> list[list[Any]]:
        return self.query(sql)[1]

    def query(self, sql: str) -> tuple[list[str], list[list[Any]]]:
        """Returns the column names and the rows."""

        def run(cursor: Any) -> tuple[list[str], list[list[Any]]]:
            rows = cursor.execute(sql).fetchall()
            # Statements such as CREATE SCHEMA return no columns at all.
            return [d[0] for d in cursor.description or ()], rows

        return self._call(run)

    def output_columns(self, sql: str) -> list[str]:
        """Column names of a query, without running it."""
        return self._call(lambda cursor: [c.name for c in cursor.describe(sql)])

    def existing_columns(self, table: type[Table]) -> dict[str, str] | None:
        """`{column: type}` of the real table, or None if it does not exist."""
        rows = self.execute(
            "SELECT column_name, data_type "
            f"FROM {quote(table.table_catalog)}.information_schema.columns "
            f"WHERE table_schema = {literal(table.table_schema)} "
            f"AND table_name = {literal(table.table_name)} ORDER BY ordinal_position"
        )
        return {name: kind for name, kind in rows} or None

    def worker_count(self) -> int:
        rows = self.execute(
            "SELECT count(*) FROM system.runtime.nodes WHERE NOT coordinator AND state = 'active'"
        )
        return int(rows[0][0])

    def _call[T](self, action: Callable[[Any], T]) -> T:
        try:
            return action(self._connection.cursor())
        except trino.exceptions.TrinoQueryError as error:
            if error.error_name in ("SERVER_STARTING_UP", "NO_NODES_AVAILABLE"):
                raise Unreachable(f"Trino at {self.address} is still starting") from None
            raise ClusterError(error.message) from None
        except trino.exceptions.Error, requests.RequestException:
            raise Unreachable(
                f"Trino does not answer at {self.address}. Start the local cluster with: "
                "typelake up"
            ) from None
