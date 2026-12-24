"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import type { Demo, Step, Story } from "./types";

/** Asks the console server on this machine. The hosted page has none and only plays the recording. */
export async function ask<T>(path: string, body?: object): Promise<T> {
  if (!/^(localhost|127\.0\.0\.1)$/.test(window.location.hostname)) throw new Error("no desk here");
  const sent = body && { method: "POST", headers: { "x-niyukti": "1" }, body: JSON.stringify(body) };
  const got = await fetch(path, sent);
  if (!got.ok || !got.headers.get("content-type")?.includes("json")) throw new Error(`the desk answered ${got.status}`);
  return (await got.json()) as T;
}

/** Where the cases come from: the recording, or a console server on this machine if one answers. */
export function useDesk(demo: Demo) {
  const [stories, setStories] = useState<Story[]>(demo.stories);
  const [live, setLive] = useState(false);
  const [id, setId] = useState(demo.stories[0]!.id);
  const [steps, setSteps] = useState<Step[]>(demo.stories[0]!.steps);
  const [busy, setBusy] = useState(false);
  const run = useRef(0);

  const story = stories.find((s) => s.id === id) ?? stories[0]!;

  const follow = useCallback(async (path: string, before: Step[]) => {
    const mine = ++run.current;
    setSteps(before);
    setBusy(true);
    try {
      const got = await fetch(path, { method: "POST", headers: { "x-niyukti": "1" } });
      if (!got.ok || !got.body) throw new Error(`the desk answered ${got.status}`);
      const reader = got.body.pipeThrough(new TextDecoderStream()).getReader();
      let text = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (mine !== run.current) {
          void reader.cancel(); // the desk works one case at a time, so let go of this one
          return;
        }
        if (done) break;
        text += value;
        const parts = text.split("\n\n");
        text = parts.pop() ?? "";
        const fresh = parts.filter((p) => p.startsWith("data: ")).map((p) => JSON.parse(p.slice(6)) as Step);
        if (fresh.length) setSteps((was) => [...was, ...fresh]);
      }
    } catch (e) {
      if (mine === run.current) setSteps((was) => [...was, { step: "stopped", seconds: 0, data: { why: String(e) } }]);
    } finally {
      if (mine === run.current) setBusy(false);
    }
  }, []);

  useEffect(() => {
    ask<Story[]>("/api/cases")
      .then((found) => {
        setLive(true);
        setStories(found.map((s) => ({ ...s, steps: [] })));
        setId(found[0]!.id);
        void follow(`/api/work/${found[0]!.id}`, []);
      })
      .catch(() => undefined);
  }, [follow]);

  const choose = useCallback(
    (next: string) => {
      setId(next);
      if (live) void follow(`/api/work/${next}`, []);
      else setSteps(stories.find((s) => s.id === next)!.steps);
    },
    [live, stories, follow],
  );

  const answer = useCallback(
    (yes: boolean) => {
      if (live) void follow(`/api/review/${id}?approve=${yes ? "yes" : "no"}`, steps);
      else setSteps([...story.steps, ...((yes ? story.approved : story.declined) ?? [])]);
    },
    [live, id, steps, story, follow],
  );

  return { stories, story, steps, choose, answer, live, busy };
}
