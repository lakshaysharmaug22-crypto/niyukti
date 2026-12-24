export type Value = string | number | null;

export interface Row {
  table: string;
  values: Record<string, Value>;
  means: Record<string, string>;
  gaps: Record<string, string>;
}

export interface Clause {
  document: string;
  clause: string;
  section: string;
  text: string;
}

export interface Version {
  document: string;
  starts: string | null;
  ends: string | null;
}

export interface Check {
  clause: string;
  finding: string;
  decides: boolean;
}

export interface Outcome {
  status?: string;
  decision?: string;
  tool?: string;
  args?: Record<string, Value>;
  clause?: string;
  quote?: string;
  why?: string;
  note?: string;
}

export type StepName = "read" | "look" | "version" | "sums" | "decide" | "check" | "waiting" | "act" | "stopped";

export interface Step {
  step: StepName;
  seconds: number;
  data: {
    facts?: Record<string, Value>;
    evidence?: { records: Row[]; empty: string[]; calls: string[] };
    basis?: string;
    versions?: Version[];
    clauses?: Clause[];
    sums?: { what: string; formula: string; result: string }[];
    reply?: { checks: Check[]; quote: string; action: { tool: string; args: Record<string, Value> } };
    problem?: string;
    outcome?: Outcome;
    why?: string;
  } & Outcome;
}

export type Level = "OBSERVE" | "SUGGEST" | "ACT_WITH_APPROVAL" | "ACT_ALONE";

export interface Story {
  id: string;
  kind: string;
  received: string;
  sender: string;
  language: string;
  message: string;
  level: Level;
  title?: string;
  steps: Step[];
  approved?: Step[];
  declined?: Step[];
  /** What the answer key says, only when the agent got it wrong. */
  key?: Outcome;
}

export interface Move {
  case: number;
  task: string;
  from: Level;
  to: Level;
  why: string;
}

export interface Day {
  id: string;
  kind: string;
  level: Level;
  right: boolean;
  serious: boolean;
  staff: boolean;
  hands: string;
  marked: boolean;
  proven: number;
  of: number;
  move: Omit<Move, "case"> | null;
}

export interface Standing {
  task: string;
  level: Level;
  right: number;
  marked: number;
  proven: number;
}

export interface Entry {
  n: number;
  at: string;
  who: string;
  event: string;
  body: string;
  prev: string;
  hash: string;
}

export interface Reader {
  real: boolean;
  name: string;
}

export interface Demo {
  reader: Reader;
  company: string;
  stories: Story[];
  rollout: {
    reader: Reader;
    days: Day[];
    summary: {
      cases: number;
      agent_right: number;
      agent_right_if_staff_were_the_key: number;
      staff_right: number;
      alone: number;
      alone_wrong: number;
      no_hands: number;
      moves: Move[];
    };
    log: Entry[];
    log_total: number;
  };
  odds: { quality: number; easy: number; ours: number }[];
  rule: { looks: number[]; bars: Record<string, number> };
  first_days: {
    questions: { ask: string; because: string; guess: string | null; answer: string | null }[];
    tables: { name: string; reads: string; columns: { column: string; means: string | null; sure: number; sample: string }[] }[];
    documents: { name: string; title: string }[];
  };
}
