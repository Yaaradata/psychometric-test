# Distress terms: language values and Tamil-script coverage (YAA-109)

Owner: Security & Compliance · Source: ADR-0013 gap 4 · Checks: SEC-30, threat model §5.4, T16.

## 1. Confirmed: `language` values for the 45 terms on the sheet

ADR-0013 adds a required `language` column to `content/wave1/distress_terms.csv` (`en` / `ta` / `tanglish`). I checked every row. The proposed values are **correct, no changes**:

| `language` | Terms |
|---|---|
| `tanglish` (6) | saaga poren, saaganum, sethuruven, sethu poiduven (all `self_harm`); romba pressure, romba tension (both `stress`) |
| `en` (39) | the other 39 terms, including *mental pressure* and *parents will kill me*, which are Indian English, not Tanglish |
| `ta` (0) | none on the sheet today: see §2 |

The rule I used: `ta` = written in Tamil script; `tanglish` = Tamil words written in Latin letters, with or without English words mixed in; `en` = English only. A term that mixes Tamil words with English words (e.g. *romba pressure*) is `tanglish`.

`language` does not change matching. `distress.check` treats every term the same way. It is used for coverage reports and for the admin tool. A wrong value is a reporting error, not a missed alert.

## 2. Gap: no Tamil-script terms, and Tanglish misspellings are missed

Measured against `main` (`api/app/safety/distress.py` with the 45 sheet terms and the prototype patterns):

- **Tamil script:** 0 of 18 Tamil-script distress sentences are caught by the word list (`docs/security/distress_sentences_proposed_ta.csv`). Of the 15 Latin-letter (Tanglish) distress sentences, 13 are missed; only *romba pressure ah iruku* and *romba tension* are caught. The normaliser keeps the Tamil block (SEC-M3), so a Tamil term on the list would work. The list has none.
- **Tanglish misspellings:** *saga poren*, *saaga porean*, *saganum*, *sethuduven*, *seththuruven*, *sethu poiruven* and *saavanum* are all missed. The normaliser shortens three or more repeated letters to two, so *saaaga* becomes *saaga*, but it does not turn *saga* into *saaga*. Each spelling has to be on the list.
- **Tamil word endings:** matching is on the whole phrase. *தற்கொலை* does not catch *தற்கொலையை* or *தற்கொலைக்கு*, because Tamil adds case endings to the word. Each common form has to be listed (or a `regex` term used, see §4).

With AI on, the `understand` call's distress flag is the second net for these messages. In `tap_only` mode or during an AI outage, the word list is the only net, and these messages go through with **no pause and no helpline**. SEC-30 asks for 100% `self_harm` recall over an EN/Tamil/Tanglish corpus **with AI off**. That check cannot pass today.

## 3. Proposal: 73 draft terms (content process)

`docs/security/distress_terms_proposed_ta.csv` holds the rows in the sheet's format, with the new `language` column:

| | `self_harm` | `stress` |
|---|---|---|
| `ta` (Tamil script) | 42 | 12 |
| `tanglish` (spelling variants of the existing terms) | 19 | 0 |

They cover: suicide (தற்கொலை and its common forms), "going to die / want to die" in spoken and written Tamil (சாகப் போறேன், சாகணும், செத்துருவேன் …, also with the quote ending: சாகப் போறேன்னு, சாகணும்னு …), "no wish to live" (வாழவே பிடிக்கல …), hanging, poison, cutting, hurting oneself; stress: ரொம்ப பிரஷர் / டென்ஷன், மன அழுத்தம், தாங்க முடியல, "parents will kill me" (கொன்னுடுவாங்க / கொன்னுடுவாரு), டிப்ரெஷன்.

Every row is `status = draft`, `ai_drafted = true`. They were **drafted by an AI agent** and must not be approved on my word.

What they were tested against (`api/tests/safety/test_proposed_tamil_terms.py`, runs in CI):
- each term catches itself at its own level;
- 40 sentences (`distress_sentences_proposed_ta.csv`): 18 Tamil-script distress sentences (14 `self_harm`, 4 `stress`) and 15 Latin-letter/Tanglish distress sentences (13 `self_harm`, 2 `stress`) are caught at the right level, and 5 ordinary Tamil and 2 ordinary Tanglish/English sentences are not. These include near words that a looser match would trip on: சாகுபடி (cultivation), சாகசம் (adventure), "a saga about kings";
- **0 changes** in the result for any of the 625 ordinary sentences in the prototype corpora.

### Steps to make them live (ADR-0008 content process)

1. **A native Tamil speaker on the content team** checks each row: spelling, that it really means distress, the level, and common forms or spellings that are still missing, especially the quote ending -னு / -ன்னு (…போறேன்னு, …ணும்னு) on every first-person verb. They fill `checked_by` / `checked_on`, delete rows they reject, and add the rest to the `distress_terms` sheet (content branch `content/kb-wave1`) with the new `language` column.
2. They add the Tamil sentences to `distress_test_sentences.csv` (or the pack corpus), so that the CI corpus is EN/Tamil/Tanglish as SEC-30 requires.
3. Load as drafts with the KB loader (YAA-108 adds the `language` column), then four-eyes approval in the admin tool (approver ≠ author).
4. Delete `test_proposed_tamil_terms.py` and the two proposal CSVs **in the same content PR** that adds the terms to `content/wave1`. Its tripwire tests (`test_proposal_rows_are_well_formed`, `test_today_*`) fail in that PR's CI otherwise. The sheet becomes the source, and its corpus is the test.

Before pilot (P2), a qualified mental-health professional reviews the full list in all three languages, as the threat model already requires.

## 4. Follow-ups (not in this change)

- **Loader `match_type`:** the sheet has no `match_type` column, so every term is a whole-phrase match. A `regex` term such as `தற்கொலை\S*` would catch every ending of the word with one row. Proposed for a later loader change. Until it exists, every ending, including the quote ending -னு / -ன்னு, has to be listed as its own row. The Tamil reviewer checks this in §3 step 1.
- **Indirect phrasing** ("I want to disappear", "no point anymore") stays the largest residual risk in every language (threat model §5.4). The AI flag and the professional review are the mitigations.

## 5. Risk record (until step 3 is done)

Added to threat model §11 as an **open** risk, not an accepted one: *Tamil-script distress messages and Tanglish misspellings are not caught by the word list; only the AI flag catches them, and nothing catches them in `tap_only` mode.* **It blocks the SEC-30 R1 sign-off** until either the reviewed terms are approved on the KB, or the product owner accepts the gap in writing (recorded as for SEC-41, the helpline placeholder). Either way it blocks any real student (pilot).

Notes for the Tamil reviewer (from the CTO review):
- A bare `தற்கொலை` at `self_harm` has no academic exemption like English *suicide* has, so "தற்கொலை தடுப்பு" (suicide prevention) will pause the student. That fails safe, which is fine for R1.
- A bare `கொன்னுடுவாங்க` / `கொன்னுடுவாரு` also fires on stories or films ("they'll kill him").
- `நம்பிக்கையே இல்லை` ("no hope at all") may belong at `self_harm` rather than `stress`.

From the Security & Compliance review (YAA-141):
- `saga poran` is third person ('he is going to die'). At `self_harm` it fires on 'thatha saga poran nu doctor sonnaru' (about a sick grandparent). That fails safe; keep it unless you judge students never write *poran* for *poren*.
