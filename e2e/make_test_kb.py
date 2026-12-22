"""Builds the KB the browser tests run on: a few TEST careers with everything they point at.

The rows are copied from content/wave1 into a scratch folder, every career/course/skill/exam name is
tagged "(e2e test)" and the source is "E2E test fixture". Nothing under content/wave1 is touched or
approved: that content stays draft until a fact checker has checked it. The scratch folder is loaded
into a throwaway database with `python -m app.kb.load ... --approve-all-as` (see e2e.yml); that flag
is refused unless APP_ENV is dev or test.

Usage: python make_test_kb.py <content/wave1> <output folder>
"""

import csv
import sys
from pathlib import Path

GROUP = "MATHS_BIO"
HOW_MANY = 6
# The careers the five sample students (api/tests/golden) type, expect as main or alternative, so the
# typed idea can be matched and the report can end with the expected careers (YAA-198).
PERSONA_CAREERS = {
    "CA_ACCOUNTS_EXEC", "CA_BANK_PO", "CA_COMPUTER_OPERATOR", "CA_COUNSELLOR", "CA_DIGITAL_MARKETER",
    "CA_DIPLOMA_CIVIL", "CA_DOCTOR", "CA_GRAPHIC_DESIGNER", "CA_HORTICULTURIST", "CA_JOURNALIST",
    "CA_NURSE", "CA_SOFTWARE_DEV", "CA_VIDEO_EDITOR", "CA_WELDER",
}
TAG = " (e2e test)"
SOURCE = "E2E test fixture"

KEY = {"careers": "career_id", "courses": "course_id", "skills": "skill_id", "entrance_exams": "exam_id"}


def read(p: Path) -> tuple[list[str], list[dict[str, str]]]:
    with p.open(encoding="utf-8", newline="") as f:
        r = csv.DictReader(f)
        return list(r.fieldnames or []), list(r)


def write(p: Path, cols: list[str], rows: list[dict[str, str]]) -> None:
    with p.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(rows)


def ids(v: str) -> set[str]:
    return {x for x in v.split("|") if x}


def main(src: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    tables = {n: read(src / f"{n}.csv") for n in [*KEY, "pathway_steps", "action_templates", "deep_dive_sets", "career_aliases"]}
    careers = [r for r in tables["careers"][1] if GROUP in ids(r["eligible_12th_groups"])]
    # Spread over the interest areas so the quiz has something to rank.
    seen: dict[str, dict[str, str]] = {}
    for r in careers:
        seen.setdefault(r["main_area"], r)
    chosen = list(seen.values())[:HOW_MANY]
    chosen += [r for r in tables["careers"][1] if r["career_id"] in PERSONA_CAREERS and r not in chosen]
    keep_c = {r["career_id"] for r in chosen}
    keep: dict[str, set[str]] = {"careers": keep_c, "courses": set(), "skills": set(), "entrance_exams": set()}
    for r in chosen:
        keep["courses"] |= ids(r["course_ids"])
        keep["entrance_exams"] |= ids(r["exam_ids"])
        keep["skills"] |= ids(r["skill_ids"])
    for r in tables["courses"][1]:
        if r["course_id"] in keep["courses"]:
            keep["entrance_exams"] |= ids(r["entrance_exam_ids"])
    for name, (cols, rows) in tables.items():
        if name in KEY:
            rows = [r for r in rows if r[KEY[name]] in keep[name]]
            for r in rows:
                for c in ("title", "name"):
                    if c in r:
                        r[c] += TAG
        elif name == "career_aliases":
            rows = [r for r in rows if ids(r["maps_to_career_ids"]) <= keep_c]
        else:
            rows = [r for r in rows if r["career_id"] in keep_c]
        for r in rows:
            if "source_name" in r:
                r["source_name"] = SOURCE
        write(out / f"{name}.csv", cols, rows)
    for p in src.glob("*.csv"):  # the small, career-independent sheets are copied as they are
        if not (out / p.name).exists() and p.name not in {"careers_subjects_basis.csv"}:
            (out / p.name).write_bytes(p.read_bytes())
    print(f"test KB: {len(chosen)} careers ({', '.join(sorted(keep_c))}) -> {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
