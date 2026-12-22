"use client";
import { useState } from "react";
import { strings } from "@/lib/strings";
import { fmt } from "@/lib/fmt";

/** Three dots; each opens a short panel. */
export function HowItWorks() {
  const t = strings.how;
  const [open, setOpen] = useState(-1);
  const step = open >= 0 ? t.steps[open] : null;
  return (
    <section className="band" aria-labelledby="hiwh">
      <div className="wrap">
        <p className="kicker">{t.label}</p>
        <h2 className="headline" id="hiwh">
          {t.heading}
        </h2>
        <div className="hiw" role="group" aria-label={t.label}>
          {t.steps.map((s, i) => (
            <button
              key={s.n}
              type="button"
              className="dotbtn"
              aria-expanded={open === i}
              aria-controls="howpanel"
              aria-label={fmt(t.dotLabel, { n: i + 1, title: s.title })}
              onClick={() => setOpen(open === i ? -1 : i)}
            >
              <i />
            </button>
          ))}
        </div>
        <div id="howpanel" hidden={!step}>
          {step && (
            <>
              <p className="label">{`${t.label} · ${t.stepWord} ${step.n}`}</p>
              <h3 className="h3">{step.title}</h3>
              <p>{step.text}</p>
            </>
          )}
        </div>
      </div>
    </section>
  );
}
