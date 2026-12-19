import csv, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from data_wave1 import *
from data_subjects import SUBJ, SUBJECT_VOCAB
out = os.path.join(os.path.dirname(__file__), "..", "wave1")
os.makedirs(out, exist_ok=True)
# Every row carries the same review columns.
REV = ["status","ai_drafted","facts_approval","source_url_opened","checked_on","checked_by"]
def rev(): return ["draft","true","pending","no","",""]
MAP={"SCI_BIO":["MATHS_BIO","PURE_SCI_BIO"],"SCI_MATHS":["MATHS_BIO","MATHS_CS"],"ANY_WITH_MATHS":["MATHS_BIO","MATHS_CS","COMMERCE"],"VOC_AGRI":["VOCATIONAL"],"ANY":["ALL"]}
def grp(g):
    o=[]
    for t in g.split("|"):
        for u in MAP.get(t,[t]):
            if u not in o: o.append(u)
    return "|".join(o)
def w(name, head, rows, extra_head=(), extra=None):
    with open(os.path.join(out,name+".csv"),"w",newline="",encoding="utf-8") as f:
        cw = csv.writer(f); cw.writerow(head+REV+list(extra_head))
        for r in rows: cw.writerow(list(r)+rev()+(list(extra(r)) if extra else []))
    print(name, len(rows))

w("entrance_exams",["exam_id","name","conducting_body","used_for","subjects_tested","eligibility_basics","source_name","source_url","dates_note"],
  [e+("Check the official website for this year's dates",) for e in EXAMS])
w("courses",["course_id","name","level","duration_years","eligible_12th_groups","entrance_exam_ids","regulator_or_body","source_url"],[x[:4]+(grp(x[4]),)+x[5:] for x in COURSES])
SK_SRC="National Qualifications Register / Naan Mudhalvan (link to portal; no course list copied)"
w("skills",["skill_id","name","interest_area","where_to_learn","source_name","source_url"],
  [s+("Naan Mudhalvan, NSQF courses, or free online courses (portal link only)",SK_SRC,"https://nqr.gov.in") for s in SKILLS])
# YAA-40: subjects_used and tie_priority (appended after the review columns)
GROUPS_ALL=6  # ALL = MATHS_BIO, MATHS_CS, PURE_SCI_BIO, COMMERCE, ARTS, VOCATIONAL
def _breadth(r):
    g=r[4].split("|"); return GROUPS_ALL if "ALL" in g else len(g)
_rows=[(x[0],x[1],x[2],x[3],grp(x[4]),x[5],x[6],x[7],x[8],"to_lookup",x[9],x[10],x[11],*SRC.get(x[0],("National Career Service","https://www.ncs.gov.in")),"R1") for x in C]
for k,(sv,_) in SUBJ.items():
    for t in filter(None,sv.split("|")): assert t in SUBJECT_VOCAB,(k,t)
assert set(SUBJ)=={r[0] for r in _rows}
# Rule: wider 12th-group eligibility first, then more course routes (course_ids), then career_id only to make the draft numbers distinct.
_order=sorted(_rows,key=lambda r:(-_breadth(r),-len(r[10].split("|")),r[0]))
TIE={r[0]:i+1 for i,r in enumerate(_order)}
w("careers",["career_id","title","main_area","second_area","eligible_12th_groups","what_the_work_is","a_day_in_the_job","typical_start","years_until_earning","nco_code","course_ids","exam_ids","skill_ids","source_name","source_url","release"],
  _rows,["subjects_used","tie_priority"],lambda r:(SUBJ[r[0]][0],TIE[r[0]]))
with open(os.path.join(out,"careers_subjects_basis.csv"),"w",newline="",encoding="utf-8") as f:
    cw=csv.writer(f); cw.writerow(["career_id","subjects_used","basis"]+REV)
    for r in _rows: cw.writerow([r[0],SUBJ[r[0]][0],SUBJ[r[0]][1]]+rev())
# YAA-42: admission on 12th marks is a route, not an exam. Student-facing text must not say "prepare for the exam" for these.
MARKS_ROUTES={"EX_TANUVAS_ADMISSION","EX_TNDALU_ADMISSION","EX_TNAU_ADM"}
_EXNAME={e[0]:e[1] for e in EXAMS}
def has_marks_route(exams): return any(e in MARKS_ROUTES for e in exams.split("|") if e)
def route_labels(exams): return "; ".join((_EXNAME[e] if e in MARKS_ROUTES else "entrance exam: "+_EXNAME[e]) for e in exams.split("|"))
steps=[]
for x in C:
    cid,title,_,_,_,_,_,start,_,courses,exams,skills,focus,during,first,growth = x
    s=[("12th","Now in 12th",focus,"",""),]
    n=1
    if exams and has_marks_route(exams): s.append(("entrance","How you get admission","How seats are filled: "+route_labels(exams)+". Check the official website for this year's dates.","",exams))
    elif exams: s.append(("entrance","Prepare for the entrance step","Plan for this step: "+"; ".join(exams.split("|"))+". Check the official website for this year's dates.","",exams))
    s.append(("course","Join the course",start+".",courses,""))
    s.append(("during_study","During your course",during,"",""))
    s.append(("skills","Build these skills","See the linked skills.",skills,""))
    s.append(("first_job","First job",first,"",""))
    s.append(("growth","Growth",growth,"",""))
    for i,(t,ti,tx,ref,ex) in enumerate(s,1):
        steps.append((f"{cid}_S{i}",cid,i,t,ti,tx,ref if t in("course","skills") else "",ex if t=="entrance" else "","Written by our team from the linked sources",SRC.get(cid,("","https://www.ncs.gov.in"))[1]))
for x in C:
    cid,title=x[0],x[1]; skills=x[11]; exams=x[10]; start=x[7]
    if has_marks_route(exams): ex="Look up the official admission pages for: "+route_labels(exams)+". Note the entry rules and the 12th subjects that count. Check the official website for this year's dates."
    else: ex=("Look up the official page for "+", ".join(exams.split("|"))+" and note the eligibility rules. Check the official website for this year's dates.") if exams else "Look up the official page of the body that runs this course and note the entry rules."
    sets=(("stage1",[("Talk to someone working as a "+title.lower()+" about a normal day.",""),(ex,exams),("Try one small activity linked to this career, for example: "+x[13].split(".")[0].lower()+".",""),("Talk it over with family or a teacher using the questions in your report.","")]),
          ("stage2",[("List the courses on your path ("+start+") and check which are open to your 12th group.",""),(ex,exams),("Pick one skill from the linked skills and start learning it.",""),("Talk it over with family or a teacher before you apply.","")]))
    for stg,acts in sets:
        for i,(t,e) in enumerate(acts,1):
            steps.append((f"{cid}_N{stg[-1]}{i}",cid,100+i,"next_3_months_"+stg,"Next 3 months",t,skills if "skill" in t else "",e,"Written by our team (action template)","https://www.ncs.gov.in"))
w("pathway_steps",["step_id","career_id","step_no","step_type","title","text","course_or_skill_ids","exam_ids","source_name","source_url"],steps)
dd=[]
for cid,qs in DD.items():
    for i,(tag,q) in enumerate(qs,1):
        dd.append((f"{cid}_Q{i}",cid,i,q,"Yes|Not sure|No",tag,"Team-drafted; counsellor to review","n/a (team-drafted)"))
w("deep_dive_sets",["question_id","career_id","q_no","question","options","concern_tag","source_name","source_url"],dd)

w("career_aliases",["alias_id","alias_text","maps_to_career_ids","note"],[a+("Alias, not a career. Fact checker to confirm the mapping",) for a in ALIASES])
