import type { Entry } from "./types";

/** The same fingerprint the gate makes: SHA-256 over the previous one and every field, joined by a separator. */
async function fingerprint(e: Entry, prev: string): Promise<string> {
  const text = [prev, String(e.n), e.at, e.who, e.event, e.body].join("\x1f");
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/** The number of the first entry that does not hold, or null. Runs in the browser, on the entries shown. */
export async function brokenAt(entries: Entry[]): Promise<number | null> {
  let prev = entries[0]?.prev ?? "";
  for (const e of entries) {
    if (e.prev !== prev || (await fingerprint(e, prev)) !== e.hash) return e.n;
    prev = e.hash;
  }
  return null;
}
