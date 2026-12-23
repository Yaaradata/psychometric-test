"use client";
import { useId, useState } from "react";
import { strings } from "@/lib/strings";

export type TimelineStep = { title: string; text: string; exam_dates?: boolean; exam_links?: ExamLink[] };
export type ExamLink = { name: string; url: string };

/** Dagger shown on every exam step; the one note sits at the foot of the report. Text nodes only, never HTML. */
export function ExamMark() {
  return (
    <>
      <span className="dag" aria-hidden="true"> †</span>
      <span className="vh"> {strings.report.footnoteSee}</span>
    </>
  );
}

/** Official websites, from approved KB rows. Only https addresses become links. The address is shown, so it also works on paper. */
export function ExamSites({ links }: { links: ExamLink[] }) {
  const ok = links.filter((l) => l.url.startsWith("https://"));
  if (!ok.length) return null;
  return (
    <ul className="sites">
      {ok.map((l) => (
        <li key={l.name}>
          <b>{l.name}</b>{" "}
          <a href={l.url} target="_blank" rel="noopener noreferrer">
            {l.url.replace(/^https:\/\/(www\.)?/, "").replace(/\/$/, "")}
            <span className="vh"> {strings.report.newTab}</span>
          </a>
        </li>
      ))}
    </ul>
  );
}

/** The steps sit on the brand line; each opens on tap. In print every step is shown open (CSS). */
export function Timeline({ steps, label, dir = "v" }: { steps: TimelineStep[]; label: string; dir?: "h" | "v" }) {
  const base = useId();
  const [open, setOpen] = useState<number | null>(null);
  return (
    <ol className={`track ${dir}`} style={{ "--n": steps.length } as React.CSSProperties} aria-label={label}>
      {steps.map((s, i) => {
        const on = open === i;
        const id = `${base}-${i}`;
        return (
          <li key={i} className={"stp" + (i === steps.length - 1 ? " last" : "")}>
            <button type="button" className="stbtn" aria-expanded={on} aria-controls={id} onClick={() => setOpen(on ? null : i)}>
              <span className="nd" aria-hidden="true" />
              <span className="tt">
                {s.title}
                {s.exam_dates ? <ExamMark /> : null}
                <span className="pm" aria-hidden="true" />
              </span>
            </button>
            <div id={id} className="detail" hidden={!on}>
              <p className="dt" aria-hidden="true">{s.title}</p>
              <p className="dx">
                {s.text}
                {s.exam_dates ? <ExamMark /> : null}
              </p>
              <ExamSites links={s.exam_links ?? []} />
            </div>
          </li>
        );
      })}
    </ol>
  );
}
