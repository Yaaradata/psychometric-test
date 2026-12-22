"""Prompts loaded and hashed once at startup; a missing prompt stops startup (ai-call-design §8)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.ai import prompts as p
from app.ai.prompts import PromptLoadError, discover, load_prompts
from app.config import Settings
from app.main import create_app
from tests.conftest import REPO_PROMPTS

SCHEMA = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}


def write(root: Path, job: str = "word", version: str = "1.0", system: str = "Be kind.") -> Path:
    d = root / job / f"v{version}"
    d.mkdir(parents=True)
    (d / "system.md").write_text(system, encoding="utf-8")
    (d / "schema.json").write_text(json.dumps(SCHEMA), encoding="utf-8")
    return d


def test_loads_system_schema_and_sha(tmp_path: Path) -> None:
    write(tmp_path)
    reg = load_prompts(tmp_path, {"word": "1.0"})
    pr = reg["word"]
    assert pr.system == "Be kind." and pr.schema == SCHEMA and pr.schema_name == "word_v1"
    assert len(pr.sha) == 64 and pr.sha == p.prompt_sha("Be kind.", SCHEMA)


def test_sha_is_stable_and_changes_when_the_prompt_changes(tmp_path: Path) -> None:
    d = write(tmp_path)
    a = load_prompts(tmp_path, {"word": "1.0"})["word"].sha
    assert load_prompts(tmp_path, {"word": "1.0"})["word"].sha == a
    (d / "schema.json").write_text(json.dumps(SCHEMA, indent=4), encoding="utf-8")
    assert load_prompts(tmp_path, {"word": "1.0"})["word"].sha == a  # formatting only
    (d / "system.md").write_text("Be very kind.", encoding="utf-8")
    assert load_prompts(tmp_path, {"word": "1.0"})["word"].sha != a


@pytest.mark.parametrize("broken", ["no_folder", "no_system", "no_schema", "bad_json", "empty"])
def test_broken_prompt_raises(tmp_path: Path, broken: str) -> None:
    if broken != "no_folder":
        d = write(tmp_path)
        if broken == "no_system":
            (d / "system.md").unlink()
        elif broken == "no_schema":
            (d / "schema.json").unlink()
        elif broken == "bad_json":
            (d / "schema.json").write_text("{nope", encoding="utf-8")
        else:
            (d / "system.md").write_text("  \n", encoding="utf-8")
    with pytest.raises(PromptLoadError):
        load_prompts(tmp_path, {"word": "1.0"})


def test_missing_prompts_dir_raises(tmp_path: Path) -> None:
    with pytest.raises(PromptLoadError, match="not a folder"):
        load_prompts(tmp_path / "absent", {})


def test_unknown_job_in_registry_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(KeyError, match="PROMPT_JOBS"):
        load_prompts(tmp_path, {})["word"]


def test_app_refuses_to_start_when_a_prompt_is_missing(
    env: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env.setattr(p, "PROMPT_JOBS", {"word": "1.0"})
    env.setenv("PROMPTS_DIR", str(tmp_path))
    with pytest.raises(PromptLoadError):
        create_app(Settings(_env_file=None))
    write(tmp_path)
    app = create_app(Settings(_env_file=None))
    assert app.state.prompts["word"].system == "Be kind."


def test_app_refuses_to_start_when_prompts_dir_is_absent(env: pytest.MonkeyPatch) -> None:
    env.setenv("PROMPTS_DIR", "/definitely/not/here")
    with pytest.raises(PromptLoadError):
        create_app(Settings(_env_file=None))


def test_default_prompts_dir_is_the_image_path() -> None:
    assert Settings.model_fields["prompts_dir"].default == "/srv/prompts"


def test_prompt_jobs_match_the_repo_prompts_folder() -> None:
    """A job PR adds its prompts/<job>/v<x.y>/ folder and its PROMPT_JOBS line together."""
    found = discover(REPO_PROMPTS)
    for job, version in p.PROMPT_JOBS.items():
        assert version in found.get(job, []), f"PROMPT_JOBS has {job}@{version}, prompts/ does not"
    load_prompts(REPO_PROMPTS)  # every listed prompt loads


def test_image_copies_prompts_to_the_prompts_dir() -> None:
    root = REPO_PROMPTS.parent
    dockerfile = (root / "deploy" / "api.Dockerfile").read_text(encoding="utf-8")
    assert "COPY prompts/ /srv/prompts/" in dockerfile
    assert "ENV PROMPTS_DIR=/srv/prompts" in dockerfile
    ignore = (root / "deploy" / "api.Dockerfile.dockerignore").read_text(encoding="utf-8")
    assert "!prompts/**" in ignore
    compose = (root / "docker-compose.yml").read_text(encoding="utf-8")
    assert "build: { context: ., dockerfile: deploy/api.Dockerfile }" in compose


def test_image_ships_prompts_and_the_dockerignore_allows_them() -> None:
    """N1: prompts/ is copied into the API image and is not excluded from the build context."""
    root = Path(__file__).resolve().parents[3] / "deploy"
    assert "COPY prompts/ /srv/prompts/" in (root / "api.Dockerfile").read_text(encoding="utf-8")
    ignore = (root / "api.Dockerfile.dockerignore").read_text(encoding="utf-8").splitlines()
    assert "!prompts/**" in ignore
