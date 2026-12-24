import type { Level, Outcome, StepName, Value } from "./types";

export const LEVELS: Level[] = ["OBSERVE", "SUGGEST", "ACT_WITH_APPROVAL", "ACT_ALONE"];

export const levelName: Record<Level, string> = {
  OBSERVE: "Observe",
  SUGGEST: "Suggest",
  ACT_WITH_APPROVAL: "Act with approval",
  ACT_ALONE: "Act alone",
};

export const levelMeans: Record<Level, string> = {
  OBSERVE: "Its decisions are noted. Staff do the work.",
  SUGGEST: "Staff see its decision and carry it out themselves.",
  ACT_WITH_APPROVAL: "It acts once a person says yes.",
  ACT_ALONE: "It acts at once. One case in five is still looked at.",
};

export const kindName: Record<string, string> = {
  short_delivery: "Short delivery",
  expiry_return: "Expiry return",
  licence_hold: "Licence hold",
};

export const stepName: Record<StepName, string> = {
  read: "Read the message",
  look: "Open the records",
  version: "Find the rules in force",
  sums: "Work out the sums",
  decide: "Decide, clause by clause",
  check: "Check the decision",
  waiting: "Wait for a person",
  act: "Act",
  stopped: "Stopped",
};

export const plain = (name: string) => name.replace(/_/g, " ");

export const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

export const day = (iso: string) =>
  new Date(iso.slice(0, 10) + "T00:00:00Z").toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });

export const clock = (iso: string) => `${day(iso)}, ${iso.slice(11, 16)}`;

export const rupees = (n: number) =>
  "₹" + n.toLocaleString("en-IN", { minimumFractionDigits: n % 1 ? 2 : 0, maximumFractionDigits: 2 });

export function show(name: string, value: Value): string {
  if (value === null || value === "") return "none";
  if (typeof value === "number" && /amount|rate|total|limit/.test(name)) return rupees(value);
  return String(value);
}

/** What the decision amounts to, in one line a person at the desk would say. */
export function verdict(o: Outcome): string {
  const a = o.args ?? {};
  switch (o.tool) {
    case "credit_note.create":
      return `Credit ${rupees(Number(a.amount))} for ${a.quantity} units on ${a.invoice_no}`;
    case "order.release":
      return `Release order ${a.order_no}`;
    case "case.escalate":
      return `Pass to ${a.team}: ${plain(String(a.reason_code))}`;
    case "case.reject":
      return `Refuse: ${plain(String(a.reason_code))}`;
    case "case.ask":
      return `Ask the customer for the ${plain(String(a.missing)).replace(" no", " number")}`;
    default:
      return "No decision";
  }
}

export function stamp(o: Outcome): { text: string; tone: "yes" | "no" | "on" } {
  if (o.status === "declined") return { text: "Declined", tone: "no" };
  if (o.status === "handed_over") return { text: "Handed over", tone: "on" };
  switch (o.decision) {
    case "approve":
      return { text: "Approved", tone: "yes" };
    case "approve_partial":
      return { text: "Part approved", tone: "yes" };
    case "reject":
      return { text: "Refused", tone: "no" };
    case "ask_customer":
      return { text: "Asked", tone: "on" };
    default:
      return { text: "Passed on", tone: "on" };
  }
}
