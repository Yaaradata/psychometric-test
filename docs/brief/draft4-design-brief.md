# Draft 4 brief: a real, responsive website in the YaaraLabs design system

19 Dec 2026 · from Usha

## Product data, not personas
Divya, Arjun, Meena, Karthik, Sneha, Priya and Karthi are made-up test students for checking the rules and running the demo. They are not product data. The real product ships with no student data: every student is anonymous and creates their own answers.

The product needs the full knowledge base: careers, courses, exams, pathway steps, skills, reality checks, nicknames, next actions and the safety lists. Usha is building these as complete CSV files for all 50 Release 1 careers, with an official source on every fact row. Quiz wording comes from `data/interest_items.csv` and `data/tie_breakers.csv` in this folder.

## What's wrong now
Draft 3 shows only a phone: the whole product sits in a fixed 390 × 844 frame on a dark background, so on a laptop it looks like a phone mock-up. Draft 4 must be a proper website that works on desktop, tablet and phone.

## What must not change
Keep the engine, the KB data, the personas, the self-check and demo mode exactly as they are. Only the presentation layer changes. After the redesign the self-check must give the same results as draft 3, including the same report fingerprints.

## 1. Layout
- Remove the phone frame (`#phone`), the dark page background and the fixed height. The site fills the browser.
- Breakpoints: mobile < 640px; tablet 640–1023px; desktop ≥ 1024px.
- Test at 360, 390, 768, 1024, 1280 and 1440px. No sideways scrolling, even at 320px.
- Grid: 12 columns, content up to 1200px. Side margins 16 / 32 / 48px (mobile / tablet / desktop). Gutters 16px mobile, 24px desktop.
- Header (all pages): YaaraLabs lockup left; "Start" and "I have a code" right. Mobile: mark only plus "Start".
- Footer: wordmark, privacy line "No name or phone needed", and yaaralabs.ai.

## 2. Pages
- **Home:** hero (kicker, headline, lead, Start button, signal motif right on desktop / below on mobile); "How it works" (3 steps joined by the signal line); "Who it's for" (studying 12th, finished 12th; college as "Coming in Release 2"); "What you get" (preview of the 7-part report); "Why you can trust it" (facts checked by our team, no personal data, no colleges or fees).
- **Chat:** desktop: conversation in a centred column up to 680px, "How it decided" panel as a 360px right rail in demo mode. Mobile: panel becomes a bottom drawer opened by a "How it decided" button; text box and answer buttons fixed at the bottom.
- **Check your answers, quiz, tie-breaker, reality check:** one centred card up to 640px on every size, large tap targets.
- **Report:** desktop: reading column up to 760px, sticky left contents list (the 7 parts), "How it decided" rail right in demo mode. Mobile: one column, parts as sections. Clean A4 print layout.
- **Resume code, distress, error screens:** centred, up to 560px.
- **Team screen:** desktop-first table (career, source, status, opened, actions); stacked cards on mobile.

## 3. Design system: use the tokens, never pick by eye
Colours:
| Token | Hex | Use |
|---|---|---|
| paper | #FBF9FD | page background |
| surface-white | #FFFFFF | cards |
| tile-lavender | #F4EDFB | panels, score tiles |
| hairline | #E3DCEB | rules, borders |
| ink | #1A0F24 | headings, key text |
| ink-body | #4A3D58 | body text |
| ink-muted | #7A6F88 | small labels; never on lavender |
| signal-purple | #9333EA | the only accent: kickers, primary buttons, selected answer, links, focus rings, signal line, top interest bar |

Pink and blue appear only inside the logo and motif, never in text, buttons or charts.

Fonts (Google Fonts): Instrument Serif for page headlines and big numbers; Hanken Grotesk for everything else; JetBrains Mono for small labels ("Question 3 of up to 12", step numbers, resume code).

Type scale, desktop / mobile px: display 64/40 · headline 40/30 · lead 20/18 · body 17/16 (never under 16) · caption 14 · kicker 13, caps, 0.2em tracking, purple · label 13 mono.

Headline style: the conclusion in ink, at most one italic phrase in purple, e.g. "Find your next step, *one honest step at a time*."

Spacing: 8, 16, 24, 32, 48, 64, 96px only. Sections: 96px padding desktop, 48px mobile.

Shape: square corners everywhere except lavender tiles (12px), small answer chips (4px) and outline pills for tags. No shadows, gradients, glows, left-border accent cards or emoji. Replace ✎ with an "Edit" text button and ★ with a "Top area" label.

Logo: use the YaaraLabs logo files or the design system's inline SVG; lockup in the header; mark alone on mobile and as the 32px favicon. Never redraw or recolour.

Signal motif: once, on the home hero only. Signal line: joins the "How it works" steps, and the main pathway steps in the report (open nodes for steps, filled node for the first job).

## 4. Components
- Buttons: primary = purple fill, white text; secondary = ink outline; all square, at least 48px tall.
- Answer options: unselected = white surface, hairline border; selected = purple border, lavender fill.
- Interest scores: horizontal bars; top area purple, the rest ink-body on hairline, numbers labelled directly.
- Fit badge (Strong / Partial / Low): purple outline pill, text in words. No red or green.
- Distress screen: calm and plain, paper background, no warning colours. Helpline stays the `HELPLINE` constant.
- Focus: 2px purple outline on every interactive element. WCAG 2.1 AA throughout.

## 5. Words
Sentence case everywhere, no exclamation marks ("Thanks!" → "Thanks."). Don't use: unlock, empower, transform, leverage, journey, seamless, cutting-edge, game-changing. English only.

## 6. Done means
- No phone frame on any screen: a website on a laptop, a mobile site on a phone.
- Every screen passes at all 6 widths, with no sideways scrolling and no text under 16px except labels and captions.
- Only design-system colours and fonts; purple the only accent; no emoji, shadows or gradients.
- Self-check gives the same results as draft 3, including the same report fingerprints.
- The report prints cleanly on A4.
- Demo mode, Alt+Shift+R and the presenter panel still work on desktop; the panel works as a drawer on mobile.

Note: the light design system (lavender-white, dark purple, one purple accent) is used because it is the newer official brand, not the dark #1c1c1c / lime theme used on other products.
