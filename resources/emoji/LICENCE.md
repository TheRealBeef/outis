# Emoji list data

`emoji-test.txt` is Unicode's emoji test data (Emoji 18.0, from https://unicode.org/Public/emoji/latest/), copyright Unicode, Inc., used under the Unicode License v3 / Terms of Use (https://www.unicode.org/terms_of_use.html, https://www.unicode.org/license.txt). It is kept unmodified.

Outis uses it only as a list of item names, groups and code points: the asset catalogue (`src/gallery/visuals/emoji_catalogue.py`, rules in `rules.json`) says which things the asset packs should have. No emoji artwork from any font or vendor (Apple, Google Noto, Twemoji, OpenMoji, Microsoft or others) is used, copied or traced; every asset in `resources/assets/` is drawn fresh.

Refresh: `python scripts/dev/emoji_catalogue.py --fetch`.
