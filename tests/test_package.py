"""The package as installed."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

import council_of_the_wise

ROOT = Path(__file__).resolve().parents[1]


def test_version_is_the_declared_one() -> None:
    with (ROOT / "pyproject.toml").open("rb") as file:
        declared = tomllib.load(file)["project"]["version"]
    assert council_of_the_wise.__version__ == declared


def test_the_package_ships_its_types() -> None:
    assert (Path(council_of_the_wise.__file__).parent / "py.typed").exists()


def test_changelog_has_an_unreleased_section() -> None:
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert re.search(r"^## \[Unreleased\]", changelog, flags=re.MULTILINE)


def test_each_model_backend_has_its_extra() -> None:
    import tomllib

    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert "agents-commons[pod]>=0.1,<0.2" in project["dependencies"]
    extra = project["optional-dependencies"]["pydantic-ai"]
    assert extra == ["agents-commons[pydantic-ai]>=0.1,<0.2"]


def test_no_dependency_comes_from_outside_pypi() -> None:
    """Only uv reads its sources: pip would look for the same name on PyPI."""
    import tomllib

    declared = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "sources" not in declared["tool"].get("uv", {})


@pytest.mark.parametrize("moot", sorted((ROOT / "examples").glob("*/moot.yaml")), ids=str)
def test_every_example_runs_with_no_context_pod(moot: Path) -> None:
    """context-pods is private: an example that needs a pod is one a stranger can't run."""
    from agent_commons import read_spec

    from council_of_the_wise import read_moot

    read = read_moot(moot)
    seats = [(seat.agent, seat.tools) for seat in read.participants]
    if read.judge is not None:
        seats.append((read.judge.agent, ()))
    for agent, granted in seats:
        spec = read_spec(agent)
        assert spec.backend in {"scripted", "claude", "human"}, agent
        if folder := spec.options.get("cwd"):
            assert spec.folder is not None
            cwd = (spec.folder / folder).resolve()
            assert cwd.is_dir()
            assert cwd.is_relative_to(ROOT)
        for tool in (*spec.capabilities, *granted):
            assert tool.settings.get("command") == "python3", agent
