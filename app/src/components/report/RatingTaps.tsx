"use client";
import { useState } from "react";
import type { RatingKind } from "@/lib/report-api";
import { strings } from "@/lib/strings";

type Props = { kind: RatingKind; question: string; initial?: number | null; onRate: (kind: RatingKind, value: number) => Promise<void> };

/** 1 to 5 taps. Saved on tap (last value wins); the selected state is only shown once the server accepted it. */
export function RatingTaps({ kind, question, initial, onRate }: Props) {
  const [value, setValue] = useState<number | null>(initial ?? null);
  const [error, setError] = useState(false);
  const tap = async (v: number) => {
    setError(false);
    try {
      await onRate(kind, v);
      setValue(v);
    } catch {
      setError(true);
    }
  };
  return (
    <div className="stack-s" role="group" aria-labelledby={`q-${kind}`}>
      <b id={`q-${kind}`}>{question}</b>
      <div className="opts">
        {[1, 2, 3, 4, 5].map((v) => (
          <button key={v} type="button" className={"chip" + (value === v ? " sel" : "")} aria-pressed={value === v} onClick={() => tap(v)}>
            {v}
          </button>
        ))}
      </div>
      <p className="caption" role="status">
        {error ? strings.report.rateFailed : value ? strings.report.thanks : ""}
      </p>
    </div>
  );
}
