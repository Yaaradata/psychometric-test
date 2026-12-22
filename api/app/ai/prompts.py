"""Prompts as files, loaded once at startup (ai-call-design §8).

Layout: `$PROMPTS_DIR/<job>/v<version>/system.md` and `schema.json`. In the image they are copied
to `/srv/prompts` (deploy/api.Dockerfile); locally and in tests `PROMPTS_DIR` points at the repo's
`prompts/` folder.

`load_prompts()` reads every prompt listed in `PROMPT_JOBS` once and computes `prompt_sha`
(sha256 of the system text + the canonical schema JSON). A missing folder, a missing file, an
empty system text or a schema that is not a JSON object stops startup with `PromptLoadError`, so
a broken image fails its health check instead of failing on the first student's call. Jobs take
their system text, schema and sha from the registry (`app.state.prompts`), never from disk.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

PROMPT_JOBS: Final[dict[str, str]] = {
    "word": "1.0",
    "understand": "1.0",
    "report": "1.0",
    # job -> prompt version. A job PR adds its line here together with its prompts/ folder;
    # tests/gateway/test_prompts.py checks that this list and the repo's prompts/ folder match.
}

_VERSION = re.compile(r"^\d+\.\d+$")


class PromptLoadError(RuntimeError):
    """A prompt the app needs is missing or broken. Raised at startup."""


@dataclass(frozen=True, slots=True)
class Prompt:
    job: str
    version: str
    system: str
    schema: Mapping[str, Any]
    sha: str

    @property
    def schema_name(self) -> str:
        """`json_schema.name` in the request (§3), e.g. `word_v1`."""
        return f"{self.job}_v{self.version.split('.')[0]}"


def prompt_sha(system: str, schema: Mapping[str, Any]) -> str:
    canonical = json.dumps(schema, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256((system + "\n" + canonical).encode("utf-8")).hexdigest()


def load_prompt(root: Path, job: str, version: str) -> Prompt:
    if not _VERSION.match(version):
        raise PromptLoadError(f"prompt {job}: version {version!r} is not like 1.0")
    folder = root / job / f"v{version}"
    system_path, schema_path = folder / "system.md", folder / "schema.json"
    for p in (system_path, schema_path):
        if not p.is_file():
            raise PromptLoadError(f"prompt {job}@{version}: missing {p}")
    system = system_path.read_text(encoding="utf-8").strip()
    if not system:
        raise PromptLoadError(f"prompt {job}@{version}: system.md is empty")
    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise PromptLoadError(f"prompt {job}@{version}: schema.json is not valid JSON ({e})") from e
    if not isinstance(schema, dict) or schema.get("type") != "object":
        raise PromptLoadError(f"prompt {job}@{version}: schema.json must be a JSON object schema")
    return Prompt(job, version, system, schema, prompt_sha(system, schema))


class PromptRegistry(Mapping[str, Prompt]):
    """Read-only job -> Prompt map, built once at startup."""

    def __init__(self, prompts: Mapping[str, Prompt]) -> None:
        self._prompts = dict(prompts)

    def __getitem__(self, job: str) -> Prompt:
        try:
            return self._prompts[job]
        except KeyError:
            raise KeyError(f"no prompt loaded for job {job!r} (add it to PROMPT_JOBS)") from None

    def __iter__(self) -> Iterator[str]:
        return iter(self._prompts)

    def __len__(self) -> int:
        return len(self._prompts)


def load_prompts(root: Path, jobs: Mapping[str, str] | None = None) -> PromptRegistry:
    """Load every prompt in `jobs` (default `PROMPT_JOBS`). Raises `PromptLoadError`."""
    jobs = PROMPT_JOBS if jobs is None else jobs
    if not root.is_dir():
        raise PromptLoadError(f"PROMPTS_DIR {root} is not a folder (is prompts/ in the image?)")
    return PromptRegistry({job: load_prompt(root, job, v) for job, v in jobs.items()})


def discover(root: Path) -> dict[str, list[str]]:
    """Every `<job>/v<version>` folder under `root` (for the repo consistency test)."""
    found: dict[str, list[str]] = {}
    for job_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        versions = sorted(
            v.name[1:] for v in job_dir.iterdir() if v.is_dir() and _VERSION.match(v.name[1:])
        )
        if versions:
            found[job_dir.name] = versions
    return found
