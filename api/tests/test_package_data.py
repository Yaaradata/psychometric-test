"""The image runs the pip-installed copy of `app`, not the source folder: every data file the code
reads must be declared as package data, or the first request that needs it fails (YAA-192)."""

from __future__ import annotations

import tomllib
from fnmatch import fnmatch
from pathlib import Path

API = Path(__file__).resolve().parents[1]
APP = API / "app"
CODE_OR_DOCS = {".py", ".pyc", ".md"}


def test_every_data_file_in_app_is_package_data() -> None:
    declared = tomllib.loads((API / "pyproject.toml").read_text(encoding="utf-8"))["tool"][
        "setuptools"
    ]["package-data"]
    missing = []
    for f in APP.rglob("*"):
        if not f.is_file() or f.suffix in CODE_OR_DOCS or "__pycache__" in f.parts:
            continue
        rel = f.relative_to(APP)
        pkg = ".".join(("app", *rel.parts[:-1]))
        # a pattern is relative to the package that declares it, so try each parent package
        ok = any(
            fnmatch(str(rel.relative_to(*rel.parts[: len(owner.split(".")) - 1])), pat)
            for owner, pats in declared.items()
            if pkg == owner or pkg.startswith(owner + ".")
            for pat in pats
        )
        if not ok:
            missing.append(str(rel))
    assert not missing, f"not declared in [tool.setuptools.package-data]: {missing}"
