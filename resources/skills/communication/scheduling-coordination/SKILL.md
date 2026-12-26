---
name: scheduling-coordination
description: "Coordinate availability, confirmations, calendar changes, and participant notifications with read-back verification"
version: 1.3.0
category: communication
tags: [calendar, scheduling, coordination, availability]
status: published
confidence: 1.0
source: builtin
created: "2026-08-30T00:00:00Z"
---

## When to Use

Arranging or changing a meeting across several participants, calendars or time zones. Only options or a draft invitation asked for: change no event. A reminder for the user is a task, not an event.

## Procedure

1. Extract participants, duration, date range, time zones and location; resolve people through entities (ask when a name matches several).
2. Check availability with `find_tasks` `agenda`; compute candidates in one named time zone, dropping conflicts and too-short buffers.
3. Unconfirmed: offer a few options or a draft.
4. Authorized or confirmed: create or update once as a dated task (`change_task` `start` + `duration`); participants, location and call link go in `content`.
5. Read the returned task back before drafting notifications.

## Pitfalls

- Moving or cancelling unrelated events; subscribed calendars are read-only.
- Times without a named time zone; a proposed time treated as confirmed; a duplicate instead of an update.

## Verification

- The read-back matches the authorized details; notifications stay drafts unless sending was authorized.
