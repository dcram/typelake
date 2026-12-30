"""Starts and stops the local cluster with Docker Compose."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

from typelake.client import DEFAULT_URL, Client, Unreachable
from typelake.errors import ClusterError

COMPOSE = Path("infra/local/compose.yaml")


def _compose(*args: str, env: dict[str, str] | None = None, capture: bool = False) -> str:
    if not COMPOSE.is_file():
        raise ClusterError(f"{COMPOSE} not found. Run this from a project made by: typelake init")
    try:
        done = subprocess.run(
            ["docker", "compose", "-f", str(COMPOSE), *args],
            env=os.environ | (env or {}),
            stdout=subprocess.PIPE if capture else None,
            text=True,
        )
    except FileNotFoundError:
        raise ClusterError("Docker is not installed: https://docs.docker.com/get-docker") from None
    if done.returncode:
        raise ClusterError("Docker Compose failed, see the messages above")
    return done.stdout or ""


def up(workers: int | None, ui: bool) -> str:
    """Returns once Trino and all its workers answer."""
    env = {"WORKERS": str(workers)} if workers else {}
    profile = ["--profile", "ui"] if ui else []
    _compose(*profile, "up", "--detach", "--wait", env=env)
    port = _compose("port", "coordinator", "8080", capture=True).strip().rsplit(":", 1)[-1]
    expected = len(_compose("ps", "--quiet", "worker", capture=True).split())
    url = f"http://localhost:{port}"
    client = Client(url)
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            if client.worker_count() >= expected:
                break
        except Unreachable:
            pass
        time.sleep(1)
    else:
        raise ClusterError(f"The {expected} workers did not join Trino within 60 seconds")
    message = f"Trino is ready with {expected} workers: {url}"
    if url != DEFAULT_URL:
        message += f"\nNow run: export TYPELAKE_TRINO_URL={url}"
    if ui:
        ui_port = _compose("--profile", "ui", "port", "ui", "8978", capture=True).strip()
        message += f"\nSQL editor: http://{ui_port}"
    return message


def down() -> None:
    _compose("--profile", "ui", "down")
