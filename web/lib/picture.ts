import { Position, type Edge, type Node, type NodeHandle, type Rect } from "@xyflow/react";

import type { Outcome, Row, Step, StepName, Story, Value } from "./types";
import { levelName, plain, sentence, show, verdict } from "./words";

export type Look = "ahead" | "seen" | "now" | "old";
export type Card = Node<{ title: string; line: string; look: Look; tone?: string; dashed?: boolean }, "card">;

const WIDE = 172;
const GAP = 38;
const TALL = 63;
const TALLER = 76;
const ROOM = 416;

/** Columns a sum can draw on. A line number that happens to match is not a source. */
const COUNTS = /quantity|rate|amount/;

/** The one value of a record worth reading from a distance. */
const TELLING = ["quantity_received", "quantity_dispatched", "expiry_date", "valid_until", "hold_code", "status", "drug_schedule"];

function telling(r: Row): string {
  const name = TELLING.find((n) => n in r.values) ?? Object.keys(r.values)[0]!;
  const means = r.means[name];
  if (means && means.length > 16) return means.split(".")[0]!; // a person's explanation says it better than a label
  return `${sentence(plain(name))}: ${means?.toLowerCase() ?? show(name, r.values[name] as Value)}`;
}

interface Box {
  id: string;
  column: number;
  step: StepName;
  title: string;
  line: string;
  old?: boolean;
  dashed?: boolean;
  tone?: string;
}

/** Where lines may meet a box. Sizes are known, so nothing has to be measured and no line can go missing. */
function ends(id: string, tall: number): NodeHandle[] {
  const at = (name: string, type: "source" | "target", position: Position, x: number, y: number) => ({ id: name, type, position, x, y, width: 1, height: 1 });
  return [
    at("left", "target", Position.Left, 0, tall / 2),
    at("right", "source", Position.Right, WIDE, tall / 2),
    at("up", "target", Position.Top, WIDE / 2, 0),
    at("down", "source", Position.Bottom, WIDE / 2, tall),
    at("side", id === "check" ? "source" : "target", Position.Right, WIDE, tall * 0.7),
  ];
}

const high = (b: Box) => (b.column === 1 || b.column === 2 ? TALL : TALLER);

/** Turns the steps done so far into a picture. Boxes for steps still to come are drawn faint, so nothing jumps. */
export function picture(story: Story, all: Step[], done: Step[]): { nodes: Card[]; edges: Edge[] } {
  const find = (name: StepName, from: Step[]) => from.findLast((s) => s.step === name);
  const now = done.at(-1)?.step;
  const seen = new Set(done.map((s) => s.step));
  const boxes: Box[] = [
    { id: "message", column: 0, step: "read", title: "Message", line: story.sender },
  ];

  const found = find("look", all)?.data.evidence;
  found?.records.forEach((r, i) => boxes.push({ id: `r${i}`, column: 1, step: "look", title: sentence(r.table), line: telling(r) }));
  found?.empty.forEach((t) => boxes.push({ id: `e${t}`, column: 1, step: "look", title: sentence(t), line: "Nothing on file", dashed: true }));

  const rules = find("version", all)?.data;
  const used = new Set(rules?.clauses?.map((c) => c.document));
  const settled = find("decide", done)?.data.reply?.checks.find((c) => c.decides)?.clause;
  rules?.versions?.forEach((v) => {
    const here = settled?.startsWith(v.document) ? `Clause ${settled.slice(v.document.length + 1)} settles it` : "In force for this case";
    boxes.push({
      id: `v${v.document}`,
      column: 2,
      step: "version",
      title: sentence(plain(v.document)),
      line: used.has(v.document) ? here : "Not in force for this case",
      old: !used.has(v.document),
    });
  });
  find("sums", all)?.data.sums?.forEach((s, i) =>
    boxes.push({ id: `s${i}`, column: 2, step: "sums", title: `Work out the ${s.what}`, line: show(s.what, Number(s.result)) }),
  );

  const reply = find("decide", done)?.data.reply;
  boxes.push({ id: "decide", column: 3, step: "decide", title: "Decision", line: reply ? verdict({ ...reply.action }) : "Clause by clause" });
  const bad = find("check", done)?.data.problem;
  const fixing = now === "decide" && done.some((s) => s.step === "check");
  boxes.push({
    id: "check",
    column: 3,
    step: "check",
    title: "Check",
    line: bad ? "Sent back to be corrected" : seen.has("check") ? "Holds up" : "Quote, figures, permission",
    tone: bad ? "no" : seen.has("check") ? "yes" : undefined,
  });

  const last = (find("act", done) ?? find("stopped", done))?.data as { outcome?: Outcome } | undefined;
  const waiting = now === "waiting";
  boxes.push({
    id: "gate",
    column: 4,
    step: waiting ? "waiting" : "act",
    title: levelName[story.level],
    line: waiting ? "Waiting for a person" : last?.outcome ? ending(last.outcome) : "The gate decides who acts",
    tone: last?.outcome ? (last.outcome.status === "declined" ? "no" : "yes") : undefined,
  });

  const look = (b: Box): Look => {
    if (b.step === now) return b.old ? "old" : "now";
    if (seen.has(b.step) || (b.id === "gate" && waiting)) return b.old ? "old" : "seen";
    return "ahead";
  };
  const nodes = boxes.map((b): Card => {
    const column = boxes.filter((x) => x.column === b.column);
    const every = Math.min(b.column === 3 ? 120 : 80, ROOM / column.length);
    const top = (ROOM - every * column.length + every - high(b)) / 2;
    return {
      id: b.id,
      type: "card",
      position: { x: b.column * (WIDE + GAP), y: top + column.indexOf(b) * every },
      data: { title: b.title, line: b.line, look: look(b), tone: b.tone, dashed: b.dashed },
      width: WIDE,
      height: high(b),
      measured: { width: WIDE, height: high(b) },
      handles: ends(b.id, high(b)),
      draggable: false,
      selectable: false,
      focusable: false,
    };
  });

  const edges: Edge[] = [];
  const join = (source: string, target: string, step: StepName, more: Partial<Edge> = {}) =>
    edges.push({
      id: `${source}-${target}`,
      source,
      target,
      className: now === step ? "now" : seen.has(step) ? "seen" : "",
      sourceHandle: "right",
      targetHandle: "left",
      focusable: false,
      ...more,
    });
  for (const b of boxes) if (b.column === 1) join("message", b.id, "look");
  // Which record the version and each sum really came from, so the lines can be believed.
  const fed = new Set<string>();
  const dated = found?.records.findIndex((r) => rules?.basis?.includes(`(${r.table})`)) ?? -1;
  for (const v of rules?.versions ?? []) {
    join(dated < 0 ? "message" : `r${dated}`, `v${v.document}`, "version");
    if (used.has(v.document)) join(`v${v.document}`, "decide", "decide");
  }
  if (dated >= 0) fed.add(`r${dated}`);
  find("sums", all)?.data.sums?.forEach((s, i) => {
    const numbers = new Set(s.formula.match(/\d+(\.\d+)?/g)?.map(Number));
    found?.records.forEach((r, k) => {
      if (!Object.entries(r.values).some(([n, v]) => typeof v === "number" && COUNTS.test(n) && numbers.has(v))) return;
      join(`r${k}`, `s${i}`, "sums");
      fed.add(`r${k}`);
    });
    join(`s${i}`, "decide", "decide");
  });
  for (const b of boxes) if (b.column === 1 && !fed.has(b.id)) join(b.id, "decide", "decide");
  join("decide", "check", "check", { sourceHandle: "down", targetHandle: "up" });
  if (bad || fixing)
    edges.push({ id: "back", source: "check", target: "decide", sourceHandle: "side", targetHandle: "side", className: "back seen", focusable: false });
  join("check", "gate", waiting ? "waiting" : "act");
  return { nodes, edges };
}

function ending(o: Outcome): string {
  if (o.status === "declined") return "A person said no";
  if (o.status === "handed_over") return "Handed to a person";
  if (o.status === "noted") return "Noted, staff will act";
  if (o.status === "suggested") return "Shown to staff";
  return "Done and logged";
}

/** What the eye should be on, for screens too narrow to show the whole picture. */
const focus: Record<StepName, RegExp> = {
  read: /^message$/,
  look: /^[re]/,
  version: /^v/,
  sums: /^s/,
  decide: /^(decide|check)$/,
  check: /^(decide|check)$/,
  waiting: /^gate$/,
  act: /^gate$/,
  stopped: /^(decide|check)$/,
};

/** The part of the picture to show: all of it, or just what is being worked on. */
export function frame(nodes: Card[], step?: StepName): Rect {
  const near = step ? nodes.filter((n) => focus[step].test(n.id)) : nodes;
  const seen = near.length ? near : nodes;
  const x = Math.min(...seen.map((n) => n.position.x));
  const y = Math.min(...seen.map((n) => n.position.y));
  const right = Math.max(...seen.map((n) => n.position.x + (n.width ?? 0)));
  const bottom = Math.max(...seen.map((n) => n.position.y + (n.height ?? 0)));
  return { x, y, width: right - x, height: bottom - y };
}
