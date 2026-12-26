---
area: phone
title: Phone and push
summary: "Outis on the phone: the Outis app and its own connection, the installable web app, its share target, the phone layout, and Settings > Notifications (browser, Outis app, email, webhook)."
---
# Phone and push

Outis on the phone: the Outis app and its own connection, the installable web app, its share target, the phone layout, and Settings > Notifications (browser, Outis app, email, webhook).

## What it is

- Installable web app: Add to Home screen; phone layout with a top bar (Chats, New chat, Inbox, Windows), full-screen tool sheets, messenger bar.
- Share target: "Share" from another phone app into Outis.
- Push: one Settings > Notifications page sends reminders, automation results, failures, approvals, research done, urgent email, System Review done, system status changes, new memories to check, plan changes and chat turns that end while you are away to the channels you pick (browser, Outis app, email, webhook). The Outis app is on by default.
- The Outis Android app keeps its own connection to Outis (no push relay, no Google push); it is the only way Outis pushes to a phone: notifications, new messages from automations and continued turns, approvals you answer from the notification (Allow once, Allow for this chat, Deny) and questions you reply to.

## Where in the UI

- Phone browser menu > Add to Home screen.
- Phone share sheet: "Shared to Outis" after sharing into the app.
- Settings > Notifications: Channels card (switch per channel, email Send from / Send to, webhook Integration + Payload, **Test**), What sends notifications (checklist), Notification log (search, status filter All Statuses / Success / Errors, Refresh, Copy per row).
- Webhook targets: Integrations.

## What you can do

### Phone app and share target

- Install: browser menu > Add to Home screen (name Outis). Opens standalone.
- Share text, a link or files (images, PDF, text, Markdown, CSV, HTML, JSON, Office docs, ODT, EPUB) from another app to Outis. Sheet "Shared to Outis" shows a preview: Add to a chat... (chat picker: New chat, This chat, Open, Recent, search; into composer and attach strip; nothing sent until you send) / Save to wiki (page in `Inbox/`, untrusted: shared text is outside text; then Open page opens it, or Close) / Discard. Files of other types: "Not taken (file type)".
- Android app: the share sheet's Workspace row, or the second target "Save to Outis workspace" (any file type, text too), asks for a folder (Shared first, then `/workspace`, then every folder) and uploads there; shared text becomes `shared-<date-time>.md`. Admin only (the workspace is).
- Limits: 10 files, 25 MB each, 60 MB total, 100,000 chars text; a share waits 1 hour. Signed out: refused, nothing stored ("Sign in, then share again").
- Phone layout: tools as full-screen sheets, messenger bar for chat, long-press for menus, back gesture steps back. See [[Manual/Windows and navigation#What you can do]].
- Offline: once the app has loaded online, a reload without network still opens it, and Library, Notes, Gallery and the other windows open from the copy it keeps. A window whose code fails to load is tried once more right away; if that fails too, it shows "Couldn't load <window>. Reload to retry." with **Reload** (offline: "You are offline"); reload once the network is back.

### Notifications page

- Channels: Browser (pop-ups in the app; every open tab and the Outis app see each notification, none takes it from another), Outis app (the Android app, over its own connection to Outis; on by default; a phone that is offline gets what it missed when it connects again; the line says how many apps are connected), Email (from an SMTP account; empty Send to = the sending address), Webhook (a Discord webhook or API service integration; `{{title}}` / `{{message}}` in the JSON payload; Discord preset fills itself; switchable once a target has a payload). A channel that cannot send yet stays off and says why.
- Notify the phone while I'm at the computer (under Outis app; off by default): while an Outis window on a computer has focus, new items still reach the Outis app (its lists, badges and Needs you update) but the phone shows no notification, approvals and questions included (the window shows the card). The window counts as "at the computer" until it loses focus or is hidden, or 75 seconds after its last report (closed laptop, lost network). Switch it on to be notified on the phone anyway. Decided when the item is made: an item that arrived just before you left the desk stays unread in the app's lists, and the phone does not notify it later. The Outis app's own web views never count as a computer.
- What sends notifications: Task reminders, Automation results (delivery "Notify me"), Automation failures / missed runs / weekly audit, An automation needs approval, Research finished, Urgent email, New email (Outis app only: sender and subject of inbox mail Outis has just seen, tap opens it), Lookout system review finished ([[Manual/System review]]), System status changed (services, backups, disk, sandbox; [[Manual/Data and backups#System status]]), Trust: outside content flagged by triage, or new memories to check (triage off) ([[Manual/Trust]]), A plan change waits for your OK while you are away ([[Manual/Plans and checklists#Changed since you looked]]), Continuations and helpers: a card waiting for you, finished, failed or stopped ([[Manual/Continuations and helpers]]), Chat goals: met, ended at a limit or stopped ([[Manual/Plans and checklists#Goal]]), Project leads: questions waiting on you, run ended (the morning report stays on the Overview) ([[Manual/Projects#Project lead]]), Chat queue: what the queued chats did, once the queue is through or at its digest time ([[Manual/Continuations and helpers#Send later and the chat queue]]), Overnight queue: the morning card of what got done, failed or still waits (one per morning, opens Automations > Queue), A chat turn finished while no app or tab had the chat open ("Answer ready in <chat>" with its first words, or "A turn failed"), An approval, question or plan waiting while no app or tab had the chat open ("Waiting for you in <chat>"), Keys: a value shown or copied, a wrong unlock password or a lock, an entry proposed ([[Manual/Keys]]), Entity questions waiting on you ("N entity questions": the extractor asks instead of guessing; [[Manual/Entities#Questions]]), Questions about your memories and wiki pages ("Is this still true?", unconfirmed claims; answer in Needs you or the item's Tell or ask box), Answers to questions that failed or need you again (one notice for several; open Needs you > Answered), Projects: an archived project goes to the Trash soon (once, when it enters the warning days; [[Manual/Projects]]), TickTick: tasks deleted in TickTick moved to the Trash here (one per sync, opens the Trash; [[Manual/TickTick sync]]), A model server did not fit after its automatic retries ([[Manual/Model hosts]]), Automation finished without a message for you (a run that sent no `send_user` message; its result stays in the Inbox), Messages Outis sends you from a chat (a `send_user` message from a chat; it opens in Messages, where every message Outis sends you is kept), Git forge: CI failing on a default branch, security findings in a repo's dependencies (listed in Needs you until read; [[Manual/Git forge#CI, milestones and dependencies]]). Keys, System status and Trust triage are listed first under Security alerts; while one is off (or no channel is on) a red line under them says what you will not hear about. A loop of continued turns says "Loop finished" once, at its end. Defaults: routine success pings start off: Automation finished without a message for you, New email, Lookout system review finished, TickTick: tasks deleted in TickTick. Everything else starts on: failures, approvals, questions, messages an automation sends you (`send_user`) and their replies, finished chat turns, research, security (Task reminders: automatic). Each switch can be turned on or off; a choice you saved stays as it is. Off = not sent on the channels (an automation run without a message still lists in the Inbox, with no phone or desktop notice). Automation status still shows in Automations.
- Task reminders start on automatic: on until TickTick is connected (its apps notify), then off. Ticking or unticking makes it fixed; **Reset to automatic** beside the switch brings automatic back.
- Test: sends one test notification on every channel that is on and shows where it went. Admin only.
- Notification log (closed group): every notification with where it went ("Sent to app, browser. Not sent: email (reason)") and automation run notices. In-app toasts are not logged.
- Channels are the deployment's: a non-admin user's notifications stay in their own browser and their own Outis app.
- In the app, the notification feed never shows a toast for what Needs you or Automations Results already shows (runs, approvals, System review, Trust): with the tab hidden it is a desktop notification, with it visible the count in Needs you / Activity > New is enough. Other notes (reminders, research, mail) still toast. The green "new result" dot on Automations is for prompt and research runs only; quick actions (TickTick sync and other built-ins) never light it.

### Messages with pictures

- A message Outis sends you (`send_user`, from an automation or a chat) can carry up to 4 pictures: a card, chart or animation it made (visual tools), a wiki picture or an image from its workspace (png, jpg, gif, webp, svg; only your own).
- They show under the message in Messages, the automation's run and the chat as the usual picture cards: animations play (a still when your system asks for reduced motion), Open in Studio.
- Notifications: the Outis app shows the first picture; an email attaches them as stills (an animation's poster frame); a webhook gets a line per picture saying where to see it.

### Questions in messages

- A message can ask you things: questions with choices or free text, and checklists ("anything you forgot to tick off?") where you tick an entry done, mark it not done, snooze it to a date or add a note. The notification starts "N questions".
- Answer in Messages (web, automation run, phone) and press Submit once: the answers go back to whoever asked (the automation's reply, or a turn in the chat that sent it), which updates the tasks or items with its normal tools and approvals. The form then shows your answers; to change something, reply. A message from an archived chat asks you to restore the chat first.

### Push targets per automation

- Automation delivery "Outis app" sends the result to the app as a notification that opens the run (no chat copy), whatever the page says; a result posted into a chat ("this chat") also reaches the app as a message; "Notify me" uses the page's channels ([[Manual/Automations and wizards#Delivery]]).
- Browser notifications (if allowed): reply or research done while tab hidden or in another chat.

## Agent tools

None of its own. `save_automation` `deliver`: `app` ([[Manual/Reference/Tools#save_automation]]).

## Settings

- `notify_channels`, `notify_sources`, `notify_email_to`, `notify_email_account_id`, `notify_webhook_integration_id`, `notify_webhook_payload_template`, `notify_phone_when_desktop_active` ([[Manual/Reference/Settings#Notifications]]). Admin only; the agent cannot change them.

## Automations

None built in. Delivery targets: [[Manual/Automations and wizards#Delivery]].

## Tips & limits

- Shared text and files are outside content: saved as untrusted, never obeyed as instructions.
- Share target needs a signed-in session in the installed app. The Android app shares with its own sign-in instead.
- Text to speech with no server engine: each app or browser speaks with its own offline voices; the server makes no audio. The phone's mic uses Android's on-device recognizer (Android 12+) or the server, never a cloud recognizer; Settings > Voice > Speech on this phone picks per phone.

## See also

- [[Manual/Manual]]: all areas
- [[Manual/Windows and navigation]]: phone layout, messenger
- [[Manual/Automations and wizards]]: delivery targets, alerts
