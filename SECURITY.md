# Security

## Reporting

Report problems through [GitHub security advisories](https://github.com/TheRealBeef/outis/security/advisories/new), not in a public issue. Only the newest version gets fixes.

## Who it is for

Outis is for people you trust, on a private network. An admin can run commands, change files and send email, so protect that login. Don't give accounts to people you don't trust, and don't put Outis on the open internet without a VPN or a reverse proxy.

## What is protected

| Area | How |
|---|---|
| Sign-in | Hashed passwords, optional two-factor, rate limits, permissions per user |
| Agent actions | Approval by you or by a reviewer model, a block list, Trash and Undo |
| Web pages, email and files | Marked as untrusted. Actions that follow from them are checked first |
| Shell | Runs in a sandbox. Internet only to allowed hosts |
| Web reader | Own container, public addresses only |
| Keys and passwords | Encrypted in the database. The agent uses them by name and never sees them |

## Safe setup

- Keep `AUTH_ENABLED=true` and `LOCALHOST_BYPASS=false`.
- Use HTTPS outside `localhost`.
- Don't publish the ports of model servers, ChromaDB or SearXNG.
- Use the sandbox and its [firewall](README.md#add-the-firewall).
- Keep `.env`, `data/`, `logs/` and backups private.
- Keep signup off.
- Replace any key that appeared in a chat, log or screenshot.

## Rules for new code

- Every route checks who is asking. Every query is limited to that user.
- Paths from outside go through `core/path_confinement.py`.
- Requests to outside addresses go through `src/trust/outbound_fetch.py`.
- Never log keys, tokens or message contents.
- New agent tools declare what they can change.
