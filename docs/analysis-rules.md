# Analysis rules (Personal Tracking and the connections)

All rules are deterministic and run on this machine. Precision is preferred over recall: a
missed finding costs less than a wrong one. Every finding names the rule that fired (`basis`,
as `rule.id: detail`), cites turn indexes, and can be edited, rejected or re-assigned.

## 1. Import formats and sources

Researched 2026-12-31. None of the export formats is a published, stable schema, so the parsers
read defensively and report a file they do not understand instead of guessing.

| Format | What is read | Sources |
|---|---|---|
| ChatGPT `conversations.json` | `mapping` walked from `current_node` to the root (deepest leaf if it is missing); only `user` and `assistant`; hidden messages, tool calls, tool output and reasoning skipped; `model_slug`, else `default_model_slug` | [OpenAI: exporting your history](https://help.openai.com/en/articles/7260999-how-do-i-export-my-chatgpt-history-and-data) (ZIP with JSON data files); field layout from [this December 2026 write-up](https://dev.to/linkguardtools/chatgpt-conversationsjson-active-branch-claude-blocks-and-in-browser-search-measured-in-one-html-2g41) and [this one on branches](https://dev.to/lukaslabs/why-naive-chatgpt-conversationsjson-parsers-break-on-regenerated-replies-and-how-to-walk-mapping-2221) |
| Claude `conversations.json` | `chat_messages` with `sender`; `content` text blocks and artifact bodies, `text` as fallback; thinking and tool blocks skipped; attachment names only; branch = newest message followed back through `parent_message_uuid`, else file order | [Claude: export your data](https://support.claude.com/en/articles/9450526-export-your-claude-data); [field layout, December 2026](https://dev.to/ashimanski/reading-claudes-conversationsjson-branches-artifacts-and-a-node-script-to-markdown-5a8d) |
| Gemini, Takeout > **My Activity** > Gemini Apps | `MyActivity.json` (`title` "Prompted …", `time`, `safeHtmlItem[].html`) or `My Activity.html` (prompt, then time, then reply). The Takeout product called "Gemini" holds Gems, not chats | [Google support thread](https://support.google.com/gemini/thread/456722291/export-gemini-chat-activity-but-no-chats-only-supports-gems-and-scheduled-actions?hl=en); [Takeout importer source](https://github.com/davidmalko87/gemini-chat-exporter/blob/master/gemini_export/takeout.py); [viewer notes](https://thefreeconverter.com/ai-tools/gemini-export-viewer) |
| Generic JSON | `messages: [{role, content}]`, alone, in a list, or under `conversations` | CONTRACT / brief |
| Pasted text and Markdown | role markers, below | ChatGPT "You said:" / "ChatGPT said:" headings: [November 2026 DOM notes](https://dev.to/tablesnap_studio/chatgpt-switched-to-codemirror-6-notion-dropped-roletable-real-2026-dom-pitfalls-in-chrome-mv3-23hp). Gemini "You said" / "Gemini said": [a paste viewer](https://og.cc.cd/chat-export/) |

**Weakly sourced:** Claude's web copy label "Claude responded:" rests on third-party pages that
quote it, not on documentation. "User:", "Human:", "Me:", "Assistant:", "AI:", `## User` and
`**User:**` are accepted too.

**Paste rules**

- A copied web chat is recognised by its "… said:" headings; then only those split turns.
- Otherwise the first user marker sets the style (plain, bold or heading) and exactly one
  assistant name in that style counts, so a "**Claude:**" bullet inside an answer stays text.
- Markers inside code fences are ignored. "You said this earlier" is prose (no colon).
- Text with no marker is one `unknown` turn with `needs_role_review`. Nothing is guessed.
- Several conversations: a line of `=====`, `--- new conversation ---`, or a `# Title` directly
  before a new user message. A plain `---` never splits (answers use it as a rule).
- Gemini Takeout has no threads: prompts are grouped by the owner's local day unless the record
  links to `/app/<id>`.

Limits for pasted text and small files (`/imports/preview`): 5 MiB and 20,000 messages. ZIP
files are refused there; full exports go to the upload route.

### Full data exports (`/imports/upload`)

| Upload | Read |
|---|---|
| ChatGPT or Claude `.zip` | `conversations.json`, or the numbered `conversations-000.json` shards of newer ChatGPT exports, at any folder depth. Nothing else (not `shared_conversations.json`, attachments or projects) |
| Gemini Takeout `.zip` | `Gemini Apps` `MyActivity.json`, else `My Activity.html` |
| a bare `.json` (or activity `.html`) file | the same formats |

Source for the shards and the double zip: a
[2026 export viewer](https://github.com/Gusarovv/chatgpt-export-viewer) reports that recent
ChatGPT exports split the file into numbered shards, and that exports requested through the
Privacy Portal wrap them in a second ZIP. **A ZIP inside a ZIP is refused** with "unzip it once
and upload the inner .zip".

Limits: 512 MiB per upload and per uncompressed file inside a ZIP (declared size and bytes
actually read are both checked); one conversation over 50 MiB is skipped with a warning and the
rest are kept; a password-protected or damaged ZIP, or JSON that is not a list, is refused and
the file deleted.

The file is streamed to `RICHARD_DATA_DIR/imports/` (folder 0700, file 0600), read without
extracting, and decoded one conversation at a time. The index holds titles (only the export's
own, redacted), dates, model, message count and fingerprint, never message text. A batch preview
takes at most 50 conversations, 32 MiB of export JSON and 20,000 messages (always at least
one), oldest first so each batch builds on the history before it. The file is deleted on cancel,
when every conversation has been imported or skipped, on data deletion, or 30 minutes after it
was last used (a background job, any personal request, and start-up).

## 2. Redaction, duplicates, revisions

Redacted before storage: provider key prefixes (OpenAI, Anthropic, GitHub, Slack, AWS,
Fireworks, Google, Hugging Face and similar), JWTs, private-key blocks, `password: …`,
high-entropy values next to words such as key, token or secret, credentials in URLs, emails,
phone numbers, and card numbers that pass the Luhn check. The preview shows each one; the owner
can keep the original or add spans. Without an `accept` list every detection stays redacted.

Deliberately left alone: a bare 10-digit number without "phone"/"mobile"/"call" (it may be a
parameter count), 40-character commit hashes, `max_tokens=4096`.

Fingerprint = SHA-256 of the normalised role-labelled turns (before redaction, so the same paste
is recognised whatever was redacted). Same fingerprint: duplicate, nothing stored. Same origin
and external ID with different content: a revision (`revision_of`). The older version stays
readable but no longer counts anywhere.

Raw text lives only in `import_previews`. It is deleted on confirm, cancel, or after 30
minutes (a queued job, plus a purge before any personal request).

## 3. Findings

The owner's words and the AI's words are kept apart. Code blocks and quoted lines in your
messages are not read as your words. In a message longer than 2,500 characters (probably pasted
material) no first-person claim is read. A pasted AI answer is treated as AI text.

| Kind | Fires when | Does not fire for |
|---|---|---|
| `question` | your sentence ends in "?" or starts "how do…", "what is…", "explain…" | "Is that right?" (confirmation only); a request for work |
| `delegated_task` | your sentence starts with write, fix, research, plan, draft… (after "please", "can you") | "Explain…", "Give me an example", "Build failed…", "Plan is to…" |
| `concept_mention` | a taxonomy alias appears. `mention.you` or `mention.ai` | alias inside another word |
| `topic` | a concept appears in two or more messages | |
| `new_concept` | see “New concepts” below | a passing mention; anything you said first |
| `familiar_concept` | "I/we use, run, deployed, built, measured…" with the concept | the same conversation asks about it, doubts it or corrects it |
| `struggle` | "I don't understand", "I'm confused", "explain that again", or the same question twice | |
| `misunderstanding` | your belief ("I think…", "…right?") or statement, then a reply opening "Not quite", "That's not right", "Actually, …" | a plain yes/no question answered "No" |
| `repeated_question` | most content words match a question in an earlier or the same conversation | |
| `unanswered_question` | no reply follows, or the reply says it does not know | |
| `research` | "I'm looking into…", or three or more messages asking about one concept | |
| `decision` | "I've decided…", "I'll go with…". `decision.own` or `decision.after-suggestion` | "Should we…?", "If we…" |
| `idea` | "What if we build…", "I have an idea", "Idea:" | "What if we run out of memory?" |
| `independent_insight` | "I figured out", "turns out", "I measured" | "turns out you were right" |
| `accepted_without_question` | a long or code answer, then only "ok", "thanks", "great" | any follow-up question |
| `questioned_suggestion` | after an answer: "are you sure", "I disagree", "but doesn't…" | |
| `verified_suggestion` | after an answer: "I tested it", "I checked the docs" | |
| `follow_up` | "I'll test/check/benchmark…", "TODO:" | |
| `project` | a known project name or repo, or a github.com link you shared | |
| `prompt_transfer` | a near-identical prompt, or a pasted answer, across two origins or models | the same origin and model |

**New concepts.** A mention is not an introduction. All of these must hold:

1. there is no earlier record of the concept;
2. you did not use it before the AI did in this conversation;
3. the AI explains it in a sentence near the alias ("X is a/an/the …", "X means", "X refers to",
   "X works by", "X stands for", "called X", "known as X", "X, which stores/lets/… ", "X: a …",
   or X as the subject of what it does, "The acceptance rule keeps …"), **or** you then ask what
   it is ("what is X?", "what does X mean", "how does X work", "explain X", "X?");
4. a core mathematics or engineering basic counts only when you ask about it.

Confidence is medium when you asked and low when only the AI explained it. Everything else stays
a `concept_mention` marked `mention.ai`. On `tests/fixtures/personal/sample_chat.txt` only the
speculative acceptance rule qualifies.

Examples: "I think a bigger batch size always lowers latency. Is that right?" followed by
"Not quite…" gives a `misunderstanding` on batching. "Great, thanks!" after a script gives
`accepted_without_question`.

`subject` is the domain with the most concept mentions (your mentions count double).

## 4. Knowledge status

Evidence rows are rebuilt from the records that exist, so a deletion or correction always
changes the numbers.

- **inferred** (conversations, reading, saved or explored developments, project events, commit
  messages): an AI mention, a saved or seen item gives `encountered`; you asking, discussing,
  reading or exploring gives `explored`. Never higher.
- **self_reported** (your "I understand this"): `understood`, labelled self-reported.
- **demonstrated**: `built` activity or a technology of a project with recorded work gives
  `implemented`; `worked`/`experimented`/`solved` activity or a successful or partial
  experiment gives `applied`; `verified` only when you record it (with a note or a link).
- `needs_attention`: a struggle, misunderstanding or "I don't understand" newer than any
  positive evidence, or two newer repeated or unanswered questions. A mention is not positive
  evidence.
- Your override wins and is labelled. The evidence stays visible.

Experiment concepts come only from filled-in fields: engine, quantisation, speculative method
(draft model; the acceptance algorithm only if you recorded an acceptance rate), GPU, GPU memory
(if you recorded memory used), measured speeds, concurrency above 1, and cost inputs.

## 5. Gaps

A missing record is not evidence that the owner does not know something. Practical experience is
taken at its word, and a gap needs either **positive trouble** or **real volume**.

- **Discussion**: a conversation, read or log where you engaged with the concept. An AI mention
  alone never counts.
- **Applied record**: demonstrated evidence (project, experiment, recorded work).
- **Trouble**: a misunderstanding, a confusion or struggle, your own "I don't understand this",
  or a "what is X?", "what does X mean?" or "how does X work?" question, newer than any positive
  evidence for X. Other questions are not trouble, including "how does X work in vLLM?", which
  asks about one setup.
- **In use**: applying a concept puts every prerequisite and parent topic of it in use. They are
  never reported as missing because records are absent.
- **School-level basics** (marked `basic` in the taxonomy: algebra, fractions, ratios, exponents,
  logarithms, functions and graphs) are never reported from absence.

| Gap | Rule |
|---|---|
| `shallow_area` | a subject with 5+ discussions **or** 2+ applied records, on 2+ different days, has a core part with no record (not in use, not basic). Or 5+ discussed concepts in one domain across 5+ records on 2+ days, none understood or used |
| `frequent_not_understood` | 3+ records **and** trouble |
| `missing_math_foundation` | trouble in a concept; a **direct** maths prerequisite of it has no evidence of understanding |
| `missing_prerequisite` | the same for a non-maths prerequisite of a concept you have not used |
| `advanced_without_fundamentals` | the same for a concept you **have** used, with trouble newer than the use |
| `repeated_asking` | 3+ questions to AI about one concept |
| `industry_never_encountered` | in 3+ developments of the last 90 days, no record of yours, not in use, not basic |
| `stale_topic` | 2+ discussions or applied records, then nothing for 90 days, while other things were recorded since; not basic, and nothing used in the last 90 days stands on it |
| `practice_theory_mismatch` | 2+ concepts in a domain used with no recorded study; only once 20+ conversations are imported |
| `strong_area` | 3+ demonstrated concepts in a domain |

**Why these thresholds.** The SPEC's own example fires after 14 discussions and 2 deployments.
One or two mentions say nothing about depth, so a shallow area needs 5 discussions or 2 applied
records, and they must fall on 2 different days so that one long session (or one piece of work
that left several records) does not count as volume. Only direct prerequisites are named:
two steps down, the link to your actual confusion is a guess.

**Thin evidence.** Under 20 imported conversations, every gap carries `caveats`: "Based on N
imported conversations. That is little to go on: something missing from your record may simply not
have been imported." An empty list of gaps carries no caveat.

One concept is named once among `shallow_area`, `advanced_without_fundamentals`,
`frequent_not_understood` and the two missing-foundation kinds, in that order.

## 6. AI dependency, activities, experiments, analytics

- Delegated counts and suggestion counts come from findings. `suggestions.of` = AI answers you
  replied to. `independent_share` = unaided ÷ (unaided + AI-assisted) activities that state it;
  activities imported from conversations are excluded. A project's AI share needs 5 signals and
  your own value overrides what is shown.
- Active day = at least one activity; inactive = a day up to today with none. Heatmap levels are
  quartiles of the daily count over active days in the range.
- Cost per million tokens = hourly cost ÷ (aggregate tokens per second × 3,600) × 1,000,000,
  only when both exist. Runs are comparable when model, GPU and engine are recorded and equal.
  Bests use successful runs; a run is labelled a best only when its group has two.
- Weeks start Monday. Days are the owner's timezone (default Asia/Kolkata).

## 7. Connections

**What you missed** (first rule that applies): explored (marked, noted or read) → already
researched (you looked into at least half of its specific concepts after it appeared) → aware
(seen or saved) → missed (price change on something you use, or touches a project) → partially
explored (you know some of its concepts) → missed (model you use, or personal score 60+) →
unexplored.

**Personalised:** project technology or repo named; a newer same-category model with a better
**sourced** result on a shared benchmark; a sourced price drop; an engine or GPU your runs used;
a concept from an open problem; a model or method you tested; a possible answer to an unanswered
question; a startup focus term; or globally important and outside your record. One problem or
experiment explains at most three developments per rule.

**Freshness:** a follow-on to a model you evaluated; a sourced price drop; a claimed speed-up
for something you recorded earlier (never from negated, disputed or rumoured text); a reported
fix for a problem you hit; an updated saved paper; a release of a repository in your record.
