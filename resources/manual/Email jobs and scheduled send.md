---
area: email-jobs
title: Email jobs and scheduled send
summary: "Seeded email jobs (summaries, AI replies, translation, tags, calendar items) and the scheduled-send queue: retries, restarts."
---
# Email jobs and scheduled send

Seeded email jobs (summaries, AI replies, translation, tags, calendar items) and the scheduled-send queue: retries, restarts.

## What it is

- Email jobs: built-in automations that work on your inbox in the background. Ship paused; resume in Automations.
- Scheduled send: mail queued with Schedule Send..., sent by a background poller. Reading and writing mail: [[Manual/Email]].

## Where in the UI

- Automations panel > **Built-in** group (collapsed; click its header): the seeded email jobs (Run now, Pause / Resume, Edit).
- Email panel > folder picker > Scheduled: queued mail with status and last error; cancel from there. On top, **Waiting for your approval**: mail to others the agent staged without a reviewer or card OK (`agent_email_confirm`), each with To / Cc / Bcc, account, staged / expires time, body (3 lines; click for all) and Send (asks first), Edit (opens it in the composer, the staged copy goes) and Discard (asks first; Undo in the toast).
- Editor send menu > **Schedule Send...** queues a draft.

## What you can do

### Built-in jobs

| Action | Seeded as | Does |
|---|---|---|
| `email_assistant` | Email: Inbox assistant, hourly, paused | one pass over new mail per option (Edit > Options): Summaries (Summary panel), Tags and urgent alerts (urgent / reply-soon / newsletter / marketing / spam; reminder when a fast reply is needed), Calendar events (bookings / meetings / invitations as dated tasks), Reply drafts, Translations (into Email Preferences > Translate To); default Summaries + Tags; Email account picker; Clear cache clears all five caches |
| `learn_sender_signatures` | not seeded | learns each sender's signature (3+ mails) so reader folds it |
| `email_starred_tasks` | not seeded | newly starred mail becomes a task (more than 5 in one run wait in Needs you as one approval); prompt JSON `{"list": "Inbox", "due": "tomorrow"}` |

- No mail account set up for the automation's owner (Settings > Integrations > Email, or complete legacy env IMAP/SMTP; another user's account does not count): these jobs don't run; Activity shows the run as skipped "No mail account".

### Scheduled send

- Poller checks the queue every 30 s; due mail is sent over SMTP, then copied to Sent.
- Mail server not reachable (connection refused, no route, DNS failure): nothing went out, so the mail stays queued as pending with "Mail server not reachable, trying again: ..." and the next pass retries. Still unreachable 24 h after its send time: failed with the last error.
- Outis restarted while a mail was sending: on the next start it shows as failed with "Outis restarted while sending this email; it may or may not have gone out. Check Sent before sending it again." It is never resent on its own.
- Any other send error: failed with the server's reason; the draft stays in Drafts.
- A mail that ends failed (not one still being retried) also sends an "Automation failures" notification, "Scheduled email not sent", with subject, recipient and error; tapping it opens Email ([[Manual/Phone and push]]).
- Agent mail waiting for your approval: sent only after Send (here, or Needs you > Emails to send); expires after 7 days (`AGENT_EMAIL_DRAFT_EXPIRE_DAYS`), then can't be sent.

## Agent tools

None of its own. Jobs are managed with `find_automations` / `save_automation` / `control_automation` ([[Manual/Reference/Tools#save_automation]]); mail tools: [[Manual/Email#Agent email workflow]].

## Settings

- `urgent_email_prompt`: triage rules for the Inbox assistant's Tags option ([[Manual/Reference/Settings#Email]]).

## Automations

- Built-in actions: [[Manual/Reference/Automations built-ins]]. Rules that run on new mail: [[Manual/Email#Rules]].

## Tips & limits

- Seeded jobs ship paused: nothing runs on mail until you resume them.
- A failed "restarted while sending" mail may already be out: look in Sent before sending again.

## See also

- [[Manual/Manual]]: all areas
- [[Manual/Email]]: inbox, drafts, accounts, rules
- [[Manual/Automations and wizards]]: running, pausing, run history
- [[Manual/Automation scheduler]]: when background jobs run
