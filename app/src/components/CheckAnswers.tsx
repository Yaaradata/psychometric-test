"use client";
import { useState } from "react";
import { strings } from "@/lib/strings";
import type { components } from "@/lib/api-types";

type Step = components["schemas"]["Step"];
type Row = NonNullable<Step["summary"]>[number];

export interface ConfirmApi {
  edit: (slot: string, value: string | string[]) => Promise<Step>;
  pickIdea: (id: string) => Promise<Step>;
  done: () => Promise<Step>;
}

const GROUPS = ["about_you", "your_idea", "your_plans"] as const;

/** S4. Shows what the API sends; flow, groups, choices and exclusions all come from the step. */
export function CheckAnswers({ step: first, api, onNext }: { step: Step; api: ConfirmApi; onNext?: (step: Step) => void }) {
  const t = strings.check;
  const [step, setStep] = useState(first);
  const [editing, setEditing] = useState<string | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const rows = step.summary ?? [];
  const titles = { about_you: t.aboutYou, your_idea: t.yourIdea, your_plans: t.yourPlans };

  async function run(p: Promise<Step>) {
    setBusy(true);
    setFailed(false);
    try {
      setStep(await p);
      setEditing(null);
      setPicked([]);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }
  async function finish() {
    setBusy(true);
    setFailed(false);
    try {
      const next = await api.done();
      onNext?.(next);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  function editor(r: Row) {
    const opts = r.options ?? [];
    const max = r.max_select ?? 1;
    return (
      <div className="editor" role="group" aria-label={[t.changePrefix, r.label].join(" ")}>
        <div className="opts">
          {opts.map((o) =>
            r.multi ? (
              <button type="button" key={o.value} className={`chip${picked.includes(o.value) ? " sel" : ""}`}
                aria-pressed={picked.includes(o.value)} disabled={busy}
                onClick={() => setPicked((p) => (p.includes(o.value) ? p.filter((x) => x !== o.value) : p.length < max ? [...p, o.value] : p))}>
                {o.label}
              </button>
            ) : (
              <button type="button" key={o.value} className="chip" disabled={busy} onClick={() => run(api.edit(r.slot, o.value))}>
                {o.label}
              </button>
            ),
          )}
        </div>
        {r.multi && picked.length > 0 && (
          <button type="button" className="btn block" disabled={busy} onClick={() => run(api.edit(r.slot, picked))}>
            {t.save}
          </button>
        )}
      </div>
    );
  }

  return (
    <main id="main" className="wrap check">
      <h1 className="headline">{t.title}</h1>
      <p className="lead">{t.lead}</p>
      {GROUPS.map((g) => {
        const list = rows.filter((r) => (r.group ?? "about_you") === g);
        if (!list.length) return null;
        return (
          <section className="grp" key={g} aria-label={titles[g]}>
            <h2 className="kicker">{titles[g]}</h2>
            {list.map((r) => (
              <div className="ans-wrap" key={r.slot}>
                <div className="ans" id={`ans-${r.slot}`}>
                  <p className="label">{r.label}</p>
                  <div className="opts">
                    {(r.chips?.length ? r.chips : [r.value_label || t.notSure]).map((c) => (
                      <button type="button" key={c} className="chipx" disabled={!r.editable}
                        aria-label={[r.label, c, t.tapToChange].join(", ")} aria-expanded={editing === r.slot}
                        onClick={() => { setPicked(r.values ?? []); setEditing(editing === r.slot || !r.options?.length ? null : r.slot); }}>
                        {c}
                      </button>
                    ))}
                  </div>
                </div>
                {editing === r.slot && editor(r)}
              </div>
            ))}
            {g === "your_idea" && (step.idea_choices?.length ?? 0) > 0 && (
              <div className="ans wide">
                <p className="label">{t.ideaWhich}</p>
                <div className="opts" role="group">
                  {step.idea_choices!.map((o) => (
                    <button type="button" key={o.value} className="chip" disabled={busy} onClick={() => run(api.pickIdea(o.value))}>
                      {o.label}
                    </button>
                  ))}
                  <button type="button" className="chip" disabled={busy} onClick={() => run(api.pickIdea("none"))}>
                    {t.ideaNone}
                  </button>
                </div>
              </div>
            )}
          </section>
        );
      })}
      {failed && <p role="alert" className="error">{t.error}</p>}
      <div className="actions looks-right">
        <button type="button" className="btn block" disabled={busy} onClick={finish}>
          {t.looksRight}
        </button>
      </div>
    </main>
  );
}
