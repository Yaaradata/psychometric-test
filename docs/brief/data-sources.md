# Data sources for the career test: colleges, courses, exams and careers in India

Dec 18, 2026 · @Yaaralabs

## Bottom line

**There is no single public file listing every course at every college in India.** The data exists, but it’s spread across several government sources:

1. **The government already collects it.** Every year the Ministry of Education’s AISHE survey asks every college to report each programme it offers, with its discipline, duration, admission criteria and approved seats. But the public download only lists the colleges, not their programmes. **The most complete source is to request AISHE’s programme-level data through TNSDC or the Ministry.**
2. **Until then, we build it from official lists:** the AISHE college directory as the master list, plus each regulator’s approved institution-and-course list (AICTE, NMC, Nursing, Pharmacy, NCTE, Architecture, Bar Council), plus Tamil Nadu’s admission portals.
3. **Careers and skills:** the National Career Service portal (3,600+ job roles), NCO-2015 job codes and the National Qualifications Register for skills.

**What to use first for the Tamil Nadu prototype:** the AISHE directory, TNGASA and TNEA seat lists, the NMC, Nursing and Pharmacy lists for health courses, and NCS career information. All are official, free, and updated every year.

## The data layers we need

To give advice the way a real counsellor would, the system needs seven layers of data, all linked together.

| Layer | The question it answers | Best source |
| --- | --- | --- |
| **1. Colleges** | Which colleges exist, where, and who runs them? | AISHE institutional directory |
| **2. Courses at each college** | Which college offers which course, with how many seats? | Regulator lists, state admission portals, AISHE programme data (on request) |
| **3. Eligibility and entry** | Who can join, and through which exam or counselling? | Regulators’ course rules, NTA and state admission notices |
| **4. Careers** | What jobs exist, and what is the work like? | National Career Service, NCO-2015 |
| **5. Skills** | Which skills does each job need, and where can you learn them? | National Qualifications Register, Naan Mudhalvan |
| **6. Outcomes** | Where do graduates of a course actually end up? | NIRF institute data (for participating institutes) |
| **7. The student** | Who is this student, and what do they want? | Our own intake questions |

## Colleges and universities: the master list

| Source | What it gives | Format | Use it for |
| --- | --- | --- | --- |
| **[AISHE institutional directory](https://aikosh.indiaai.gov.in/home/datasets/details/all_colleges_as_per_aishe_dashboard_3.html)** (Ministry of Education) | Every college’s AISHE code, name, state, district, year started, location, type, management and affiliated university. Separate files for universities and standalone institutions | Excel download on AIKosh; [AISHE dashboard](https://dashboard.aishe.gov.in/hedirectory/#/hedirectory) | **The master list.** The AISHE code becomes our ID for every college |
| **AISHE programme data** (not public) | For every programme: level, name, discipline, duration, admission criterion, approved seats by category, start year and accreditation ([as in the college survey form](https://www.agcw.edu.in/AISHE/aishe%202022-23.pdf)) | Collected every year from every college; only totals are published | **The ideal source** for “which college offers which course”. Request it through TNSDC or the Ministry |
| **Colleges’ own AISHE forms** | Many colleges post their filled AISHE form on their website ([example](https://kathir.ac.in/wp-content/uploads/2026/AISHE-2024-25.pdf)) | PDF per college | A fallback to fill gaps, one college at a time |
| **Unofficial APIs** | For example, [an open API of 39,268 colleges](https://indian-colleges-list.vercel.app) built from public lists | JSON | Quick testing only. Not official, so not for production |

**Scale:** one recent AISHE publication lists [903 universities, 39,050 colleges and 10,011 standalone institutions](https://cdnbbsr.s3waas.gov.in/s392049debbe566ca5782a3045cf300a3c/uploads/2025/06/202506041358047572.pdf).

## Which college offers which course: sources by field

Each professional field has a regulator that publishes its approved colleges, usually with the course and the number of seats. Together they cover most professional courses in India.

| Field | Source | What the list gives | Format |
| --- | --- | --- | --- |
| **Engineering, MBA, MCA, pharmacy, architecture, hotel management, diploma; now also BBA, BCA and BMS** | AICTE approved institutes and each college’s [approval letter](https://cvru.ac.in/PDFDoc/CvruApprovalLetters/AICTE_EoA26-27.PDF) | Institute, level, programme, course, affiliating university and approved seats for each year. AICTE now also approves [BBA, BCA and BMS](https://aicte.gov.in/sites/default/files/FAQ%20Updated.pdf) in arts and science colleges | Online dashboard and PDFs |
| **MBBS** | [National Medical Commission](https://nmc.org.in/whats-new/download/1892) | College name, state, type, year started and approved MBBS seats. For 2026–27 it covers [1,40,664 MBBS seats across 839 colleges](https://news.careers360.com/nmc-revises-mbbs-seat-matrix-adds-13636-mbbs-seats-cross-1-40-lakhs-neet-ug-counselling-2026-admission/amp) | PDF and web list |
| **Nursing** | [Indian Nursing Council](https://indiannursingcouncil.org/nursing-institute-for-the-year-2024-25) | Institutions found suitable for each programme each year, with seats | Yearly PDFs per programme |
| **Pharmacy** | [Pharmacy Council of India](https://www.pci.nic.in) | Approved institutions for D.Pharm, B.Pharm, Pharm.D and M.Pharm, with [intake and the year approval runs to](https://www.ugc.gov.in/UGCofficials/Professional_Councils) | Web lists |
| **Teacher education (B.Ed, D.El.Ed)** | [NCTE](https://ncte.gov.in/Website/nrcrecognizedInstitutions.aspx) regional committees | Recognised institutions and courses | Web lists by region |
| **Architecture** | Council of Architecture | [Approved institutions for each session](https://education.gov.in/sites/upload_files/mhrd/files/Notice_List_Institutions_approved_by_CoA.pdf), with institution codes | PDF |
| **Law** | [Bar Council of India](https://www.barcouncilofindia.org/info/recognised-universities-colleges) | Law colleges by university, with [course, seats and the year approval runs to](https://nsuniv.ac.in/wp-content/uploads/2025/06/BCI-Approval-of-Affiliation.pdf), for example “3-year LLB (120)” | Web and PDF |
| **Arts and science (B.A., B.Sc, B.Com)** | No national list. Use state admission portals (TNGASA in Tamil Nadu), each university’s list of affiliated colleges and courses, and AISHE programme data | Courses and seats, college by college | Portal lists and PDFs |
| **Agriculture, veterinary, fisheries** | State agricultural and veterinary universities’ admission lists (in Tamil Nadu, their own counselling) | Courses and seats | Prospectus PDFs |

**Gap to plan for:** private arts and science colleges are the hardest to cover, because no national regulator lists their courses. That’s where AISHE programme data would help most.

## Entrance exams, eligibility and seats

| What | Source | Notes |
| --- | --- | --- |
| **National entrance exams** (JEE Main, NEET-UG, CUET-UG and CUET-PG) | National Testing Agency information bulletins | Eligibility, subjects needed, dates. Updated every year |
| **Central counselling** (IITs and NITs; all-India medical quota) | JoSAA and Medical Counselling Committee seat matrices | Seats by institute and course |
| **Tamil Nadu admissions** | TNEA (engineering, based on 12th marks), TNGASA (government arts and science), state medical and paramedical counselling, polytechnic admissions | Seat lists by college and course, published every admission season |
| **Course eligibility rules** | Each regulator’s course regulations (for example, PCI’s B.Pharm regulations, INC’s nursing rules) | Which 12th subjects and minimum marks a course needs |

**How we store it:** each course in our database gets eligible 12th groups, minimum marks, entrance exam and admission route, checked against the latest official notice every year.

## Careers, jobs and skills

| Source | What it gives | Use it for |
| --- | --- | --- |
| **[National Career Service](https://dge.gov.in/ncs)** (Ministry of Labour) | Career information on [over 3,600 job roles across 52 sectors](https://dge.gov.in/ncs), plus live job postings, job fairs, and skill and apprenticeship information | **Our main career content:** what the job is, the path into it, and the sector |
| **[National Classification of Occupations 2015](https://labour.gov.in/sites/default/files/National%20Classification%20of%20Occupations_Vol%20II-B-%202015.pdf)** | Official Indian job titles, codes and descriptions, aligned with the international standard | **Career IDs:** every career in our database carries its NCO code |
| **[National Qualifications Register](https://ncvet.gov.in/?p=2524)** (NCVET) | All approved skill qualifications across 59 sectors, each with its job role, level and course content | **Skills to build** and where to learn them |
| **Naan Mudhalvan course catalogue** (via TNSDC) | Tamil Nadu’s own skill courses for college students | Suggested skill courses in reports |
| **[NIRF institute data](https://www.nirfindia.org/nirfpdfcdn/2025/pdf/University/IR-O-U-0239.pdf)** | For each participating institute: sanctioned intake, students placed, [median salary of placed graduates](https://www.nirfindia.org/nirfpdfcdn/2019/pdf/OVERALL/IR-O-U-0239.pdf) and students going on to higher study, by programme level | **Outcomes:** “graduates of this kind of course typically…”. Only covers institutes that join NIRF |
| **Periodic Labour Force Survey** (MoSPI) | Employment and earnings by sector and education level | State-level job demand trends |

## Private aggregators and licensing

Sites like Careers360, Shiksha and CollegeDunia have the richest college-and-course data (fees, cut-offs, reviews), because they collect it from the same official lists plus colleges themselves.

| Option | Pros | Cons |
| --- | --- | --- |
| **Scrape their sites** | Fast, rich data | Their terms usually forbid it, the data can be out of date, and it’s risky for a government project. **Don’t do this** |
| **Licence their data or partner** | Fees and cut-offs we can’t easily get elsewhere | Costs money; we depend on them |
| **Use them only to cross-check** | Helps catch gaps in our official data | Manual work |

**Recommendation:** build on official government sources, and talk to one aggregator about licensing fees and cut-offs later if TNSDC wants them.

## How we build the data pipeline and keep it updated

*Diagram: Every list goes through the same five steps, every year (data pipeline · 5 steps, yearly)*

| Step | How | Tools |
| --- | --- | --- |
| **1. Collect** | Download the AISHE directory; save each regulator’s list and each admission portal’s seat list, with the date and link | Small scripts per source; a folder of raw files kept forever |
| **2. Extract** | Turn PDFs and web pages into clean rows: college, course, seats, year | PDF table tools, with AI to read messy tables |
| **3. Match** | Link every row to a college’s AISHE code, and every course name to our standard course list (for example, “B.Sc. (Nursing)” and “BSc Nursing” become one course) | Fuzzy name matching, with AI suggestions |
| **4. Check** | A person reviews new colleges, dropped colleges and big seat changes before anything goes live | A simple review sheet or admin screen |
| **5. Load** | Update the content database, keeping the source and date on every row | Versioned database tables |

**Yearly calendar:** college lists and regulator approvals change from **March to May**, and seat lists are published from **May to August**, so we refresh during those months. Every report shows “data as of” a date.

## Counsellor-style AI intake

The intake should feel like sitting with a career counsellor: a short conversation, not a form. AI asks, listens and asks a sensible follow-up, while everything is saved as structured fields so the scoring and data matching still work.

### How the AI behaves

1. **Start with where the student is.** One question sets the stage, and every later question depends on it.
2. **Ask about the idea and where it came from.** “Where did this idea come from: family, a friend, a film, or something you tried?” This separates real interest from family or prestige pressure, which Arulmani’s research showed matters a lot in India.
3. **Follow up only when needed:** at most 2 follow-ups per answer, picked from an approved follow-up bank.
4. **Repeat it back.** “Here’s what I understood: you’ve finished 12th in Maths–Biology, you’re thinking of medicine because your parents suggested it, and you’d like to stay near Madurai. Is that right?” The student confirms or corrects. Good counsellors do this.
5. **Save structured fields** (stage, group, idea, idea source, confidence, constraints) that the rest of the system uses.

### Intake questions by stage

**Everyone (5 questions):**

| Question | Why it matters |
| --- | --- |
| Which describes you? (Studying 12th / Finished 12th / In college, which year / Final year / Graduated) | Sets the whole path |
| Your group in 12th, or your current degree and major | Decides which courses or roles are possible |
| Do you have a career idea? What is it? | Starting point for the deep dive |
| Where did that idea come from, and how sure are you (1 to 5)? | Separates real interest from pressure |
| What worries you most about this decision? | Shows the real need: money, marks, family, confusion |

**Then, by stage (3 to 5 questions):**

| Stage | Questions |
| --- | --- |
| **Studying or finished 12th** | Marks (expected or actual), entrance exams written or planned, how many years of study you’re ready for, government college only or open to private, can you move away from home |
| **College, 1st to 3rd year** | Favourite and least favourite subjects, marks or CGPA range, projects, internships or clubs you’ve done, skills you’ve picked up, open to a master’s later? |
| **Final year** | Leaning towards: job, master’s, government exam or business? Placement status, target roles, exams you’re preparing for (CAT, GATE, TNPSC…), how soon you need to earn |
| **Graduated** | Months since graduating, working or not, current role if any, the role you want, open to retraining or a short course? |

### How the questions get better over time

| What we track | What we do with it |
| --- | --- |
| Questions students skip, change or take too long on | Reword or remove them |
| Follow-ups the AI wanted to ask but weren’t in the bank | Review them weekly and add the good ones to the bank |
| Where students drop out | Shorten that part |
| Student and counsellor ratings of the report (“Does this sound like you?”) | Find intake questions that lead to poor reports |
| Two wordings of the same question tested on different students | Keep the wording that’s clearer |
| Counsellor review panel (monthly) | Real counsellors check sample conversations and suggest new questions |

## Sources

**Colleges and programmes**

- [AISHE: all colleges dataset (AIKosh)](https://aikosh.indiaai.gov.in/home/datasets/details/all_colleges_as_per_aishe_dashboard_3.html)
- [AISHE institutional directory](https://dashboard.aishe.gov.in/hedirectory/#/hedirectory)
- [AISHE college survey form, showing programme fields](https://www.agcw.edu.in/AISHE/aishe%202022-23.pdf)
- [AISHE publication with institution counts](https://cdnbbsr.s3waas.gov.in/s392049debbe566ca5782a3045cf300a3c/uploads/2025/06/202506041358047572.pdf)
- [Unofficial Indian colleges API](https://indian-colleges-list.vercel.app)

**Regulators**

- [AICTE approval letter example (2026–27)](https://cvru.ac.in/PDFDoc/CvruApprovalLetters/AICTE_EoA26-27.PDF) and [AICTE FAQ on BBA, BCA and BMS](https://aicte.gov.in/sites/default/files/FAQ%20Updated.pdf)
- [NMC college and seat list](https://nmc.org.in/whats-new/download/1892) and [Careers360 on the 2026–27 seat matrix](https://news.careers360.com/nmc-revises-mbbs-seat-matrix-adds-13636-mbbs-seats-cross-1-40-lakhs-neet-ug-counselling-2026-admission/amp)
- [Indian Nursing Council institution lists](https://indiannursingcouncil.org/nursing-institute-for-the-year-2024-25)
- [Pharmacy Council of India](https://www.pci.nic.in)
- [UGC: professional councils overview](https://www.ugc.gov.in/UGCofficials/Professional_Councils)
- [NCTE recognised institutions](https://ncte.gov.in/Website/nrcrecognizedInstitutions.aspx)
- [Council of Architecture approved institutions](https://education.gov.in/sites/upload_files/mhrd/files/Notice_List_Institutions_approved_by_CoA.pdf)
- [Bar Council of India recognised colleges](https://www.barcouncilofindia.org/info/recognised-universities-colleges) and [an example approval list](https://nsuniv.ac.in/wp-content/uploads/2025/06/BCI-Approval-of-Affiliation.pdf)

**Careers, skills and outcomes**

- [National Career Service (DGE)](https://dge.gov.in/ncs)
- [National Classification of Occupations 2015](https://labour.gov.in/sites/default/files/National%20Classification%20of%20Occupations_Vol%20II-B-%202015.pdf)
- [National Qualifications Register (NCVET)](https://ncvet.gov.in/?p=2524)
- [NIRF institute data example](https://www.nirfindia.org/nirfpdfcdn/2025/pdf/University/IR-O-U-0239.pdf)
