# CSS snapshot

Checks that moving or reordering CSS didn't change how pages look. It compares the computed styles of a fixed list of elements with `baseline.json`.

```bash
npm ci && npx playwright install chromium
./venv/bin/python scripts/dev/css_snapshot.py --check            # compare
./venv/bin/python scripts/dev/css_snapshot.py --dump after.json  # raw values, to find what changed
./venv/bin/python scripts/dev/css_snapshot.py --write-baseline   # after a change you wanted
```

| File | |
|---|---|
| `inventory.json` | Pages, elements, properties and screen sizes |
| `baseline.json` | Hashes of the last accepted state |
| `capture.mjs` | Reads the styles with Playwright |
| `bench.html` | Empty page for single selectors |

Sizes and positions, `:hover` and `:focus`, and classes added by JavaScript are not covered. To cover another element, add it to `inventory.json` and write a new baseline.
