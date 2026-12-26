---
area: visuals
title: Card examples lists and words
summary: "Verified make_graphic card examples to copy, one method each, L1 then L2 or L3: steps, timeline, checklist, outline, relations, definition, quote, callout, profile, cover; data only first, then the variant, params and a build animation."
aliases: [List card examples, Quote card examples, Steps card examples]
---
# Card examples lists and words

Verified make_graphic card examples to copy, one method each, L1 then L2 or L3: steps, timeline, checklist, outline, relations, definition, quote, callout, profile, cover; data only first, then the variant, params and a build animation.

L1 gives the data (the method is picked from its keys, or named as `template`); L2 changes the structure with `variant` and params; L3 adds motion (`animate`). Every call is whole, was rendered through `make_graphic` and looked at; a test runs them all. `Shows:` says what the call teaches, `Gotcha:` the mistake it avoids. Read one section: `find_wiki` action `read`, target `Manual/Agent/Card examples lists and words#<Section>`. More: [[Manual/Agent/Card examples figures and comparisons]], [[Manual/Agent/Card examples batches and saved cards]]. The guide: [[Manual/Agent/Guides/Making cards]].

## Steps

How a release ships, in three steps.

**L1** Shows: `steps [{title, detail}]`: picked as `steps`, a row for a few steps.
Gotcha: a step's `detail` is one short sentence; long text wraps into a tall card.

```json make_graphic still
{"template": "card", "title": "How a release ships", "steps": [{"title": "Plan", "detail": "Pick the issues."}, {"title": "Build", "detail": "Code and review."}, {"title": "Ship", "detail": "Tag and deploy."}]}
```

**L2** Shows: `variant: "chevrons"`: arrows that point the reading direction.
Gotcha: `variant` changes structure only; colours come from `style`, `theme` or a look.

```json make_graphic still
{"template": "steps", "variant": "chevrons", "title": "How a release ships", "steps": [{"title": "Plan", "detail": "Pick the issues."}, {"title": "Build", "detail": "Code and review."}, {"title": "Test", "detail": "CI and QA."}, {"title": "Ship", "detail": "Tag and deploy."}]}
```

**L3** Shows: `animate: "build"`: the title, then each step in turn; the output stays vector.
Gotcha: frame 0 is the finished card (so a still viewer shows it); the build starts as it fades, so check the motion with frames, not the thumbnail.

```json make_graphic
{"template": "steps", "variant": "chevrons", "title": "How a release ships", "steps": [{"title": "Plan", "detail": "Pick the issues."}, {"title": "Build", "detail": "Code and review."}, {"title": "Test", "detail": "CI and QA."}, {"title": "Ship", "detail": "Tag and deploy."}], "animate": "build"}
```

## Timeline

The project's milestones.

**L1** Shows: `events [{date, title, detail}]`: picked as `timeline` on an axis.
Gotcha: `date` is shown as written (any text: "Q1", "Mar 2026"); events are drawn in the order given, so sort them.

```json make_graphic still
{"template": "card", "title": "Outis 2026", "events": [{"date": "Feb", "title": "Studio", "detail": "Create panel"}, {"date": "May", "title": "Storyboards"}, {"date": "Aug", "title": "Video timeline"}, {"date": "Nov", "title": "Animation guides"}]}
```

**L2** Shows: `variant: "vertical"` for longer details; `emphasis` marks the current milestone.
Gotcha: `alternate` and `axis` need short details; with sentences pick `vertical`.

```json make_graphic still
{"template": "timeline", "variant": "vertical", "title": "Outis 2026", "emphasis": 4, "events": [{"date": "Feb", "title": "Studio", "detail": "One place to create visuals."}, {"date": "May", "title": "Storyboards", "detail": "Shots planned with the user."}, {"date": "Aug", "title": "Video timeline", "detail": "Clips, music and voice."}, {"date": "Nov", "title": "Animation guides", "detail": "Every route, level by level."}]}
```

## Checklist

A launch checklist with owners.

**L1** Shows: `items [{text, done, owner}]` with `template: "checklist"`.
Gotcha: `done` is true / false; a status word ("in progress") goes in the text.

```json make_graphic still
{"template": "checklist", "title": "Launch", "items": [{"text": "Release notes", "done": true, "owner": "Ada"}, {"text": "Status page", "done": true, "owner": "Alan"}, {"text": "Email users", "done": false, "owner": "Grace"}, {"text": "Social post", "done": false}]}
```

**L2** Shows: `variant: "agenda"`: the same list as a meeting agenda (numbered, owners on the right).
Gotcha: `variant` changes only the structure; the same `items` work in `checks`, `agenda` and `columns`.

```json make_graphic still
{"template": "checklist", "variant": "agenda", "title": "Launch review, 10:00", "items": [{"text": "Release notes", "owner": "Ada"}, {"text": "Status page", "owner": "Alan"}, {"text": "Email users", "owner": "Grace"}]}
```

## Outline

The structure of a report as a hierarchy.

**L1** Shows: `root {label, children}`: an indented outline.
Gotcha: an outline is text structure; boxes and lines (an org chart) are the `tree` template.

```json make_graphic still
{"template": "outline", "title": "Annual report", "root": {"label": "2026", "children": [{"label": "Product", "children": ["Studio", "Storyboards"]}, {"label": "People", "children": ["Hiring", "Training"]}, {"label": "Money", "children": ["Revenue", "Costs"]}]}}
```

**L2** Shows: `variant: "indent"`: an indented outline with guide lines, for deeper or longer branches (the auto pick above drew columns).
Gotcha: the auto pick reads the shape of the data; name the variant when the reader needs the other structure.

```json make_graphic still
{"template": "outline", "variant": "indent", "title": "Annual report", "root": {"label": "2026", "children": [{"label": "Product", "children": ["Studio", "Storyboards"]}, {"label": "People", "children": ["Hiring", "Training"]}, {"label": "Money", "children": ["Revenue", "Costs"]}]}}
```

## Relations

One service and what depends on it.

**L1** Shows: `centre` and `links [{to, label}]`: a hub with spokes.
Gotcha: relations are one thing and its neighbours; a web of many-to-many links is the `network` template.

```json make_graphic still
{"template": "relations", "title": "Who uses Auth", "centre": "Auth", "links": [{"to": "Web", "label": "login"}, {"to": "API", "label": "tokens"}, {"to": "Mobile", "label": "login"}, {"to": "Admin", "label": "roles"}]}
```

**L3** Shows: `animate: "flow"`: dots run along each link in turn.
Gotcha: `flow` works on relations, steps, timelines and diagrams; on other cards it is an error listing `build` / `highlight`.

```json make_graphic
{"template": "relations", "title": "Who uses Auth", "centre": "Auth", "links": [{"to": "Web", "label": "login"}, {"to": "API", "label": "tokens"}, {"to": "Mobile", "label": "login"}, {"to": "Admin", "label": "roles"}], "animate": "flow"}
```

## Definition

A term for a glossary slide.

**L1** Shows: `term`, `kind`, `pronunciation`, `definition`, `examples`: a dictionary entry.
Gotcha: keep `definition` to one or two sentences; examples are short phrases.

```json make_graphic still
{"template": "definition", "term": "Latency", "kind": "noun", "pronunciation": "LAY-tun-see", "definition": "The time between asking for something and starting to get it.", "examples": ["120 ms to first byte", "a slow DNS lookup"], "related": ["throughput", "jitter"]}
```

**L2** Shows: `variant: "split"`: the term large on the left, the meaning on the right.
Gotcha: `glossary` is for several terms (it needs a list); one term uses `entry` or `split`.

```json make_graphic still
{"template": "definition", "variant": "split", "term": "Latency", "kind": "noun", "definition": "The time between asking for something and starting to get it.", "examples": ["120 ms to first byte"]}
```

## Quote

A customer quote for a slide.

**L1** Shows: `quote`, `author`, `role`: picked as `quote` with a large mark.
Gotcha: no quotation marks in the text; the card draws them.

```json make_graphic still
{"template": "card", "quote": "We shipped the redesign a week early because the storyboards caught every gap.", "author": "Mara Okafor", "role": "Design lead"}
```

**L3** Shows: `variant: "centred"` with `animate {mode: "build", enter: "rise"}`: the quote rises in, then the author.
Gotcha: `enter` / `exit` go inside the `animate` object with `build`; on their own they are unknown keys.

```json make_graphic
{"template": "quote", "variant": "centred", "quote": "We shipped the redesign a week early because the storyboards caught every gap.", "author": "Mara Okafor", "role": "Design lead", "animate": {"mode": "build", "enter": "rise", "hold": 2}}
```

## Callout

One takeaway to end a section.

**L1** Shows: `label`, `text`, `detail`, `icon`: picked as `callout`.
Gotcha: `icon` is an app icon name; one that does not exist (`trending-down`) is an error listing close names (`trending-up`). A callout is one message; two are two cards.

```json make_graphic still
{"template": "card", "label": "Takeaway", "text": "Churn fell for the third month in a row", "detail": "Mostly from the new onboarding emails.", "icon": "users"}
```

**L2** Shows: `variant: "headline"` with `theme: "light"` and `style: "bold"`.
Gotcha: `theme` and `style` change colours and weight, never layout; layout is `variant`.

```json make_graphic still
{"template": "callout", "variant": "headline", "theme": "light", "style": "bold", "label": "Takeaway", "text": "Churn fell for the third month in a row", "detail": "Mostly from the new onboarding emails."}
```

## Profile

A speaker card.

**L1** Shows: `name`, `role`, `about`, `facts {label: value}`, `tags`: picked as `profile`.
Gotcha: `facts` is an object of label to value; a list of strings becomes `tags`, not facts.

```json make_graphic still
{"template": "card", "name": "Ada Lovelace", "role": "Analyst, Platform team", "about": "Writes the first programs for engines that do not exist yet.", "facts": {"Based in": "London", "Joined": "2024", "Talks": "12"}, "tags": ["maths", "engines", "poetry"]}
```

**L2** Shows: `variant: "badge"`: a conference badge layout, compact.
Gotcha: a key the profile does not know (`picture`) becomes a fact named after it, and the result says so; for a photo, put the card beside an image in a scene or storyboard.

```json make_graphic still
{"template": "profile", "variant": "badge", "density": "compact", "name": "Ada Lovelace", "role": "Analyst", "facts": {"Based in": "London", "Talk": "Engines, 14:00"}}
```

## Cover

The cover of a monthly report.

**L1** Shows: `title`, `subtitle`, `kicker`, `author`, `date` with `template: "cover"`.
Gotcha: a cover is a still page; an animated title for a video is the `title_card` recipe.

```json make_graphic still
{"template": "cover", "kicker": "Monthly report", "title": "November 2026", "subtitle": "Product, people and money", "author": "Platform team", "date": "1 Dec 2026"}
```

**L2** Shows: `variant: "split"` at a video size (`width` 1280, `height` 720) for a storyboard panel.
Gotcha: give both `width` and `height` for an exact frame; `height` alone keeps the method's default width (1200 for a cover).

```json make_graphic still
{"template": "cover", "variant": "split", "kicker": "Monthly report", "title": "November 2026", "subtitle": "Product, people and money", "author": "Platform team", "date": "1 Dec 2026", "width": 1280, "height": 720}
```
