# voice-ghostwriter

A Claude skill that learns how you write from text you wrote yourself, then rewrites AI drafts so they read like you.

1. **Collect**: your own lines from Claude Code sessions, Telegram, LinkedIn, sent mail or a folder of your texts. Never the other side of a chat.
2. **Profile**: measured voice (dashes, "!", sentence length, your phrases, what you delete from AI drafts), a private profile with your real quotes, and a shareable tone of voice card for your team (values, 6 axes, dictionary).
3. **Rewrite**: Claude rewrites a draft with the profile and your closest real texts as samples.
4. **Check**: hard fails against your own baseline, not a generic list.

Everything stays on your machine in `~/.local/share/voice-ghostwriter` (mode 700).

## Install

```bash
npx skills add <repo-url>
```

or copy `skills/voice-ghostwriter` into `~/.claude/skills/`. Then ask Claude: "build my voice profile".

## Requirements & integrations

| Integration | Used for | Required? | Auth/setup |
|---|---|---|---|
| Python 3.9+ | all scripts (standard library only) | Yes | none |
| Claude Code | sessions source + draft->rewrite pairs; runs the skill | Yes | none |
| Telegram Desktop export | your outgoing messages | No | Settings > Advanced > Export data, JSON |
| LinkedIn data export | your DMs, posts, comments | No | Settings > Data privacy > Get a copy of your data |
| Sent mail (.mbox) | your letters | No | Google Takeout > Mail, or Apple Mail export |
| Mail connector (Gmail MCP) | letters without an export | No | connector writes rows to `raw/email.jsonl` |

## Privacy

The corpus and profile quote your private chats. Do not commit `$VOICE_HOME`, do not paste samples into anything you publish.

## License

MIT
