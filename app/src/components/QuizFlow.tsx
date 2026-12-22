"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { strings } from "@/lib/strings";
import { loadQuizCached, type Quiz, type QuizAnswer, type QuizApi, type SessionView } from "@/lib/quiz-client";

type Option = { value: string; label: string };
type Phase = "loading" | "quiz" | "step" | "error" | "done";
type Props = {
  api: QuizApi;
  /** Pause before the picked option moves on, and the slide-out length (ms). Tests pass 0. */
  fillMs?: number;
  slideMs?: number;
  onDone?: (view: SessionView) => void;
  /** The session as the server sees it now: answers continue after its last_seq, from its current step. */
  start?: SessionView;
};

const t = strings.quiz;
const fmt = (s: string, v: Record<string, string | number>) => s.replace(/\{(\w+)\}/g, (_, k: string) => String(v[k]));
const reduced = () => typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
const wait = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** S5 quiz, S6 tie-breaker, S7 reality check. The server decides the flow; the client only shows the step it is given. */
export function QuizFlow({ api, fillMs = 140, slideMs = 160, onDone, start }: Props) {
  const [items, setItems] = useState<Quiz["items"]>([]);
  const [idx, setIdx] = useState(0);
  const [view, setView] = useState<SessionView | null>(null);
  const [phase, setPhase] = useState<Phase>("loading");
  const [picked, setPicked] = useState<string | null>(null);
  const [leaving, setLeaving] = useState(false);
  const [entering, setEntering] = useState(false);
  const [toast, setToast] = useState(false);
  const [sending, setSending] = useState(false);
  const busy = useRef(false);
  // ADR-0012: the chat and check screens already used numbers up to last_seq.
  const seq = useRef(start?.last_seq ?? 0);
  const pending = useRef<QuizAnswer[]>([]);
  // Latest state for the key handler and pick: always read the current card, never a stale closure.
  const cur = useRef({ idx: 0, items: [] as Quiz["items"], phase: "loading" as Phase, view: null as SessionView | null });
  cur.current.items = items;
  cur.current.phase = phase;
  cur.current.view = view;
  const chain = useRef<Promise<unknown>>(Promise.resolve());

  /** Answers go out in client_seq order, one batch at a time. A failed batch stays queued. */
  const flush = useCallback((): Promise<SessionView | null> => {
    const run = chain.current
      .catch(() => undefined)
      .then(async () => {
        if (!pending.current.length) return null;
        const batch = [...pending.current];
        const v = await api.submit(batch);
        pending.current.splice(0, batch.length);
        return v;
      });
    chain.current = run;
    return run;
  }, [api]);

  const show = useCallback(
    (v: SessionView | null) => {
      if (!v) return;
      const k = v.step.kind;
      if (k === "tie_breaker" || k === "reality_check") {
        setView(v);
        setPicked(null);
        setSending(false);
        setPhase("step");
      } else if (k !== "quiz_item") {
        setPhase("done");
        onDone?.(v);
      }
    },
    [onDone],
  );
  const settle = useCallback(() => {
    setSending(true);
    setPhase(cur.current.view ? "step" : "quiz");
    flush().then(show, () => {
      setSending(false);
      setPhase("error");
    });
  }, [flush, show]);

  useEffect(() => {
    let live = true;
    loadQuizCached(api).then(
      (q) => {
        if (!live) return;
        setItems(q.items);
        // Mid-quiz the server may already be on a tie-breaker, reality check or the report.
        if (start && start.state !== "QUIZ" && start.step.kind !== "quiz_item") return show(start);
        // Resume at the item the server expects next (answers before it are saved already).
        const at = start?.step.item_id ? q.items.findIndex((it) => it.item_id === start.step.item_id) : -1;
        if (at > 0) {
          cur.current.idx = at;
          setIdx(at);
        }
        setPhase("quiz");
      },
      () => live && setPhase("error"),
    );
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once; start is the view at page load
  }, [api]);

  const item = items[idx];
  const options = useMemo<Option[]>(
    () => (phase === "quiz" ? (item?.options ?? []) : phase === "step" ? ((view?.step.options as Option[]) ?? []) : []),
    [phase, item, view],
  );

  const pick = useCallback(
    async (value: string) => {
      if (busy.current) return;
      busy.current = true;
      setPicked(value);
      await wait(fillMs);
      const { phase: ph, items: its, idx: i, view: vw } = cur.current;
      if (ph === "quiz") {
        pending.current.push({ client_seq: ++seq.current, item_id: its[i].item_id, value: value as QuizAnswer["value"] });
        if (i + 1 < its.length) {
          void flush().catch(() => undefined); // offline: the answer stays queued and the quiz carries on
          if (!reduced()) {
            setLeaving(true);
            await wait(slideMs);
            setLeaving(false);
            setEntering(true);
          }
          cur.current.idx = i + 1; // update now so a quick next key press answers the next card
          setIdx(i + 1);
          setPicked(null);
        } else settle();
      } else if (vw) {
        pending.current.push({ client_seq: ++seq.current, item_id: vw.step.item_id ?? "", value: value as QuizAnswer["value"] });
        settle();
      }
      busy.current = false;
    },
    [fillMs, slideMs, flush, settle],
  );
  const pickRef = useRef(pick);
  pickRef.current = pick;

  const sendingRef = useRef(false);
  sendingRef.current = sending;
  // The key listener is attached once, on mount, and reads the current options from a ref. Re-attaching it
  // whenever the options changed left a gap (after the card was painted, before the effect ran) where a key was lost.
  const optionsRef = useRef(options);
  optionsRef.current = options;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || (e.target as HTMLElement | null)?.closest?.("input,textarea,select")) return;
      const o = optionsRef.current[Number(e.key) - 1];
      if (o && !sendingRef.current) void pickRef.current(o.value);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const pause = () => {
    void flush().catch(() => undefined);
    setToast(true);
    setTimeout(() => setToast(false), 2400);
  };

  if (phase === "loading") return <main id="main" className="wrap"><p className="lead" role="status">{t.loading}</p></main>;
  if (phase === "error")
    return (
      <main id="main" className="wrap narrow">
        <h1 className="headline">{t.netTitle}</h1>
        <p className="lead">{t.netBody}</p>
        <button className="btn" onClick={() => (items.length ? settle() : window.location.reload())}>{t.retry}</button>
      </main>
    );
  if (phase === "done")
    return <main id="main" className="wrap narrow"><h1 className="headline">{t.building}</h1><p className="lead">{t.buildingBody}</p></main>;

  const step = view?.step;
  const optionButtons = (cls: string, withKeys: boolean) => (
    <div className={cls} role="group">
      {options.map((o, n) => (
        <button key={o.value} type="button" className={"opt" + (picked === o.value ? " fill" : "")} onClick={() => void pick(o.value)} disabled={sending}>
          {withKeys && <span className="k label" aria-hidden="true">{n + 1}</span>}
          <span className="cap">{o.label}</span>
        </button>
      ))}
    </div>
  );

  if (phase === "step" && step) {
    const isTie = step.kind === "tie_breaker";
    return (
      <main id="main" className="wrap">
        <div className="qcard">
          <p className="kicker">{isTie ? t.tieKicker : fmt(t.rcKicker, { career: step.career_title ?? "" })}</p>
          <p className="vh">{fmt(isTie ? t.tieLabel : t.rcLabel, { n: step.step_no ?? 1, total: step.step_total ?? 1 })}</p>
          <h1 className="qstat">{step.text}</h1>
          {optionButtons(isTie ? "tbopts" : "qopts rc3", !isTie)}
        </div>
      </main>
    );
  }

  const total = items.length;
  const group = Math.ceil(total / 3);
  const kindTotal = items.filter((x) => x.kind === item.kind).length;
  const kindNo = items.slice(0, idx + 1).filter((x) => x.kind === item.kind).length;
  return (
    <main id="main" className="wrap">
      <div className="marks" role="progressbar" aria-label={t.progress} aria-valuemin={1} aria-valuemax={total} aria-valuenow={idx + 1} aria-valuetext={fmt(t.progressText, { n: idx + 1, total })}>
        {[0, 1, 2].map((g) => (
          <span className="g" key={g}>
            {Array.from({ length: group }, (_, k) => g * group + k).filter((n) => n < total).map((n) => (
              <i key={n} className={n < idx ? "on" : n === idx ? "now" : ""} />
            ))}
          </span>
        ))}
      </div>
      <div key={idx} className={"qcard" + (leaving ? " slideout" : entering && !reduced() ? " slidein" : "")}>
        <p className="label">{fmt(item.kind === "activity" ? t.activity : t.strength, { n: kindNo, total: kindTotal })}</p>
        <h1 className="qstat">{item.text}</h1>
        {optionButtons("qopts", true)}
        {idx === 0 && <p className="caption hint">{t.firstHint}</p>}
      </div>
      <div className="row quizfoot">
        <button type="button" className="btn link" onClick={pause}>{t.pause}</button>
      </div>
      {toast && <div className="toast" role="status">{t.saved}</div>}
    </main>
  );
}
