#!/usr/bin/env python3
"""collect.py: build YOUR voice corpus from text you wrote yourself. Only your lines, never the other side.

Everything stays on your machine in $VOICE_HOME (default ~/.local/share/voice-ghostwriter, mode 700).
It holds private chats: never copy it into a repo, a shared doc or a prompt you publish.

Sources (each one optional; run what you have):
  sessions   your own typed messages in Claude Code (~/.claude/projects/*/*.jsonl)        -> chat
             + pairs: an AI draft Claude gave you -> your rewrite of it (the most valuable data)
  telegram   Telegram Desktop export, JSON format (Settings > Advanced > Export data)     -> chat
  linkedin   LinkedIn data export folder: messages.csv (your DMs), Shares.csv (posts),
             Comments.csv (your comments)                                                -> chat/post/comment
  mbox       sent mail as .mbox (Google Takeout > Mail, or Apple Mail export)            -> email
  email      rows fetched through a mail connector, see SKILL.md                          -> email
  files      a folder of .txt/.md you wrote yourself (old posts, letters, notes)          -> --register

    python3 collect.py sessions
    python3 collect.py telegram --telegram ~/Downloads/Telegram\\ Desktop/DataExport/result.json --me "Your Name"
    python3 collect.py linkedin --linkedin ~/Downloads/Basic_LinkedInDataExport --me "Your Name"
    python3 collect.py mbox --mbox ~/Downloads/Sent.mbox --me you@company.com
    python3 collect.py files --files ~/Documents/my-posts --register post
    python3 collect.py --selftest

Your name/email is saved in $VOICE_HOME/config.json after the first run, so later runs need no --me.
Rows: {src, register, date, lang, era, text, ctx}. era = "pre-ai" before 2022-12 (ChatGPT): the cleanest signal.
"""
from __future__ import annotations

import argparse
import csv
import difflib
import glob
import html
import json
import mailbox
import os
import re
import sys
from email.header import decode_header, make_header
from pathlib import Path

HOME = Path(os.environ.get("VOICE_HOME", Path.home() / ".local/share/voice-ghostwriter"))
CORPUS = HOME / "corpus"
CONFIG = HOME / "config.json"
PROJECTS = Path(os.environ.get("CLAUDE_PROJECTS", Path.home() / ".claude/projects"))
AI_START = "2022-12"  # ChatGPT release: text older than this was written by hand

DROP_PREFIX = ("<", "Background (from the session", "Task (from the session", "This session is being continued",
               "Base directory for this skill", "Caveat:", "[Request interrupted")


# ---------- text helpers ----------

def lang(s: str) -> str:
    letters = [c for c in s if c.isalpha()]
    if not letters:
        return "?"
    cyr = sum("Ѐ" <= c <= "ӿ" for c in letters) / len(letters)
    return "cyr" if cyr >= 0.6 else ("latin" if cyr <= 0.1 else "mixed")


def ai_paste(t: str) -> bool:
    """Text you pasted from an AI or a doc rather than typed: em dash, arrows, checkmarks, markdown, bullet stacks."""
    lines = [l for l in t.splitlines() if l.strip()]
    bullets = sum(bool(re.match(r"\s*([-•→*]|\d+[.)])\s", l)) for l in lines)
    return bool(re.search(r"[—→✅❌✓]|\*\*|^#+ ", t, flags=re.M)) or bullets >= 3 or len(re.findall(r"https?://", t)) >= 2


def tidy(t: str) -> str:
    t = re.sub(r"https?://\S+", "", t)
    return re.sub(r"[ \t]+", " ", t).strip()


def keep(t: str) -> bool:
    return len(t.split()) >= 3 and not ai_paste(t)


def similarity(a: str, b: str) -> float:
    wa, wb = re.findall(r"\w+", a.lower()), re.findall(r"\w+", b.lower())
    return difflib.SequenceMatcher(None, wa, wb, autojunk=False).ratio() if wa and wb else 0.0


def row(src: str, register: str, date: str, text: str, ctx: str = "") -> dict:
    date = (date or "")[:10]
    return {"src": src, "register": register, "date": date, "lang": lang(text),
            "era": "pre-ai" if date and date < AI_START else "ai-era", "text": text, "ctx": ctx}


def config(me: str | None = None, email: str | None = None) -> dict:
    c = json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
    if me:
        c["me"] = me
    if email:
        c["email"] = email
    if me or email:
        HOME.mkdir(parents=True, exist_ok=True)
        CONFIG.write_text(json.dumps(c, ensure_ascii=False, indent=1))
    return c


def is_me(name: str, me: str) -> bool:
    n, m = (name or "").strip().lower(), (me or "").strip().lower()
    return bool(n and m) and (n == m or n.startswith(m) or m.startswith(n))


# ---------- Claude Code sessions: your prompts + draft->rewrite pairs ----------

def msg_text(d: dict) -> str:
    c = d.get("message", {}).get("content", "")
    if isinstance(c, list):
        c = "\n".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
    return c or ""


def is_human(d: dict) -> bool:
    if d.get("type") != "user" or d.get("isMeta") or d.get("isSidechain"):
        return False
    o = d.get("origin")
    if o is not None:  # newer Claude Code marks typed messages explicitly
        return o.get("kind") == "human"
    c = d.get("message", {}).get("content")
    return isinstance(c, str) or (isinstance(c, list) and all(x.get("type") == "text" for x in c if isinstance(x, dict)))


def clean_prompt(t: str) -> str:
    t = re.sub(r"<pasted_content[^>]*>.*?</pasted_content[^>]*>", " ", t, flags=re.S)
    t = re.sub(r"<([a-z-]+)[^>]*>.*?</\1>", " ", t, flags=re.S)
    t = re.sub(r"```.*?```", " ", t, flags=re.S)  # pasted code / text blocks are not your prose
    return tidy(t)


def text_blocks(s: str) -> list[str]:
    """Drafts Claude handed you: fenced text blocks of 25+ words."""
    return [b.strip() for b in re.findall(r"```(?:text|plain|markdown|md)?\n(.*?)```", s, flags=re.S)
            if len(b.split()) >= 25]


def collect_sessions():
    prompts, pairs, seen, ai_blocks = [], [], set(), []
    for f in sorted(glob.glob(str(PROJECTS / "*/*.jsonl"))):
        last: list[str] = []
        for line in open(f, errors="ignore"):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("type") == "assistant":
                tb = text_blocks(msg_text(d))
                ai_blocks += tb
                last = tb or last
                continue
            if not is_human(d):
                continue
            raw = msg_text(d)
            if raw.lstrip().startswith(DROP_PREFIX):
                continue
            t = clean_prompt(raw)
            if len(t.split()) < 4 or t in seen:
                continue
            seen.add(t)
            date = d.get("timestamp", "")
            if not ai_paste(raw):
                prompts.append(row("sessions", "chat", date, t, Path(f).parent.name[-20:]))
            for b in last:  # your rewrite of the last draft: same words, your changes
                s = similarity(b, t)
                if 0.35 <= s <= 0.93 and len(t.split()) >= 25:
                    pairs.append({"src": "pairs", "date": date[:10], "draft": b, "final": t, "sim": round(s, 2)})
    return prompts, pairs, ai_blocks


# ---------- Telegram Desktop export ----------

def tg_text(m: dict) -> str:
    t = m.get("text", "")
    if isinstance(t, list):
        t = "".join(x if isinstance(x, str) else x.get("text", "") for x in t)
    return t


def collect_telegram(path: str, me: str | None) -> list[dict]:
    data = json.load(open(path, encoding="utf-8"))
    my_id = str((data.get("personal_information") or {}).get("user_id") or "")
    chats = (data.get("chats") or {}).get("list") or [data]  # full export or a single-chat export
    out = []
    for ch in chats:
        typ = ch.get("type", "")
        if "bot" in typ:
            continue
        for m in ch.get("messages", []):
            if m.get("type") != "message" or m.get("forwarded_from") or m.get("via_bot"):
                continue
            mine = (my_id and str(m.get("from_id", "")).endswith(my_id)) or is_me(m.get("from", ""), me or "")
            t = tidy(tg_text(m))
            if mine and keep(t):
                reg = "post" if "channel" in typ else "chat"
                out.append(row("telegram", reg, m.get("date", ""), t, f"{typ}:{ch.get('name', '')}"))
    return out


# ---------- LinkedIn data export ----------

def read_csv(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with open(p, encoding="utf-8-sig", errors="ignore") as fh:
        return list(csv.DictReader(fh))


def strip_html(t: str) -> str:
    return tidy(html.unescape(re.sub(r"<[^>]+>", " ", t or "")))


def collect_linkedin(folder: str, me: str | None) -> list[dict]:
    d, out = Path(folder).expanduser(), []
    for r in read_csv(d / "messages.csv"):
        if r.get("IS MESSAGE DRAFT", "").lower() == "yes" or not is_me(r.get("FROM", ""), me or ""):
            continue
        t = strip_html(r.get("CONTENT", ""))
        if keep(t):
            out.append(row("linkedin", "chat", r.get("DATE", ""), t, "dm"))
    for r in read_csv(d / "Shares.csv"):
        t = strip_html((r.get("ShareCommentary") or "").replace('""', '"'))
        if len(t.split()) >= 10:  # posts can be AI-assisted; era tells which to trust
            out.append(row("linkedin", "post", r.get("Date", ""), t, "post"))
    for r in read_csv(d / "Comments.csv"):
        t = strip_html(r.get("Message", ""))
        if keep(t):
            out.append(row("linkedin", "comment", r.get("Date", ""), t, "comment"))
    return out


# ---------- sent mail ----------

QUOTE_START = re.compile(r"^(On .+ wrote:|.+ написав\(ла\):|-----Original Message-----|From: |Від: |Sent from my )", re.I)


def own_part(body: str) -> str:
    """Your new words only: cut quoted history, signature, forwarded block."""
    keep_lines = []
    for ln in body.splitlines():
        if QUOTE_START.match(ln.strip()) or ln.strip() in ("--", "-- "):
            break
        if not ln.startswith(">"):
            keep_lines.append(ln)
    return tidy("\n".join(keep_lines))


def mail_body(msg) -> str:
    part = next((p for p in msg.walk() if p.get_content_type() == "text/plain"), None)
    if part is None:
        return ""
    raw = part.get_payload(decode=True) or b""
    return raw.decode(part.get_content_charset() or "utf-8", errors="ignore")


def collect_mbox(path: str, my_email: str | None) -> list[dict]:
    from email.utils import parsedate_to_datetime
    out, seen = [], set()
    for msg in mailbox.mbox(path):
        frm = str(make_header(decode_header(msg.get("From", ""))))
        if my_email and my_email.lower() not in frm.lower():
            continue
        t = own_part(mail_body(msg))
        if len(t.split()) < 5 or t in seen or ai_paste(t):
            continue
        seen.add(t)
        try:
            date = parsedate_to_datetime(msg.get("Date")).strftime("%Y-%m-%d")
        except Exception:
            date = ""
        out.append(row("mbox", "email", date, t, str(make_header(decode_header(msg.get("Subject", ""))))[:60]))
    return out


def collect_email_rows() -> list[dict]:
    """Rows {date, subject, text} that a mail connector wrote to $VOICE_HOME/raw/email.jsonl (see SKILL.md)."""
    p = HOME / "raw/email.jsonl"
    if not p.exists():
        return []
    rows = [json.loads(l) for l in open(p) if l.strip()]
    subj = lambda r: re.sub(r"^((re|fwd?|aw):\s*)+", "", (r.get("subject") or "").strip(), flags=re.I).lower()
    counts: dict[str, int] = {}
    for r in rows:
        counts[subj(r)] = counts.get(subj(r), 0) + 1
    out = []
    for r in rows:
        t = own_part(r.get("text") or "")
        if counts.get(subj(r), 0) >= 3 or len(t.split()) < 5 or ai_paste(t):  # same subject 3+ times = a template
            continue
        out.append(row("email", "email", r.get("date", ""), t, (r.get("subject") or "")[:60]))
    return out


def drop_ai_written(rows: list[dict], ai_blocks: list[str]) -> tuple[list[dict], list[dict]]:
    """A letter/post that matches a Claude draft >=93% was written by Claude: drop it. 35-93% = your edit: a pair."""
    if not ai_blocks:
        return rows, []
    idx: dict[str, set] = {}
    sh = lambda t: {" ".join(w[i:i + 5]) for w in [re.findall(r"\w+", t.lower())] for i in range(len(w) - 4)}
    for i, b in enumerate(ai_blocks):
        for s in sh(b):
            idx.setdefault(s, set()).add(i)
    own, pairs = [], []
    for r in rows:
        cand = {i for s in sh(r["text"]) for i in idx.get(s, ())}
        best, bi = max(((similarity(ai_blocks[i], r["text"]), i) for i in cand), default=(0.0, None))
        if best >= 0.93:
            continue
        if best >= 0.35 and len(r["text"].split()) >= 25:
            pairs.append({"src": "pairs", "date": r["date"], "draft": ai_blocks[bi], "final": r["text"], "sim": round(best, 2)})
            continue
        own.append(r)
    return own, pairs


# ---------- files ----------

def collect_files(folder: str, register: str) -> list[dict]:
    import datetime as dt
    out = []
    for p in sorted(Path(folder).expanduser().rglob("*")):
        if p.suffix.lower() in (".txt", ".md") and p.is_file():
            t = tidy(p.read_text(errors="ignore"))
            if len(t.split()) >= 5:
                out.append(row("files", register, f"{dt.date.fromtimestamp(p.stat().st_mtime)}", t, p.name))
    return out


# ---------- io ----------

def write(name: str, rows: list[dict]):
    CORPUS.mkdir(parents=True, exist_ok=True)
    os.chmod(HOME, 0o700)
    p = CORPUS / f"{name}.jsonl"
    with open(p, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"{name}: {len(rows)} rows -> {p}")


def selftest():
    assert clean_prompt("ok <pasted_content id=x>their text</pasted_content id=x> mine") == "ok mine"
    assert similarity("I realised one thing about AI", "I realised one thing for myself") > 0.5
    assert ai_paste("Step — next\n→ a") and not ai_paste("ok, let's do it like that")
    assert lang("привіт світ") == "cyr" and lang("hello") == "latin"
    assert own_part("Thanks, will do.\n\nOn Mon, Jan 1 Bob wrote:\n> hi") == "Thanks, will do."
    assert is_me("Jane Doe", "jane doe") and not is_me("Bob", "Jane")
    assert row("x", "chat", "2021-05-01", "hi there you")["era"] == "pre-ai"
    tg = {"personal_information": {"user_id": 7}, "chats": {"list": [{"type": "personal_chat", "name": "A", "messages": [
        {"type": "message", "from_id": "user7", "date": "2026-01-02T10:00:00", "text": ["ok, let ", {"type": "bold", "text": "do it"}, " today"]},
        {"type": "message", "from_id": "user9", "date": "2026-01-02T10:01:00", "text": "their words here ok"}]}]}}
    p = Path(os.environ.get("TMPDIR", "/tmp")) / "vg_selftest_tg.json"
    p.write_text(json.dumps(tg))
    got = collect_telegram(str(p), None)
    assert [r["text"] for r in got] == ["ok, let do it today"], got
    p.unlink()
    print("selftest ok")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sources", nargs="*", help="sessions telegram linkedin mbox email files")
    ap.add_argument("--me", help="your name exactly as it shows in Telegram / LinkedIn")
    ap.add_argument("--email", help="your address, for mbox")
    ap.add_argument("--telegram", help="path to Telegram Desktop result.json")
    ap.add_argument("--linkedin", help="path to the unzipped LinkedIn export folder")
    ap.add_argument("--mbox", help="path to a .mbox with your sent mail")
    ap.add_argument("--files", help="folder of .txt/.md you wrote")
    ap.add_argument("--register", default="post", help="register for --files: post|email|chat|comment")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    cfg = config(a.me, a.email or (a.me if a.me and "@" in a.me else None))
    me, my_email = cfg.get("me"), cfg.get("email")
    src = set(a.sources) or {"sessions"}
    pr, pa, ai_blocks = collect_sessions()  # Claude drafts are also needed to spot AI-written mail and posts
    if "sessions" in src:
        p = CORPUS / "pairs.jsonl"
        other = [r for r in (json.loads(l) for l in open(p)) if r.get("from") == "other"] if p.exists() else []
        write("sessions", pr)
        write("pairs", pa + other)
    extra_pairs = []
    if "telegram" in src:
        if not a.telegram:
            sys.exit("telegram: pass --telegram path/to/result.json (Telegram Desktop > Settings > Advanced > Export data, JSON)")
        write("telegram", collect_telegram(a.telegram, me))
    if "linkedin" in src:
        if not a.linkedin or not me:
            sys.exit("linkedin: pass --linkedin <export folder> and --me \"Your Name\" (as on your profile)")
        own, pr = drop_ai_written(collect_linkedin(a.linkedin, me), ai_blocks)
        write("linkedin", own)
        extra_pairs += pr
    if "mbox" in src:
        if not a.mbox:
            sys.exit("mbox: pass --mbox path/to/Sent.mbox and --email you@domain")
        own, pr = drop_ai_written(collect_mbox(a.mbox, my_email), ai_blocks)
        write("mbox", own)
        extra_pairs += pr
    if "email" in src:
        own, pr = drop_ai_written(collect_email_rows(), ai_blocks)
        write("email", own)
        extra_pairs += pr
    if "files" in src:
        if not a.files:
            sys.exit("files: pass --files <folder>")
        write("files", collect_files(a.files, a.register))
    if extra_pairs:
        p = CORPUS / "pairs.jsonl"
        old = [json.loads(l) for l in open(p)] if p.exists() else []
        have = {(r["draft"][:80], r["final"][:80]) for r in old}
        new = [dict(r, **{"from": "other"}) for r in extra_pairs if (r["draft"][:80], r["final"][:80]) not in have]
        write("pairs", old + new)


if __name__ == "__main__":
    main()
