#!/usr/bin/env python3
"""examples.py: pick k of YOUR real texts closest to a draft, as few-shot samples before a rewrite.

    python3 examples.py draft.txt --register post     # post | chat | email | comment
    python3 examples.py draft.txt --k 8
    python3 examples.py --selftest

Pool per register: post = your rewrites of AI drafts first, then your posts (written before AI first);
chat / email / comment = your texts of that register, pre-AI first. Falls back to all your text if the register is empty.
Private: samples may quote your chats. Show them to the model, never paste them into what you publish.
"""
from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path

HOME = Path(os.environ.get("VOICE_HOME", Path.home() / ".local/share/voice-ghostwriter"))
SOURCES = ("sessions", "telegram", "linkedin", "mbox", "email", "files")


def load(name: str) -> list[dict]:
    p = HOME / "corpus" / f"{name}.jsonl"
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()] if p.exists() else []


def pool(register: str) -> list[str]:
    rows = [r for n in SOURCES for r in load(n)]
    mine = sorted((r for r in rows if r["register"] == register), key=lambda r: r.get("era") != "pre-ai")
    texts = [r["text"] for r in mine]
    if register == "post":
        texts = [p["final"] for p in load("pairs")] + texts
    return texts or [r["text"] for r in rows]


def stems(t: str) -> set[str]:
    return {w[:5] for w in re.findall(r"\w+", t.lower()) if len(w) > 3}


def pick(draft: str, texts: list[str], k: int) -> list[str]:
    d = stems(draft)
    # overlap normalised by length, so long texts do not win on size alone; stable sort keeps pool order on ties
    scored = sorted(texts, key=lambda t: len(d & stems(t)) / (len(stems(t)) ** 0.5 + 1), reverse=True)
    out, seen = [], set()
    for t in scored:
        if t[:60] not in seen:
            seen.add(t[:60])
            out.append(t)
        if len(out) == k:
            break
    return out


def selftest():
    texts = ["We shipped the outbound campaign last week and got replies.", "Lunch was great today.",
             "We shipped the outbound campaign last week and got replies."]
    got = pick("outbound campaign replies", texts, 2)
    assert got[0].startswith("We shipped") and len(got) == 2 and got[1] == "Lunch was great today.", got
    print("selftest ok")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("draft", nargs="?")
    ap.add_argument("--register", default="post")
    ap.add_argument("--k", type=int, default=6)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        selftest()
    else:
        for i, t in enumerate(pick(Path(a.draft).read_text(), pool(a.register), a.k), 1):
            print(f"--- example {i}\n{t[:1500]}\n")
