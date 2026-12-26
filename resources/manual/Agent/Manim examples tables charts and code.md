---
area: visuals
title: Manim examples tables charts and code
summary: "Verified ManimCE 0.22 examples to copy, one feature each: Table with a highlighted cell, MathTable, Code with line highlighting, BarChart whose bars change, and Graph (networks) with a layout and a path lit up."
aliases: [Manim table examples, Manim code examples, Manim chart examples, Manim network examples]
---
# Manim examples tables charts and code

Verified ManimCE 0.22 examples to copy, one feature each: Table with a highlighted cell, MathTable, Code with line highlighting, BarChart whose bars change, and Graph (networks) with a layout and a path lit up.

Each example is a whole script for the python tool, rendered with ManimCE 0.22.1 through `manim_render` and checked frame by frame (a test runs them all); then `draw_custom` `{"from_workspace": "<out>.frames"}`. Docstring = alt text, `# Teaches:` = what it shows, `# Gotcha:` = the mistake it avoids. Examples adapted from the ManimCE docs (MIT). Read one section: `find_wiki` action `read`, target `Manual/Agent/Manim examples tables charts and code#<Section>`. A plain data chart or table with no maths is cheaper as a `draw_custom` template ([[Manual/Agent/Recipes and templates guide]]).

## Table

```python
from manim import *
from outis_anim import manim_render

class Scores(Scene):
    """A three by three table of scores with row and column labels; the best score's cell lights up."""
    # Teaches: Table(rows of strings, row_labels=, col_labels=), get_cell((row, col)) counting labels, add_highlighted_cell.
    # Gotcha: cells are Text by default (MathTable / element_to_mobject=MathTex for maths); positions count from 1 and include the label row / column.
    def construct(self):
        t = Table([["7", "4", "9"], ["5", "8", "6"]],
                  row_labels=[Text("Ann"), Text("Bo")], col_labels=[Text("Mon"), Text("Tue"), Text("Wed")],
                  include_outer_lines=True).scale(0.8)
        self.add(t)
        self.wait(0.5)
        self.play(Create(SurroundingRectangle(t.get_cell((2, 4)), color=YELLOW, buff=0)))
        t.add_highlighted_cell((2, 4), color=GREEN_E)
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Scores", out="scores")
```

## MathTable

```python
from manim import *
from outis_anim import manim_render

class Squares(Scene):
    """A table of n, n squared and n cubed for n from 1 to 3, written row by row."""
    # Teaches: MathTable takes LaTeX strings; get_rows() / get_columns() give groups to animate one at a time.
    # Gotcha: every entry is typeset by LaTeX, so a big table is slow on first render (the cache helps after); numbers need no $.
    def construct(self):
        t = MathTable([["n", "n^2", "n^3"], ["1", "1", "1"], ["2", "4", "8"], ["3", "9", "27"]],
                      include_outer_lines=True).scale(0.9)
        rows = t.get_rows()
        self.add(t.get_horizontal_lines(), t.get_vertical_lines(), rows[0])
        self.play(LaggedStart(*[Write(r) for r in rows[1:]], lag_ratio=0.6), run_time=2)
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Squares", out="squares")
```

## Code

```python
from manim import *
from outis_anim import manim_render

SOURCE = '''def mean(xs):
    total = sum(xs)
    return total / len(xs)
'''

class Listing(Scene):
    """A three-line Python function in a window, its return line framed in yellow."""
    # Teaches: Code(code_string=, language=, background="window"); code.code_lines[i] is line i for highlighting.
    # Gotcha: 0.19+ names: code_string / formatter_style / paragraph_config (old: code= / style= / font=); lines index from 0.
    def construct(self):
        code = Code(code_string=SOURCE, language="python", background="window", formatter_style="monokai",
                    paragraph_config={"font": "DejaVu Sans Mono"}).scale(1.2)
        self.add(code)
        self.wait(0.5)
        self.play(Create(SurroundingRectangle(code.code_lines[2], color=YELLOW, buff=0.08)))
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Listing", out="listing")
```

## BarChart

```python
from manim import *
from outis_anim import manim_render

class Votes(Scene):
    """A bar chart of four options A to D; the bars change to new values, then each bar gets its value on top."""
    # Teaches: BarChart(values, bar_names, y_range, bar_colors); chart.animate.change_bar_values(new) moves the bars; get_bar_labels.
    # Gotcha: keep new values inside y_range (bars are not clipped); bar names are small by default (x_axis_config font_size) and are Tex text, plain words only.
    def construct(self):
        chart = BarChart([3, 5, 2, 4], bar_names=["A", "B", "C", "D"], y_range=[0, 8, 2], x_length=8, y_length=5,
                         bar_colors=[BLUE, TEAL, GREEN, YELLOW], x_axis_config={"font_size": 40})
        self.add(chart)
        self.play(chart.animate.change_bar_values([6, 4, 3, 7]), run_time=2)
        self.play(FadeIn(chart.get_bar_labels(font_size=36)))
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Votes", out="votes")
```

## Graph networks

```python
from manim import *
from outis_anim import manim_render

class Network(Scene):
    """Six labelled nodes in a circle joined by edges; the path 1-2-4-6 lights up in yellow."""
    # Teaches: Graph(vertices, edges, layout=, labels=True); g[v] is a node, g.edges[(u, v)] an edge to colour or animate.
    # Gotcha: edges are keyed by the tuple as given ((1, 2), not (2, 1)); set_color on a labelled node paints its label too (set_fill(family=False) keeps it).
    def construct(self):
        edges = [(1, 2), (1, 3), (2, 4), (3, 5), (4, 6), (5, 6), (2, 3)]
        g = Graph(list(range(1, 7)), edges, layout="circular", layout_scale=3, labels=True,
                  vertex_config={"radius": 0.3}, edge_config={"stroke_width": 4})
        self.add(g)
        path = [(1, 2), (2, 4), (4, 6)]
        self.play(LaggedStart(*[g.edges[e].animate.set_color(YELLOW).set_stroke(width=10) for e in path], lag_ratio=0.6))
        self.play(*[g[v].animate.set_fill(YELLOW, family=False) for v in (1, 2, 4, 6)])   # the disc, not its label
        self.wait(0.5)

if __name__ == "__main__":
    manim_render(scene="Network", out="network")
```

## Related

- [[Manual/Agent/Manim objects]]: Text, Code and the other mobjects by name.
- [[Manual/Agent/Manim examples maths and geometry]]: MathTex parts and geometry.
