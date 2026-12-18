import csv, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from data_wave1 import *
out = os.path.join(os.path.dirname(__file__), "..", "wave1")
os.makedirs(out, exist_ok=True)
# Every row carries the same review columns.
REV = ["status","ai_drafted","facts_approval","pathway_logic_approval","source_url_opened","checked_on","checked_by"]
def rev(): return ["draft","true","pending","pending","no","",""]
def w(name, head, rows):
    with open(os.path.join(out,name+".csv"),"w",newline="",encoding="utf-8") as f:
        cw = csv.writer(f); cw.writerow(head+REV)
        for r in rows: cw.writerow(list(r)+rev())
    print(name, len(rows))

w("entrance_exams",["exam_id","name","conducting_body","used_for","subjects_tested","eligibility_basics","source_name","source_url","dates_note"],
  [e+("Check the official website for this year's dates",) for e in EXAMS])
w("courses",["course_id","name","level","duration_years","eligible_12th_groups","entrance_exam_ids","regulator_or_body","source_url"],COURSES)
SK_SRC="National Qualifications Register / Naan Mudhalvan (link to portal; no course list copied)"
w("skills",["skill_id","name","interest_area","where_to_learn","source_name","source_url"],
  [s+("Naan Mudhalvan, NSQF courses, or free online courses (portal link only)",SK_SRC,"https://nqr.gov.in") for s in SKILLS])
w("careers",["career_id","title","main_area","second_area","eligible_12th_groups","what_the_work_is","a_day_in_the_job","typical_start","years_until_earning","nco_code","course_ids","exam_ids","skill_ids","source_name","source_url","release"],
  [(x[0],x[1],x[2],x[3],x[4],x[5],x[6],x[7],x[8],"to_lookup",x[9],x[10],x[11],"National Career Service","https://www.ncs.gov.in","R1") for x in C])
steps=[]
for x in C:
    cid,title,_,_,_,_,_,start,_,courses,exams,skills,focus,during,first,growth = x
    s=[("12th","Now in 12th",focus,"",""),]
    n=1
    if exams: s.append(("entrance","Prepare for the entrance step","Plan for this step: "+"; ".join(exams.split("|"))+". Check the official website for this year's dates.","",exams))
    s.append(("course","Join the course",start+".",courses,""))
    s.append(("during_study","During your course",during,"",""))
    s.append(("skills","Build these skills","See the linked skills.",skills,""))
    s.append(("first_job","First job",first,"",""))
    s.append(("growth","Growth",growth,"",""))
    for i,(t,ti,tx,ref,ex) in enumerate(s,1):
        steps.append((f"{cid}_S{i}",cid,i,t,ti,tx,ref if t in("course","skills") else "",ex if t=="entrance" else "","Written by our team from the linked sources","https://www.ncs.gov.in"))
w("pathway_steps",["step_id","career_id","step_no","step_type","title","text","course_or_skill_ids","exam_ids","source_name","source_url"],steps)
dd=[]
for cid,qs in DD.items():
    for i,(tag,q) in enumerate(qs,1):
        dd.append((f"{cid}_Q{i}",cid,i,q,"Yes|Not sure|No",tag,"Team-drafted; counsellor to review","n/a (team-drafted)"))
w("deep_dive_sets",["question_id","career_id","q_no","question","options","concern_tag","source_name","source_url"],dd)
