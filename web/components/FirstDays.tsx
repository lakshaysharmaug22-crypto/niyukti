"use client";

import type { Demo } from "@/lib/types";
import { plain, sentence } from "@/lib/words";

export function FirstDays({ demo }: { demo: Demo }) {
  const { questions, tables, documents } = demo.first_days;
  return (
    <div className="page">
      <header>
        <h1>What it did before touching a case</h1>
        <p>
          {demo.company} handed over {tables.length} tables with names like CUSTMST and {documents.length} rule documents, and no manual. The agent
          worked out what each column means, then asked about the {questions.length} things the data could not tell it.
        </p>
      </header>
      <section>
        <h2 style={{ marginBottom: 10 }}>The questions it asked</h2>
        <ol className="qa">
          {questions.map((q) => (
            <li key={q.ask}>
              <h3>{q.ask}</h3>
              <p className="soft">{q.because}</p>
              {q.guess && <p>Its own guess: {q.guess}</p>}
              <p className="answer">{q.answer ?? "No answer yet. It carries on without, and says so when it matters."}</p>
            </li>
          ))}
        </ol>
      </section>
      <section>
        <h2 style={{ marginBottom: 10 }}>What it worked out</h2>
        <div className="tables">
          {tables.map((t) => (
            <div key={t.name}>
              <h3>
                {t.name} <span className="soft">is the {t.reads}</span>
              </h3>
              <table>
                <tbody>
                  {t.columns.map((c) => (
                    <tr key={c.column}>
                      <td>{c.column}</td>
                      <td>{c.means ? sentence(plain(c.means)) : "Not known"}</td>
                      <td className="soft">{c.sample}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
