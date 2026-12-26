---
name: systematic-debugging
description: Find the root cause of a bug or failure before changing anything
version: 1.1.0
category: workflows
tags: [debugging, root-cause, troubleshooting, homelab]
status: published
confidence: 1.0
source: builtin
owner: ""
created: "2026-10-13T00:00:00Z"
---

## When to Use

Use when something is broken, failing, slow or behaving unexpectedly: an error message, a crashing service, a failing test, a container that will not start.

## Procedure

1. Reproduce the problem and write down the exact symptom, error text and where it appears.
2. Read the full error and the relevant logs or code before guessing; note what changed recently. Output truncated to a file: read that file (ranges or search), don't rerun.
3. Form one hypothesis about the cause and the smallest check that would confirm or rule it out.
4. Run that check. If it rules the hypothesis out, form the next one; change one thing at a time.
5. Once the cause is confirmed, make the smallest fix for it and leave unrelated issues as notes.
6. Re-run the original reproduction to show the symptom is gone. A long command runs in the background (first line `#!bg`; poll with `manage_bg_jobs`), never started twice.

## Pitfalls

- Several fixes at once hide which one worked and can add new problems.
- A symptom that disappears after a restart has not been explained; keep looking or say so.
- Installing packages or changing global config before confirming they are missing and needed.
- Three failed hypotheses usually mean the mental model is wrong: step back and re-read the evidence.

## Verification

- The root cause is stated with the evidence that confirmed it.
- The original reproduction now passes, and that output is shown.
