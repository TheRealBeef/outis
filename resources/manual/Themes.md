---
area: themes
title: Themes
summary: "The Theme window: ten built-in themes that differ in kind (light, dark, paper, high contrast, terminal, chat-app, neon, blueprint, pastel), all WCAG AA readable; colors and style edits; custom presets; /theme. Layout is its own choice."
---
# Themes

The Theme window: ten built-in themes that differ in kind (light, dark, paper, high contrast, terminal, chat-app, neon, blueprint, pastel), all WCAG AA readable; colors and style edits; custom presets; /theme. Layout is its own choice.

## What it is

- Theme = colors + style (font, size, density, corners, borders, shadows). Picking a built-in applies both.
- Layout (chat column, messages, composer, docks) is a separate choice: a theme never changes it, and theme export / import carries none. See [[Manual/Layouts]].
- Ten built-ins, each a different kind, not only a different hue. Every one passes WCAG AA on its own tokens: body text 7:1, muted text, links, code, the accent as text, chips and text on accent buttons 4.5:1, borders and toggles 3:1.
- Chosen theme and custom presets are saved to your account.

## Where in the UI

- Settings > Appearance > **Theme** card: the current theme, **Mode** (Light and Dark switch to the last light or dark theme you picked; Auto follows the system's light / dark setting, from the moment the page opens; kept in this browser), the built-in and custom themes as swatches (click = apply), **Customise…**.
- Theme window: **Customise…**, or `/theme` with no name. Tabs: Themes (Built-in Themes, Custom Presets: Rename, Export, Delete, Import file, Export all), Colours (per-colour reset, Background / Effect, Save as preset, Reset to Default), Style (font, size, density, corners). Layout is on Settings > Appearance ([[Manual/Layouts]]). Floats over the app so you see each change.

## What you can do

### Built-in themes

| Theme | Kind | Look |
|---|---|---|
| original (`dark`) | dark, default | grey page, cyan text, mono, bubbles |
| `light` | light | white panels, mono, soft shadows |
| `paper` | warm light | cream page, serif, roomy, flat cards (no shadows) |
| high contrast (`contrast`) | high contrast | black and white, 2 px borders, sharp corners, heavier text |
| `terminal` | mono terminal | green on black, compact, flat, sharp |
| GPT (`gpt`) | chat app | neutral grey, sans, round |
| `claude` | warm dark | warm grey, sans, soft corners |
| `cyberpunk` | colourful | violet page, pink accent, strong shadows |
| `blueprint` | technical | navy, amber accent, sharp, flat |
| `cute` | pastel light | pink page, sans, round, roomy |

### Removed built-ins

- Old built-ins are gone (fresh start, no aliases): `midnight`, `eclipse`, `yoyo`, `monolith`, `organs`, `retrowave`, `arcade`, `ume`, `ocean`, `forest`, `porcelain`.
- If one was your saved theme (or the saved name is no built-in or preset any more), the next load opens the default theme (original) with its own look; your layout stays. Custom presets are untouched, even one you name like a removed built-in.

### Readable colors in any theme

- Code and link colors are lifted until they read at 4.5:1 on the page, the panel, code blocks and inline code, custom themes included.
- Text and icons on accent buttons (send, primary buttons, badges) use the page background, or black or white, whichever reads.
- Light themes switch native controls (scrollbars, select popups, date pickers) to light.

### Edit and keep

- Editing a built-in applies at once but never changes it; **Save as preset** keeps the edits as a custom preset (max 24).
- `/theme name`: [[Manual/Reference/Slash commands#/theme]]: apply a built-in or custom preset (unknown name lists them); `/theme save <name>` saves current colors; `/theme delete <name>` (or `all`) removes custom ones (Undo). Built-ins can't be overwritten.

## Agent tools

- `ui_control` `set_theme` (a built-in or custom name), `create_theme` (custom colors, applied at once; a new preset under a free name, kept on every device; a preset of that name not yet saved to your account moves to name-2), `get_theme`: [[Manual/Reference/Tools#ui_control]].

## Settings

None. Theme and presets are per-user preferences, not settings.

## Automations

None.

## Tips & limits

- Custom colors are contrast-checked with the same WCAG AA rules as the built-ins: Colors shows a warning with the worst pairs and their ratios (for example `Text on bg: 1.3:1 (needs 7:1)`) while any pair falls short. It warns, never blocks; code, link and on-accent colors are still derived for readability. The first paint after a reload uses the same code colors.
- Background effects default off where they would sit behind text (paper, high contrast, terminal, GPT, claude); turn one on in Colors > Background / Effect. With reduced motion (system or theme setting) they are a still picture.

## See also

- [[Manual/Layouts]]: layout presets, saved layouts
- [[Manual/Settings overview]]
- [[Manual/Windows and navigation]]
- [[Manual/Chat and personas]]
