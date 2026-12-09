---
name: voice-ghostwriter
description: >-
  Learns how YOU write from text you wrote yourself (Claude Code sessions, Telegram export, LinkedIn export,
  sent mail, your own files) and rewrites any AI draft (LinkedIn post, DM, email, comment) so it reads like
  you wrote it. Four jobs: collect your corpus (only your lines, stored locally outside git), measure your voice
  and write a voice profile with your real phrases plus a shareable tone of voice card, rewrite a draft against it with few-shot samples, check the
  result against your own baseline. Use when someone says "rewrite this in my voice", "sounds like AI",
  "doesn't sound like me", "ghostwriter", "build my voice profile", "update my voice corpus", or before posting
  any AI-drafted text under their name. NOT a generic humanizer: without a corpus it has nothing to learn from.
---

# Voice ghostwriter

AI drafts fail the same way for everyone: they chop stories into punchy fragments, add "let's dive in" and
"save this post", put a number-claim in the title, use em dashes you never type. You then rewrite by hand.
This skill learns from how you write when no AI is involved, and from your rewrites of AI drafts.

Data lives in `$VOICE_HOME` (default `~/.local/share/voice-ghostwriter`, mode 700), outside every repo.
It holds your private chats: never copy it into a repo, a shared doc or anything you publish.

| file | what |
|---|---|
| `corpus/*.jsonl` | your texts per source: `{src, register, date, lang, era, text, ctx}`; `era=pre-ai` = before Dec 2022 |
| `corpus/pairs.jsonl` | AI draft -> your rewrite of it. The most valuable data |
| `stats.json` | your measured voice; `check.py` reads your baseline from it |
| `voice_profile.md` | THE profile: rules with your real quotes. Read it before every rewrite |
| `tone_card.md` | shareable tone of voice card for your team: values, 6 axes, dictionary. No chat quotes |

Scripts are in `scripts/` next to this file. Python 3.9+, standard library only.

## Job 1: collect the corpus

Run what you have; every source is optional. `--me` is saved after the first run.

```bash
python3 scripts/collect.py sessions                     # your typed messages in Claude Code + draft->rewrite pairs
python3 scripts/collect.py telegram --telegram path/to/result.json --me "Your Name"
python3 scripts/collect.py linkedin --linkedin path/to/LinkedInExport --me "Your Name"
python3 scripts/collect.py mbox --mbox path/to/Sent.mbox --email you@company.com
python3 scripts/collect.py files --files path/to/my-old-posts --register post
```

Exports: Telegram Desktop > Settings > Advanced > Export data (JSON, personal chats). LinkedIn > Settings >
Data privacy > Get a copy of your data. Gmail: Google Takeout > Mail (Sent), or a mail connector writing
`{date, subject, text}` rows to `$VOICE_HOME/raw/email.jsonl`, then `collect.py email`.

Only your lines are kept, never the other side. Pastes that look AI-written (em dashes + arrows + bullet lists)
are dropped; a letter or post that matches a Claude draft by 93%+ is dropped, 35-93% becomes a pair.

## Job 2: build the profile

```bash
python3 scripts/profile_stats.py > "$VOICE_HOME/stats.md"
```

Then read `stats.md` plus 30-50 samples (`examples.py` with a neutral draft, or the jsonl files) and write
`$VOICE_HOME/voice_profile.md` from `references/voice_profile_template.md`. Every rule needs a real quote and
a number from `stats.md`. Ask the user the 3 interview questions from the template before writing it.

Then write the shareable card `$VOICE_HOME/tone_card.md` from `references/tone_card_template.md`: three values,
six axes scored 1-5 with a quote each, dictionary, form rules, samples. It is the same voice for people (a
teammate, a freelancer, a Notion page), so it quotes only public text, never chats. Unknown = "to confirm".

## Job 3: rewrite a draft

1. Read `voice_profile.md`.
2. `python3 scripts/examples.py draft.txt --register post --k 6` and read the samples.
3. Rewrite. Keep the facts and the order of events; change rhythm, words, openers, endings to the profile.
   Do not invent stories, numbers or opinions the draft does not have. Do not copy typos or slang from chats
   into a post.
4. Run Job 4. Show the user the result and one line on what you changed.

## Job 4: check

```bash
python3 scripts/check.py rewrite.txt --register post   # exit 1 = hard fail
```

Hard fails: a mark you almost never use (under 0.5 per 1000 words in your corpus), "not X, but Y" after the
first line, stock AI phrases. Fix every hard fail and re-run. Soft signals are for judgment.

## Keep it honest

- After the user edits your rewrite, run `collect.py sessions` again: the new pair teaches the next rewrite.
- Re-run Jobs 1-2 monthly. A profile older than the corpus drifts.
- Posts written with AI help are the weakest source. Pre-AI text and pairs are the strongest.
