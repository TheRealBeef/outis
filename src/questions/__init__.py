"""One question system.

Every question for the user is one stored card (``user_questions``): ask_user in any chat (lead, worker,
plain chat) and a review page's checks. The asking chat shows it; project scope mirrors the same row on the
project Overview, the lead chat strip, Needs you and the phone. Answering anywhere settles it everywhere and
resumes (blocking) or wakes (non-blocking) the asker.

- store: rows, card shape, answer / dismiss / close, delivery to the asker
- form: ask_user arguments -> card form, answers -> the text the asker reads
- routes: /api/questions
"""
