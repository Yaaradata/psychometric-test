"""Fixed plain-words vocabulary for the template's `*_words` slots.

These map fixed codes (stage, group, idea source, slot names) to short phrases so the approved
`report_template` sentences read well. They are code constants, not KB facts: no career, exam,
course, date or number appears here. Content team: review the wording with the template rows.
"""

from __future__ import annotations

STAGE_WORDS = {
    "studying_12th": "a student in Class 12",
    "finished_12th": "a student who has finished Class 12",
}

GROUP_WORDS = {
    "maths_bio": "studying Maths and Biology",
    "maths_cs": "studying Maths and Computer Science",
    "pure_sci_bio": "studying Science with Biology",
    "commerce": "studying Commerce",
    "arts": "studying Arts",
    "vocational": "in a vocational group",
    "other": "in another group",
}

SOURCE_WORDS = {
    "own_interest": ", an idea of your own",
    "family": ", an idea that came from your family",
    "friends": ", an idea that came from friends",
    "teacher": ", an idea that came from a teacher",
    "media": ", an idea you came across in the media",
    "salary": ", an idea that came from what people earn",
}

# Concern codes from the builder (spec 6.4) in plain words.
CONCERN_TEXT = {
    "long_study": "the study route is long",
    "earn_soon_conflict": "it takes a while before you start earning",
    "hard_subject_in_exam": "a subject you find hard is tested in the entrance exam",
    "high_competition": "many students compete for the places",
    "marks_not_enough": "marks may make some routes harder",
}

# Slot names (profile field) in plain words, for "we didn't get answers about ...".
SLOT_WORDS = {
    "education.marks_band": "your marks",
    "education.score_band": "your degree score",
    "idea.source": "where your idea came from",
    "idea.confidence": "how sure you are",
    "subjects.liked": "the subjects you like",
    "subjects.hard": "the subjects you find hard",
    "exams": "the exams you are preparing for",
    "worries": "your worries",
    "constraints.study_years": "how long you can study",
    "constraints.earn_soon": "how soon you want to earn",
}

# Interest area names (interest_areas sheet), used when the caller gives no labels.
AREA_LABELS = {
    "BLD": "Build and fix",
    "COD": "Code and data",
    "SCI": "Discover and test",
    "HLT": "Heal and care",
    "PPL": "Teach and support",
    "CRT": "Create and design",
    "BIZ": "Lead and sell",
    "NUM": "Organise and account",
    "GOV": "Serve and protect",
    "NAT": "Grow and nature",
}


def join_words(items: list[str]) -> str:
    """["a", "b", "c"] -> "a, b and c"."""
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]
