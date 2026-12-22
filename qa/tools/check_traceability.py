#!/usr/bin/env python3
"""Check qa/traceability.csv against the tech-spec AC list and the tests in the repo.

Rules (always enforced):
  * every AC in the spec (R1: AC-01..AC-69 as listed below, R2: AC-80..AC-87) has a row;
  * every row names a module task and at least one test path;
  * a test file that exists must mark the AC it covers: @pytest.mark.ac("AC-nn")
    (or `ac("AC-nn")`, or `gate("G-nn")` for gates), and may only name ACs in the matrix.
Reported, not failed (suites are written as modules merge, test-plan section 5):
  * rows whose test file does not exist yet ("pending").
With --strict (release exit, test-plan section 6) pending rows fail too.
Usage: python3 -I qa/tools/check_traceability.py [--strict] [--csv PATH] [--root PATH]
"""
import argparse, csv, re, sys
from pathlib import Path

R1 = [1, 2, 3, 4, 5, 6, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26,
      30, 31, 32, 33, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50,
      60, 61, 62, 63, 64, 65, 66, 67, 68, 69]
R2 = list(range(80, 88))
SPEC = {f"AC-{n:02d}": "R1" for n in R1} | {f"AC-{n:02d}": "R2" for n in R2}
GATES = {f"G-{n:02d}" for n in range(1, 9)}
MARK = re.compile(r"""\b(?:ac|gate)\(\s*["']((?:AC|G)-\d\d)["']\s*\)""")
SPEC_MARK = re.compile(r"""(?:@pytest\.mark\.ac|\bac)\(\s*["'](AC-\d\d)["']""")


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--strict", action="store_true")
    here = Path(__file__).resolve().parents[2]
    p.add_argument("--root", default=str(here))
    p.add_argument("--csv", default=None)
    a = p.parse_args(argv)
    root = Path(a.root)
    rows = list(csv.DictReader(open(a.csv or root / "qa/traceability.csv", newline="", encoding="utf-8")))
    errors, pending = [], []
    seen = {}
    for r in rows:
        key = r["ac"]
        seen[key] = r
        if key not in SPEC and key not in GATES:
            errors.append(f"{key}: not an AC in tech-spec section 13 or a build-plan section 6 gate")
        if not r["module_tasks"].strip():
            errors.append(f"{key}: no module task named (flag it to the CTO)")
        tests = [t.strip() for t in r["tests"].split(";") if t.strip()]
        if not tests:
            errors.append(f"{key}: no test")
    for ac in SPEC:
        if ac not in seen:
            errors.append(f"{ac}: in the spec but missing from the matrix")
    for g in GATES:
        if g not in seen:
            errors.append(f"{g}: gate missing from the matrix")
    covered = set()
    for key, r in seen.items():
        for t in [t.strip() for t in r["tests"].split(";") if t.strip()]:
            path = t.split(" ")[0]
            f = root / path
            if not f.is_file():
                pending.append(f"{key}: {path}")
                continue
            if path.endswith(".py"):
                found = set(MARK.findall(f.read_text(encoding="utf-8")))
                if key in found:
                    covered.add(key)
                else:
                    errors.append(f"{key}: {path} exists but has no ac/gate marker for {key}")
    # markers must name known ids
    qa = root / "qa" / "suites"
    for f in qa.rglob("*.py") if qa.is_dir() else []:
        for m in MARK.findall(f.read_text(encoding="utf-8")):
            if m not in seen:
                errors.append(f"{f.relative_to(root)}: marker {m} is not in the matrix")
    if a.strict:
        errors += [f"pending (strict): {p}" for p in pending]
    total = len(seen)
    print(f"matrix rows: {total} ({len([k for k in seen if k in SPEC])} ACs, {len([k for k in seen if k in GATES])} gates)")
    print(f"tests written and marked: {len(covered)} ; pending (module not merged / suite not written): {len(pending)}")
    for e in errors:
        print("ERROR", e)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
