"""Timeline, a thing's real-world dates (events, changes, deadlines, goals).

Pages are canonical (``## Timeline`` lines, ``page.py``); memories carry ``from:`` / ``until:``; ``index.py``
keeps ``timeline_index`` in step; ``store.py`` is the one read / write path; ``derive.py`` and ``rollup.py``
add computed entries on read. History (changes recorded inside Outis) is a different thing:
``src/entities/provenance.py``.
"""
