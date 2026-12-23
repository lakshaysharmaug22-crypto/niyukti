"""One small door to any language model. Swapping the model is a change of address, not of code."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from threading import Lock
from typing import Any, Protocol

import httpx

from .trace import span


@dataclass(frozen=True)
class Ask:
    """One question to the model. data is what the text was written from, so a test can read it without parsing prose."""

    step: str
    system: str
    user: str
    schema: dict[str, Any]
    data: dict[str, Any] = field(default_factory=dict, compare=False)

    @property
    def key(self) -> str:
        return hashlib.sha256(json.dumps([self.system, self.user, self.schema], sort_keys=True).encode()).hexdigest()[:24]


@dataclass(frozen=True)
class Said:
    reply: dict[str, Any]
    tokens_in: int = 0
    tokens_out: int = 0
    seconds: float = 0.0


class ModelError(Exception):
    """No usable reply. retry says whether asking again could help."""

    def __init__(self, detail: str, retry: bool) -> None:
        super().__init__(detail)
        self.retry = retry


class Model(Protocol):
    name: str

    def ask(self, q: Ask, history: Sequence[tuple[dict[str, Any], str]] = ()) -> Said:
        """history holds earlier replies to this question and what was wrong with each."""
        ...


def _messages(q: Ask, history: Sequence[tuple[dict[str, Any], str]]) -> list[dict[str, str]]:
    out = [{"role": "system", "content": q.system}, {"role": "user", "content": q.user}]
    for reply, problem in history:
        out += [{"role": "assistant", "content": json.dumps(reply, ensure_ascii=False)}, {"role": "user", "content": problem}]
    return out


def _read(text: str) -> dict[str, Any]:
    m = re.search(r"\{.*\}", text, re.S)
    try:
        got = json.loads(m[0]) if m else None
    except json.JSONDecodeError:
        got = None
    if not isinstance(got, dict):
        raise ModelError(f"the reply is not JSON: {text[:160]!r}", retry=True)
    return got


class Served:
    """A model behind an address: Ollama's own API, or anything that speaks OpenAI's, such as vLLM or LiteLLM."""

    def __init__(self, name: str, url: str, kind: str = "openai", key: str = "", room: int = 8192, longest: int = 1400) -> None:
        self.name, self.url, self.kind, self.room, self.longest = name, url.rstrip("/"), kind, room, longest
        self.http = httpx.Client(timeout=300, headers={"Authorization": f"Bearer {key}"} if key else {})

    def ask(self, q: Ask, history: Sequence[tuple[dict[str, Any], str]] = ()) -> Said:
        messages = _messages(q, history)
        if self.kind == "ollama":
            path, body = (
                "/api/chat",
                {
                    "model": self.name,
                    "messages": messages,
                    "format": q.schema,
                    "think": False,
                    "stream": False,
                    "keep_alive": "30m",
                    "options": {"temperature": 0, "seed": 7, "num_ctx": self.room, "num_predict": self.longest},
                },
            )
        else:
            path, body = (
                "/v1/chat/completions",
                {
                    "model": self.name,
                    "messages": messages,
                    "temperature": 0,
                    "seed": 7,
                    "max_tokens": self.longest,
                    "response_format": {"type": "json_schema", "json_schema": {"name": q.step, "schema": q.schema}},
                },
            )
        started = time.perf_counter()
        with span(
            f"chat {self.name}", {"gen_ai.operation.name": "chat", "gen_ai.request.model": self.name, "step": q.step}
        ) as s:
            try:
                got = self.http.post(self.url + path, json=body)
            except httpx.HTTPError as e:
                raise ModelError(f"{type(e).__name__}: {e}", retry=True) from None
            if got.status_code != 200:
                raise ModelError(
                    f"HTTP {got.status_code}: {got.text[:200]}", retry=got.status_code >= 500 or got.status_code == 429
                )
            data = got.json()
            if self.kind == "ollama":
                text, used = data["message"]["content"], (data.get("prompt_eval_count", 0), data.get("eval_count", 0))
            else:
                u = data.get("usage") or {}
                text, used = (
                    data["choices"][0]["message"]["content"],
                    (u.get("prompt_tokens", 0), u.get("completion_tokens", 0)),
                )
            s.set_attributes({"gen_ai.usage.input_tokens": used[0], "gen_ai.usage.output_tokens": used[1]})
        return Said(_read(text), *used, round(time.perf_counter() - started, 3))


class Remembered:
    """Keeps every reply in a file and answers from it next time. A run that was cut short picks up where it was,
    and a demo can replay real replies with no model running."""

    def __init__(self, path: Path, inner: Model | None = None, name: str = "") -> None:
        self.path, self.inner, self.lock = path, inner, Lock()
        self.name = inner.name if inner else name
        self.known: dict[str, Said] = {}
        if path.exists():
            for line in path.read_text("utf-8").splitlines():
                try:
                    row = json.loads(line)
                    self.known[row["key"]] = Said(**row["said"])
                except (json.JSONDecodeError, KeyError, TypeError):  # half a line, from a machine that was switched off
                    continue

    def ask(self, q: Ask, history: Sequence[tuple[dict[str, Any], str]] = ()) -> Said:
        key = hashlib.sha256(json.dumps([self.name, q.key, list(history)], sort_keys=True).encode()).hexdigest()[:24]
        if key in self.known:
            return self.known[key]
        if self.inner is None:
            raise ModelError("this question was never recorded", retry=False)
        said = self.inner.ask(q, history)
        with self.lock:
            self.known[key] = said
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"key": key, "step": q.step, "said": asdict(said)}, ensure_ascii=False) + "\n")
        return said


def from_settings(name: str = "", url: str = "", kind: str = "") -> Served:
    """NIYUKTI_MODEL, NIYUKTI_MODEL_URL, NIYUKTI_MODEL_KIND (ollama or openai) and NIYUKTI_MODEL_KEY."""
    url = url or os.environ.get("NIYUKTI_MODEL_URL", "http://127.0.0.1:11434")
    kind = kind or os.environ.get("NIYUKTI_MODEL_KIND", "ollama" if url.endswith(":11434") else "openai")
    return Served(name or os.environ.get("NIYUKTI_MODEL", "qwen3.5:4b"), url, kind, os.environ.get("NIYUKTI_MODEL_KEY", ""))
