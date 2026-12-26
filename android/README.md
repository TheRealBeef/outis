# Outis for Android

Android app for an Outis server. Kotlin, Jetpack Compose and Ktor, Android 9 or newer.

Building and signing: [DEV.md](../DEV.md#android-apk).

## Setup

1. Enter the address of your server, such as `https://outis.example.com`. Turn on your VPN first if the server needs it.
2. Sign in with your Outis name and password.
3. Allow notifications.

The app warns about plain `http` addresses outside your own network. Settings takes extra addresses, tried in order when the first one doesn't answer.

To sign a phone out from the web app: **Settings > Account > Devices**.

## Notifications

The app keeps its own connection to your server, without Google services. Choose when under **Settings > Notifications**: always, while the screen is on, on Wi-Fi, or never. With "never" it still checks every 15 minutes.

You can reply, answer questions and approve actions from the notification. Approving asks for the screen lock.

## Other features

- Share text, links and files to a chat, the wiki, Tasks or the workspace
- Widgets for quick questions, today and approvals
- Quick Settings tiles and app shortcuts
- Fingerprint lock
- Saved copies when the server is offline. Tasks and wiki edits are sent later, chat messages are not
- `outis://` links

## Code

Everything is under `app/src/main/java/dev/outis/app/`.

| Path | |
|---|---|
| `core/network` | API client and streaming |
| `core/data` | Account, cache and offline queue |
| `core/platform` | Links, notifications, server addresses, app lock |
| `core/ui` | Theme, icons and shared components |
| `feature/<name>` | One package per screen |

### Shared components

- `container.cache` keeps the last state of a screen, so it opens at once.
- `container.queueWrite` stores a change made offline. Never use it for chat messages.
- `ComposerPrefill` fills the chat composer from other screens.
- `DeepLinks` reads links, `DeepLinkBus` opens them.
- `AuthImage` and `ServerImage` load images that need sign-in.
- `WebStopgapScreen` shows a page of the web app for parts the app doesn't have yet.
- `CommonUi.kt` has the loading, empty and error lines.

### Rules

- Read the server's routes before writing a call. The server decides, the app shows.
- Use the same words, icons and undo behaviour as the web app.
- Build screens from `core/ui/components`. Extend a component instead of adding a second one.
- Spacing, radii and colours come from `Tokens.kt` and the theme.
- Every list action works without hover. Every screen has loading, empty and error states.
- Leaving a chat never stops its answer.
- No short keepalives and no wakelocks while idle.
- Check visual changes with `e2e/run.sh --only TourTest`.

Fonts: Fira Code, Work Sans and Figtree, SIL Open Font License 1.1 (`licenses/`).
