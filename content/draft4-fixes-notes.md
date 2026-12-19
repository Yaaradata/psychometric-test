# Draft 4 review fixes, data half (YAA-44)

All rows stay `draft`, `facts_approval` pending, `source_url_opened = no`. Regenerate with `build_wave1.py`, then `import_pack.py`, then `draft4_fixes.py` (data in `tools/data_draft4.py`; source links in `tools/sources_draft4.csv`).

## second_area (item 4)
Rule: every career has a second area. It is the kind of work (see the 10 areas in the framework) that a working day uses most after the main area, read from `what_the_work_is` and `a_day_in_the_job`. It differs from the main area. This replaces the earlier rule that allowed blanks. The 32 existing second areas are unchanged. Judged career by career, no persona or ranking run was used.

| Career | Main | New second | Why |
|---|---|---|---|
| Software developer | COD | SCI | testing code and finding why a bug happens |
| Mechanical engineer | BLD | SCI | tests designs, finds why a machine broke down |
| Civil engineer | BLD | NUM | plans and tracks materials, quantities and records |
| Electrical engineer | BLD | SCI | tests equipment and checks it against measurements |
| Research scientist | SCI | COD | collects and analyses data with software |
| Chemist | SCI | NUM | records every result and checks quality against set limits |
| School teacher | PPL | NUM | plans lessons, checks work and keeps marks and records |
| Graphic designer | CRT | BIZ | works for clients, pitches and sells ideas |
| Animator / VFX artist | CRT | COD | most of the day is spent in modelling and animation software |
| Video editor / filmmaker | CRT | COD | most of the day is spent in editing software on a computer |
| Journalist / content writer | CRT | PPL | interviews and listens to people |
| Sales executive | BIZ | PPL | explains, listens and builds relationships with customers |
| Hotel / hospitality manager | BIZ | PPL | guests and staff all day |
| Accounts executive | NUM | BIZ | matches Usha's Release 1 pack (NUM / BIZ). Changed from GOV after the round 2 test, see "Two provisional value changes" |
| Civil services officer (UPSC) | GOV | BIZ | leads offices and programmes, decides who does what |
| TNPSC Group officer | GOV | NUM | files, records and office procedures |
| Police sub-inspector | GOV | SCI | investigation: gathering evidence and finding out what happened |
| Armed forces officer | GOV | PPL | trains and leads people |
| Horticulturist | NAT | SCI | checks plant health and finds the cause of problems |
| Electrician | BLD | SCI | tests circuits and finds faults |
| Fitter | BLD | SCI | measures and checks fit against tolerances |
| Welder | BLD | SCI | checks and inspects joints |
| Motor vehicle mechanic | BLD | SCI | diagnoses faults and tests repairs |
| Refrigeration and air-conditioning technician | BLD | SCI | checks cooling systems and finds faults |
| Mechanical technician (diploma) | BLD | SCI | checks machines and quality |
| Civil site supervisor (diploma) | BLD | NUM | keeps records and checks quantities |
| Electrical and electronics technician (diploma) | BLD | SCI | tests equipment and finds faults |

## tie_priority (item 5)
Order inside each area, closest to the core of the area first, with one line of reasoning per area. Final numbers are unique (1 to 59) and are given round-robin across areas: every area's first career gets 1 to 10, every area's second career 11 to 20, and so on, so that no area wins a cross-area tie just because of its position. Career ID order is never used.

**BLD**: 1. Electrician (#1), 2. Mechanical engineer (#11), 3. Civil engineer (#21), 4. Motor vehicle mechanic (#31), 5. Electrical engineer (#41), 6. Fitter (#51), 7. Welder (#53), 8. Mechanical technician (diploma) (#54), 9. Civil site supervisor (diploma) (#55), 10. Electrical and electronics technician (diploma) (#56), 11. Refrigeration and air-conditioning technician (#57), 12. Electronics and communication engineer (#58), 13. Architect (#59)

Build and fix is making and repairing machines, wiring and structures with your hands and tools. Wiring, mechanical and civil work are the core, then the other repair and fitting trades and the diploma technician roles. RAC is repair work with a cooling-system focus. Electronics (ECE) leans to code and data, and architecture leans to design, so they come last.

**COD**: 1. Software developer (#2), 2. Web developer (#12), 3. Mobile app developer (#22), 4. Data analyst (#32), 5. Cybersecurity analyst (#42), 6. Computer operator and programming assistant (#52)

Code and data starts with writing software, then the web and mobile specialisations, then work on data, then security. Computer operator is mostly typing and office computer work, so it is furthest from writing code.

**SCI**: 1. Research scientist (#3), 2. Chemist (#13), 3. Biotechnologist (#23), 4. Statistician (#33), 5. Forensic scientist (#43)

Discover and test is experiments and finding out why. Research and lab chemistry are the core, biotechnology adds living cells, statistics is mostly numbers (close to code and data), and forensic science is tied to police and courts (close to public service).

**HLT**: 1. Doctor (MBBS) (#4), 2. Nurse (#14), 3. Physiotherapist (#24), 4. Dentist (BDS) (#34), 5. Pharmacist (#44)

Heal and care is looking after patients. Direct patient care comes first: doctor, nurse and physiotherapist. Dentist is direct care but narrower. Pharmacist works mainly with medicines and stock, so it comes after the direct-care careers.

**PPL**: 1. School teacher (#5), 2. Counsellor / psychologist (#15), 3. Special educator (#25), 4. Social worker (#35), 5. HR executive (#45)

Teach and support is teaching, listening and helping people grow. Teaching comes first, then counselling, then special education and social work. Counsellor and special educator were swapped after the round 2 test, see "Two provisional value changes". HR works with people inside an organisation and has more records and rules, so it is last.

**CRT**: 1. Graphic designer (#6), 2. Journalist / content writer (#16), 3. Video editor / filmmaker (#26), 4. Animator / VFX artist (#36), 5. UX / UI designer (#46)

Create and design is drawing, writing, video and design. Graphic design is the plainest design work, writing is next, then video and animation (more software), and UX design leans to code, so it is last.

**BIZ**: 1. Sales executive (#7), 2. Marketing executive (#17), 3. Digital marketer (#27), 4. Hotel / hospitality manager (#37), 5. Business analyst (#47)

Lead and sell is persuading and selling. Selling comes first, then marketing, then digital marketing (more tools), then hospitality management (leading a service business), and business analysis, which is mostly data work, last.

**NUM**: 1. Accounts executive (#8), 2. Chartered accountant (#18), 3. Bank officer (PO) (#28), 4. Financial analyst (#38), 5. Company secretary (#48)

Organise and account is records, accounts, planning and banking. Day-to-day accounts are the core, then chartered accountancy, banking, and financial analysis. Company secretary work is mostly rules and compliance, so it is closest to public service and comes last.

**GOV**: 1. Civil services officer (UPSC) (#9), 2. TNPSC Group officer (#19), 3. Police sub-inspector (#29), 4. Lawyer (#39), 5. Armed forces officer (#49)

Serve and protect is public service, rules, justice and safety. Government officers come first, then police, then law (justice work in courts), then the armed forces, which is the narrowest route into this area.

**NAT**: 1. Agricultural officer (#10), 2. Horticulturist (#20), 3. Veterinarian (#30), 4. Food processing technologist (#40), 5. Environmental consultant (#50)

Grow and nature is farming, animals, food and the environment. Farming and plants come first, then animals, then food processing (factory work), then environmental consulting, which is mostly site studies and reports.

## Nicknames (item 3)
New words: 107. Each wave-1 career now has at least 3 own nicknames (checked by script). `engineer` and `engineering` map to Mechanical, Civil and Electrical engineer. `government job`, `govt job`, `sarkari job` map to TNPSC Group officer, Civil services officer and Police sub-inspector. `ias` has its own plain row (it also still works through the older `IAS / IPS officer` row, so the word appears twice for the same career). `doctor` already mapped to Doctor (MBBS) and is unchanged. Six existing words now list the better wave-1 career first: web developer, app developer, horticulture, marketing executive, business analyst, marketing.

Pack words with no honest wave-1 match, left out on purpose: athlete, coach, cricketer, footballer, fitness trainer, gym trainer, sports coach (no sports career in wave 1); aquaculture, bfsc, fish farming, fisheries, marine biology; ayush, bsms, siddha, siddha doctor, naattu maruthuvam, traditional medicine; blood test lab, dmlt, lab tech, lab technician, medical lab, mlt; boutique, costume design, dress designer, fashion, fashion design, fashion designer; diet, dietician, dietitian, nutrition, nutritionist; forest, forest officer, forestry, ifs, ranger, wildlife; robotics ai; entrepreneur and business owner are already covered by the older row.

## Source links (item 9)
Replaced for 44 of 48 careers. Each page was opened by the research agent and checked to name the course or the exam. Left on the old ncs.gov.in link (no official page found that names the course): Marketing executive, Financial analyst, Lawyer, Environmental consultant. Weaker matches to look at first when you open them: Teacher (Teachers Recruitment Board home page, names TN TET only), Graphic designer and UX designer (B.Des pages of the IITs, one route among many), Digital marketer and Sales executive (AICTE approval page, names BBA in general), Research scientist (B.Sc Mathematics syllabus only), Journalist (B.A. English syllabus, no B.A. Journalism page found), Statistician (older University of Madras regulations), Civil services officer and Armed forces officer (year-specific UPSC pages that may change each cycle), Cybersecurity analyst (shared Anna University UG list, no dedicated cybersecurity degree page). Many are deep PDF links that may move.

| Career | Page | Seen as |
|---|---|---|
| Doctor (MBBS) | https://nmc.org.in/page/information-desk-for-colleges-ug-curriculum | verified |
| Dentist (BDS) | https://mcc.nic.in/ug-medical-counselling/ | verified |
| Nurse | https://indiannursingcouncil.org/publications | verified |
| Physiotherapist | https://www.tnmgrmu.ac.in/wp-content/uploads/2026/07/Revised-BPT-Syllabus-Jan2022.pdf | verified |
| Pharmacist | https://www.pci.nic.in/FaQs.html | verified |
| Software developer | https://cac.annauniv.edu/aidetails/ai_ug_courses.html | verified |
| Data analyst | https://egovernance.unom.ac.in/ugsyllabus2324/pdf/BCD-PREAMBLE.pdf | verified |
| Web developer | https://syllabus.b-u.ac.in/syl_college/2023_24/bca_2022_23.pdf | verified |
| Cybersecurity analyst | https://cac.annauniv.edu/aidetails/ai_ug_courses.html | verified |
| Mobile app developer | https://egovernance.unom.ac.in/ugsyllabus2324/pdf/BCA-PREAMBLE.pdf | verified |
| Mechanical engineer | https://cac.annauniv.edu/aidetails/ai_ug_courses.html | verified |
| Civil engineer | https://cac.annauniv.edu/aidetails/ai_ug_courses.html | verified |
| Electrical engineer | https://cac.annauniv.edu/aidetails/ai_ug_courses.html | verified |
| Electronics and communication engineer | https://cac.annauniv.edu/aidetails/ai_ug_courses.html | verified |
| Architect | https://nata.in/ | verified |
| Research scientist | https://egovernance.unom.ac.in/ugsyllabus2324/pdf/BMA-PREAMBLE.pdf | verified |
| Chemist | https://egovernance.unom.ac.in/ugsyllabus2324/pdf/BCY-PREAMBLE.pdf | verified |
| Biotechnologist | https://cac.annauniv.edu/aidetails/ai_ug_courses.html | verified |
| Statistician | https://www.unom.ac.in/webportal/uploads/admissions/cbcs/2008-2009/B.SC.STATISTICS%20_R&S_.pdf | verified |
| Forensic scientist | https://syllabus.b-u.ac.in/syl_college/2023_24/bsc_forensic_sci_2022_23.pdf | verified |
| School teacher | https://trb.tn.gov.in/ | home_page_only |
| Counsellor / psychologist | https://egovernance.unom.ac.in/ugsyllabus2324/pdf/BPY-PREAMBLE.pdf | verified |
| Social worker | https://b-u.ac.in/node/1307 | verified |
| HR executive | https://b-u.ac.in/node/1134 | verified |
| Special educator | https://rehabcouncil.nic.in/regular-mode/ | verified |
| Graphic designer | https://www.uceed.iitb.ac.in/2027/index.html | verified |
| UX / UI designer | https://www.idc.iitb.ac.in/admissions/bdes/ | verified |
| Animator / VFX artist | https://b-u.ac.in/286/affiliated-colleges-courses-offered | verified |
| Video editor / filmmaker | https://egovernance.unom.ac.in/ugsyllabus2324/pdf/BVC-PREAMBLE.pdf | verified |
| Journalist / content writer | https://egovernance.unom.ac.in/ugsyllabus/pdf/BEN-DSC06.pdf | verified |
| Marketing executive | https://iimcat.ac.in/ | none_found |
| Digital marketer | https://aicte.gov.in/approal-process-2024-2027 | verified |
| Sales executive | https://aicte.gov.in/approal-process-2024-2027 | verified |
| Hotel / hospitality manager | https://nchm.gov.in/admission/bsc-hospitality-and-hotel-administration-generic | verified |
| Accounts executive | https://egovernance.unom.ac.in/ugsyllabus2324/pdf/BCS-PREAMBLE.pdf | verified |
| Bank officer (PO) | https://www.ibps.in/index.php/management-trainees/ | verified |
| Financial analyst | https://tancet.annauniv.edu/ | none_found |
| Civil services officer (UPSC) | https://www.upsc.gov.in/active-examinations/civil-services-preliminary-examination-2026/ | verified |
| TNPSC Group officer | https://www.tnpsc.gov.in/english/syllabus.html | verified |
| Police sub-inspector | https://www.tnusrb.tn.gov.in/sitaluk-tnusrb.php | verified |
| Armed forces officer | https://www.upsc.gov.in/active-examinations/national-defence-academy-and-naval-academy-examination-i-2027/ | verified |
| Lawyer | https://consortiumofnlus.ac.in/clat-2027/ug-instructions.html | none_found |
| Agricultural officer | https://tnau.ac.in/site/college-acrimadurai/ug-course-programmes/ | verified |
| Horticulturist | https://tnau.ac.in/site/hcri-coimbatore/ug-course-programmes/ | verified |
| Veterinarian | https://www.tanuvas.ac.in/ce_ug.php | verified |
| Food processing technologist | https://www.tanuvas.ac.in/ce_ug.php | verified |
| Environmental consultant | https://cuet.nta.nic.in/ | none_found |
| Business analyst | https://b-u.ac.in/286/affiliated-colleges-courses-offered | verified |

## Two provisional value changes (YAA-46, after the round 2 test)

1. **Accounts executive, second_area GOV to BIZ.** Usha's Release 1 pack has NUM / BIZ for the accountant, so the second area now matches the pack.
2. **tie_priority, Counsellor before Special educator.** Counsellor / psychologist goes from 25 to 15 and Special educator from 15 to 25. No other number changes. In PPL the order is now School teacher, Counsellor, Special educator, Social worker, HR executive.

**Both are provisional and the team can reverse them.** Both were chosen after seeing persona results from the round 2 test, not from the career descriptions alone. That is the opposite of how the other second areas and tie numbers were set (career by career, no persona or ranking run). I proposed both to Usha. On 19 Dec she told me to complete the work. She did not answer each value separately, so this is not a per-value sign-off. To reverse: set `CA_ACCOUNTS_EXEC` back to `GOV` in `SECOND_AREA` and swap the Counsellor and Special educator places in the `PPL` list of `TIE_ORDER`, both in `tools/data_draft4.py`, then rebuild.

The generator (`tools/data_draft4.py`, used by `tools/draft4_fixes.py`) carries both changes, so a rebuild keeps them. A full rebuild (`build_wave1.py`, `import_pack.py`, `draft4_fixes.py`) changed only these three rows in `careers.csv`. Everything stays draft.
