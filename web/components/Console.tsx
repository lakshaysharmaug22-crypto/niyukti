"use client";

import { useCallback, useEffect, useState } from "react";

import type { Demo } from "@/lib/types";
import { CaseView } from "./CaseView";
import { FirstDays } from "./FirstDays";
import { LogView } from "./LogView";
import { ServiceBook } from "./ServiceBook";

const PAGES = { case: "A case, live", book: "Service book", log: "The log", days: "First days" } as const;
type Page = keyof typeof PAGES;

const here = (): Page => {
  const at = window.location.hash.slice(2);
  return at in PAGES ? (at as Page) : "case";
};

export function Console() {
  const [demo, setDemo] = useState<Demo | null>(null);
  const [page, setPage] = useState<Page>("case");
  const [dark, setDark] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    fetch(`${process.env.NEXT_PUBLIC_BASE ?? ""}/demo.json`)
      .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then(setDemo)
      .catch(() => setFailed(true));
    setDark(document.documentElement.dataset.look === "dark");
    const follow = () => setPage(here());
    follow();
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);

  const flip = useCallback(() => {
    setDark((was) => {
      const look = was ? "light" : "dark";
      document.documentElement.dataset.look = look;
      try {
        localStorage.setItem("look", look);
      } catch {
        /* private windows may refuse; the switch still works for this visit */
      }
      return !was;
    });
  }, []);

  return (
    <div className="wrap">
      <div className="top">
        <div className="name">
          <span lang="hi">नियुक्ति</span> Niyukti
        </div>
        <nav className="tabs" aria-label="Pages">
          {(Object.keys(PAGES) as Page[]).map((p) => (
            <button key={p} aria-current={p === page ? "page" : undefined} onClick={() => (window.location.hash = `/${p}`)}>
              {PAGES[p]}
            </button>
          ))}
        </nav>
        <button className="look" onClick={flip}>
          {dark ? "Light look" : "Dark look"}
        </button>
      </div>
      {failed && <p className="notice">The recording did not load. Reload the page to try again.</p>}
      {demo && (
        <main>
          {page === "case" && <CaseView demo={demo} />}
          {page === "book" && <ServiceBook demo={demo} />}
          {page === "log" && <LogView demo={demo} />}
          {page === "days" && <FirstDays demo={demo} />}
        </main>
      )}
      <p className="foot">
        Devdar is an invented company and every customer in it is made up. Built by Lakshay Sharma.{" "}
        <a href="https://github.com/lakshaysharmaug22-crypto/niyukti">Source on GitHub</a>
      </p>
    </div>
  );
}
