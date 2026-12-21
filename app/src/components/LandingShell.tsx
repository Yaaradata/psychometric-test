import { strings } from "@/lib/strings";

/** Empty landing shell. Never auto-opens a session (C4); real flow is added by later tasks. */
export function LandingShell() {
  const t = strings.landing;
  return (
    <>
      <a className="skiplink" href="#main">
        {strings.a11y.skipToContent}
      </a>
      <main id="main" className="wrap">
        <section className="hero">
          <p className="eyebrow">{t.eyebrow}</p>
          <h1 className="display">{t.title}</h1>
          <p className="lead">{t.lead}</p>
          <div className="actions">
            <a className="btn" href="/start">
              {t.start}
            </a>
            <a className="btn ghost" href="/resume">
              {t.resume}
            </a>
          </div>
        </section>
      </main>
    </>
  );
}
