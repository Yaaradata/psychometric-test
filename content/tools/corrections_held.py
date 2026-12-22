"""Career-fact corrections (YAA-44, from the draft 4 review item 3). Approved by the owner on 21 Dec 2026 in place of Ranjith's review, applied to main in YAA-119.
Run after draft4_fixes.py:  python3 -I content/tools/corrections_held.py  (reads commit f99428d, which must be in the local object store; it refuses to run twice).
Values for Vet, Lawyer, Agricultural officer, Horticulturist, Teacher and Armed forces are copied from the earlier proposal commit f99428d (official pages were opened by the KB agent then).
Nurse, Physiotherapist, Pharmacist route: taken from the Release 1 pack row EX_TN_MEDICAL_COUNSELLING ("fills nursing, physiotherapy, pharmacy and allied health degree seats using 12th marks, with no entrance exam"). NO official page was opened for these three: the fact checker opens the official page when approving the rows.
Environmental consultant: science groups only."""
import csv, io, os, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))
from data_draft4 import COURSE, EXAM, ADM, EXL
W = os.path.join(os.path.dirname(__file__), "..", "wave1"); REPO = os.path.join(W, "..", "..")
OLD = "f99428d"
def rd(n): return list(csv.DictReader(open(os.path.join(W, n + ".csv"), encoding="utf-8")))
def wr(n, rows):
    with open(os.path.join(W, n + ".csv"), "w", newline="", encoding="utf-8") as f:
        cw = csv.DictWriter(f, list(rows[0].keys()), lineterminator="\r\n"); cw.writeheader(); cw.writerows(rows)
def old(n): return list(csv.DictReader(io.StringIO(subprocess.check_output(["git", "-C", REPO, "show", f"{OLD}:content/wave1/{n}.csv"]).decode("utf-8"), newline="")))
careers = rd("careers"); C = {r["career_id"]: r for r in careers}
assert C["CA_VET"]["exam_ids"] == "EX_NEET_UG", "already applied"
oc = {r["career_id"]: r for r in old("careers")}
os_ = {}
for r in old("pathway_steps"):
    if r["step_type"] == "12th": os_[r["career_id"]] = r["text"]
SIX = ["CA_VET", "CA_LAWYER", "CA_AGRI_OFFICER", "CA_HORTICULTURIST", "CA_TEACHER", "CA_ARMED_FORCES"]
for c in SIX:
    for k in ("eligible_12th_groups", "typical_start", "years_until_earning", "course_ids", "exam_ids"): C[c][k] = oc[c][k]
C["CA_LAWYER"]["source_name"] = "TNDALU Admission Notification (admission route only)"
C["CA_LAWYER"]["source_url"] = "https://www.tndalu.ac.in/storage/cms/6a057054d1ef7.pdf"
# Nurse, Physiotherapist, Pharmacist: route by TN medical and paramedical counselling
for c in ("CA_NURSE", "CA_PHYSIO", "CA_PHARMACIST"): C[c]["exam_ids"] = "EX_TN_MEDICAL_COUNSELLING"
C["CA_PHARMACIST"]["typical_start"] = "B.Pharm after 12th. The 2-year D.Pharm is a shorter route."
# Environmental consultant: science groups only
C["CA_ENV_CONSULTANT"]["eligible_12th_groups"] = "MATHS_BIO|MATHS_CS|PURE_SCI_BIO"
wr("careers", careers)
# courses
courses = rd("courses"); CO = {r["course_id"]: r for r in courses}
for r in old("courses"):
    if r["course_id"] in ("CO_LLB_5", "CO_BSC_AGRI", "CO_BSC_HORT", "CO_BVSC"):
        for k in ("duration_years", "eligible_12th_groups", "entrance_exam_ids", "source_url"): CO[r["course_id"]][k] = r[k]
    if r["course_id"] == "CO_ITEP": courses.append({**{k: "" for k in courses[0]}, **r})
for c in ("CO_BSC_NURSING", "CO_BPT", "CO_BPHARM"): CO[c]["entrance_exam_ids"] = "EX_TN_MEDICAL_COUNSELLING"
CO["CO_BSC_ENV"]["eligible_12th_groups"] = "MATHS_BIO|MATHS_CS|PURE_SCI_BIO"
wr("courses", courses)
# exams
exams = rd("entrance_exams"); EXR = {r["exam_id"]: r for r in exams}
for r in old("entrance_exams"):
    if r["exam_id"] in ("EX_NDA", "EX_TNAU_ADM", "EX_TANUVAS_ADMISSION", "EX_TNDALU_ADMISSION"):
        for k in ("name", "conducting_body", "used_for", "subjects_tested", "eligibility_basics", "source_name", "source_url"): EXR[r["exam_id"]][k] = r[k]
    if r["exam_id"] == "EX_NCET": exams.append({**{k: "" for k in exams[0]}, **r, "kind": "exam"})
# KB load check (app.kb.checks): no percentages in KB text
EXR["EX_TANUVAS_ADMISSION"]["eligibility_basics"] = EXR["EX_TANUVAS_ADMISSION"]["eligibility_basics"].replace("A share of seats (15%) is kept", "A share of seats is kept")
wr("entrance_exams", exams)
# steps: rewrite the affected careers
steps = rd("pathway_steps")
REV = dict(status="draft", ai_drafted="true", facts_approval="pending", source_url_opened="no", checked_on="", checked_by="")
keep = {}
for s in steps:
    if int(s["step_no"]) < 100: keep.setdefault(s["career_id"], {})[s["step_type"]] = s
ROUTES = {
 "CA_VET": ("Biology and Physics marks decide admission at TANUVAS. Keep Chemistry too, as NEET tests it.",
   [("admission", "Admission", "Apply to TANUVAS. Admission is on 12th marks in Biology and Physics, with no entrance exam. A share of seats is filled nationally through NEET (UG)." + " " + EXL, "EX_TANUVAS_ADMISSION|EX_NEET_UG")], None),
 "CA_LAWYER": (None,
   [("admission", "Admission", "For a Tamil Nadu law college, apply to TNDALU: admission is on 12th marks, with no entrance test. For a National Law University you write CLAT (UG) instead." + " " + EXL, "EX_TNDALU_ADMISSION|EX_CLAT_UG")], None),
 "CA_AGRI_OFFICER": ("Keep Biology (or Botany and Zoology), with Physics and Chemistry. TNAU needs Biology.", [("admission", "Admission", ADM["EX_TNAU_ADM"] + " " + EXL, "EX_TNAU_ADM")], None),
 "CA_HORTICULTURIST": ("Keep Biology (or Botany and Zoology), with Physics and Chemistry. TNAU needs Biology.", [("admission", "Admission", ADM["EX_TNAU_ADM"] + " " + EXL, "EX_TNAU_ADM")], None),
 "CA_TEACHER": ("Choose a degree in the subject you want to teach, or look at the 4-year ITEP after 12th.",
   [("entrance", "Entrance exam", "The 4-year ITEP after 12th is admitted through NCET. Prepare for NCET if you choose that route. The degree and B.Ed route needs no entrance exam at this step. " + EXL, "EX_NCET")], "TNTET"),
 "CA_ARMED_FORCES": ("The NDA Army wing takes any 12th group. The Navy, Air Force and Naval Academy entries need Physics, Chemistry and Maths. Stay fit.", None, None),
 "CA_NURSE": (None, [("admission", "Admission", "Apply through the Tamil Nadu medical and paramedical counselling. Seats are filled on 12th marks, with no entrance exam. NEET is for MBBS and BDS, not for this course. " + EXL, "EX_TN_MEDICAL_COUNSELLING")], None),
 "CA_PHYSIO": (None, [("admission", "Admission", "Apply through the Tamil Nadu medical and paramedical counselling. Seats are filled on 12th marks, with no entrance exam. NEET is for MBBS and BDS, not for this course. " + EXL, "EX_TN_MEDICAL_COUNSELLING")], None),
 "CA_PHARMACIST": (None, [("admission", "Admission", "Apply through the Tamil Nadu medical and paramedical counselling. Seats are filled on 12th marks, with no entrance exam. NEET is for MBBS and BDS, not for this course. " + EXL, "EX_TN_MEDICAL_COUNSELLING")], None),
 "CA_ENV_CONSULTANT": ("Choose a science group: Maths-Biology, Maths-Computer Science or Pure Science with Biology.", None, None),
}
for c in list(ROUTES):
    text12, extra, selex = ROUTES[c]; r = C[c]; o = keep[c]
    if c == "CA_ARMED_FORCES": o["during_study"]["text"] = o["during_study"]["text"]
    seq = [o["12th"]] ; seq[0] = dict(o["12th"], text=text12 or o["12th"]["text"])
    new = [("12th", "Now in 12th", seq[0]["text"], "", "")]
    if extra: new += [(t, ti, tx, "", e) for (t, ti, tx, e) in extra]
    elif "admission" in o: new.append(("admission", "Admission", o["admission"]["text"], "", o["admission"]["exam_ids"]))
    elif "entrance" in o: new.append(("entrance", "Entrance exam", o["entrance"]["text"], "", o["entrance"]["exam_ids"]))
    new.append(("course", "Join the course", {"CA_VET": COURSE["CA_VET"], "CA_TEACHER": "Any recognised degree, then B.Ed, or the 4-year ITEP."}.get(c, COURSE[c]), r["course_ids"], ""))
    new.append(("during_study", "During your course", o["during_study"]["text"], "", ""))
    new.append(("skills", "Build these skills", "See the linked skills.", r["skill_ids"], ""))
    if selex: new.append(("selection_exam", "Selection exam", EXAM["EX_TNTET"] + " " + EXL, "", "EX_TNTET"))
    new.append(("first_job", "First job", o["first_job"]["text"], "", ""))
    new.append(("growth", "Growth", o["growth"]["text"], "", ""))
    steps = [s for s in steps if not (s["career_id"] == c and int(s["step_no"]) < 100)]
    add = [dict(step_id=f"{c}_S{i}", career_id=c, step_no=str(i), step_type=t, title=ti, text=tx, course_or_skill_ids=ref if t in ("course", "skills") else "", exam_ids=e,
                source_name="Written by our team from the linked sources", source_url=r["source_url"], **REV) for i, (t, ti, tx, ref, e) in enumerate(new, 1)]
    steps = steps + add
# put rows back in career order, steps before next_3_months
order = [r["career_id"] for r in careers]
main = sorted([s for s in steps if int(s["step_no"]) < 100], key=lambda s: (order.index(s["career_id"]), int(s["step_no"])))
steps = main + [s for s in steps if int(s["step_no"]) >= 100]
wr("pathway_steps", steps)
print("applied to", len(ROUTES), "careers")
