"""Import Usha's Release 1 pack (content/pack_r1/pack_*.csv) into content/wave1 (YAA-43).

Run AFTER build_wave1.py (it reads the wave-1 base files that build_wave1.py writes):
    python3 -I content/tools/build_wave1.py && python3 -I content/tools/import_pack.py
It never touches careers.csv, courses.csv or pathway_steps.csv.
Writes: deep_dive_sets, career_aliases, entrance_exams (merged), action_templates, worry_lines,
talk_it_over_questions, distress_terms, distress_test_sentences, banned_phrases (new files),
and content/pack_r1/IMPORT_NOTES.md (wave-2 rows left out, clashes, gaps, validation).
"""
import csv, os, re, sys, collections
HERE = os.path.dirname(os.path.abspath(__file__))
W1 = os.path.join(HERE, "..", "wave1")
PK = os.path.join(HERE, "..", "pack_r1")

def rd(p):
    with open(p, encoding="utf-8", newline="") as f: return list(csv.DictReader(f))
def wr(name, head, rows):
    with open(os.path.join(W1, name + ".csv"), "w", encoding="utf-8", newline="") as f:
        cw = csv.writer(f); cw.writerow(head)
        for r in rows: cw.writerow([r.get(h, "") for h in head])
    print(name, len(rows))

CAREER_MAP = {"CA_PSYCHOLOGIST": "CA_COUNSELLOR", "CA_BANK_OFFICER": "CA_BANK_PO", "CA_DIGITAL_MKT": "CA_DIGITAL_MARKETER",
              "CA_UIUX": "CA_UX_DESIGNER", "CA_GRAPHIC_DES": "CA_GRAPHIC_DESIGNER", "CA_HOTEL_MGR": "CA_HOTEL_MANAGER",
              "CA_ACCOUNTANT": "CA_ACCOUNTS_EXEC", "CA_DEFENCE_OFFICER": "CA_ARMED_FORCES", "CA_AUTO_TECH": "CA_MOTOR_MECHANIC",
              "CA_ENV_SCI": "CA_ENV_CONSULTANT"}
WAVE2 = ["CA_AI_ENG", "CA_MLT", "CA_SIDDHA", "CA_DIETITIAN", "CA_PE_TEACHER", "CA_FASHION", "CA_CONTENT", "CA_ENTREPRENEUR",
         "CA_GOVT_ASSISTANT", "CA_FISHERIES", "CA_FOREST_OFFICER"]
EXAM_MAP = {"EX_TNAU_ADMISSION": "EX_TNAU_ADM", "EX_POLY_ADMISSION": "EX_POLY_ADM", "EX_ITI_ADMISSION": "EX_ITI_ADM"}
# Old free-form concern tags -> pack concern codes (judgement; old tag kept in old_concern_tag for the fact checker)
TAG_MAP = {}
for code, tags in {
 "long_study": "long_study study early_years learning learn keep_learning learn_sql training long_term",
 "exam_competition": "exam exam_pressure aptitude_test long_prep written",
 "hard_subject": "biology maths physics physics_maths numbers accounts excel coding logic data software cad typing",
 "work_conditions": "blood_illness clinic factory fitness hands_on long_hours outdoors physical safety shifts sitting bed transfer postings duty deadlines targets risk pressure stress work_abroad service private",
 "people": "care customers emotions explain listen patients social speak team feedback",
 "earning": "income",
 "own_choice": "own_choice",
 "fit": "self drawing drawings portfolio write stories reading detail fine_work patience discipline responsibility practice backup",
}.items():
    for t in tags.split(): TAG_MAP[t] = code
CODES = {"long_study", "hard_subject", "exam_competition", "work_conditions", "people", "earning", "own_choice", "fit"}
BOOL = {"Y": "true", "N": "false"}

careers = {r["career_id"] for r in rd(os.path.join(W1, "careers.csv"))}
assert len(careers) == 59
def cmap(c):  # pack id -> wave-1 id, or None for wave 2
    if c in WAVE2: return None
    m = CAREER_MAP.get(c, c)
    assert m in careers, ("unknown career", c)
    return m

notes = []; N = notes.append
def pack(name): return rd(os.path.join(PK, "pack_" + name + ".csv"))
def rev(r):  # review columns as in the pack
    return {"status": r["status"], "ai_drafted": BOOL.get(r["ai_drafted"], r["ai_drafted"]), "facts_approval": "pending",
            "source_url_opened": r["source_url_opened"], "checked_on": r["checked_on"], "checked_by": r["checked_by"]}

if "kind" in rd(os.path.join(W1, "entrance_exams.csv"))[0] or "old_concern_tag" in rd(os.path.join(W1, "deep_dive_sets.csv"))[0]:
    sys.exit("already imported: run build_wave1.py first to regenerate the wave-1 base")

dropped = collections.OrderedDict()  # file -> list of ids
# ---------------- deep_dive_sets ----------------
old = rd(os.path.join(W1, "deep_dive_sets.csv"))
new = pack("deep_dive_sets")
covered = {cmap(r["career_id"]) for r in new} - {None}
N_DD_HEAD = ["question_id", "career_id", "q_no", "question", "options", "concern_tag", "source_name", "source_url", "status", "ai_drafted",
             "facts_approval", "source_url_opened", "checked_on", "checked_by", "old_concern_tag"]
rows = []; replaced = 0
for r in old:
    if r["career_id"] in covered: replaced += 1; continue
    r = dict(r); r["old_concern_tag"] = r["concern_tag"]; r["concern_tag"] = TAG_MAP[r["concern_tag"]]; rows.append(r)
kept_old = len(rows)
dd_new = 0
for r in new:
    c = cmap(r["career_id"])
    if c is None: dropped.setdefault("deep_dive_sets", []).append(r["question_id"]); continue
    assert r["concern_code"] in CODES
    rows.append(dict(question_id=r["question_id"], career_id=c, q_no=r["seq"], question=r["question"], options="Yes|Not sure|No",
                     concern_tag=r["concern_code"], source_name=r["source_name"], source_url=r["source_url"], **rev(r)))
    dd_new += 1
rows.sort(key=lambda r: (r["career_id"], int(r["q_no"])))
wr("deep_dive_sets", N_DD_HEAD, rows)
DD = rows

# ---------------- career_aliases ----------------
oldal = rd(os.path.join(W1, "career_aliases.csv"))
def variants(t): return {v.strip().lower() for v in t.split("/")} | {t.strip().lower()}
wave_words = {}
for r in oldal:
    for v in variants(r["alias_text"]): wave_words[v] = r
pa = pack("career_aliases")
groups = collections.OrderedDict(); clashes = []; al_in = 0
for r in pa:
    c = cmap(r["career_id"])
    if c is None: dropped.setdefault("career_aliases", []).append(f'{r["alias_text"]} -> {r["career_id"]}'); continue
    key = r["alias_text"].strip().lower()
    if key in wave_words:
        clashes.append((r["alias_text"], r["career_id"], c, wave_words[key]["alias_id"], wave_words[key]["maps_to_career_ids"])); continue
    al_in += 1
    groups.setdefault(key, []).append((int(r["rank"]), c, r))
AL_HEAD = ["alias_id", "alias_text", "maps_to_career_ids", "note", "status", "ai_drafted", "facts_approval", "source_url_opened", "checked_on", "checked_by", "ranks"]
al_rows = [dict(r, ranks="") for r in oldal]
for key, lst in groups.items():
    lst.sort(key=lambda x: x[0])
    ids = []; ranks = []
    for rk, c, _ in lst:
        if c not in ids: ids.append(c); ranks.append(str(rk))
    r0 = lst[0][2]
    aid = "AL_R1_" + re.sub(r"[^A-Z0-9]+", "_", key.upper()).strip("_"); n = 2; base = aid
    while aid in {x["alias_id"] for x in al_rows}: aid = f"{base}_{n}"; n += 1
    al_rows.append(dict(alias_id=aid, alias_text=r0["alias_text"],
                        maps_to_career_ids="|".join(ids), note="Release 1 pack. Alias, not a career. Fact checker to confirm the mapping",
                        ranks="|".join(ranks), **rev(r0)))
assert len({r["alias_id"] for r in al_rows}) == len(al_rows), "duplicate alias ids"
wr("career_aliases", AL_HEAD, al_rows)

# ---------------- action_templates ----------------
AT_HEAD = ["action_id", "career_id", "stage", "seq", "text", "version", "status", "ai_drafted", "source_name", "source_url", "source_url_opened", "checked_by", "checked_on", "approved_by", "approved_at"]
at = []
for r in pack("action_templates"):
    c = cmap(r["career_id"])
    if c is None: dropped.setdefault("action_templates", []).append(r["action_id"]); continue
    r = dict(r); r["career_id"] = c; r["ai_drafted"] = BOOL.get(r["ai_drafted"], r["ai_drafted"]); at.append(r)
wr("action_templates", AT_HEAD, at)

# ---------------- plain copies ----------------
def copy(name, head):
    rows = pack(name)
    for r in rows:
        if "ai_drafted" in r: r["ai_drafted"] = BOOL.get(r["ai_drafted"], r["ai_drafted"])
    wr(name, head, rows); return rows
STD = ["version", "status", "ai_drafted", "source_name", "source_url", "source_url_opened", "checked_by", "checked_on", "approved_by", "approved_at"]
WL = copy("worry_lines", ["worry_code", "label", "line", "action"] + STD)
TK = copy("talk_it_over_questions", ["question_id", "trigger", "text"] + STD)
DT = copy("distress_terms", ["term", "level"] + STD)
DS = copy("distress_test_sentences", ["sentence", "expected"])
BP = copy("banned_phrases", ["phrase", "reason"] + STD)

# ---------------- entrance_exams ----------------
ex = rd(os.path.join(W1, "entrance_exams.csv"))
EX_HEAD = list(ex[0].keys()) + ["kind", "high_competition", "student_answer"]
MARKS_OLD = {"EX_TNEA", "EX_NONE_12TH", "EX_ITI_ADM", "EX_POLY_ADM", "EX_TNAU_ADM"}
pe = [r for r in pack("entrance_exams") if r["kind"] == "marks_based"]
exam_skipped = [r["exam_id"] for r in pack("entrance_exams") if r["kind"] != "marks_based"]
idx = {r["exam_id"]: r for r in ex}
for r in ex:
    r["kind"] = "marks_based" if r["exam_id"] in MARKS_OLD else "exam"; r["high_competition"] = ""; r["student_answer"] = ""
SUBJ_WORD = {"maths": "Mathematics", "physics": "Physics", "chemistry": "Chemistry", "biology": "Biology", "botany": "Botany", "zoology": "Zoology"}
merged = []; added = []
for r in pe:
    eid = EXAM_MAP.get(r["exam_id"], r["exam_id"])
    if eid in idx:
        t = idx[eid]; t["high_competition"] = r["high_competition"]; t["student_answer"] = r["student_answer"]
        merged.append((r["exam_id"], eid))
    else:
        subj = ", ".join(SUBJ_WORD.get(s, s.capitalize()) for s in r["subjects_tested"].split(";") if s) or "Not applicable. Uses 12th marks"
        ex.append(dict(exam_id=eid, name=r["name"], conducting_body=r["conducted_by"], used_for=r["used_for"], subjects_tested=subj,
                       eligibility_basics="", source_name=r["source_name"], source_url=r["source_url"],
                       dates_note="Check the official website for this year's dates", kind="marks_based",
                       high_competition=r["high_competition"], student_answer=r["student_answer"], **rev(r)))
        added.append(eid)
assert len({r["exam_id"] for r in ex}) == len(ex), "duplicate exam ids"
wr("entrance_exams", EX_HEAD, ex)
EX = ex

# ---------------- validation ----------------
errs = []
def chk(cond, msg):
    if not cond: errs.append(msg)
for name, rows in (("deep_dive_sets", DD), ("action_templates", at)):
    chk(all(r["career_id"] in careers for r in rows), name + ": unknown career id")
ids = [r["question_id"] for r in DD]; chk(len(ids) == len(set(ids)), "duplicate question ids")
ids = [r["action_id"] for r in at]; chk(len(ids) == len(set(ids)), "duplicate action ids")
cnt = collections.Counter((r["career_id"], r["stage"]) for r in at)
chk(all(v == 3 for v in cnt.values()), "actions not 3 per career per stage")
stages = {r["stage"] for r in at}
chk(all((c, s) in cnt for c in {r["career_id"] for r in at} for s in stages), "a career lacks a stage")
for r in al_rows:
    for c in r["maps_to_career_ids"].split("|"): chk(c in careers, "alias to unknown career " + c)
ban = [b["phrase"].lower() for b in BP]
MONTH = re.compile(r"\b(?:January|February|March|April|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\b\.?|\bMay (?:\d|in\b|of\b)")
bad = []
def scan(tag, text):
    t = text
    if re.search(r"\b(?:19|20)\d\d\b", t): bad.append((tag, "year", text))
    if re.search(r"[₹$]|\bRs\.?\b|\brupees?\b|\blakhs?\b|\bcrores?\b|\bINR\b", t, re.I): bad.append((tag, "money", text))
    if re.search(r"%|\bper ?cent\b|\bpercent(?:age)?\b", t, re.I): bad.append((tag, "percentage", text))
    if MONTH.search(t): bad.append((tag, "month", text))
    for b in ban:
        if re.search(r"(?<![a-z])" + re.escape(b) + r"(?![a-z])", t.lower()): bad.append((tag, "banned: " + b, text))
for r in DD: scan("deep_dive " + r["question_id"], r["question"])
for r in at: scan("action " + r["action_id"], r["text"])
for r in WL: scan("worry " + r["worry_code"], r["line"] + " " + r["action"])
for r in TK: scan("talk " + r["question_id"], r["text"])
for r in EX:
    if r["student_answer"]: scan("exam " + r["exam_id"], r["student_answer"])
new_ids = {r["question_id"] for r in DD if r["question_id"].startswith("DD_")}
# report only: old (pre-existing) rows are not rewritten in this task
bad_new = [b for b in bad if not b[0].startswith("deep_dive ") or b[0].split()[1] in new_ids]
bad_old = [b for b in bad if b not in bad_new]

# gaps
has_dd = {r["career_id"] for r in DD}; has_al = {c for r in al_rows for c in r["maps_to_career_ids"].split("|")}; has_at = {r["career_id"] for r in at}
gap = lambda s: sorted(careers - s)

# ---------------- notes ----------------
N("# Release 1 pack import notes (YAA-43)\n")
N("Generated by `content/tools/import_pack.py`. Source files: `content/pack_r1/pack_*.csv` (as attached to YAA-43, unchanged).\n")
N("## Counts\n")
N(f"- Pack careers covered by wave-1: {len(covered)} of 50 (the other {50-len(covered)} are wave 2).")
pdd = len(new); N(f"- Reality-check questions: {dd_new} of {pdd} come in ({len(covered)} careers replaced; {replaced} old rows replaced, {kept_old} old rows kept for {len({r['career_id'] for r in old}-covered)} careers). File total {len(DD)} rows for {len(has_dd)} careers.")
N(f"- Nicknames: {al_in} of {len(pa)} pack rows come in, as {len(groups)} new words (one row per word, several careers joined by `|`, `ranks` aligned); {len(clashes)} pack rows skipped because the word is already in wave-1. File total {len(al_rows)} rows.")
N(f"- Actions: {len(at)} of {len(pack('action_templates'))} come in ({len({r['career_id'] for r in at})} careers x 2 stages x 3).")
N(f"- Worry lines {len(WL)}, talk-it-over questions {len(TK)}, distress terms {len(DT)}, distress test sentences {len(DS)}, banned phrases {len(BP)}: all copied (no career link).")
N(f"- Exam routes: file total {len(EX)}. Merged into existing wave-1 rows (kept wave-1 IDs, filled `high_competition` and `student_answer`): " + ", ".join(f"{a}->{b}" if a != b else a for a, b in merged) + f". Added as new rows: {', '.join(added)}. Not linked to any career. Pack rows with kind=exam ({len(exam_skipped)}) not imported, as instructed.\n")
N("## Wave-2 rows left out (pack careers not in wave-1)\n")
N("Careers: " + ", ".join(WAVE2) + ".\n")
for f, l in dropped.items():
    N(f"### {f} ({len(l)} rows)\n"); N(", ".join(l) + "\n")
N("Also not imported: pack files careers, courses, career_courses, pathway_steps, skills, internship_types and others (outside this task).\n")
N("## Nickname clashes (wave-1 row kept)\n")
for a, pc, wc, aid, wm in clashes:
    N(f"- \"{a}\": pack maps to {wc}{' (pack id ' + pc + ')' if pc != wc else ''}; wave-1 row {aid} maps to {wm}.")
N("")
N("## Old reality-check concern tags mapped to pack codes\n")
N("Kept old rows now carry the pack code in `concern_tag` and the old value in `old_concern_tag` (empty for pack rows). The mapping is a judgement; the fact checker can change it.\n")
for code in sorted(CODES):
    N(f"- `{code}`: " + ", ".join(sorted(t for t, c in TAG_MAP.items() if c == code)))
N("")
N("## Wave-1 careers still without content (nothing written for them in this task)\n")
N(f"- No reality check ({len(gap(has_dd))}): " + ", ".join(gap(has_dd)))
N(f"- No nicknames ({len(gap(has_al))}): " + ", ".join(gap(has_al)))
N(f"- No actions ({len(gap(has_at))}): " + ", ".join(gap(has_at)) + "\n")
N("## Validation\n")
N(f"- Errors: {len(errs)}" + ("".join("\n  - " + e for e in errs)))
N("- Every career ID exists in careers.csv; no duplicate question, action, alias or exam IDs; exactly 3 actions per career per stage.")
N(f"- Student-facing text in imported rows (month, year, money, percentage, banned phrase): {len(bad_new)} hits." + "".join(f"\n  - {t}: {k}: {x}" for t, k, x in bad_new))
N(f"- Same scan on old rows kept from wave-1 (report only, not changed): {len(bad_old)} hits." + "".join(f"\n  - {t}: {k}: {x}" for t, k, x in bad_old))
open(os.path.join(PK, "IMPORT_NOTES.md"), "w", encoding="utf-8").write("\n".join(notes) + "\n")
print("\n".join(notes))
if errs: sys.exit(1)
