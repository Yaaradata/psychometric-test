#!/usr/bin/env python3
"""Regenerate the KB data block inside prototype/index.html from the wave-1 draft CSVs.

Usage: python3 -I prototype/tools/build_data.py <dir with the wave-1 CSVs> <source commit id>
The CSVs live on branch content/kb-wave1 (content/wave1/). Every row there is a DRAFT; nothing here marks a row approved.
"""
import csv, json, re, sys, pathlib

args = [a for a in sys.argv[1:]]
extras = None; extras_commit = ''
if '--extras' in args:           # optional: take distress_terms.csv and the exam 'kind' column from another KB snapshot
    i = args.index('--extras'); extras = pathlib.Path(args[i + 1]); extras_commit = args[i + 2]; del args[i:i + 3]
src = pathlib.Path(args[0]); commit = args[1] if len(args) > 1 else 'unknown'
html_path = pathlib.Path(__file__).resolve().parent.parent / 'index.html'
rd = lambda n: list(csv.DictReader(open(src / (n + '.csv'), encoding='utf-8')))
sp = lambda s: [x for x in (s or '').split('|') if x]

def years(t):
    """Years until earning, as a number, from the draft text. None = unknown ('Varies by route')."""
    t = t.lower()
    if 'varies' in t: return None
    t = re.sub(r'\bor more\b', '', t)
    t = re.split(r'\bplus\b|\bincluding\b|\+ exam|\bof training\b', t)[0] if 'plus' in t or 'including' in t else t
    alts = re.split(r'\bor\b', t)
    vals = []
    for a in alts:
        a = a.replace('years', '').replace('year', '')
        if ' to ' in a:                       # "3 to 4": use the larger (cautious)
            nums = [float(x) for x in re.findall(r'\d+(?:\.\d+)?', a)]
            vals.append(max(nums)) if nums else None
        else:
            nums = [float(x) for x in re.findall(r'\d+(?:\.\d+)?', a)]
            if nums: vals.append(sum(nums))
    return min(vals) if vals else None

KB = {'meta': {'source': 'content/kb-wave1 @ ' + commit, 'status': 'ALL ROWS ARE DRAFT. Facts approval pending (our team). source_url_opened = no for every row.'}}
# tie_priority and subjects_used are required (tie rule, decision of 19 Dec 2026). Stop with a clear message if the sheet is wrong.
_rows = rd('careers')
_missing = [r['career_id'] for r in _rows if not (r.get('tie_priority') or '').strip().isdigit()]
if _missing: sys.exit('careers.csv: tie_priority is missing or not a whole number for: ' + ', '.join(_missing))
_seen = {}
for r in _rows:
    t = int(r['tie_priority'])
    if t in _seen: sys.exit('careers.csv: tie_priority %d is used twice (%s and %s). It must be unique.' % (t, _seen[t], r['career_id']))
    _seen[t] = r['career_id']
_nosub = [r['career_id'] for r in _rows if 'subjects_used' not in r]
if _nosub: sys.exit('careers.csv: the subjects_used column is missing')
careers = {}
for r in _rows:
    careers[r['career_id']] = dict(t=r['title'], m=r['main_area'], s=r['second_area'], g=sp(r['eligible_12th_groups']), work=r['what_the_work_is'],
        yt=r['years_until_earning'], y=years(r['years_until_earning']), co=sp(r['course_ids']), ex=sp(r['exam_ids']), sk=sp(r['skill_ids']),
        su=sp(r['subjects_used']), tp=int(r['tie_priority']), src=r['source_name'], url=r['source_url'], st=r['status'], ap=r['facts_approval'], op=r['source_url_opened'])
KB['careers'] = careers
KB['aliases'] = [dict(id=r['alias_id'], t=r['alias_text'], ids=sp(r['maps_to_career_ids']), st=r['status']) for r in rd('career_aliases')]
steps, n1, n2 = {}, {}, {}
for r in rd('pathway_steps'):
    c = r['career_id']; ty = r['step_type']
    if ty == 'next_3_months_stage1': n1.setdefault(c, []).append(dict(n=int(r['step_no']), t=r['text'], ex=sp(r['exam_ids']), sk=sp(r['course_or_skill_ids'])))
    elif ty == 'next_3_months_stage2': n2.setdefault(c, []).append(dict(n=int(r['step_no']), t=r['text'], ex=sp(r['exam_ids']), sk=sp(r['course_or_skill_ids'])))
    else: steps.setdefault(c, []).append(dict(n=int(r['step_no']), ty=ty, title=r['title'], t=r['text'], ids=sp(r['course_or_skill_ids']), ex=sp(r['exam_ids'])))
for d in (steps, n1, n2):
    for k in d: d[k].sort(key=lambda x: x['n'])
KB['steps'], KB['next1'], KB['next2'] = steps, n1, n2
KB['exams'] = {r['exam_id']: dict(n=r['name'], body=r['conducting_body'], used=r['used_for'], subj=r['subjects_tested'], url=r['source_url'], st=r['status']) for r in rd('entrance_exams')}
if extras:
    _k = {r['exam_id']: r.get('kind', '') for r in csv.DictReader(open(extras / 'entrance_exams.csv', encoding='utf-8'))}
    for _id, _e in KB['exams'].items():
        if _id in _k: _e['kind'] = _k[_id]
    _terms = list(csv.DictReader(open(extras / 'distress_terms.csv', encoding='utf-8')))
    KB['distress'] = [dict(t=r['term'].strip(), l=r['level'].strip()) for r in _terms if r['term'].strip()]
    if any(d['l'] not in ('self_harm', 'stress') for d in KB['distress']): sys.exit('distress_terms.csv: level must be self_harm or stress')
    KB['meta']['extras'] = 'distress_terms and exam kind from content/kb-wave1 @ ' + extras_commit
KB['skills'] = {r['skill_id']: dict(n=r['name'], a=r['interest_area'], st=r['status']) for r in rd('skills')}
KB['courses'] = {r['course_id']: dict(n=r['name'], lvl=r['level'], yrs=r['duration_years'], g=sp(r['eligible_12th_groups']), st=r['status']) for r in rd('courses')}
dd = {}
for r in rd('deep_dive_sets'):
    dd.setdefault(r['career_id'], []).append(dict(id=r['question_id'], n=int(r['q_no']), q=r['question'], tag=r['concern_tag'], st=r['status']))
for k in dd: dd[k].sort(key=lambda x: x['n'])
KB['dd'] = dd
blob = json.dumps(KB, ensure_ascii=False, separators=(',', ':'))
html = html_path.read_text(encoding='utf-8')
a, b = '/*KB_DATA:BEGIN*/', '/*KB_DATA:END*/'
i, j = html.index(a), html.index(b)
html = html[:i] + a + '\nconst KB=' + blob + ';\n' + html[j:]
html_path.write_text(html, encoding='utf-8')
print('careers', len(careers), 'aliases', len(KB['aliases']), 'exams', len(KB['exams']), 'sets', len(dd), 'bytes', len(blob))
for k, v in careers.items(): print(k, '|', v['yt'], '->', v['y'])
