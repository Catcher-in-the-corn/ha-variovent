"""The library is published from pyproject.toml; keep its metadata well-formed."""

from __future__ import annotations

import tomllib
from pathlib import Path

PYPROJECT = Path(__file__).parent.parent / "pyproject.toml"


def test_classifiers_belong_to_the_project_table_not_to_the_extras() -> None:
    project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]
    assert "Topic :: Home Automation" in project["classifiers"]
    assert "classifiers" not in project["optional-dependencies"]


def test_extras_are_requirements() -> None:
    from packaging.requirements import Requirement

    extras = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["optional-dependencies"]
    for requirements in extras.values():
        for req in requirements:
            Requirement(req)  # raises InvalidRequirement for anything else
