"use client";
import { useState } from "react";
import { strings } from "@/lib/strings";
import { fmt } from "@/lib/fmt";

/** Example report section for a made-up student; steps open on tap. */
export function ReportPreview() {
  const t = strings.preview;
  const [open, setOpen] = useState(-1);
  return (
    <section className="band" aria-labelledby="pvh">
      <div className="wrap">
        <p className="kicker">{t.kicker}</p>
        <h2 className="headline" id="pvh">
          {t.heading}
        </h2>
        <p className="fitrow">
          <b>{fmt(t.main, { title: t.mainTitle })}</b>
        </p>
        <ol className="track">
          {t.steps.map((s, i) => (
            <li key={s.title} className="stp">
              <button type="button" className="stbtn" aria-expanded={open === i} aria-controls={`pv-${i}`} onClick={() => setOpen(open === i ? -1 : i)}>
                {s.title}
              </button>
              <div id={`pv-${i}`} className="detail" hidden={open !== i}>
                <p>{s.text}</p>
              </div>
            </li>
          ))}
        </ol>
        <p className="caption hint">{t.hint}</p>
      </div>
    </section>
  );
}
