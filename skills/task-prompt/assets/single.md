<!-- Single end-to-end prompt (XS/S). File: NN-<odooid>-<slug>.md
Layout: context-<project>.md, rules-block.md, then this task section after a `---` line.
Runtime: OpenCode Go or Gemini. -->

---

# Task: <PREFIX>-<id> — <card title in plain English>

Odoo: <task_url> (<stage>, <assignee or unassigned>)

**Complexity:** <XS|S> — <one-line reason>. Prompt <NN> of <total> in this set.

## The problem

<What the user sees today vs what they should see. Two to four sentences.>

## Evidence (re-check)

- `<repo>@<integration>:<path>:<line>`: <what the code does>.
- <where it is used / which endpoint feeds it>.

## Do

1. <Investigate the one unknown, if any.>
2. <The change, naming the layer it belongs in.>
3. Write the test first: <concrete input → expected output>.
4. <If UI: the e2e run to record.>

## Done when

- [ ] Given <state>, when <action>, then <observable result>.
- [ ] Given <edge case>, when <action>, then <result>.

## Open

- <undecided business rule, or "None expected. If X, ask.">
