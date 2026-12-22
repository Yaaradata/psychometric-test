# Definition of Done

A change is done only when all of these hold. Passing unit tests and fake-API tests is not enough:
they all passed while the real app was broken at the first tap (YAA-192).

1. Reviewed and merged by PR; unit and contract tests green for the area touched.
2. **The `e2e / journey` check is green.** It runs the whole student journey in a real browser
   (Chromium) against the real docker compose stack (db, migrate, api, web; only the AI gateway is
   faked): landing, Start, chat, check your answers, quiz, report; distress pause and resume;
   resume with a code; admin login and a KB draft approved by a second person.
3. The journey is not skipped. While YAA-189/YAA-192 are open the student-run and distress specs skip
   themselves (`test.fixme`); once they land, set `E2E_STRICT=1` in `.github/workflows/e2e.yml` so a skip is a
   failure. No `test.fixme` hides a known gap in that journey. A fixme is allowed only with an open task
   that names it, and the task is not Done while the fixme stays.
4. A new screen or step in the journey adds or updates its e2e spec in the same PR (`e2e/tests/`).
5. Docs and strings updated; no secrets in the diff.

`e2e / journey` is a required status check on `main` (no path filter, so it always reports).
Run it locally: `docker compose -f docker-compose.yml -f e2e/docker-compose.e2e.yml --profile app up -d --build --wait`,
then `cd e2e && npm ci && npx playwright install chromium && E2E_ADMIN_PASSWORD=... npm test`
(seed the admin accounts first with `e2e/seed_admins.py`, see `.github/workflows/e2e.yml`).
