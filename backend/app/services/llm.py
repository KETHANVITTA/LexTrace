"""LLM client. OpenRouter speaks the OpenAI chat-completions protocol, so plain httpx is enough.

Key rotation: keys come from OPENROUTER_API_KEY, OPENROUTER_API_KEY_FALLBACKS and (re-read on every call)
OPENROUTER_API_KEY_FILE. If a key is rejected (401/403) the next one is tried, so a key can be rotated with no downtime.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

import httpx

from ..config import get_settings
from ..logging_config import get_logger

log = get_logger("llm")


class LLMError(RuntimeError):
    pass


@dataclass
class LLMResult:
    text: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cost_usd: float | None = None


def api_keys() -> list[str]:
    s = get_settings()
    keys = []
    if s.openrouter_api_key_file:
        try:
            keys.append(Path(s.openrouter_api_key_file).read_text().strip())
        except OSError:
            log.warning("api_key_file_unreadable")
    keys.append(s.openrouter_api_key)
    keys += [k.strip() for k in s.openrouter_api_key_fallbacks.split(",")]
    seen, out = set(), []
    for k in keys:
        if k and k not in seen:
            seen.add(k)
            out.append(k)
    return out


def complete_with_usage(system: str, user: str, max_tokens: int | None = None, task: str = "qa") -> LLMResult:
    s = get_settings()
    if s.llm_backend == "fake":
        return LLMResult(_fake(user, task), 100, 20, None)
    keys = api_keys()
    if not keys:
        raise LLMError("OPENROUTER_API_KEY is not set")
    body = {
        "model": s.llm_model,
        "max_tokens": max_tokens or s.llm_max_tokens,
        "temperature": 0,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    last = None
    for i, key in enumerate(keys):
        try:
            resp = httpx.post(
                f"{s.openrouter_base_url}/chat/completions", headers={"Authorization": f"Bearer {key}"}, json=body, timeout=90
            )
            if resp.status_code in (401, 403) and i < len(keys) - 1:
                log.warning("llm_key_rejected_trying_next", key_index=i, status=resp.status_code)
                last = resp
                continue
            resp.raise_for_status()
            data = resp.json()
            text = data["choices"][0]["message"]["content"].strip()
            usage = data.get("usage") or {}
            pt, ct = usage.get("prompt_tokens"), usage.get("completion_tokens")
            cost = usage.get("cost")
            if cost is None and pt is not None and (s.llm_cost_per_1m_input or s.llm_cost_per_1m_output):
                cost = (pt * s.llm_cost_per_1m_input + (ct or 0) * s.llm_cost_per_1m_output) / 1_000_000
            return LLMResult(text, pt, ct, cost)
        except httpx.HTTPStatusError as exc:
            raise LLMError(f"LLM provider returned {exc.response.status_code}") from exc
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            raise LLMError("LLM request failed") from exc
    raise LLMError(f"LLM provider returned {last.status_code if last is not None else 'no response'}")


def complete(system: str, user: str, max_tokens: int | None = None, task: str = "qa") -> str:
    return complete_with_usage(system, user, max_tokens, task).text


def complete_json(system: str, user: str, max_tokens: int = 2000, task: str = "json") -> tuple[dict, LLMResult]:
    """Ask for a JSON object; retry once if the reply isn't parseable."""
    last = None
    for attempt in range(2):
        res = complete_with_usage(system, user if attempt == 0 else user + "\n\nReturn ONLY one valid JSON object.", max_tokens, task)
        text = re.sub(r"^```(?:json)?|```$", "", res.text.strip(), flags=re.M).strip()
        try:
            return json.loads(text[text.index("{") : text.rindex("}") + 1]), res
        except ValueError as exc:
            last = exc
    raise LLMError("The AI service returned an unreadable reply") from last


def _fake(user: str, task: str) -> str:
    """Deterministic stand-ins for tests and offline development."""
    if task == "summary":
        text = re.search(r"<document>\n(.*?)\n</document>", user, re.S)
        body = text.group(1) if text else ""
        sent = next((x.strip() for x in re.split(r"(?<=[.!?])\s+", body) if " shall " in x), "")
        quote = re.sub(r"^\[p\.\d+\]\s*", "", sent)
        return json.dumps(
            {
                "executive_summary": "This document sets out the parties' obligations and the terms of their relationship.",
                "obligations": [
                    {"party": "The Client", "obligation": "Meet the stated obligations", "consequence": "", "quote": quote, "page": 1}
                ]
                if quote
                else [],
                "risks": [],
            }
        )
    if task == "compare":
        return "The revised version changes the clauses listed below."
    if "HALLUCINATE" in user:
        return 'The Client must pay a penalty of $5,000 within 10 days [1]. See "the secret clause" [2].'
    m = re.search(r'<source id="1"[^>]*>\n(.*?)\n</source>', user, re.S)
    words = (m.group(1) if m else "").split()[:14]
    return f'"{" ".join(words)}" [1]'
