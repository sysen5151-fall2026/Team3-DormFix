from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any

from config import LLM_API_KEY, LLM_MODEL, LLM_URL, SUPPORTED_CATEGORIES
from ticket_store import record_diagnostic

EMERGENCY_KEYWORDS = (
    "fire", "smoke", "gas leak", "gas smell", "severe water leak", "flooding", "electrical fire"
)


def has_emergency_signal(description: str) -> bool:
    """Conservative demo rule: ignore only explicit, local negative assertions.

    A negative in one clause must never suppress a hazard elsewhere. Ambiguous
    wording remains flagged; this is not a general natural-language classifier.
    """
    text = description.lower().replace("’", "'")
    # Split contrast/uncertainty clauses as well as sentence boundaries.
    clauses = re.split(r"[.!?;,\n]|\b(?:but|however|although|yet|except)\b", text)
    keywords = "|".join(re.escape(k) for k in sorted(EMERGENCY_KEYWORDS, key=len, reverse=True))
    for clause in clauses:
        matches = list(re.finditer(r"\b(?:" + keywords + r")\b", clause))
        if not matches:
            continue
        if re.search(r"\b(?:maybe|possibly|possible|unsure|uncertain|not sure|cannot rule out|can't rule out)\b", clause):
            return True
        for match in matches:
            before = clause[:match.start()]
            after = clause[match.end():]
            negative_before = re.search(
                r"(?:^|\b)(?:no(?: signs? of)?|without|not|isn't|aren't)\s+$", before
            )
            negative_after = re.match(
                r"\s+(?:is|was)\s+not\s+(?:present|observed|detected)\b", after
            )
            if not negative_before and not negative_after:
                return True
    return False


def _category_from_text(text: str) -> str | None:
    t = text.lower()
    if any(k in t for k in ("sink", "toilet", "leak", "faucet", "pipe", "drain")):
        return "plumbing"
    if any(k in t for k in ("outlet", "power", "light", "breaker", "electrical")):
        return "electrical"
    if any(k in t for k in ("fridge", "refrigerator", "oven", "stove", "dishwasher", "microwave", "washer", "dryer")):
        return "appliances"
    if text.strip():
        return "general"
    return None


def _heuristic(description: str, provided: dict[str, Any]) -> dict[str, Any]:
    category = provided.get("category") or _category_from_text(description)
    summary = description.strip()[:180] if description.strip() else None
    location = None
    if provided.get("building") and provided.get("room"):
        location = f"{provided['building']}, {provided['room']}"
    return {
        "category": category if category in SUPPORTED_CATEGORIES else None,
        "summary": summary,
        "location": location,
        "availability": provided.get("availability") or None,
        "missing_fields": [],
        "source": "local-heuristic",
    }


def _call_llm(description: str, provided: dict[str, Any]) -> dict[str, Any]:
    if not LLM_URL:
        raise RuntimeError("No LLM endpoint configured")
    prompt = {
        "description": description,
        "provided": provided,
        "allowed_categories": list(SUPPORTED_CATEGORIES),
        "instruction": (
            "Return one JSON object with only category, summary, location, availability, missing_fields. "
            "Use null for unknown values. Never invent building/room/access. Never return priority or assignee."
        ),
    }
    body = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": "You are an advisory intake parser for routine non-emergency student housing maintenance."},
            {"role": "user", "content": json.dumps(prompt)},
        ],
        "temperature": 0,
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(
        LLM_URL,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {LLM_API_KEY}"} if LLM_API_KEY else {}),
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        record_diagnostic("ai_connection", "failure", type(exc).__name__)
        raise RuntimeError("AI service unavailable") from exc
    try:
        content = payload["choices"][0]["message"]["content"]
        data = json.loads(content)
    except Exception as exc:
        record_diagnostic("ai_response", "failure", "malformed_response")
        raise RuntimeError("AI response malformed") from exc
    allowed = {"category", "summary", "location", "availability", "missing_fields"}
    data = {k: v for k, v in data.items() if k in allowed}
    if data.get("category") not in (*SUPPORTED_CATEGORIES, None):
        data["category"] = None
    if not isinstance(data.get("missing_fields", []), list):
        raise RuntimeError("AI missing_fields must be a list")
    data["source"] = "configured-llm"
    return data


def structure_request(description: str, provided: dict[str, Any] | None = None, use_ai: bool = True) -> dict[str, Any]:
    provided = dict(provided or {})
    emergency = has_emergency_signal(description)
    fallback = False
    if use_ai and LLM_URL:
        try:
            suggestions = _call_llm(description, provided)
        except Exception:
            suggestions = _heuristic(description, provided)
            fallback = True
    else:
        suggestions = _heuristic(description, provided)
        fallback = bool(use_ai and not LLM_URL)
        if fallback:
            record_diagnostic("ai_connection", "degraded", "no_endpoint_configured")

    draft = {
        "description": description.strip(),
        "building": (provided.get("building") or "").strip(),
        "room": (provided.get("room") or "").strip(),
        "category": (provided.get("category") or suggestions.get("category") or "").strip(),
        "availability": (provided.get("availability") or suggestions.get("availability") or "").strip(),
        "resident_contact": (provided.get("resident_contact") or "").strip(),
    }
    missing = [f for f in ("description", "building", "room", "category", "availability") if not draft.get(f)]
    suggestions["missing_fields"] = missing
    return {
        "draft": draft,
        "suggestions": suggestions,
        "missing_fields": missing,
        "manual_fallback": fallback,
        "emergency_warning": emergency,
    }
