import tomllib
from pathlib import Path

import pytest
from typelake.cli import main

EXAMPLE = str(Path(__file__).parents[2] / "examples" / "tpch" / "tables.py")


def test_init_creates_a_working_project(tmp_path, capsys):
    folder = tmp_path / "My Demo"
    assert main(["init", str(folder)]) == 0
    assert (folder / "infra/local/compose.yaml").is_file()
    assert (folder / "infra/trino/worker/config.properties").is_file()
    assert tomllib.loads((folder / "pyproject.toml").read_text())["project"]["name"] == "my-demo"
    assert main(["graph", "--file", str(folder / "tables.py")]) == 0
    assert "lake.marts.daily_revenue <- tpch.tiny.orders" in capsys.readouterr().out


def test_init_refuses_a_folder_in_use(tmp_path, capsys):
    (tmp_path / "mine.txt").write_text("keep")
    assert main(["init", str(tmp_path)]) == 1
    assert "not empty" in capsys.readouterr().err
    assert [p.name for p in tmp_path.iterdir()] == ["mine.txt"]


@pytest.mark.parametrize("command", [["run"], ["apply"], ["plan"], ["show", "DailyRevenue"]])
def test_trino_not_started(command, monkeypatch, capsys):
    monkeypatch.setenv("TYPELAKE_TRINO_URL", "http://localhost:1")
    assert main([*command, "--file", EXAMPLE]) == 1
    error = capsys.readouterr().err
    assert "typelake up" in error
    assert error.count("\n") == 1


def test_missing_project_file(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["run"]) == 1
    assert "typelake init" in capsys.readouterr().err


def test_up_outside_a_project(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["up"]) == 1
    assert "typelake init" in capsys.readouterr().err


@pytest.mark.parametrize("url", ["localhost:8080", "ftp://x", "http://u:secret@host"])
def test_bad_url_does_not_leak_the_password(url, monkeypatch, capsys):
    monkeypatch.setenv("TYPELAKE_TRINO_URL", url)
    assert main(["apply", "--file", EXAMPLE]) == 1
    assert "secret" not in capsys.readouterr().err
