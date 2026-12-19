# Draft 4 review fixes (YAA-44). All text is our own, all rows stay draft. No dates, money, percentages or years.

# ---- 1. second_area for the 27 careers that had none. One rule: the kind of work a working day uses most after the main area.
SECOND_AREA = {
 "CA_SOFTWARE_DEV":"SCI",      # testing code and finding why a bug happens
 "CA_MECH_ENG":"SCI",          # tests designs, finds why a machine broke down
 "CA_CIVIL_ENG":"NUM",         # plans and tracks materials, quantities and records
 "CA_ELEC_ENG":"SCI",          # tests equipment and checks it against measurements
 "CA_RESEARCH_SCI":"COD",      # collects and analyses data with software
 "CA_CHEMIST":"NUM",           # records every result and checks quality against set limits
 "CA_TEACHER":"NUM",           # plans lessons, checks work and keeps marks and records
 "CA_GRAPHIC_DESIGNER":"BIZ",  # works for clients, pitches and sells ideas
 "CA_ANIMATOR":"COD",          # most of the day is spent in modelling and animation software
 "CA_VIDEO_EDITOR":"COD",      # most of the day is spent in editing software on a computer
 "CA_JOURNALIST":"PPL",        # interviews and listens to people
 "CA_SALES_EXEC":"PPL",        # explains, listens and builds relationships with customers
 "CA_HOTEL_MANAGER":"PPL",     # guests and staff all day
 "CA_ACCOUNTS_EXEC":"BIZ",     # matches Usha's Release 1 pack (NUM / BIZ); provisional, see draft4-fixes-notes.md
 "CA_CIVIL_SERVICES":"BIZ",    # leads offices and programmes, decides who does what
 "CA_TNPSC_OFFICER":"NUM",     # files, records and office procedures
 "CA_POLICE_SI":"SCI",         # investigation: gathering evidence and finding out what happened
 "CA_ARMED_FORCES":"PPL",      # trains and leads people
 "CA_HORTICULTURIST":"SCI",    # checks plant health and finds the cause of problems
 "CA_ELECTRICIAN":"SCI",       # tests circuits and finds faults
 "CA_FITTER":"SCI",            # measures and checks fit against tolerances
 "CA_WELDER":"SCI",            # checks and inspects joints
 "CA_MOTOR_MECHANIC":"SCI",    # diagnoses faults and tests repairs
 "CA_RAC_TECH":"SCI",          # checks cooling systems and finds faults
 "CA_DIPLOMA_MECH":"SCI",      # checks machines and quality
 "CA_DIPLOMA_CIVIL":"NUM",     # keeps records and checks quantities
 "CA_DIPLOMA_ELEC":"SCI",      # tests equipment and finds faults
}

# ---- 2. tie_priority: order inside each area (core of the area first) with one line of reasoning. Lower number wins.
TIE_ORDER = {
 "BLD":(["CA_ELECTRICIAN","CA_MECH_ENG","CA_CIVIL_ENG","CA_MOTOR_MECHANIC","CA_ELEC_ENG","CA_FITTER","CA_WELDER","CA_DIPLOMA_MECH","CA_DIPLOMA_CIVIL","CA_DIPLOMA_ELEC","CA_RAC_TECH","CA_ECE_ENG","CA_ARCHITECT"],
  "Build and fix is making and repairing machines, wiring and structures with your hands and tools. Wiring, mechanical and civil work are the core, then the other repair and fitting trades and the diploma technician roles. RAC is repair work with a cooling-system focus. Electronics (ECE) leans to code and data, and architecture leans to design, so they come last."),
 "COD":(["CA_SOFTWARE_DEV","CA_WEB_DEV","CA_MOBILE_DEV","CA_DATA_ANALYST","CA_CYBERSEC","CA_COMPUTER_OPERATOR"],
  "Code and data starts with writing software, then the web and mobile specialisations, then work on data, then security. Computer operator is mostly typing and office computer work, so it is furthest from writing code."),
 "SCI":(["CA_RESEARCH_SCI","CA_CHEMIST","CA_BIOTECH","CA_STATISTICIAN","CA_FORENSIC"],
  "Discover and test is experiments and finding out why. Research and lab chemistry are the core, biotechnology adds living cells, statistics is mostly numbers (close to code and data), and forensic science is tied to police and courts (close to public service)."),
 "HLT":(["CA_DOCTOR","CA_NURSE","CA_PHYSIO","CA_DENTIST","CA_PHARMACIST"],
  "Heal and care is looking after patients. Direct patient care comes first: doctor, nurse and physiotherapist. Dentist is direct care but narrower. Pharmacist works mainly with medicines and stock, so it comes after the direct-care careers."),
 "PPL":(["CA_TEACHER","CA_COUNSELLOR","CA_SPECIAL_EDUCATOR","CA_SOCIAL_WORKER","CA_HR_EXEC"],
  "Teach and support is teaching, listening and helping people grow. Teaching comes first, then counselling, then special education and social work. (Counsellor and special educator were swapped after the round 2 test; provisional, see draft4-fixes-notes.md.) HR works with people inside an organisation and has more records and rules, so it is last."),
 "CRT":(["CA_GRAPHIC_DESIGNER","CA_JOURNALIST","CA_VIDEO_EDITOR","CA_ANIMATOR","CA_UX_DESIGNER"],
  "Create and design is drawing, writing, video and design. Graphic design is the plainest design work, writing is next, then video and animation (more software), and UX design leans to code, so it is last."),
 "BIZ":(["CA_SALES_EXEC","CA_MARKETING_EXEC","CA_DIGITAL_MARKETER","CA_HOTEL_MANAGER","CA_BUSINESS_ANALYST"],
  "Lead and sell is persuading and selling. Selling comes first, then marketing, then digital marketing (more tools), then hospitality management (leading a service business), and business analysis, which is mostly data work, last."),
 "NUM":(["CA_ACCOUNTS_EXEC","CA_CA","CA_BANK_PO","CA_FIN_ANALYST","CA_COMPANY_SEC"],
  "Organise and account is records, accounts, planning and banking. Day-to-day accounts are the core, then chartered accountancy, banking, and financial analysis. Company secretary work is mostly rules and compliance, so it is closest to public service and comes last."),
 "GOV":(["CA_CIVIL_SERVICES","CA_TNPSC_OFFICER","CA_POLICE_SI","CA_LAWYER","CA_ARMED_FORCES"],
  "Serve and protect is public service, rules, justice and safety. Government officers come first, then police, then law (justice work in courts), then the armed forces, which is the narrowest route into this area."),
 "NAT":(["CA_AGRI_OFFICER","CA_HORTICULTURIST","CA_VET","CA_FOOD_TECH","CA_ENV_CONSULTANT"],
  "Grow and nature is farming, animals, food and the environment. Farming and plants come first, then animals, then food processing (factory work), then environmental consulting, which is mostly site studies and reports."),
}
AREA_ORDER = ["BLD","COD","SCI","HLT","PPL","CRT","BIZ","NUM","GOV","NAT"]

# ---- 3. nicknames. word -> (career ids, ranks). New rows unless the word is in CHANGE (existing row to extend).
NEW_ALIASES = {
 "engineer":(["CA_MECH_ENG","CA_CIVIL_ENG","CA_ELEC_ENG"],"Matches the three careers whose title says engineer and that are common first choices. Software and ECE have their own words."),
 "engineering":(["CA_MECH_ENG","CA_CIVIL_ENG","CA_ELEC_ENG"],"Same as engineer"),
 "ias":(["CA_CIVIL_SERVICES"],"Plain word, same career as the older row IAS / IPS officer"),
 "government job":(["CA_TNPSC_OFFICER","CA_CIVIL_SERVICES","CA_POLICE_SI"],"Pack word. Wave-1 careers that are government posts"),
 "govt job":(["CA_TNPSC_OFFICER","CA_CIVIL_SERVICES","CA_POLICE_SI"],"Pack word. Wave-1 careers that are government posts"),
 "sarkari job":(["CA_TNPSC_OFFICER","CA_CIVIL_SERVICES","CA_POLICE_SI"],"Pack word. Wave-1 careers that are government posts"),
 "tnpsc":(["CA_TNPSC_OFFICER"],"Pack word"),
 "tnpsc officer":(["CA_TNPSC_OFFICER"],""),
 "tnpsc exam":(["CA_TNPSC_OFFICER"],""),
 "group 1":(["CA_TNPSC_OFFICER"],"Group 1 is a TNPSC exam"),
 "group 2":(["CA_TNPSC_OFFICER"],"Group 2 is a TNPSC exam"),
 "group 4":(["CA_TNPSC_OFFICER"],"Pack word. Group 4 is a TNPSC exam for state posts; the Group 4 exam itself is not yet in wave-1 exams"),
 "vao":(["CA_TNPSC_OFFICER"],"Pack word. State government post filled through TNPSC"),
 "junior assistant":(["CA_TNPSC_OFFICER"],"Pack word. State government post filled through TNPSC"),
 "ai":(["CA_SOFTWARE_DEV","CA_DATA_ANALYST"],"Pack word for a wave-2 career. Nearest wave-1 careers, build software and work with data"),
 "ai engineer":(["CA_SOFTWARE_DEV","CA_DATA_ANALYST"],"Pack word for a wave-2 career. Nearest wave-1 careers"),
 "artificial intelligence":(["CA_SOFTWARE_DEV","CA_DATA_ANALYST"],"Pack word for a wave-2 career. Nearest wave-1 careers"),
 "machine learning":(["CA_SOFTWARE_DEV","CA_DATA_ANALYST"],"Pack word for a wave-2 career. Nearest wave-1 careers"),
 "ml engineer":(["CA_SOFTWARE_DEV","CA_DATA_ANALYST"],"Pack word for a wave-2 career. Nearest wave-1 careers"),
 "pe teacher":(["CA_TEACHER"],"Pack word. A PE teacher is a school teacher"),
 "pt teacher":(["CA_TEACHER"],"Pack word. A PT teacher is a school teacher"),
 "sports teacher":(["CA_TEACHER"],"Pack word. A sports teacher is a school teacher"),
 "business":(["CA_SALES_EXEC","CA_MARKETING_EXEC","CA_BUSINESS_ANALYST"],"Same mapping as the existing Entrepreneur / business owner row"),
 "businessman":(["CA_SALES_EXEC","CA_MARKETING_EXEC","CA_BUSINESS_ANALYST"],"Same mapping as the existing Entrepreneur / business owner row"),
 "own business":(["CA_SALES_EXEC","CA_MARKETING_EXEC","CA_BUSINESS_ANALYST"],"Same mapping as the existing Entrepreneur / business owner row"),
 "shop owner":(["CA_SALES_EXEC","CA_MARKETING_EXEC","CA_BUSINESS_ANALYST"],"Same mapping as the existing Entrepreneur / business owner row"),
 "startup":(["CA_SALES_EXEC","CA_MARKETING_EXEC","CA_BUSINESS_ANALYST"],"Same mapping as the existing Entrepreneur / business owner row"),
 "content creator":(["CA_VIDEO_EDITOR","CA_DIGITAL_MARKETER"],"Pack word, same careers as the YouTuber row"),
 "influencer":(["CA_VIDEO_EDITOR","CA_DIGITAL_MARKETER"],"Pack word, same careers as the YouTuber row"),
 "instagram":(["CA_VIDEO_EDITOR","CA_DIGITAL_MARKETER"],"Pack word, same careers as the YouTuber row"),
 "reels":(["CA_VIDEO_EDITOR","CA_DIGITAL_MARKETER"],"Pack word, same careers as the YouTuber row"),
 "vlogger":(["CA_VIDEO_EDITOR","CA_DIGITAL_MARKETER"],"Pack word, same careers as the YouTuber row"),
 "streamer":(["CA_VIDEO_EDITOR","CA_DIGITAL_MARKETER"],"Pack word, same careers as the YouTuber row"),
 "youtube":(["CA_VIDEO_EDITOR","CA_DIGITAL_MARKETER"],"Pack word, same careers as the YouTuber row"),
 # careers that had none
 "frontend developer":(["CA_WEB_DEV"],""),"full stack developer":(["CA_WEB_DEV"],""),"website developer":(["CA_WEB_DEV"],""),"html":(["CA_WEB_DEV"],""),
 "android developer":(["CA_MOBILE_DEV"],""),"ios developer":(["CA_MOBILE_DEV"],""),"mobile developer":(["CA_MOBILE_DEV"],""),"mobile app":(["CA_MOBILE_DEV"],""),
 "electrical engineer":(["CA_ELEC_ENG"],""),"eee":(["CA_ELEC_ENG"],""),"electrical engineering":(["CA_ELEC_ENG"],""),"power engineer":(["CA_ELEC_ENG"],""),
 "statistician":(["CA_STATISTICIAN"],""),"statistics":(["CA_STATISTICIAN"],""),"bsc statistics":(["CA_STATISTICIAN"],""),"stats":(["CA_STATISTICIAN"],""),
 "forensic":(["CA_FORENSIC"],""),"forensic scientist":(["CA_FORENSIC"],""),"forensic science":(["CA_FORENSIC"],""),"forensics":(["CA_FORENSIC"],""),"crime lab":(["CA_FORENSIC"],""),
 "special educator":(["CA_SPECIAL_EDUCATOR"],""),"special teacher":(["CA_SPECIAL_EDUCATOR"],""),"special education":(["CA_SPECIAL_EDUCATOR"],""),"special needs teacher":(["CA_SPECIAL_EDUCATOR"],""),
 "financial analyst":(["CA_FIN_ANALYST"],""),"finance":(["CA_FIN_ANALYST"],""),"finance job":(["CA_FIN_ANALYST"],""),"investment analyst":(["CA_FIN_ANALYST"],""),
 "horticulturist":(["CA_HORTICULTURIST"],""),"nursery":(["CA_HORTICULTURIST"],""),"gardening":(["CA_HORTICULTURIST"],""),"flower farming":(["CA_HORTICULTURIST"],""),
 "food technologist":(["CA_FOOD_TECH"],""),"food technology":(["CA_FOOD_TECH"],""),"food processing":(["CA_FOOD_TECH"],""),"food science":(["CA_FOOD_TECH"],""),
 "welder":(["CA_WELDER"],""),"welding":(["CA_WELDER"],""),"arc welding":(["CA_WELDER"],""),"fabrication":(["CA_WELDER"],""),"iti welder":(["CA_WELDER"],""),
 "computer operator":(["CA_COMPUTER_OPERATOR"],""),"copa":(["CA_COMPUTER_OPERATOR"],""),"data entry":(["CA_COMPUTER_OPERATOR"],""),"data entry operator":(["CA_COMPUTER_OPERATOR"],""),"typist":(["CA_COMPUTER_OPERATOR"],""),
 # careers that had fewer than 3 own words
 "brand manager":(["CA_MARKETING_EXEC"],""),"marketing manager":(["CA_MARKETING_EXEC"],""),"marketing job":(["CA_MARKETING_EXEC"],""),
 "business analysis":(["CA_BUSINESS_ANALYST"],""),"it business analyst":(["CA_BUSINESS_ANALYST"],""),"process analyst":(["CA_BUSINESS_ANALYST"],""),
 "fitter":(["CA_FITTER"],""),"iti fitter":(["CA_FITTER"],""),"machine fitter":(["CA_FITTER"],""),"fitting work":(["CA_FITTER"],""),
 "ac technician":(["CA_RAC_TECH"],""),"refrigeration technician":(["CA_RAC_TECH"],""),"fridge mechanic":(["CA_RAC_TECH"],""),"rac technician":(["CA_RAC_TECH"],""),
 "diploma mechanical":(["CA_DIPLOMA_MECH"],""),"mechanical technician":(["CA_DIPLOMA_MECH"],""),"polytechnic mechanical":(["CA_DIPLOMA_MECH"],""),
 "diploma civil":(["CA_DIPLOMA_CIVIL"],""),"civil supervisor":(["CA_DIPLOMA_CIVIL"],""),"polytechnic civil":(["CA_DIPLOMA_CIVIL"],""),
 "diploma eee":(["CA_DIPLOMA_ELEC"],""),"electrical diploma":(["CA_DIPLOMA_ELEC"],""),"polytechnic eee":(["CA_DIPLOMA_ELEC"],""),
 "video editor":(["CA_VIDEO_EDITOR"],""),"video editing":(["CA_VIDEO_EDITOR"],""),"filmmaker":(["CA_VIDEO_EDITOR"],""),
}
# Existing words that now have a better first match: word -> ids to put first (rest kept after)
CHANGE_FIRST = {"web developer":["CA_WEB_DEV"],"app developer":["CA_MOBILE_DEV"],"horticulture":["CA_HORTICULTURIST"],
                "marketing executive":["CA_MARKETING_EXEC"],"business analyst":["CA_BUSINESS_ANALYST"],"marketing":["CA_MARKETING_EXEC"]}

# Pack words with no honest wave-1 match (left out on purpose)
UNMAPPED_NOTE = "athlete, coach, cricketer, footballer, fitness trainer, gym trainer, sports coach (no sports career in wave 1); aquaculture, bfsc, fish farming, fisheries, marine biology; ayush, bsms, siddha, siddha doctor, naattu maruthuvam, traditional medicine; blood test lab, dmlt, lab tech, lab technician, medical lab, mlt; boutique, costume design, dress designer, fashion, fashion design, fashion designer; diet, dietician, dietitian, nutrition, nutritionist; forest, forest officer, forestry, ifs, ranger, wildlife; robotics ai; entrepreneur and business owner are already covered by the older row"

# ---- 4a. Reality checks for the 12 careers with none. (tag, question)
DD = {
 "CA_BUSINESS_ANALYST":[("fit","Do you enjoy asking why until you understand how a business really works?"),("hard_subject","Are you comfortable using Maths and Excel for everyday analysis?"),("people","Would you enjoy talking to many different teams to find out what they need?"),("fit","Are you ready to learn Excel and SQL on your own?"),("long_study","Are you open to an MBA later, which means more years of study?"),("people","Can you stay calm when people disagree with your suggestions?")],
 "CA_ELEC_ENG":[("hard_subject","Do you enjoy Physics and Maths enough to use them every day on circuits and power systems?"),("work_conditions","Are you comfortable working near electrical equipment and following strict safety rules?"),("work_conditions","Would you be happy to visit plants, substations or sites, and not only sit in an office?"),("long_study","Are you ready for a long engineering degree with many tests and projects?"),("fit","Do you enjoy finding out why something stopped working?"),("work_conditions","Would you accept a posting in a town away from home, such as a power plant or factory?")],
 "CA_FIN_ANALYST":[("fit","Do you enjoy working with numbers and spreadsheets for hours?"),("hard_subject","Are you comfortable with Maths and Accountancy or Economics?"),("fit","Can you read a company's report and say in plain words what it means?"),("long_study","Are you ready for an MBA or a finance course to grow in this career?"),("work_conditions","Can you stay calm when a financial suggestion you made turns out to be wrong?"),("people","Would you enjoy explaining your findings to managers who make the decision?")],
 "CA_FOOD_TECH":[("hard_subject","Do you enjoy Chemistry and Biology practicals?"),("work_conditions","Are you comfortable working in a factory with strict hygiene and safety rules?"),("fit","Would you enjoy testing the same food product carefully many times?"),("work_conditions","Are you fine with shift work in a food plant?"),("long_study","Are you ready for a technology degree with lab work and projects?"),("earning","Are you open to starting as a trainee and growing step by step?")],
 "CA_FORENSIC":[("hard_subject","Do you enjoy Chemistry and Biology practicals?"),("work_conditions","Can you handle seeing difficult crime-scene material without getting too upset?"),("fit","Are you patient enough to record every small detail exactly?"),("people","Are you comfortable explaining your findings in a court if you are asked?"),("long_study","Are you open to an M.Sc later for better roles?"),("exam_competition","Are you ready to compete for a small number of posts in forensic labs?")],
 "CA_HORTICULTURIST":[("hard_subject","Do you enjoy Biology and learning how plants grow?"),("work_conditions","Are you happy to work outdoors in sun and rain?"),("fit","Can you care for plants every day, even on holidays?"),("work_conditions","Are you ready for hands-on farm and nursery training during the course?"),("people","Would you enjoy advising farmers and growers about their plants?"),("earning","Are you open to starting as an assistant, or running your own nursery with good and bad seasons?")],
 "CA_MARKETING_EXEC":[("fit","Do you enjoy wondering why people buy one thing and not another?"),("people","Are you comfortable talking to customers and teams all day?"),("work_conditions","Can you handle a campaign that does not work and start again?"),("long_study","Are you open to an MBA after your degree to move up?"),("fit","Do you enjoy writing short catchy messages or making simple designs?"),("work_conditions","Are you fine with targets and deadlines?")],
 "CA_MOBILE_DEV":[("fit","Do you enjoy solving puzzles that may take hours?"),("hard_subject","Are you comfortable with Maths and logic?"),("work_conditions","Are you happy to sit at a computer for most of the day?"),("fit","Will you keep learning new tools, since phone software changes often?"),("fit","Have you tried building a simple app, and did you like it?")],
 "CA_SPECIAL_EDUCATOR":[("fit","Do you have the patience to repeat the same thing many times with a child?"),("people","Are you comfortable working closely with children who have learning or physical needs?"),("fit","Can you stay calm and kind when progress is very slow?"),("long_study","Are you ready for a B.Ed in Special Education after your degree?"),("people","Would you enjoy working with parents and therapists as a team?"),("earning","Are you fine with a modest start in this career?")],
 "CA_STATISTICIAN":[("hard_subject","Do you enjoy Maths and finding patterns in numbers?"),("fit","Are you ready to learn statistics software and some programming?"),("work_conditions","Would you be happy with long hours of careful desk work?"),("long_study","Are you open to an M.Sc later for better roles?"),("people","Can you explain your results in simple words to people who dislike numbers?"),("fit","Will you check your work twice, since one small mistake can change a result?")],
 "CA_TNPSC_OFFICER":[("exam_competition","Are you ready to study for a competitive exam that very many people write?"),("exam_competition","Can you keep studying every day for a long time, even before you see a result?"),("work_conditions","Are you fine with transfers and postings to different districts?"),("fit","Do you want to serve people through a government department, even when work is slow and has many rules?"),("fit","Are you ready to read newspapers and the official syllabus every day?"),("fit","Will you plan a backup career alongside your preparation?")],
 "CA_WEB_DEV":[("fit","Do you enjoy solving puzzles that may take hours?"),("work_conditions","Are you happy to sit at a computer for most of the day?"),("fit","Have you tried making a simple web page, and did you like it?"),("fit","Will you keep learning new tools, since web tools change often?"),("fit","Do you like both how a page looks and how it works behind the screen?"),("hard_subject","Are you comfortable with basic Maths and logic?")],
}

# ---- 4b. Next-step actions for the 20 careers the pack does not cover: (stage1 x3, stage2 x3)
ACT = {
 "CA_BUSINESS_ANALYST":(["Keep Maths and English strong.","Learn basic Excel: make a simple table with totals and a chart.","Pick a small shop or canteen and write down how it earns and spends."],
                         ["Apply for BBA or B.Com.","Take a free Excel course before college starts.","Talk to someone who works as a business analyst."]),
 "CA_COMPUTER_OPERATOR":(["Practise typing for a few minutes every day.","Learn basic Word and Excel on a school or friend's computer.","Read about the ITI Computer Operator and Programming Assistant trade."],
                          ["Check the Tamil Nadu ITI admission notice for the COPA trade and its entry rules.","Keep practising typing and spreadsheets.","Visit a nearby ITI or ask a student of the trade about the course."]),
 "CA_DIPLOMA_CIVIL":(["Keep Maths and Physics strong.","Watch a building or road site near you and note who does what.","Read about the Diploma in Civil Engineering at a polytechnic."],
                      ["Check the Tamil Nadu polytechnic admission notice and the entry rules for a direct second-year diploma.","Visit a polytechnic and see the survey and drawing labs.","Talk to a site supervisor about a normal working day."]),
 "CA_DIPLOMA_ELEC":(["Keep Maths and Physics strong.","Build a simple circuit with a battery, a switch and a bulb.","Read about the Diploma in Electrical and Electronics Engineering at a polytechnic."],
                     ["Check the Tamil Nadu polytechnic admission notice and the entry rules for a direct second-year diploma.","Visit a polytechnic and see the electrical lab.","Talk to a diploma electrical technician about a normal working day."]),
 "CA_DIPLOMA_MECH":(["Keep Maths and Physics strong.","Visit a local workshop and watch how parts are made and checked.","Read about the Diploma in Mechanical Engineering at a polytechnic."],
                     ["Check the Tamil Nadu polytechnic admission notice and the entry rules for a direct second-year diploma.","Visit a polytechnic and see the workshop.","Talk to a mechanical technician about a normal working day."]),
 "CA_ELEC_ENG":(["Revise Maths, Physics and Chemistry, the three subjects TNEA uses.","Build a simple circuit and learn what current and voltage do.","Read how electricity reaches your home from the power station."],
                 ["Read how TNEA counselling works on its official website.","Try a free circuit simulator online.","Talk to an electrical engineer or a final-year student about the course."]),
 "CA_FIN_ANALYST":(["Keep Maths strong and take Accountancy or Economics if you can.","Make a simple monthly budget table in a spreadsheet.","Read the business page of a newspaper once a week."],
                    ["Apply for B.Com or BBA.","Take a free beginner course on spreadsheets or financial statements.","Talk to someone who works as a financial analyst."]),
 "CA_FITTER":(["Practise measuring with a ruler and reading simple drawings.","Visit a local workshop and watch how parts are fitted.","Read about the ITI Fitter trade."],
               ["Check the Tamil Nadu ITI admission notice for the Fitter trade and its entry rules.","Visit a nearby ITI and see the fitting workshop.","Talk to a fitter about a normal working day."]),
 "CA_FOOD_TECH":(["Keep Chemistry and Biology marks strong.","Read the label on a packed food item and note how it is kept safe.","Learn the safety rules in your school lab."],
                  ["Read how TNEA and TNAU admission work on their official websites.","Talk to someone who works in a food factory or a quality lab.","Look up what a B.Tech Food Technology course covers."]),
 "CA_FORENSIC":(["Keep Chemistry and Biology marks strong.","Learn the lab safety rules in your school lab.","Read about how fingerprints and other evidence are tested."],
                 ["Apply for B.Sc Forensic Science at colleges that offer it.","Talk to someone who works in a forensic lab.","Look up what an M.Sc adds after the degree."]),
 "CA_HORTICULTURIST":(["Keep Biology marks strong.","Grow a plant from a seed at home and note how it changes.","Visit a plant nursery near you and ask how they care for plants."],
                       ["Read how TNAU admission works on its official website.","Spend a day at a nursery or farm and help with the work.","Talk to a horticulture officer or a nursery owner."]),
 "CA_MARKETING_EXEC":(["Practise speaking and writing in English.","Help promote a school event with a poster or message.","Notice one advertisement a day and think about who it is for."],
                       ["Apply for BBA or B.Com.","Take a free beginner course in marketing basics.","Talk to someone who works in marketing."]),
 "CA_MOBILE_DEV":(["Keep Maths strong.","Try a free app-building tool and make a very simple app.","Start a free beginner programming course."],
                   ["Apply through TNEA, and to arts and science colleges for BCA.","Finish a beginner programming course before college starts.","Build one small app that does something useful for your family."]),
 "CA_RAC_TECH":(["Practise basic Physics and learn simple circuits.","Watch a technician service an air conditioner or fridge, and ask what each part does.","Read about the ITI Refrigeration and Air Conditioning trade."],
                 ["Check the Tamil Nadu ITI admission notice for the trade and its entry rules.","Visit a nearby ITI or a service shop.","Talk to an RAC technician about a normal working day."]),
 "CA_SPECIAL_EDUCATOR":(["Choose any group and build patience and listening skills.","Spend time helping a younger child who learns slowly.","Read about what a special school does."],
                         ["Apply for a degree you enjoy. A B.Ed in Special Education follows it.","Volunteer at a special school or therapy centre.","Talk to a special educator about a normal day."]),
 "CA_STATISTICIAN":(["Keep Maths strong.","Collect simple data from your class, such as heights, and make a chart.","Read how a survey or a poll is done."],
                     ["Apply for B.Sc Statistics.","Take a free beginner course in a spreadsheet or statistics tool.","Talk to someone who works with statistics."]),
 "CA_TNPSC_OFFICER":(["Read one newspaper every day.","Read the TNPSC Group 1 and Group 2 syllabus on its official website.","Choose a degree subject you really enjoy."],
                      ["Apply for a degree you enjoy.","Make a daily study timetable that fits around college.","Plan a backup career alongside preparation."]),
 "CA_VIDEO_EDITOR":(["Shoot a short video on your phone and cut it into a clear story.","Try a free video editing app.","Watch two short films and note where each scene changes."],
                     ["Apply for B.Sc Visual Communication or a similar course.","Make a short showreel of your best clips.","Talk to a video editor about a normal working day."]),
 "CA_WEB_DEV":(["Try HTML and CSS in a free online tutorial.","Make a one-page website about yourself.","Keep Maths and English strong."],
                ["Apply for B.Sc Computer Science, BCA or a computer degree.","Finish a free beginner course in HTML, CSS and JavaScript.","Put a small project online and ask a friend to test it."]),
 "CA_WELDER":(["Practise measuring and reading simple drawings.","Visit a local fabrication workshop and watch the welders.","Read about the ITI Welder trade."],
               ["Check the Tamil Nadu ITI admission notice for the Welder trade and its entry rules.","Visit a nearby ITI and see the welding shop.","Talk to a welder about a normal working day and the safety rules."]),
}

# ---- 5. Steps. Route per career and the texts that are written fresh.
ROUTE = {}
for c in "CA_DOCTOR CA_DENTIST CA_VET CA_ARCHITECT CA_LAWYER CA_ARMED_FORCES CA_CA CA_COMPANY_SEC CA_RESEARCH_SCI CA_CHEMIST CA_BIOTECH CA_STATISTICIAN CA_FORENSIC CA_ENV_CONSULTANT".split(): ROUTE[c]="EXAM"
for c in "CA_SOFTWARE_DEV CA_MOBILE_DEV CA_MECH_ENG CA_CIVIL_ENG CA_ELEC_ENG CA_ECE_ENG CA_FOOD_TECH CA_AGRI_OFFICER CA_HORTICULTURIST CA_ELECTRICIAN CA_FITTER CA_WELDER CA_MOTOR_MECHANIC CA_RAC_TECH CA_COMPUTER_OPERATOR CA_DIPLOMA_MECH CA_DIPLOMA_CIVIL CA_DIPLOMA_ELEC".split(): ROUTE[c]="MARKS"
for c in "CA_BANK_PO CA_CIVIL_SERVICES CA_TNPSC_OFFICER CA_POLICE_SI CA_TEACHER".split(): ROUTE[c]="DEG_EXAM"
for c in "CA_HR_EXEC CA_MARKETING_EXEC CA_FIN_ANALYST CA_BUSINESS_ANALYST".split(): ROUTE[c]="DEG_MBA"
for c in "CA_NURSE CA_PHYSIO CA_PHARMACIST CA_DATA_ANALYST CA_WEB_DEV CA_CYBERSEC CA_COUNSELLOR CA_SOCIAL_WORKER CA_SPECIAL_EDUCATOR CA_GRAPHIC_DESIGNER CA_UX_DESIGNER CA_ANIMATOR CA_VIDEO_EDITOR CA_JOURNALIST CA_DIGITAL_MARKETER CA_SALES_EXEC CA_HOTEL_MANAGER CA_ACCOUNTS_EXEC".split(): ROUTE[c]="DIRECT"

# "Join the course" text: names only the course.
COURSE = {
 "CA_DOCTOR":"MBBS.","CA_DENTIST":"BDS.","CA_NURSE":"B.Sc Nursing.","CA_PHYSIO":"Bachelor of Physiotherapy (BPT).","CA_PHARMACIST":"B.Pharm.",
 "CA_SOFTWARE_DEV":"B.E./B.Tech Computer Science or IT, B.Sc Computer Science or BCA.","CA_DATA_ANALYST":"B.Sc Statistics, BCA, B.Sc Computer Science or B.Com.",
 "CA_WEB_DEV":"B.Sc Computer Science, BCA or B.E./B.Tech Computer Science or IT.","CA_CYBERSEC":"B.E./B.Tech Computer Science or IT, or B.Sc Computer Science.",
 "CA_MOBILE_DEV":"B.E./B.Tech Computer Science or IT, or BCA.","CA_MECH_ENG":"B.E./B.Tech Mechanical Engineering.","CA_CIVIL_ENG":"B.E./B.Tech Civil Engineering.",
 "CA_ELEC_ENG":"B.E./B.Tech Electrical and Electronics Engineering.","CA_ECE_ENG":"B.E./B.Tech Electronics and Communication Engineering.","CA_ARCHITECT":"B.Arch.",
 "CA_RESEARCH_SCI":"B.Sc in Physics, Chemistry, Maths, Zoology, Botany or a similar subject, then M.Sc.","CA_CHEMIST":"B.Sc Chemistry.","CA_BIOTECH":"B.Sc or B.Tech Biotechnology.",
 "CA_STATISTICIAN":"B.Sc Statistics.","CA_FORENSIC":"B.Sc Forensic Science.","CA_TEACHER":"Any recognised degree, then B.Ed.","CA_COUNSELLOR":"B.A. or B.Sc Psychology, then M.A. or M.Sc.",
 "CA_SOCIAL_WORKER":"BSW or B.A. (Social Work), then MSW.","CA_HR_EXEC":"BBA or B.Com.","CA_SPECIAL_EDUCATOR":"Any recognised degree, then B.Ed Special Education.",
 "CA_GRAPHIC_DESIGNER":"B.Des or B.Sc Visual Communication.","CA_UX_DESIGNER":"B.Des, B.Sc Computer Science or B.Sc Visual Communication.","CA_ANIMATOR":"B.Sc Animation or Visual Effects.",
 "CA_VIDEO_EDITOR":"B.Sc Visual Communication.","CA_JOURNALIST":"B.A. English, or Journalism and Mass Communication.","CA_MARKETING_EXEC":"BBA or B.Com.",
 "CA_DIGITAL_MARKETER":"Any recognised degree, or BBA.","CA_SALES_EXEC":"Any recognised degree, or BBA.","CA_HOTEL_MANAGER":"B.Sc Hotel Management or BHM.",
 "CA_CA":"Chartered Accountancy (CA) course, with a B.Com alongside.","CA_ACCOUNTS_EXEC":"B.Com.","CA_BANK_PO":"Any recognised degree.","CA_COMPANY_SEC":"Company Secretary (CS) course, with a degree alongside.",
 "CA_FIN_ANALYST":"B.Com or BBA.","CA_CIVIL_SERVICES":"Any recognised degree.","CA_TNPSC_OFFICER":"Any recognised degree.","CA_POLICE_SI":"Any recognised degree.",
 "CA_ARMED_FORCES":"NDA officer training, or any recognised degree for the CDS route.","CA_LAWYER":"5-year integrated LLB (B.A. LL.B or B.B.A. LL.B), or 3-year LLB after a degree.",
 "CA_AGRI_OFFICER":"B.Sc (Hons) Agriculture.","CA_HORTICULTURIST":"B.Sc (Hons) Horticulture.","CA_VET":"BVSc & AH.","CA_FOOD_TECH":"B.Tech Food Technology.",
 "CA_ENV_CONSULTANT":"B.Sc Environmental Science.","CA_BUSINESS_ANALYST":"BBA or B.Com.","CA_ELECTRICIAN":"ITI Electrician trade.","CA_FITTER":"ITI Fitter trade.","CA_WELDER":"ITI Welder trade.",
 "CA_MOTOR_MECHANIC":"ITI Mechanic Motor Vehicle trade.","CA_RAC_TECH":"ITI Refrigeration and Air Conditioning trade.","CA_COMPUTER_OPERATOR":"ITI Computer Operator and Programming Assistant (COPA) trade.",
 "CA_DIPLOMA_MECH":"Diploma in Mechanical Engineering (polytechnic).","CA_DIPLOMA_CIVIL":"Diploma in Civil Engineering (polytechnic).","CA_DIPLOMA_ELEC":"Diploma in Electrical and Electronics Engineering (polytechnic).",
}
EXL = "Check the official website for this year's dates."
# Texts of "Admission" (marks-based) and "Entrance exam" / "Selection exam" steps, by exam id. Never "prepare for" in an admission text.
ADM = {
 "EX_TNEA":"Apply through TNEA counselling. There is no entrance exam: seats are given on your 12th marks.",
 "EX_TNAU_ADM":"Apply to Tamil Nadu Agricultural University (TNAU). It admits students on 12th marks, with no entrance exam. Read its admission notice for the subjects it asks for.",
 "EX_ITI_ADM":"Apply for a seat through Tamil Nadu ITI admission. Seats go by marks, with no entrance exam. Most trades need a 10th pass.",
 "EX_POLY_ADM":"Apply to a Tamil Nadu polytechnic college. Seats go by marks, with no entrance exam. After 12th you can also join the diploma directly in the second year.",
}
EXAM = {
 "EX_NEET_UG":"Prepare for NEET (UG). It tests Physics, Chemistry and Biology.",
 "EX_NATA":"Prepare for NATA, which tests drawing, aesthetic sense and general aptitude. JEE Main Paper 2 is another way into B.Arch.",
 "EX_CLAT_UG":"Prepare for CLAT (UG) if you want a National Law University. It tests English, current affairs, legal reasoning, logical reasoning and quantitative techniques.",
 "EX_CA_FOUNDATION":"Register with ICAI and prepare for the CA Foundation. It tests accounting, business laws, quantitative aptitude and economics.",
 "EX_CSEET":"Prepare for CSEET, the Company Secretary entry test run by ICSI. It tests business communication, legal aptitude, economics and current affairs.",
 "EX_NDA":"Prepare for the NDA and Naval Academy exam from UPSC. It tests Mathematics and general ability. The Air Force and Navy wings need Physics and Mathematics.",
 "EX_CUET_UG":"Prepare for CUET (UG) if the universities you want use it. Many other colleges admit on 12th marks, so read each college's admission notice.",
 "EX_IBPS_PO":"Prepare for the IBPS PO/MT exam. It tests English, quantitative aptitude, reasoning and general awareness. A degree in any subject is needed.",
 "EX_UPSC_CSE":"Prepare for the UPSC Civil Services Examination. It has general studies, an aptitude paper, one optional subject and an interview.",
 "EX_TNPSC":"Prepare for TNPSC Group 1 or Group 2 and 2A, depending on the post you want. Read the official notification for the syllabus and age rules.",
 "EX_TNUSRB_SI":"Prepare for the TNUSRB Sub-Inspector exam. It has a written test, physical tests and an interview. Read the official notice for physical standards and age rules.",
 "EX_TNTET":"Prepare for TN TET, the eligibility test for school teachers in Tamil Nadu. You take it after your B.Ed.",
 "MBA":"If you plan an MBA, prepare for CAT or TANCET in your last degree year.",
}
ENG_JEE = " JEE Main is a separate exam, needed only for national-level institutes."
ARMED_DURING = "Stay fit, build leadership and follow the officer training schedule."
