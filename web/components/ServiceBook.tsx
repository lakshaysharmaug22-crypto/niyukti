"use client";

import { useEffect, useState } from "react";

import { ask } from "@/lib/desk";
import type { Day, Demo, Level, Standing } from "@/lib/types";
import { kindName, levelMeans, levelName, LEVELS } from "@/lib/words";

const percent = (x: number) => (x > 0 && x < 0.005 ? "under 1%" : `${Math.round(x * 100)}%`);

const look = (d: Day) => (d.right ? (d.marked ? "" : "un") : d.serious ? "grave" : "bad");

function tells(d: Day, n: number): string {
  const how = d.right ? "right" : d.serious ? "wrong, and serious" : "wrong";
  const eyes = d.marked ? "looked at by staff" : "not looked at";
  return `Case ${n + 1}: ${how}, ${eyes}, at “${levelName[d.level]}”.`;
}

function Book({ kind, days }: { kind: string; days: Day[] }) {
  const [on, setOn] = useState<number | null>(null);
  const spans = LEVELS.map((l) => ({ level: l, n: days.filter((d) => d.level === l).length })).filter((s) => s.n);
  const moves = days.map((d, i) => ({ d, i })).filter((x) => x.d.move);
  const wrong = days.filter((d) => !d.right).length;
  return (
    <section className="book">
      <h2>
        {kindName[kind]}
        <span>
          {days.length} cases, {wrong} wrong
        </span>
      </h2>
      <div className="spans" aria-hidden>
        {spans.map((s) => (
          <div key={s.level} style={{ flex: s.n }} title={levelName[s.level]}>
            {levelName[s.level]}
          </div>
        ))}
      </div>
      <div className="ticks" onPointerLeave={() => setOn(null)}>
        {days.map((d, i) => (
          <i key={d.id} className={look(d)} onPointerEnter={() => setOn(i)} />
        ))}
      </div>
      <p className="keys">
        {on === null ? "One mark for each case, in the order they came." : tells(days[on]!, on)}
      </p>
      <ol className="moves">
        {moves.map(({ d, i }) => (
          <li key={d.id}>
            <span className="soft">Case {i + 1}</span>
            <span>
              Moved to <b>{levelName[d.move!.to]}</b>: {d.move!.why}.
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** Only on your own machine: where the live agent stands, and a person's right to move it. */
function Now() {
  const [found, setFound] = useState<Standing[]>([]);
  useEffect(() => void ask<Standing[]>("/api/trust").then(setFound, () => undefined), []);
  if (!found.length) return null;
  const move = (task: string, level: Level) => void ask<Standing[]>("/api/level", { task, level }).then(setFound, () => undefined);
  return (
    <section>
      <h2 style={{ marginBottom: 10 }}>The agent on this desk</h2>
      <div className="scroll">
        <table>
          <tbody>
            {found.map((s) => (
              <tr key={s.task}>
                <th scope="row">{kindName[s.task]}</th>
                <td>{s.marked ? `${s.right} of ${s.marked} right, which proves ${percent(s.proven)}` : "No marked cases yet"}</td>
                <td>
                  <select aria-label={`Level for ${kindName[s.task]}`} value={s.level} onChange={(e) => move(s.task, e.target.value as Level)}>
                    {LEVELS.map((l) => (
                      <option key={l} value={l}>
                        {levelName[l]}
                      </option>
                    ))}
                  </select>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function ServiceBook({ demo }: { demo: Demo }) {
  const { days, summary } = demo.rollout;
  const [quality, setQuality] = useState(0.9);
  const odds = demo.odds.reduce((a, b) => (Math.abs(b.quality - quality) < Math.abs(a.quality - quality) ? b : a));
  const kinds = [...new Set(days.map((d) => d.kind))];
  return (
    <div className="page">
      <header>
        <h1>How it earns the right to act alone</h1>
        <p>
          A new hire is watched before being trusted. The agent starts each kind of work at “Observe” and moves up one step at a time,
          only when enough marked cases prove it. The last step also needs a person’s signature.
        </p>
        {demo.rollout.reader.real ? (
          <p className="soft">Every case here was read by {demo.rollout.reader.name}, running on one ordinary graphics card.</p>
        ) : (
          <p className="notice" style={{ margin: "6px 0 0" }}>
            These 600 cases were read by a stand-in that slips on purpose in about 1.5% of cases. They show the rule at work, not how
            good a model is.
          </p>
        )}
      </header>
      <Now />
      <div>
        <p className="keys" style={{ marginBottom: 12 }}>
          <span><i />right</span>
          <span><i className="un" />right, not looked at</span>
          <span><i className="bad" />wrong</span>
          <span><i className="grave" />wrong and serious</span>
        </p>
        {kinds.map((k) => (
          <Book key={k} kind={k} days={days.filter((d) => d.kind === k)} />
        ))}
      </div>
      <div className="figures">
        <p>
          <b>{summary.alone} of {summary.cases} cases</b> it settled alone. {summary.alone_wrong} of them were wrong.
        </p>
        <p>
          <b>{summary.no_hands} cases</b> needed nobody at all. The rest of its solo work was spot checked.
        </p>
        <p>
          <b>{summary.agent_right_if_staff_were_the_key}, not {summary.agent_right}</b> is how many it would seem to have right if staff were never wrong.
          Staff slip too, so a reviewer settles each disagreement.
        </p>
      </div>
      <section className="odds" aria-labelledby="odds">
        <h2 id="odds">Would this rule trust the wrong agent?</h2>
        <p>
          Suppose an agent is really right {percent(odds.quality)} of the time. This is the chance that it is acting alone within its first
          200 cases.
        </p>
        <label>
          <span className="soft">How often the agent is really right</span>
          <input type="range" min={0.7} max={0.99} step={0.01} value={quality} onChange={(e) => setQuality(Number(e.target.value))} aria-valuetext={percent(quality)} />
        </label>
        <div className="bar">
          <span>Going by the score so far</span>
          <div><i style={{ width: `${odds.easy * 100}%` }} /></div>
          <b>{percent(odds.easy)}</b>
        </div>
        <div className="bar ours">
          <span>Going by what is proven</span>
          <div><i style={{ width: `${odds.ours * 100}%` }} /></div>
          <b>{percent(odds.ours)}</b>
        </div>
        <p className="soft">
          The first rule promotes when the plain score passes the bar, checked after every case. This project uses the second: it looks only
          after {demo.rule.looks.join(", ")} marked cases, and asks what the score proves at worst.
        </p>
      </section>
      <section>
        <h2 style={{ marginBottom: 10 }}>The four levels</h2>
        <div className="scroll">
          <table>
            <tbody>
              {LEVELS.map((l) => (
                <tr key={l}>
                  <th scope="row">{levelName[l]}</th>
                  <td>{levelMeans[l]}</td>
                  <td>{demo.rule.bars[l] ? `Leaves this level once ${percent(demo.rule.bars[l]!)} is proven` : "Loses it after a serious mistake, or 4 wrong in 20"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
