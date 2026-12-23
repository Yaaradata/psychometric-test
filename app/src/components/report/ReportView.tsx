"use client";
import { useState } from "react";
import type { Report, ReportApi, SessionView } from "@/lib/report-api";
import { strings } from "@/lib/strings";
import { CodeDialog } from "./CodeDialog";
import { RatingTaps } from "./RatingTaps";
import { ExamMark, Timeline } from "./Timeline";

const P = ({ text }: { text: string }) => <p>{text}</p>;

/** S9. Every string from the API is rendered as a text node, never as HTML. */
export function ReportView({ report, api, onNudge }: { report: Report; api: ReportApi; onNudge?: (view: SessionView) => void }) {
  const t = strings.report;
  const [codeOpen, setCodeOpen] = useState(false);
  const [nudgeError, setNudgeError] = useState(false);
  const { parts, pathways } = report;
  const main = pathways?.main;
  const alts = pathways?.alternatives ?? [];
  const anyExam = [main, ...alts].some((p) => p?.steps.some((s) => s.exam_dates));
  const startNudge = async () => {
    setNudgeError(false);
    try {
      onNudge?.(await api.nudge());
    } catch {
      setNudgeError(true);
    }
  };
  // TODO(BE8): pick compare facts by a step kind from the API; matching English titles breaks with other wording or languages.
  const facts = (steps: NonNullable<typeof main>["steps"]) =>
    steps.filter((s) => s.exam_dates || /course|job/i.test(s.title)).map((s) => (
      <div key={s.title}>
        <dt className="label">{s.title}</dt>
        <dd>{s.text}{s.exam_dates ? <ExamMark /> : null}</dd>
      </div>
    ));
  return (
    <main id="main" className="wrap l-report">
      <div className="rep">
        <section className="hl" aria-label={t.headline}>
          <div>
            <p className="kicker">{t.label}</p>
            <h1 className="display">{t.mainIs} <em>{main?.title ?? parts.part1.title}</em></h1>
            <P text={parts.part1.text} />
            <div className="actions noprint">
              <button type="button" className="btn" onClick={() => window.print()}>{t.savePdf}</button>
              <button type="button" className="btn ghost" onClick={() => setCodeOpen(true)}>{t.yourCode}</button>
            </div>
          </div>
          <aside className="others" aria-labelledby="oth">
            <h2 id="oth" className="kicker">{t.others}</h2>
            <ul>
              {alts.map((a, i) => (
                <li key={a.career_id}><a href={`#alt-${i}`}><b>{a.title}</b><span className="caption">{a.area}</span></a></li>
              ))}
            </ul>
          </aside>
        </section>

        <section id="main-path" aria-labelledby="main-h">
          <h2 id="main-h">{t.mainTitle}</h2>
          <div className="partbody">
            <P text={parts.part4.text} />
            {main ? <Timeline steps={main.steps} label={t.mainTitle} dir="h" /> : null}
            <p className="caption hint">{t.tapHint}</p>
          </div>
        </section>

        <section id="compare" aria-labelledby="compare-h">
          <h2 id="compare-h">{t.compareTitle}</h2>
          <P text={parts.part5.text} />
          {main ? (
            <div className="cmp">
              {[main, ...alts].map((p, i) => (
                <div key={p.career_id} id={i === 0 ? "main-col" : `alt-${i - 1}`} className={i === 0 ? "main" : undefined}>
                  <p className="kicker">{i === 0 ? t.mainTag : `${t.otherTag} ${i}`}</p>
                  <h3 className="h3">{p.title}</h3>
                  <p className="caption area">{p.area}</p>
                  <dl className="cmp-facts">{facts(p.steps)}</dl>
                  {i === 0 ? <p className="noprint"><a href="#main-path">{t.seeTimeline}</a></p> : <Timeline steps={p.steps} label={p.title} />}
                </div>
              ))}
            </div>
          ) : null}
        </section>

        {parts.part3 ? (
          <section id="idea" aria-labelledby="idea-h"><h2 id="idea-h">{t.ideaTitle}</h2><P text={parts.part3.text} /></section>
        ) : null}

        <section id="enjoy" aria-labelledby="enjoy-h">
          <h2 id="enjoy-h">{t.enjoyTitle}</h2>
          <div className="partbody">
            {(report.interest_scores ?? []).filter((x) => x.score > 0).map((x, i) => (
              <div key={x.area} className={"sc" + (i === 0 ? " top" : "")}>
                <b>{x.name}{i === 0 ? <span className="tag">{t.topArea}</span> : null}</b>
                <div className="bar" aria-hidden="true"><i style={{ width: `${x.score}%` }} /></div>
                <span className="v">{x.score}</span>
              </div>
            ))}
            <P text={parts.part2.text} />
          </div>
        </section>

        <section id="next" aria-labelledby="next-h"><h2 id="next-h">{t.nextTitle}</h2><P text={parts.part6.text} /></section>
        <section id="talk" aria-labelledby="talk-h"><h2 id="talk-h">{t.talkTitle}</h2><P text={parts.part7.text} /></section>

        {report.questions.length ? (
          <section id="part-q" aria-labelledby="q-h">
            <h2 id="q-h">{t.questionsTitle}</h2>
            <ul className="plist">{report.questions.map((q, i) => <li key={i}>{q}</li>)}</ul>
          </section>
        ) : null}

        <div className="foots">
          {anyExam ? <p id="fn"><span className="dag" aria-hidden="true">† </span>{t.examFootnote}</p> : null}
          {pathways?.exam_sites?.length ? (
            <div className="sites">
              <p className="label">{t.examSites}</p>
              <ul className="plist">
                {pathways.exam_sites.map((s) => (
                  <li key={s.url}>
                    {s.name}: <a href={s.url} target="_blank" rel="noopener noreferrer">{s.url.replace(/^https:\/\//, "").replace(/\/$/, "")}</a>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          <p className="caption">{t.factsNote}</p>
        </div>
      </div>

      {report.nudge ? (
        <div className="stack rule noprint nudge" role="region" aria-label={t.nudgeButton}>
          <p>{t.nudgeText}</p>
          <button type="button" className="btn ghost" onClick={startNudge}>{t.nudgeButton}</button>
          {nudgeError ? <p className="caption" role="alert">{t.nudgeFailed}</p> : null}
        </div>
      ) : null}

      <div className="stack rule noprint">
        <RatingTaps kind="sounds_like_you" question={t.soundsLike} initial={report.ratings.sounds_like_you} onRate={api.rate} />
        <RatingTaps kind="clarity_after" question={t.clarityAfter} initial={report.ratings.clarity_after} onRate={api.rate} />
      </div>
      <CodeDialog hint={report.resume_code_hint} open={codeOpen} onClose={() => setCodeOpen(false)} />
    </main>
  );
}
