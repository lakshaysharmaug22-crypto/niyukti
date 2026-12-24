"use client";

import type { Row, Step, Story, Value } from "@/lib/types";
import { day, levelMeans, plain, sentence, show, stamp, stepName, verdict } from "@/lib/words";

/** The message with the facts the agent picked out of it marked, so a reader can see what it went on. */
function Message({ text, facts }: { text: string; facts: Record<string, Value> }) {
  const words = Object.values(facts)
    .filter((v) => v !== null && v !== "")
    .map((v) => String(v).replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!words.length) return <p className="message">{text}</p>;
  const parts = text.split(new RegExp(`\\b(${words.join("|")})\\b`, "i"));
  return <p className="message">{parts.map((p, i) => (i % 2 ? <mark key={i}>{p}</mark> : p))}</p>;
}

function Record({ row }: { row: Row }) {
  return (
    <div>
      <h3>{sentence(row.table)}</h3>
      <dl>
        {Object.entries(row.values).map(([name, value]) => (
          <div key={name}>
            <dt>{sentence(plain(name))}</dt>
            <dd>
              {show(name, value)}
              {(row.means[name] ?? row.gaps[name]) && <em>{row.means[name] ?? row.gaps[name]}</em>}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function Body({ step, story, steps, settle }: { step: Step; story: Story; steps: Step[]; settle: (yes: boolean) => void }) {
  const { data } = step;
  switch (step.step) {
    case "read":
      return (
        <>
          <Message text={story.message} facts={data.facts ?? {}} />
          <dl className="facts">
            {Object.entries(data.facts ?? {}).map(([name, value]) => (
              <div key={name}>
                <dt>{sentence(plain(name))}</dt>
                <dd>{show(name, value)}</dd>
              </div>
            ))}
          </dl>
        </>
      );
    case "look":
      return (
        <>
          <div className="rows">
            {data.evidence?.records.map((r, i) => (
              <Record key={i} row={r} />
            ))}
          </div>
          {!!data.evidence?.empty.length && (
            <p className="soft" style={{ marginTop: 14 }}>
              Looked for and not found: {data.evidence.empty.join(", ")}.
            </p>
          )}
        </>
      );
    case "version": {
      const used = new Set(data.clauses?.map((c) => c.document));
      const settled = steps.findLast((s) => s.step === "decide")?.data.reply?.checks.map((c) => c.clause) ?? [];
      const clauses = data.clauses?.filter((c) => settled.includes(`${c.document} ${c.clause}`)) ?? [];
      return (
        <>
          <ul className="books">
            {data.versions?.map((v) => (
              <li key={v.document} className={used.has(v.document) ? "in" : "out"}>
                <b>{sentence(plain(v.document))}</b>
                <br />
                {v.starts ? `From ${day(v.starts)}` : "No start date"}
                {v.ends ? ` to ${day(v.ends)}` : ""}
              </li>
            ))}
          </ul>
          <p>
            What decides the version: <b>{data.basis?.replace(/^\w+/, (w) => plain(w))}</b>. {data.clauses?.length} clauses are in force for this
            case. The ones it will use:
          </p>
          <ul className="clauses" style={{ marginTop: 8 }}>
            {clauses.map((c) => (
              <li key={c.document + c.clause}>
                <b>{c.clause}</b>
                <span>{c.text}</span>
              </li>
            ))}
          </ul>
        </>
      );
    }
    case "sums":
      return data.sums?.length ? (
        <>
          {data.sums.map((s) => (
            <p className="sum" key={s.what}>
              <span>{s.formula}</span>
              <b>{show(s.what, Number(s.result))}</b>
            </p>
          ))}
          <p className="soft" style={{ marginTop: 12 }}>
            The agent writes the sum and code works it out. Every number in it has to come from the message, a record or a rule.
          </p>
        </>
      ) : (
        <p>This case needs no sums.</p>
      );
    case "decide":
      return (
        <>
          <ul className="checks">
            {data.reply?.checks.map((c) => (
              <li key={c.clause} className={c.decides ? "hit" : ""}>
                <b>{c.clause.split(" ").at(-1)}</b>
                <span>{c.finding}</span>
                {c.decides && <q>{data.reply?.quote}</q>}
              </li>
            ))}
          </ul>
          <p className="verdict">{verdict(data.reply?.action ?? {})}</p>
        </>
      );
    case "check":
      return data.problem ? (
        <>
          <p className="wrong">{data.problem.replace(/([.] )([a-z])/g, (_, dot: string, a: string) => dot + a.toUpperCase())}</p>
          <p className="soft" style={{ marginTop: 12 }}>
            {data.outcome ? "Three tries were not enough, so a person takes over." : "The agent gets this back and has to answer again."}
          </p>
        </>
      ) : (
        <ul className="passed">
          <li>The clause exists and is in force for this case.</li>
          <li>The quote is in that clause, word for word.</li>
          <li>Every figure comes from the records or the sums.</li>
          <li>Nothing is given beyond what was asked.</li>
          <li>The gate tried the action without doing it, and would allow it.</li>
        </ul>
      );
    case "waiting":
      return (
        <>
          <p className="verdict" style={{ marginTop: 0 }}>
            {verdict(data)}
          </p>
          <p style={{ marginTop: 6 }}>Nothing has been written yet. {levelMeans[story.level]} You are that person.</p>
          <div className="ask">
            <button className="btn go" onClick={() => settle(true)}>
              Approve
            </button>
            <button className="btn" onClick={() => settle(false)}>
              Decline
            </button>
          </div>
        </>
      );
    case "act": {
      const o = data.outcome ?? {};
      const made = Object.values((o as { result?: Record<string, Value> }).result ?? {}).find((v) => /^CN-/.test(String(v)));
      return (
        <>
          <p className="verdict" style={{ marginTop: 0 }}>
            {verdict(o)}
          </p>
          <p style={{ marginTop: 8, maxWidth: "62ch" }}>
            {o.status === "declined"
              ? "A person said no, so nothing was written. The case goes back to staff."
              : "Written to the company's systems once, and to the log."}
            {made && <span style={{ whiteSpace: "nowrap" }}> Credit note {made}.</span>}
          </p>
          {story.key && o.status !== "declined" && (
            <p className="wrong" style={{ marginTop: 12 }}>
              This is wrong. The answer key says: {verdict(story.key)}.
            </p>
          )}
          {o.quote && (
            <p style={{ marginTop: 14, maxWidth: "62ch" }}>
              <span className="soft">Clause {o.clause?.split(" ").at(-1)}: </span>“{o.quote}”
            </p>
          )}
        </>
      );
    }
    default:
      return <p className="wrong">The case stopped: {data.why}. Open it again to retry.</p>;
  }
}

export function Sheet({ story, steps, at, go, settle }: { story: Story; steps: Step[]; at: number; go: (n: number) => void; settle: (yes: boolean) => void }) {
  const step = steps[at]!;
  const outcome = step.step === "act" ? step.data.outcome : undefined;
  const mark = outcome && stamp(outcome);
  return (
    <div className="sheet" aria-live="polite">
      <div className="trail">
        {steps.map((s, i) => (
          <button key={i} className={i === at ? "now" : i < at ? "seen" : ""} onClick={() => go(i)} aria-label={`Go to: ${stepName[s.step]}`} />
        ))}
      </div>
      <header>
        <h2>{outcome ? (outcome.status === "declined" ? "Sent back to staff" : "Carried out") : stepName[step.step]}</h2>
      </header>
      {mark && (
        <div className={`stamp ${mark.tone}`}>
          {mark.text}
          <small>{day(story.received)}</small>
        </div>
      )}
      <Body step={step} story={story} steps={steps} settle={settle} />
    </div>
  );
}
