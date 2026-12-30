"""`typelake init`: a small project with its own copy of the local infrastructure."""

from __future__ import annotations

import json
import re
import shutil
from importlib.metadata import distribution, version
from pathlib import Path

from typelake.errors import ProjectError


def _template() -> dict[str, Path]:
    package = Path(__file__).parent / "_template"
    if package.is_dir():
        return {"infra": package / "infra", "tables.py": package / "tables.py"}
    repository = Path(__file__).parents[2]  # working from a clone
    return {
        "infra": repository / "infra",
        "tables.py": repository / "examples" / "tpch" / "tables.py",
    }


def init(folder: Path) -> None:
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise ProjectError(f"{folder} already exists and is not empty")
    template = _template()
    folder.mkdir(parents=True, exist_ok=True)
    for part in ("local", "trino"):
        shutil.copytree(
            template["infra"] / part,
            folder / "infra" / part,
            ignore=shutil.ignore_patterns(".env"),
        )
    shutil.copy(template["tables.py"], folder / "tables.py")
    (folder / ".gitignore").write_text(".venv/\n__pycache__/\n.env\n")
    (folder / "pyproject.toml").write_text(_pyproject(folder.resolve().name))


def _pyproject(name: str) -> str:
    name = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "demo"
    if name == "typelake":
        name = "typelake-project"  # a project cannot depend on its own name
    source = _source()
    requirement = "typelake" if source else f"typelake>={version('typelake')}"
    text = (
        f'[project]\nname = "{name}"\nversion = "0.1.0"\n'
        f'requires-python = ">=3.15"\ndependencies = ["{requirement}"]\n'
    )
    return text + (f"\n[tool.uv.sources]\ntypelake = {source}\n" if source else "")


def _source() -> str | None:
    """Where typelake was installed from, when that is not PyPI."""
    raw = distribution("typelake").read_text("direct_url.json")
    if raw is None:
        return None
    info = json.loads(raw)
    if "vcs_info" in info:
        return (
            f"{{ git = {json.dumps(info['url'])}, "
            f"rev = {json.dumps(info['vcs_info']['commit_id'])} }}"
        )
    if info["url"].startswith("file://"):
        path = json.dumps(str(Path.from_uri(info["url"])))
        editable = ", editable = true" if info.get("dir_info", {}).get("editable") else ""
        return f"{{ path = {path}{editable} }}"
    return f"{{ url = {json.dumps(info['url'])} }}"
