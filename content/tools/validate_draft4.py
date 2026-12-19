"""Checks for the draft 4 data fixes (YAA-44). python3 -I content/tools/validate_draft4.py  (exit 1 on any error)"""
import csv, os, re, collections, sys
W = os.path.join(os.path.dirname(__file__), "..", "wave1")
rd = lambda n: list(csv.DictReader(open(os.path.join(W, n + ".csv"), encoding="utf-8")))
err = []
def E(m): err.append(m)
C = rd("careers"); ids = {r["career_id"] for r in C}
courses = {r["course_id"] for r in rd("courses")}; exams = {r["exam_id"] for r in rd("entrance_exams")}; skills = {r["skill_id"] for r in rd("skills")}
if len(C) != 59: E("career count")
for r in C:
    if not r["second_area"] or r["second_area"] == r["main_area"]: E("second_area " + r["career_id"])
    for c in r["course_ids"].split("|"):
        if c not in courses: E("course " + c)
    for e in filter(None, r["exam_ids"].split("|")):
        if e not in exams: E("exam " + e)
if sorted(int(r["tie_priority"]) for r in C) != list(range(1, 60)): E("tie_priority not unique 1..59")
banned = [r["phrase"].lower() for r in rd("banned_phrases")]
def chk(t, w):
    l = t.lower()
    for b in banned:
        if re.search(r"(?<![a-z])" + re.escape(b) + r"(?![a-z])", l): E(f"banned '{b}' in {w}")
    if re.search(r"%|₹|\brs\b|\b(19|20)\d\d\b|january|february|april|june|july|august|september|october|november|december", l): E("money/year/month in " + w)
by = collections.defaultdict(list)
for s in rd("pathway_steps"):
    chk(s["text"], s["step_id"])
    if re.search(r"\b(EX|CO|SK)_[A-Z]", s["text"]): E("raw id in " + s["step_id"])
    for e in filter(None, s["exam_ids"].split("|")):
        if e not in exams: E("step exam " + e)
    for e in filter(None, s["course_or_skill_ids"].split("|")):
        if e not in courses | skills: E("step ref " + e)
    if int(s["step_no"]) < 100: by[s["career_id"]].append(s)
if set(by) != ids: E("steps missing for some careers")
for c, ss in by.items():
    ty = [s["step_type"] for s in ss]
    if [s["step_no"] for s in ss] != [str(i) for i in range(1, len(ss) + 1)]: E("step numbers " + c)
    for s in ss:
        if s["step_type"] == "admission" and (s["title"] != "Admission" or "prepare for" in s["text"].lower()): E("admission wording " + c)
        if s["step_type"] == "entrance" and s["title"] == "Admission": E("entrance titled Admission " + c)
        if s["step_type"] == "course" and s["title"] != "Join the course": E("course title " + c)
    for x in ("selection_exam",):
        if x in ty and ty.index("course") > ty.index(x): E("exam before degree " + c)
    if "selection_exam" in ty and "entrance" in ty and ty.index("entrance") < ty.index("course") and c != "CA_TEACHER": E("entrance before course " + c)
dd = collections.Counter(r["career_id"] for r in rd("deep_dive_sets"))
for c in ids:
    if not 5 <= dd[c] <= 6: E(f"reality check count {c}={dd[c]}")
ac = collections.Counter((r["career_id"], r["stage"]) for r in rd("action_templates"))
for c in ids:
    for st in ("studying_12th", "finished_12th"):
        if ac[(c, st)] != 3: E(f"actions {c} {st}")
for r in rd("deep_dive_sets"): chk(r["question"], r["question_id"])
for r in rd("action_templates"): chk(r["text"], r["action_id"])
al = collections.defaultdict(set)
for r in rd("career_aliases"):
    for w in r["alias_text"].split("/"):
        for c in r["maps_to_career_ids"].split("|"):
            if c not in ids: E("alias target " + c)
            al[c].add(w.strip().lower())
for c in ids:
    if len(al[c]) < 3: E(f"nicknames {c}={len(al[c])}")
allw = {w for s in al.values() for w in s}
for w in ("engineer", "government job", "ias", "doctor"):
    if w not in allw: E("missing nickname " + w)
if not any(r["term"] == "ITI" for r in rd("glossary")): E("glossary ITI")
print("errors:", len(err)); [print(" ", e) for e in err]
sys.exit(1 if err else 0)
