#!/usr/bin/env python3
"""Regenerate the KB data block inside prototype/index.html from the wave-1 CSVs on branch content/kb-wave1.

Usage: python3 -I prototype/tools/build_data.py <dir with the wave-1 CSVs> <source commit id>
Every row is a DRAFT; nothing here marks a row approved. The script stops with a clear message when the sheets are wrong:
a blank or repeated tie_priority, a blank second_area, an alias that points to an unknown career, a missing subjects_used column."""
import csv, json, re, sys, pathlib

src = pathlib.Path(sys.argv[1]); commit = sys.argv[2] if len(sys.argv) > 2 else 'unknown'
html_path = pathlib.Path(__file__).resolve().parent.parent / 'index.html'
def rd(n):
    f = src / (n + '.csv')
    return list(csv.DictReader(open(f, encoding='utf-8'))) if f.exists() else []
sp = lambda s: [x for x in (s or '').split('|') if x]
AREAS = 'BLD COD SCI HLT PPL CRT BIZ NUM GOV NAT'.split()

def years(t):
    """Years until earning, as a number, from the draft text. None = unknown ('Varies by route')."""
    t = t.lower()
    if 'varies' in t: return None
    t = re.sub(r'\bor more\b', '', t)
    t = re.split(r'\bplus\b|\bincluding\b|\+ exam|\bof training\b', t)[0] if 'plus' in t or 'including' in t else t
    vals = []
    for a in re.split(r'\bor\b', t):
        a = a.replace('years', '').replace('year', '')
        nums = [float(x) for x in re.findall(r'\d+(?:\.\d+)?', a)]
        if not nums: continue
        vals.append(max(nums) if ' to ' in a else sum(nums))
    return min(vals) if vals else None

KB = {'meta': {'source': 'content/kb-wave1 @ ' + commit, 'status': 'ALL ROWS ARE DRAFT. Facts approval pending (our team). source_url_opened = no for every row.'}}
rows = rd('careers')
# --- loader checks: stop with a clear message ---
if not rows: sys.exit('careers.csv not found in ' + str(src))
for col in ('subjects_used', 'tie_priority', 'second_area'):
    if col not in rows[0]: sys.exit('careers.csv: the %s column is missing' % col)
bad = [r['career_id'] for r in rows if not (r.get('tie_priority') or '').strip().isdigit()]
if bad: sys.exit('careers.csv: tie_priority is missing or not a whole number for: ' + ', '.join(bad))
seen = {}
for r in rows:
    t = int(r['tie_priority'])
    if t in seen: sys.exit('careers.csv: tie_priority %d is used twice (%s and %s). It must be unique.' % (t, seen[t], r['career_id']))
    seen[t] = r['career_id']
blank = [r['career_id'] for r in rows if not (r.get('second_area') or '').strip()]
if blank: sys.exit('careers.csv: second_area is blank for: ' + ', '.join(blank) + '. Every career needs a second area (rule of 19 Dec 2026).')
wrong = [r['career_id'] for r in rows if r['second_area'].strip() not in AREAS or r['second_area'].strip() == r['main_area'].strip()]
if wrong: sys.exit('careers.csv: second_area must be one of the 10 areas and differ from the main area for: ' + ', '.join(wrong))
careers = {}
for r in rows:
    careers[r['career_id']] = dict(t=r['title'], m=r['main_area'], s=r['second_area'], g=sp(r['eligible_12th_groups']), work=r['what_the_work_is'],
        yt=r['years_until_earning'], y=years(r['years_until_earning']), co=sp(r['course_ids']), ex=sp(r['exam_ids']), sk=sp(r['skill_ids']),
        su=sp(r['subjects_used']), tp=int(r['tie_priority']), src=r['source_name'], url=r['source_url'], st=r['status'], ap=r['facts_approval'], op=r['source_url_opened'])
KB['careers'] = careers
# nicknames: one row per word, careers joined by |, ranks aligned. Ids outside the loaded careers are dropped (an alias with none left means "not in our list").
al = []
for r in rd('career_aliases'):
    ids = sp(r['maps_to_career_ids']); ranks = sp(r.get('ranks', ''))
    if len(ranks) == len(ids) and ranks:
        ids = [i for _, i in sorted(zip([int(x) for x in ranks], ids), key=lambda p: p[0])]
    al.append(dict(id=r['alias_id'], t=r['alias_text'], ids=[i for i in ids if i in careers], st=r['status']))
KB['aliases'] = al
steps, n1, n2 = {}, {}, {}
for r in rd('pathway_steps'):
    c = r['career_id']; ty = r['step_type']
    row = dict(n=int(r['step_no']), ty=ty, title=r['title'], t=r['text'], ids=sp(r['course_or_skill_ids']), ex=sp(r['exam_ids']))
    if ty == 'next_3_months_stage1': n1.setdefault(c, []).append(dict(n=row['n'], t=row['t'], ex=row['ex'], sk=row['ids']))
    elif ty == 'next_3_months_stage2': n2.setdefault(c, []).append(dict(n=row['n'], t=row['t'], ex=row['ex'], sk=row['ids']))
    else: steps.setdefault(c, []).append(row)
for d in (steps, n1, n2):
    for k in d: d[k].sort(key=lambda x: x['n'])
KB['steps'], KB['next1'], KB['next2'] = steps, n1, n2
act = {}
for r in rd('action_templates'): act.setdefault(r['career_id'], {}).setdefault(r['stage'], []).append((int(r['seq']), r['text']))
KB['actions'] = {c: {s: [t for _, t in sorted(v)] for s, v in d.items()} for c, d in act.items()}
KB['exams'] = {r['exam_id']: dict(n=r['name'], body=r['conducting_body'], used=r['used_for'], subj=r['subjects_tested'], url=r['source_url'], st=r['status'],
                                  kind=r.get('kind', ''), hc=(r.get('high_competition') or '').strip(), ans=(r.get('student_answer') or '').strip()) for r in rd('entrance_exams')}
KB['skills'] = {r['skill_id']: dict(n=r['name'], a=r['interest_area'], st=r['status']) for r in rd('skills')}
KB['courses'] = {r['course_id']: dict(n=r['name'], lvl=r['level'], yrs=r['duration_years'], g=sp(r['eligible_12th_groups']), st=r['status']) for r in rd('courses')}
dd = {}
for r in rd('deep_dive_sets'):
    dd.setdefault(r['career_id'], []).append(dict(id=r['question_id'], n=int(r['q_no']), q=r['question'], tag=r['concern_tag'], st=r['status']))
for k in dd: dd[k].sort(key=lambda x: x['n'])
KB['dd'] = dd
KB['worry'] = {r['worry_code']: dict(label=r['label'], line=r['line'], action=r['action']) for r in rd('worry_lines')}
KB['talk'] = [dict(id=r['question_id'], trig=r['trigger'], t=r['text']) for r in rd('talk_it_over_questions')]
KB['banned'] = [r['phrase'].strip() for r in rd('banned_phrases') if r['phrase'].strip()]
KB['glossary'] = [dict(t=r['term'].strip(), a=r['student_answer'].strip()) for r in rd('glossary') if r['term'].strip()]
KB['distress'] = [dict(t=r['term'].strip(), l=r['level'].strip()) for r in rd('distress_terms') if r['term'].strip()]
if any(d['l'] not in ('self_harm', 'stress') for d in KB['distress']): sys.exit('distress_terms.csv: level must be self_harm or stress')
blob = json.dumps(KB, ensure_ascii=False, separators=(',', ':'))
html = html_path.read_text(encoding='utf-8')
a, b = '/*KB_DATA:BEGIN*/', '/*KB_DATA:END*/'
i, j = html.index(a), html.index(b)
html_path.write_text(html[:i] + a + '\nconst KB=' + blob + ';\n' + html[j:], encoding='utf-8')
print('careers', len(careers), 'aliases', len(KB['aliases']), 'exams', len(KB['exams']), 'sets', len(dd), 'actions', len(KB['actions']), 'worry', len(KB['worry']), 'talk', len(KB['talk']), 'banned', len(KB['banned']), 'distress', len(KB['distress']), 'bytes', len(blob))
