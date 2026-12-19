"""Draft 4 review fixes (YAA-44). Run AFTER build_wave1.py and import_pack.py:
   python3 -I content/tools/build_wave1.py && python3 -I content/tools/import_pack.py && python3 -I content/tools/draft4_fixes.py
Edits the wave-1 CSVs in place (second_area, tie_priority, steps, nicknames, reality checks, actions, glossary, source links).
Refuses to run twice (checks a marker in the careers file)."""
import csv, os, sys, re
sys.path.insert(0, os.path.dirname(__file__))
from data_draft4 import *
W = os.path.join(os.path.dirname(__file__), "..", "wave1")
def rd(n): return list(csv.DictReader(open(os.path.join(W, n + ".csv"), encoding="utf-8")))
def wr(n, rows, head=None):
    head = head or list(rows[0].keys())
    with open(os.path.join(W, n + ".csv"), "w", newline="", encoding="utf-8") as f:
        cw = csv.DictWriter(f, head, lineterminator="\r\n"); cw.writeheader(); cw.writerows(rows)
def head(n): return list(csv.DictReader(open(os.path.join(W, n + ".csv"), encoding="utf-8")).fieldnames)
REV = dict(status="draft", ai_drafted="true", facts_approval="pending", source_url_opened="no", checked_on="", checked_by="")

careers = rd("careers"); C = {r["career_id"]: r for r in careers}
assert all(r["second_area"] == "" for r in careers if r["career_id"] in SECOND_AREA) and sum(1 for r in careers if not r["second_area"]) == 27, "already applied or data changed"

# 1. second areas
for k, v in SECOND_AREA.items():
    assert v != C[k]["main_area"]; C[k]["second_area"] = v
assert all(r["second_area"] for r in careers)

# 2. tie_priority, round-robin across areas so no area is favoured, core-first inside each area
n = 0; pos = 0; tie = {}
while any(pos < len(TIE_ORDER[a][0]) for a in AREA_ORDER):
    for a in AREA_ORDER:
        if pos < len(TIE_ORDER[a][0]): n += 1; tie[TIE_ORDER[a][0][pos]] = n
    pos += 1
assert len(tie) == 59 and set(tie) == set(C) and sorted(tie.values()) == list(range(1, 60))
for a in AREA_ORDER: assert {c for c in TIE_ORDER[a][0]} == {c for c in C if C[c]["main_area"] == a}, a
for k, v in tie.items(): C[k]["tie_priority"] = str(v)

# 6. pharmacist length
C["CA_PHARMACIST"]["years_until_earning"] = "4 years (B.Pharm)"

# 8. source links
src_file = os.path.join(os.path.dirname(__file__), "sources_draft4.csv")
SRC = {r["career_id"]: r for r in csv.DictReader(open(src_file, encoding="utf-8"))}
for k, r in SRC.items():
    if r["status"] in ("verified", "home_page_only"):
        C[k]["source_name"] = r["source_name"]; C[k]["source_url"] = r["source_url"]
wr("careers", careers)

# 3. nicknames
al = rd("career_aliases"); H = head("career_aliases")
def words(r): return [w.strip().lower() for w in r["alias_text"].split("/")]
have = {w for r in al for w in words(r)}
for r in al:
    for w in words(r):
        if w in CHANGE_FIRST:
            ids = r["maps_to_career_ids"].split("|"); first = CHANGE_FIRST[w]
            ids = first + [i for i in ids if i not in first]
            r["maps_to_career_ids"] = "|".join(ids)
            r["ranks"] = "|".join(str(i + 1) for i in range(len(ids))) if r["ranks"] else ""
            r["note"] += " Order changed in draft 4 fixes (YAA-44)."
for w, (ids, note) in NEW_ALIASES.items():
    if w in have and w not in ("ias",): print("skip, word already present:", w); continue
    assert all(i in C for i in ids)
    al.append(dict(alias_id="AL_D4_" + re.sub(r"\W+", "_", w.upper()), alias_text=w, maps_to_career_ids="|".join(ids),
                   note=("Draft 4 fixes. " + note).strip() + " Alias, not a career. Fact checker to confirm the mapping",
                   status="draft", ai_drafted="true", facts_approval="pending", source_url_opened="", checked_on="", checked_by="",
                   ranks="|".join(str(i + 1) for i in range(len(ids)))))
wr("career_aliases", al, H)

# 4a. reality checks
dd = rd("deep_dive_sets"); H = head("deep_dive_sets")
have_dd = {r["career_id"] for r in dd}
for c, qs in DD.items():
    assert c not in have_dd and 5 <= len(qs) <= 6
    for i, (tag, q) in enumerate(qs, 1):
        dd.append(dict(question_id=f"DD_{c[3:]}_{i}", career_id=c, q_no=str(i), question=q, options="Yes|Not sure|No", concern_tag=tag,
                       source_name="Team-written", source_url="", **{k: v for k, v in REV.items() if k != "source_url_opened"}, source_url_opened="", old_concern_tag=""))
wr("deep_dive_sets", dd, H)

# 4b. actions
ac = rd("action_templates"); H = head("action_templates")
have_ac = {r["career_id"] for r in ac}
for c, (s1, s2) in ACT.items():
    assert c not in have_ac and len(s1) == 3 and len(s2) == 3
    for stg, code, lst in (("studying_12th", "STU", s1), ("finished_12th", "FIN", s2)):
        for i, t in enumerate(lst, 1):
            ac.append(dict(action_id=f"ACT_{c[3:]}_{code}_{i}", career_id=c, stage=stg, seq=str(i), text=t, version="1", status="draft", ai_drafted="true",
                           source_name="Team-written", source_url="", source_url_opened="", checked_by="", checked_on="", approved_by="", approved_at=""))
wr("action_templates", ac, H)

# 5. steps
old = rd("pathway_steps"); H = head("pathway_steps")
oldmap = {}
for r in old:
    if int(r["step_no"]) < 100: oldmap.setdefault(r["career_id"], {})[r["step_type"]] = r
OVERRIDE_ADM = {}
for c in "CA_RESEARCH_SCI CA_CHEMIST CA_STATISTICIAN CA_FORENSIC CA_ENV_CONSULTANT".split():
    OVERRIDE_ADM[c] = "Many colleges admit B.Sc students on 12th marks, with no entrance exam. Some universities use CUET (UG) scores instead, so read the admission notice of each college you want."
OVERRIDE_ADM["CA_BIOTECH"] = "For a B.Tech, apply through TNEA counselling: seats go on 12th marks, with no entrance exam. For a B.Sc, many colleges admit on 12th marks and some universities use CUET (UG), so read each college's admission notice."
OVERRIDE_ADM["CA_FOOD_TECH"] = "Apply through TNEA counselling or to TNAU. Both admit on 12th marks, with no entrance exam."
OVERRIDE_ADM["CA_SOFTWARE_DEV"] = ADM["EX_TNEA"] + " B.Sc and BCA colleges run their own admissions, so read each college's notice."
OVERRIDE_ADM["CA_MOBILE_DEV"] = OVERRIDE_ADM["CA_SOFTWARE_DEV"]
for c in "CA_MECH_ENG CA_CIVIL_ENG CA_ELEC_ENG CA_ECE_ENG".split(): OVERRIDE_ADM[c] = ADM["EX_TNEA"] + ENG_JEE
steps = []
for r in careers:
    c = r["career_id"]; o = oldmap[c]; route = ROUTE[c]; ex = r["exam_ids"]; exl = [e for e in ex.split("|") if e]
    s = [("12th", "Now in 12th", o["12th"]["text"], "", "")]
    if c == "CA_PHARMACIST":
        s[0] = ("12th", "Now in 12th", o["12th"]["text"] + " A shorter route is the 2-year D.Pharm, which the Pharmacy Council of India lists for pharmacist registration.", "", "")
    if route == "MARKS":
        text = OVERRIDE_ADM.get(c) or ADM[exl[0]]
        s.append(("admission", "Admission", text + " " + EXL, "", ex))
    elif route == "EXAM":
        key = exl[0]
        s.append(("entrance", "Entrance exam", EXAM[key] + " " + EXL, "", ex))
    s.append(("course", "Join the course", COURSE[c], r["course_ids"], ""))
    s.append(("during_study", "During your course", ARMED_DURING if c == "CA_ARMED_FORCES" else o["during_study"]["text"], "", ""))
    s.append(("skills", "Build these skills", "See the linked skills.", r["skill_ids"], ""))
    if route == "DEG_EXAM":
        key = "EX_TNPSC" if c == "CA_TNPSC_OFFICER" else exl[0]
        s.append(("selection_exam", "Selection exam", EXAM[key] + " " + EXL, "", ex))
    elif route == "DEG_MBA":
        s.append(("entrance", "MBA entrance exam", EXAM["MBA"] + " " + EXL, "", ex))
    s.append(("first_job", "First job", o["first_job"]["text"], "", ""))
    s.append(("growth", "Growth", o["growth"]["text"], "", ""))
    url = r["source_url"]
    for i, (t, ti, tx, ref, e) in enumerate(s, 1):
        steps.append(dict(step_id=f"{c}_S{i}", career_id=c, step_no=str(i), step_type=t, title=ti, text=tx, course_or_skill_ids=ref if t in ("course", "skills") else "",
                          exam_ids=e, source_name="Written by our team from the linked sources", source_url=url, **REV))
# next-3-months rows now come from action_templates (3 per stage, no raw IDs)
for a in ac:
    stg = "1" if a["stage"] == "studying_12th" else "2"
    steps.append(dict(step_id=f"{a['career_id']}_N{stg}{a['seq']}", career_id=a["career_id"], step_no=str(100 + int(a["seq"])), step_type="next_3_months_stage" + stg,
                      title="Next 3 months", text=a["text"], course_or_skill_ids="", exam_ids="", source_name="Written by our team (action template)", source_url="", **REV))
wr("pathway_steps", steps, H)

# 7. glossary
g = os.path.join(W, "glossary.csv")
with open(g, "w", newline="", encoding="utf-8") as f:
    cw = csv.writer(f, lineterminator="\r\n")
    cw.writerow("term,student_answer,version,status,ai_drafted,source_name,source_url,source_url_opened,checked_by,checked_on,approved_by,approved_at".split(","))
    cw.writerow(["ITI", "ITI means Industrial Training Institute, a place that teaches a hands-on trade such as Electrician, Fitter or Welder. Most trades need a 10th pass, and the courses run for one or two years.",
                 "1", "draft", "true", "Directorate General of Training", "https://dgt.gov.in", "", "", "", "", ""])
print("careers", len(careers), "steps", len(steps), "aliases", len(al), "dd", len(dd), "actions", len(ac))
