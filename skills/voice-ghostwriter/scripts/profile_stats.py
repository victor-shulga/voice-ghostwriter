#!/usr/bin/env python3
"""profile_stats.py: the measurable side of your voice, from the corpus collect.py built.

Writes $VOICE_HOME/stats.json (check.py reads your baseline from it) and prints stats.md-style report.
The other side (voice_profile.md: rules with your real quotes) Claude writes from this report + samples.

    python3 profile_stats.py > ~/.local/share/voice-ghostwriter/stats.md
    python3 profile_stats.py --selftest
"""
from __future__ import annotations

import difflib
import json
import os
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

HOME = Path(os.environ.get("VOICE_HOME", Path.home() / ".local/share/voice-ghostwriter"))
CORPUS = HOME / "corpus"
WORD = re.compile(r"[\w'’ʼ-]+", re.U)
STOP = set(("і й та а але в у на з із до від за що це як не я ми ви він вона вони його її їх мене мені для по про то так "
            "же би б чи ще вже теж тут там цей ця ці той ті був була були є бути "
            "the a an and or but to of in on at for with is are was were be been it this that i you we he she they my "
            "your our me us so as if not do did have has had will would can just").split())
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
FIRST = {"я", "мені", "мене", "мій", "моя", "моє", "мої", "i", "me", "my", "mine"}
WE = {"ми", "нам", "нас", "наш", "наша", "наші", "we", "us", "our"}


def load(name: str) -> list[dict]:
    p = CORPUS / f"{name}.jsonl"
    return [json.loads(l) for l in open(p, encoding="utf-8")] if p.exists() else []


def sentences(t: str) -> list[str]:
    return [p.strip(" →-•") for p in re.split(r"(?<=[.!?…])\s+|\n+", t) if WORD.search(p)]


def words(t: str) -> list[str]:
    return [w.lower() for w in WORD.findall(t)]


def rates(texts: list[str]) -> dict:
    joined = "\n".join(texts)
    n = max(len(words(joined)), 1)
    sl = [len(words(s)) for t in texts for s in sentences(t)]
    k = lambda c: round(1000 * c / n, 1)
    ws = words(joined)
    return {
        "texts": len(texts), "words": n,
        "sentence_len_median": statistics.median(sl) if sl else 0,
        "sentence_len_p90": sorted(sl)[int(0.9 * (len(sl) - 1))] if sl else 0,
        "em_dash_per_1k": k(joined.count("—") + joined.count("–")),
        "spaced_hyphen_per_1k": k(len(re.findall(r" - ", joined))),
        "exclaim_per_1k": k(joined.count("!")),
        "question_per_1k": k(joined.count("?")),
        "smiley_per_1k": k(len(re.findall(r"[:;]-?\)|\)\)|\bhaha|хаха|😅|🙂|🤷", joined, re.I))),
        "emoji_per_1k": k(len(EMOJI.findall(joined))),
        "first_person_per_1k": k(sum(w in FIRST for w in ws)),
        "we_per_1k": k(sum(w in WE for w in ws)),
    }


def ngrams(texts: list[str], n: int) -> Counter:
    """Document frequency: a sign-off repeated in 100 posts counts once per text, not 100 phrases."""
    c = Counter()
    for t in set(texts):
        for s in sentences(t):
            w = words(s)
            c.update({" ".join(w[i:i + n]) for i in range(len(w) - n + 1)})
    return c


def openers(texts: list[str]) -> Counter:
    c = Counter()
    for t in texts:
        for s in sentences(t):
            w = words(s)
            if len(w) >= 3:
                c[" ".join(w[:2])] += 1
    return c


def pair_diff(pairs: list[dict]) -> tuple[Counter, Counter]:
    """Word level: what you delete from AI drafts and what you add."""
    removed, added = Counter(), Counter()
    for p in pairs:
        a, b = words(p["draft"]), words(p["final"])
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if op in ("delete", "replace"):
                removed.update(a[i1:i2] if i2 - i1 > 3 else [" ".join(a[i1:i2])])
            if op in ("insert", "replace"):
                added.update(b[j1:j2] if j2 - j1 > 3 else [" ".join(b[j1:j2])])
    for c in (removed, added):
        for key in [key for key in c if key in STOP or key.isdigit()]:
            del c[key]
    return removed, added


def distinctive(mine: Counter, base: Counter, min_count: int = 4, top: int = 50) -> list[tuple[str, int]]:
    if not base:
        return [(g, c) for g, c in mine.most_common(top * 3) if not set(g.split()) <= STOP][:top]
    tm, tb = sum(mine.values()) or 1, sum(base.values()) or 1
    score = {g: (c / tm) / ((base[g] + 1) / tb) for g, c in mine.items() if c >= min_count}
    return [(g, mine[g]) for g in sorted(score, key=score.get, reverse=True)[:top]]


def corpus() -> dict[str, list[dict]]:
    rows = [r for name in ("sessions", "telegram", "linkedin", "mbox", "email", "files") for r in load(name)]
    by = {}
    for r in rows:
        by.setdefault(r["register"], []).append(r)
    return by


def build() -> dict:
    by, pairs = corpus(), load("pairs")
    texts = lambda rs: [r["text"] for r in rs]
    yours = texts(by.get("chat", []) + by.get("email", []) + by.get("comment", [])) + [p["final"] for p in pairs] \
        + texts([r for r in by.get("post", []) if r["era"] == "pre-ai"])
    ai = [p["draft"] for p in pairs]
    removed, added = pair_diff(pairs)
    regs = {k: rates(texts(v)) for k, v in by.items() if v}
    for k, v in by.items():  # posts written before AI are a separate, stronger signal
        pre = [r for r in v if r["era"] == "pre-ai"]
        if pre and len(pre) < len(v):
            regs[f"{k} (pre-ai)"] = rates(texts(pre))
    return {
        "registers": regs,
        "yours": rates(yours) if yours else {},
        "ai_drafts": rates(ai) if ai else {},
        "your_rewrites": rates([p["final"] for p in pairs]) if pairs else {},
        "pairs": len(pairs),
        "languages": dict(Counter(r["lang"] for v in by.values() for r in v)),
        "removed_from_ai": removed.most_common(50),
        "added_by_you": added.most_common(50),
        "openers": openers(yours).most_common(40),
        "distinctive_2g": distinctive(ngrams(yours, 2), ngrams(ai, 2)),
        "distinctive_3g": distinctive(ngrams(yours, 3), ngrams(ai, 3), min_count=3),
    }


def report(s: dict) -> str:
    out = ["# Your voice, measured", "", f"Languages: {s['languages']}", "",
           "| register | texts | words | sentence median | p90 | em dash/1k | !/1k | ?/1k | I/1k | we/1k | emoji/1k |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    rows = dict(s["registers"])
    if s["yours"]:
        rows["ALL YOURS"] = s["yours"]
    if s["pairs"]:
        rows["AI drafts you rewrote"] = s["ai_drafts"]
        rows["your rewrites"] = s["your_rewrites"]
    for k, r in rows.items():
        out.append(f"| {k} | {r['texts']} | {r['words']} | {r['sentence_len_median']} | {r['sentence_len_p90']} | "
                   f"{r['em_dash_per_1k']} | {r['exclaim_per_1k']} | {r['question_per_1k']} | "
                   f"{r['first_person_per_1k']} | {r['we_per_1k']} | {r['emoji_per_1k']} |")
    out += ["", f"Draft -> rewrite pairs: {s['pairs']}"]
    if s["pairs"]:
        out += ["You delete from AI: " + ", ".join(w for w, _ in s["removed_from_ai"][:30]),
                "You add: " + ", ".join(w for w, _ in s["added_by_you"][:30])]
    out += ["Sentence openers: " + ", ".join(w for w, _ in s["openers"][:25]),
            "Your 2-word phrases: " + "; ".join(w for w, _ in s["distinctive_2g"][:30]),
            "Your 3-word phrases: " + "; ".join(w for w, _ in s["distinctive_3g"][:30])]
    return "\n".join(out)


def selftest():
    assert sentences("I see. And it works!\n→ item") == ["I see.", "And it works!", "item"]
    r, a = pair_diff([{"draft": "this is a key milestone for agencies", "final": "this matters for agencies"}])
    assert "milestone" in r and "matters" in a, (r, a)
    assert rates(["I am here — and done!"])["em_dash_per_1k"] > 0
    print("selftest ok")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        st = build()
        HOME.mkdir(parents=True, exist_ok=True)
        (HOME / "stats.json").write_text(json.dumps(st, ensure_ascii=False, indent=1))
        print(report(st))
