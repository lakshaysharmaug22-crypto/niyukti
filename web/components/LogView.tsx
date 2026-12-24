"use client";

import { useEffect, useMemo, useState } from "react";

import { brokenAt } from "@/lib/chain";
import { ask } from "@/lib/desk";
import type { Demo, Entry } from "@/lib/types";
import { plain, sentence } from "@/lib/words";

const saying: Record<string, string> = {
  read: "Read a record", dry_run: "Tried it without doing it", suggested: "Suggested", waiting: "Asked for approval", acting: "Started the write",
  done: "Finished the write", approved: "Approved", repeat: "Asked again, nothing written twice", level_changed: "Level changed", noted: "Noted",
};

function about(e: Entry): string {
  const b = JSON.parse(e.body) as { tool?: string; case_id?: string; why?: string; args?: Record<string, unknown> };
  if (b.why) return sentence(b.why);
  const args = Object.entries(b.args ?? {}).map(([k, v]) => `${plain(k)} ${plain(String(v))}`).join(", ");
  return `${b.case_id ?? ""} ${b.tool ? plain(b.tool).replace(".", ", ") : ""}${args ? `: ${args}` : ""}`;
}

export function LogView({ demo }: { demo: Demo }) {
  const [live, setLive] = useState<Entry[] | null>(null);
  useEffect(() => void ask<{ entries: Entry[] }>("/api/log").then((d) => d.entries.length && setLive(d.entries), () => undefined), []);
  const kept = live ?? demo.rollout.log;
  const target = useMemo(() => Math.max(0, kept.findIndex((e) => e.event === "approved")), [kept]);
  const [changed, setChanged] = useState(false);
  const [broken, setBroken] = useState<number | null | undefined>(undefined);
  const shown = useMemo(
    () => (changed ? kept.map((e, i) => (i === target ? { ...e, who: "someone-else" } : e)) : kept),
    [kept, changed, target],
  );

  useEffect(() => {
    let mine = true;
    void brokenAt(shown).then((n) => mine && setBroken(n), () => mine && setBroken(undefined));
    return () => {
      mine = false;
    };
  }, [shown]);

  return (
    <div className="page">
      <header>
        <h1>Every read, write and refusal is on record</h1>
        <p>
          Each entry carries a fingerprint made from its own words and the fingerprint before it. Change one old entry and every later
          fingerprint stops fitting. Your browser is checking{" "}
          {live ? `the last ${kept.length} entries of this desk` : `these ${kept.length} of ${demo.rollout.log_total.toLocaleString("en-IN")} entries`} now.
        </p>
      </header>
      <div style={{ display: "flex", gap: 18, alignItems: "center", flexWrap: "wrap" }}>
        <button className="btn go" onClick={() => setChanged(!changed)}>
          {changed ? "Put it back" : `Change who made entry ${kept[target]!.n}`}
        </button>
        <p className={`seal ${broken === null ? "good" : broken ? "bad" : ""}`} role="status">
          {broken === undefined ? "Checking" : broken === null ? "All fingerprints fit" : `Entry ${broken} has been changed`}
        </p>
      </div>
      <div className="scroll">
        <table className="wide">
          <thead>
            <tr>
              <th scope="col">Entry</th>
              <th scope="col">Who</th>
              <th scope="col">What</th>
              <th scope="col">About</th>
              <th scope="col">Fingerprint</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((e) => (
              <tr key={e.n} className={broken ? (e.n === broken ? "cut" : e.n > broken ? "after" : "") : ""}>
                <td>{e.n}</td>
                <td>{sentence(plain(e.who).replace(/-/g, " "))}</td>
                <td>{saying[e.event] ?? sentence(plain(e.event))}</td>
                <td>{about(e)}</td>
                <td className="print">{e.hash.slice(0, 12)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
