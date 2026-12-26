"""Sample content for the LaTeX export themes (compile tests, thumbnail script)."""
from __future__ import annotations

import base64
import io
from typing import Dict, Tuple

DOCUMENT_MD = r"""# Planning the spring workshop

The workshop runs over **two days** in March. This page sets out the programme, the budget and the open
questions, with a short note on the room layout.[^room]

## Programme

1. Morning sessions on *methods*, afternoons on worked examples
2. A short talk on growth rates, where $r = \ln(N_t / N_0) / t$
3. Closing panel and feedback

- [x] Book the main room
- [ ] Confirm the second speaker

The expected attendance follows

$$
\bar{n} = \frac{1}{k} \sum_{i=1}^{k} n_i \approx 42
$$

## Budget

| Item | Day 1 | Day 2 | Notes |
|---|---:|---:|---|
| Room hire | 300 | 300 | Includes the projector & screen |
| Catering | 420 | 380 | Lunch and two coffee breaks |
| Printing | 60 | 0 | Handouts for 50 people |

> Keep the sessions short; the best discussions happen in the breaks.

```python
def per_head(total, people):
    return round(total / max(people, 1), 2)  # 100% of costs shared
```

## Open questions

Whether to record the talks, and where to post the slides afterwards (see the
[venue page](https://example.org/venue)).

[^room]: Tables in groups of six, facing the screen.
"""


def _png(colour: Tuple[int, int, int], size=(1000, 560)) -> bytes:
    from PIL import Image, ImageDraw
    img = Image.new("RGB", size, colour)
    d = ImageDraw.Draw(img)
    w, h = size
    for i in range(7):
        x = int(w * (0.06 + 0.13 * i))
        top = int(h * (0.75 - 0.08 * ((i * 3) % 7)))
        d.rectangle([x, top, x + int(w * 0.09), int(h * 0.9)], fill=tuple(min(255, c + 70) for c in colour))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def png_uri(colour=(60, 96, 130)) -> str:
    return "data:image/png;base64," + base64.b64encode(_png(colour)).decode("ascii")


def report_html() -> str:
    """A research draft as the document look renders it (lead, cards, figure, table, citations, sources)."""
    cite = lambda n, url: f'<sup class="cite"><a href="{url}">{n}</a></sup>'  # noqa: E731
    u1, u2, u3 = "https://example.org/field-study", "https://example.org/survey-2025", "https://example.org/review"
    return (
        "<h1>Community gardens raise local food access</h1>"
        '<div class="lead"><h2 id="key-findings">Key findings</h2><ul>'
        f"<li><strong>Plots per 1,000 residents</strong> doubled between 2019 and 2025{cite(1, u1)}.</li>"
        f"<li><strong>Fresh produce</strong> eaten by participants rose by about a third{cite(2, u2)}{cite(1, u1)}.</li>"
        f"<li><strong>Costs</strong> stay low where councils provide water and land{cite(3, u3)}.</li>"
        "</ul></div>"
        '<div class="card card-stat"><p class="card-title">Key figures</p><div class="card-cols">'
        '<div class="stat"><p class="stat-value">2.1x</p><p class="stat-label">Plots since 2019</p></div>'
        '<div class="stat"><p class="stat-value">+34%</p><p class="stat-label">Fresh produce eaten</p></div>'
        '<div class="stat"><p class="stat-value">&#163;180</p><p class="stat-label">Yearly cost per plot</p></div>'
        "</div></div>"
        '<h2 id="how">How the gardens work</h2>'
        f"<p>Most gardens are run by volunteers on council land, with a waiting list in nine of ten areas{cite(1, u1)}. "
        f"Growth follows roughly $N(t) = N_0 e^{{rt}}$ with $r \\approx 0.12$ per year{cite(3, u3)}.</p>"
        f'<figure class="richtext-image"><img alt="Plots by year" class="richtext-image richtext-image-size-80" '
        f'src="{png_uri()}"/><figcaption class="richtext-image-caption">Plots by year (example.org)</figcaption></figure>'
        '<h3 id="costs">Costs</h3>'
        "<table><thead><tr><th>Item</th><th style=\"text-align: right\">Per plot</th><th>Source</th></tr></thead>"
        f"<tbody><tr><td>Water</td><td style=\"text-align: right\">&#163;40</td><td>{cite(3, u3)}</td></tr>"
        f"<tr><td>Tools and seed</td><td style=\"text-align: right\">&#163;95</td><td>{cite(2, u2)}</td></tr>"
        f"<tr><td>Insurance</td><td style=\"text-align: right\">&#163;45</td><td>{cite(3, u3)}</td></tr></tbody></table>"
        '<div class="card card-compare"><p class="card-title">Two models</p><div class="card-cols">'
        '<div class="card-col"><p class="card-col-title">Council-run</p><ul><li>Stable land</li><li>Slower to start</li></ul></div>'
        '<div class="card-col"><p class="card-col-title">Volunteer-run</p><ul><li>Fast to start</li><li>Depends on a few people</li></ul></div>'
        "</div></div>"
        '<h2 id="who">Who takes part</h2>'
        f"<p>Participants skew older, but schools now run a fifth of new plots{cite(2, u2)}.</p>"
        '<div class="callout callout-uncertain"><h2 id="uncertain">What is uncertain</h2><ul>'
        f"<li><strong>Health effects:</strong> the studies are small and short{cite(2, u2)}.</li></ul></div>"
        '<div class="callout callout-bottom-line"><h2 id="bottom-line">Bottom line</h2>'
        f"<p>Gardens are a cheap way to widen access to fresh food where land is available{cite(1, u1)}.</p></div>"
        '<h2 id="sources">Sources</h2><ol class="sources">'
        f'<li><a href="{u1}">Field study of urban plots</a> · example.org · 2025-03-12</li>'
        f'<li><a href="{u2}">Gardeners survey 2025</a> · example.org · 2025-06-01</li>'
        f'<li><a href="{u3}">Review of allotment costs</a> · example.org · 2024-11</li></ol>'
    )


REPORT_COVER: Dict[str, str] = {
    "title": "Community gardens raise local food access",
    "subtitle": "Do community gardens improve access to fresh food in towns?",
    "meta": "Draft 2 · Full report · 20 Nov 2026",
    "choice": "Agent chose: format (several findings with figures)",
}


def document_html() -> str:
    import markdown
    from src.documents.latex import mathsrc
    md, restore = mathsrc.protect_markdown(DOCUMENT_MD)
    return restore(markdown.markdown(md, extensions=["extra", "sane_lists"]))
