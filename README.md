# PenPrint

**Keep your business sounding like *you*, even when AI helps with the writing.**

You don't need to be technical to use it. If you can say "that doesn't sound like me," PenPrint can help you prove it and fix it.

---

## Does this sound familiar?

- You tried an AI tool for your newsletter or website, and the result was *fine*, but it read like everyone else.
- You'd like to use AI to save time, but you worry your customers will notice. You worry that you'll lose the voice you've spent years building.
- You're not a "tech person," and every new tool feels like one more thing that might go wrong.

That's completely normal, and it's fixable. Your voice is worth protecting, and a little help goes a long way.

## What PenPrint does

PenPrint is a gentle second pair of eyes for your writing. It works in three friendly steps:

1. **It reads your own writing.** Point it at your website (WordPress works today) or hand it a collection of things you've written. It learns the way you actually write: how long your sentences run, the words you reach for, and the habits you'd never have.
2. **You stay in charge.** PenPrint suggests simple "house rules" (for example, *"you never use fancy dashes"*). You approve or reject each one. Nothing becomes a rule until you say so, and it keeps a record of who approved what.
3. **It checks new drafts and tells you exactly what to change.** Whether you or an AI wrote the draft, PenPrint points to the exact words that don't sound like you and suggests a plain fix. No guesswork: every point it takes off is explained.

Here's what it looks like. It shows the line and the word, says what's off and offers a fix:

```text
post.md:3:6   block  EXTRA_PHRASE      Banned phrase 'meaningful' from the voice profile.
post.md:3:25  block  PERFORMATIVE_VERB 'fosters' is a performative verb. Use 'builds'.
post.md:3:49  block  EM_DASH           Em dash in prose. Use a comma or a period.
```

## What PenPrint will never do

We built it to be a safe, calm tool. It will never:

- **Post, publish or send anything** on your behalf.
- **Rewrite your words behind your back.** It only points things out. You decide what to change.
- **Accuse anyone.** It tells you whether a text matches your voice, never who or what wrote it.
- **Use your writing to train an AI.** There is no AI model inside the checker at all, so the same text always gets the same answer.
- **Keep your text in its log.** The log records a fingerprint of each check, not the words.

## Who it's for

- **Small business owners** who want AI help without losing their voice.
- **The people who help them**: web designers, agencies, virtual assistants and marketers who look after someone else's website.
- **Anyone who writes a lot** and wants a patient, consistent editor.

## Getting started

**If you have a web person:** show them this page and ask them to set up PenPrint. It takes them a few minutes with Docker (see the [technical reference](docs/TECHNICAL.md)). After that, you can check a draft with one command:

```bash
penprint check my-draft.md --profile my-profile.json
```

**If you're comfortable with a terminal,** the reference has everything: building a profile from a WordPress site, approving rules, and checking drafts from the command line or from an AI assistant.

## Small questions, plain answers

**Do I need to know how to code?** No. Someone technical sets it up once, and after that checking a draft is one command.

**Is my writing private?** Yes. You run PenPrint yourself, so your writing stays on your machine or your server. It never sends your text to an AI service to check it.

**Will it work with my website?** WordPress works today. Anything else works if you can give PenPrint your text.

**Does it write for me?** Not yet. PenPrint checks and guides. It's built to sit alongside whatever writing tool you like, and it helps that tool stay in your voice.

**What does it cost?** PenPrint is free and open source. You only pay for wherever you run it.

**Is it finished?** It's early, and honest about it. So far it has been tried on one real website, it's English-only for now, and it needs a good amount of your own writing to learn from (about 5,000 words to start, 20,000 for best results).

## Where it's going

We're building toward a calm, simple helper that any small business can lean on, so keeping your voice never feels like a technology project.

## Built on good foundations

PenPrint stands on the open-source [write-like-me](https://github.com/Hiro-Inagawa/write-like-me) project (MIT licence), with thanks to its author. See [`third_party/write_like_me/NOTICE.md`](third_party/write_like_me/NOTICE.md).

Made with care by [WebDevs](https://webdevs.net).

## For developers

The [technical reference](docs/TECHNICAL.md) covers the API, the command line, the MCP server, rule packs, drift reports and the Claude Code hook.
