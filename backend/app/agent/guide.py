"""Website knowledge for LLUVIA: sections of docs/USER_GUIDE.md picked by topic (read-only, no network)."""
from __future__ import annotations

import re
from functools import lru_cache

from app.core.config import REPO_ROOT

GUIDE = REPO_ROOT / "docs" / "USER_GUIDE.md"
_START = ("What ORBIS is", "Getting started (step by step)")
_STOP = {"the", "a", "an", "to", "of", "and", "or", "in", "on", "is", "it", "how", "do", "i", "what", "does", "for", "my",
         "me", "can", "you", "this", "that", "with", "use", "where", "why", "page", "website", "orbis", "explain", "about"}


@lru_cache(maxsize=1)
def sections() -> dict[str, str]:
    """{title: body} for every '## ' section of the guide."""
    parts = re.split(r"^## ", GUIDE.read_text(encoding="utf-8"), flags=re.M)[1:]
    return {p.split("\n", 1)[0].strip(): p.split("\n", 1)[1].strip() for p in parts}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9δΔ]+", text.lower()) if w not in _STOP and len(w) > 1}


def lookup(topic: str, k: int = 3) -> dict:
    secs = sections()
    q = _words(topic)
    if not q:
        return {"topics": list(secs), "sections": {t: secs[t] for t in _START}, "source": "docs/USER_GUIDE.md"}
    # title words count three times as much as body words
    score = {t: 3 * len(q & _words(t)) + len(q & _words(b)) for t, b in secs.items()}
    best = [t for t in sorted(secs, key=lambda t: -score[t]) if score[t] > 0][:k]
    return {"topics": list(secs), "sections": {t: secs[t] for t in (best or _START)},
            "matched": bool(best), "source": "docs/USER_GUIDE.md"}
