"use client";
import { useEffect, useRef, useState } from "react";
import { strings } from "@/lib/strings";
import type { SessionGateway, SessionView } from "@/lib/session-client";

const MAX_TEXT = 500;
type Line = { who: "bot" | "me"; text: string };
type Option = { value: string; label: string };

const fmt = (s: string, v: Record<string, string | number>) => s.replace(/\{(\w+)\}/g, (_, k) => String(v[k]));

function Mark() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d="M4 3l8 10 8-10M12 13v8" fill="none" stroke="#9333EA" strokeWidth="2.5" />
    </svg>
  );
}

function botLines(v: SessionView): Line[] {
  const out: Line[] = (v.messages ?? []).map((m) => ({ who: "bot", text: m.text }));
  if (v.step.text) out.push({ who: "bot", text: v.step.text });
  return out;
}

/** Renders SessionView only: no flow logic here. Text is always rendered as text, never HTML. */
export function Chat({ gateway, initial }: { gateway: SessionGateway; initial: SessionView }) {
  const t = strings.chat;
  const [view, setView] = useState(initial);
  const [lines, setLines] = useState<Line[]>(() => botLines(initial));
  const [seq, setSeq] = useState(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [typing, setTyping] = useState(false);
  const [text, setText] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const endRef = useRef<HTMLDivElement>(null);

  const step = view.step;
  const options: Option[] = step.options ?? [];
  // A text-only step (e.g. the "Other" box) has no buttons, so the box is open from the start.
  const textOpen = !!step.allow_text && (typing || options.length === 0);
  const tooLong = text.length > MAX_TEXT;

  useEffect(() => { endRef.current?.scrollIntoView?.({ block: "end" }); }, [lines]);

  async function send(req: { input: "tap" | "text" | "skip"; value?: string | string[]; text?: string }, shown: string) {
    if (busy) return;
    setBusy(true);
    setError(false);
    try {
      const next = await gateway.submitAnswer({ client_seq: seq, slot: step.slot ?? "", ...req });
      setSeq(seq + 1);
      setLines((l) => [...l, { who: "me", text: shown }, ...botLines(next)]);
      setView(next);
      setText("");
      setPicked([]);
      setTyping(false);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  const label = (v: string) => options.find((o) => o.value === v)?.label ?? v;
  const n = view.progress.questions_used;
  const stepNo = Math.min(5, Math.max(1, Math.ceil((n / view.progress.max_questions) * 5)));

  return (
    <main id="main" className="wrap l-chat">
      <div id="hdr">
        <div className="r">
          <span className="lab label">{n ? fmt(t.progress, { n, max: view.progress.max_questions }) : t.progressNone}</span>
          <ol className="path5" aria-label={t.path}>
            {[1, 2, 3, 4, 5].map((i) => (
              <li key={i} className={i < stepNo ? "done" : i === stepNo ? "cur" : ""} aria-current={i === stepNo ? "step" : undefined}>
                <span className="d" />
                <span className="vh">{fmt(t.pathStep, { n: i })}</span>
              </li>
            ))}
          </ol>
        </div>
      </div>
      <div id="col" role="log" aria-live="polite">
        {lines.map((l, i) =>
          l.who === "bot" ? (
            <div key={i} className={`msg bot new${i > 0 && lines[i - 1].who === "bot" ? " cont" : ""}`}>
              <span className="mk"><Mark /></span>
              <span>{l.text}</span>
            </div>
          ) : (
            <div key={i} className="msg me new">{l.text}</div>
          ),
        )}
        <div ref={endRef} />
      </div>
      <div id="dock">
        {options.length > 0 && (
          <div className="opts stepwrap" role="group" aria-label={step.text}>
            {options.map((o) => {
              const sel = picked.includes(o.value);
              return (
                <button
                  key={o.value}
                  type="button"
                  className={`opt${sel ? " sel" : ""}`}
                  disabled={busy}
                  aria-pressed={step.multi ? sel : undefined}
                  onClick={() => {
                    if (step.multi) {
                      const max = step.max_select ?? options.length;
                      setPicked((p) => (p.includes(o.value) ? p.filter((x) => x !== o.value) : p.length < max ? [...p, o.value] : p));
                    } else void send({ input: "tap", value: o.value }, o.label);
                  }}
                >
                  {o.label}
                </button>
              );
            })}
          </div>
        )}
        {step.multi && picked.length > 0 && (
          <button type="button" className="btn block" disabled={busy} onClick={() => void send({ input: "tap", value: picked }, picked.map(label).join(", "))}>
            {t.done}
          </button>
        )}
        {step.allow_text && !textOpen && (
          <div className="typer">
            <button type="button" className="btn link" onClick={() => setTyping(true)}>{t.typeInstead}</button>
          </div>
        )}
        {textOpen && (
          <form
            className="typer"
            onSubmit={(e) => {
              e.preventDefault();
              const v = text.trim();
              if (v && !tooLong) void send({ input: "text", text: v }, v);
            }}
          >
            <div className="irow">
              <input
                type="text"
                autoFocus
                autoComplete="off"
                value={text}
                aria-label={options.length ? t.typeLabel : t.otherLabel}
                placeholder={options.length ? t.typePlaceholder : t.otherLabel}
                aria-invalid={tooLong}
                onChange={(e) => setText(e.target.value)}
              />
              <button type="submit" className="btn" disabled={busy || tooLong || !text.trim()}>{t.send}</button>
            </div>
            {tooLong && <p className="caption" role="alert">{t.tooLong}</p>}
          </form>
        )}
        {step.allow_skip && (
          <div className="opts typer">
            <button type="button" className="opt skip" disabled={busy} onClick={() => void send({ input: "skip" }, t.skip)}>{t.skip}</button>
          </div>
        )}
        {error && <p className="caption" role="alert">{t.sendFailed}</p>}
      </div>
    </main>
  );
}
