"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useDesk } from "@/lib/desk";
import type { Demo, Step, StepName } from "@/lib/types";
import { clock, kindName, levelName } from "@/lib/words";
import { Flow } from "./Flow";
import { Sheet } from "./Sheet";

/** How long each step stays on screen. Real steps can take milliseconds or a minute; neither can be followed. */
const HOLD: Record<StepName, number> = {
  read: 2600, look: 3600, version: 3800, sums: 2800, decide: 4600, check: 2600, waiting: 0, act: 0, stopped: 0,
};

export function CaseView({ demo }: { demo: Demo }) {
  const desk = useDesk(demo);
  const { story, steps, choose, answer, live, busy } = desk;
  const [at, setAt] = useState(0);
  const [playing, setPlaying] = useState(true);
  const last = steps.length - 1;
  const step: Step | undefined = steps[Math.min(at, last)];
  const top = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) setPlaying(false);
  }, []);

  useEffect(() => {
    if (!playing || !step || at >= last) return;
    const timer = setTimeout(() => setAt(at + 1), HOLD[step.step]);
    return () => clearTimeout(timer);
  }, [playing, at, last, step]);

  const open = useCallback(
    (id: string) => {
      choose(id);
      setAt(0);
      setPlaying(true);
      top.current?.scrollIntoView({ block: "nearest" });
    },
    [choose],
  );
  const settle = useCallback(
    (yes: boolean) => {
      answer(yes);
      setPlaying(true);
      setAt((n) => n + 1);
    },
    [answer],
  );
  const go = useCallback((n: number) => {
    setPlaying(false);
    setAt(n);
  }, []);
  const done = useMemo(() => steps.slice(0, at + 1), [steps, at]);

  return (
    <>
      {!live && !demo.reader.real && (
        <p className="notice">
          The reading here was done by a stand-in, not yet by a language model. Records, rules, sums, checks and permissions are the
          real system.
        </p>
      )}
      {!live && demo.reader.real && (
        <p className="notice">
          Read by {demo.reader.name}, an open model running on one ordinary graphics card. Its replies are played back as it gave them.
        </p>
      )}
      <div className="case" ref={top}>
        <nav className="files" aria-label="Cases">
          <h2>{live ? "Cases on the desk" : "Cases worth watching"}</h2>
          {desk.stories.map((s) => (
            <button key={s.id} aria-pressed={s.id === story.id} onClick={() => open(s.id)}>
              {s.title ?? s.sender}
              <small>{kindName[s.kind]}</small>
            </button>
          ))}
        </nav>
        <section aria-label={`Case ${story.id}`}>
          <div className="play">
            <h1>{story.title ?? story.sender}</h1>
            <button className="btn" onClick={() => go(Math.max(0, at - 1))} disabled={at === 0}>
              Back
            </button>
            <button className="btn go" onClick={() => (at >= last && !busy ? (setAt(0), setPlaying(true)) : setPlaying(!playing))}>
              {at >= last && !busy ? "Start over" : playing ? "Pause" : "Play"}
            </button>
            <button className="btn" onClick={() => go(at + 1)} disabled={at >= last}>
              Next
            </button>
          </div>
          <p className="soft" style={{ marginBottom: 12 }}>
            {story.sender} wrote on {clock(story.received)}. For this kind of case the agent is at “{levelName[story.level]}”.
          </p>
          {step ? (
            <>
              <Flow key={story.id} story={story} all={steps} done={done} />
              <Sheet story={story} steps={steps} at={Math.min(at, last)} go={go} settle={settle} />
            </>
          ) : (
            <div className="sheet">The agent is reading the message.</div>
          )}
        </section>
      </div>
    </>
  );
}
