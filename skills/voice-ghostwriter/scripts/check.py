#!/usr/bin/env python3
"""check.py: does a text read like YOU? Measured against your own baseline in $VOICE_HOME/stats.json. No LLM.

    python3 check.py draft.txt --register post        # post | chat | email | comment
    echo "..." | python3 check.py - --register chat
    python3 check.py --selftest

Exit 1 = a hard fail: fix it before you show or send the text. Report is JSON.

Hard fails: a mark you almost never use (em dash, "!": your own rate < 0.5 per 1000 words), and AI constructions
nobody writes by hand ("not X, but Y" after the first line, "let's dive in", "here's the thing", "game-changer").
Soft signals: sentence rhythm far from yours, too many 1-2 word fragments, a number-claim as the title.
Without stats.json (profile_stats.py not run yet) the marks fall back to "rarely used": dash and "!" are hard fails.
"""
from __future__ import annotations

import json
import os
import re
import statistics
import sys
from pathlib import Path

HOME = Path(os.environ.get("VOICE_HOME", Path.home() / ".local/share/voice-ghostwriter"))
RARE = 0.5  # per 1000 words: below this a mark is not part of your voice

# constructions that are AI tells in any register, EN + UK (the two languages collect.py tags)
AI_PHRASES = [
    r"let'?s dive (in|into)", r"here'?s the thing", r"game[- ]?changer", r"in today'?s (fast[- ]paced|digital)",
    r"it'?s not just about", r"unlock(ing)? (the|your) (power|potential)", r"the secret (is|sauce)",
    r"(save|bookmark) this (post|for later)", r"swipe (to|through)", r"i hope this (email|message) finds you",
    r"i wanted to reach out", r"\bdelve\b", r"\btapestry\b", r"\btestament to\b", r"key takeaway",
    r"давайте розберемо", r"секрет (у|в) тому", r"ключов(ий|е|а) (етап|момент|урок|інсайт)",
    r"справжн(ій|я|є) (магія|сила)", r"висновок простий", r"збережіть (собі )?(пост|шпаргалку|карусель)",
    r"гортайте до слайд", r"і це (лише|тільки) початок",
]
NEG_PAR = re.compile(r"\b(not|isn'?t|не)\s+[^.,!?\n]{1,40},\s*(but|а)\s", re.I)


def sentences(t: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?…])\s+|\n+", t) if re.search(r"\w", s)]


def baseline(register: str) -> dict:
    p = HOME / "stats.json"
    if not p.exists():
        return {}
    s = json.loads(p.read_text())
    return s.get("registers", {}).get(register) or s.get("yours") or {}


def check(text: str, register: str = "post", base: dict | None = None) -> dict:
    base = baseline(register) if base is None else base
    lines = [l for l in text.splitlines() if l.strip()]
    hard, soft = [], []
    dash = text.count("—") + text.count("–")
    if dash and base.get("em_dash_per_1k", 0) < RARE:
        hard.append(f"em dash x{dash}: you use {base.get('em_dash_per_1k', 0)}/1k words; write ' - ', a colon or a new sentence")
    if "!" in text and base.get("exclaim_per_1k", 0) < RARE:
        hard.append(f"'!': you use {base.get('exclaim_per_1k', 0)}/1k words")
    for i, l in enumerate(lines):
        if i > 0 and NEG_PAR.search(l):
            hard.append(f"'not X, but Y' after the first line: {l.strip()[:80]}")
    for p in AI_PHRASES:
        m = re.search(p, text, re.I)
        if m:
            hard.append(f"AI phrase: '{m.group(0)}'")
    if register == "post" and lines and re.search(r"\d", lines[0]) and re.search(r"[:.]\s*\S", lines[0]):
        soft.append("first line is a number-claim; titles that name the thing usually read more human")
    sl = [len(re.findall(r"\w+", s)) for s in sentences(text)]
    med = statistics.median(sl) if sl else 0
    mine = base.get("sentence_len_median")
    if sl and mine and not (mine * 0.6 <= med <= mine * 1.6):
        soft.append(f"sentence median {med} words, yours is {mine}")
    prose = [s for s in sentences(text) if not re.match(r"\s*([→•*-]|\d+[.)])\s", s)]  # list items may be one word
    frag = sum(1 for s in prose if len(re.findall(r"\w+", s)) <= 2)
    if sl and frag / len(sl) > 0.25:
        soft.append(f"{frag} of {len(sl)} sentences are 1-2 word fragments: AI chops stories, people connect them")
    return {"hard_fails": hard, "soft": soft, "sentence_median": med, "baseline": bool(base), "pass": not hard}


def selftest():
    calm = {"em_dash_per_1k": 0.1, "exclaim_per_1k": 0.2, "sentence_len_median": 7}
    bad = check("My AI journey: 10 steps.\nIt's not about tools, but about results!\nLet's dive in — now.", "post", calm)
    assert not bad["pass"] and len(bad["hard_fails"]) >= 4, bad
    good = check("My AI journey\n\nI thought it was not for me.\nBut in a year I went a long way with it.", "post", calm)
    assert good["pass"], good
    dashy = {"em_dash_per_1k": 3.0, "exclaim_per_1k": 2.0}  # a writer who does use dashes keeps them
    assert check("It works — and fast!", "chat", dashy)["pass"]
    assert not check("Працює — і швидко.", "chat", {})["pass"]  # no baseline: dash stays a hard fail
    print("selftest ok")


if __name__ == "__main__":
    a = sys.argv[1:]
    if "--selftest" in a:
        selftest()
        sys.exit(0)
    reg = a[a.index("--register") + 1] if "--register" in a else "post"
    src = a[0] if a and not a[0].startswith("--") else "-"
    res = check(sys.stdin.read() if src == "-" else Path(src).read_text(), reg)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    sys.exit(0 if res["pass"] else 1)
