"""Writes up discovery the way it would be handed over: the map, then the questions."""

from __future__ import annotations

from .run import Customer, Findings, score


def _name(concept: str | None) -> str:
    return (concept or "not sure").replace("_", " ")


def markdown(found: Findings, company: str, title: str) -> str:
    s, customer = score(found, company), Customer(company)
    out = [f"# {title}: what the first look found", ""]
    out += [
        "Written by `niyukti discover " + company + "`. The systems were opened read-only.",
        "",
        f"- **{s.fields_right} of {s.fields}** fields matched to their real meaning",
        f"- **{len(s.asked)} of {len(s.asked) + len(s.missed)}** planted traps raised as a question",
        f"- {len(s.extra)} questions that lead to no trap",
        "",
        "## Questions for the customer",
        "",
        "| # | Question | What was seen | Best guess | The customer's answer |",
        "|---|---|---|---|---|",
    ]
    for i, q in enumerate(found.questions, 1):
        reply = customer.reply(q)
        cells = [q.ask, q.because, q.guess or "", reply.answer if reply else "*Nothing to add*"]
        out.append(f"| {i} | " + " | ".join(c.replace("|", "\\|") for c in cells) + " |")
    out += ["", "## How the tables join", "", "```mermaid", "erDiagram"]
    seen = set()
    for x in found.links:
        child, parent = x.child.split(".")[0], x.parent.split(".")[0]
        column = x.child.split(".")[1]
        if (child, parent) not in seen and column == x.parent.split(".")[1]:
            seen.add((child, parent))
            out.append(f"    {parent} ||--o{{ {child} : {column}")
    out += ["```", "", "## Every field", "", "| Field | Read as | Sure? |", "|---|---|---|"]
    wrong = {ref for ref, _, _ in s.wrong}
    for m in found.fields:
        mark = " (wrong)" if m.ref in wrong else ""
        out.append(f"| `{m.ref}` | {_name(m.concept)}{mark} | {m.confidence:.0%} |")
    return "\n".join(out) + "\n"
