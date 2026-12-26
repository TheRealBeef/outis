---
area: documents
title: LaTeX
summary: "Agent reference for LaTeX in Outis: maths in chat and documents, what the sandbox TeX Live has, the export theme classes and their outis macros, TikZ, pgfplots, tables and boxes, compiling in the sandbox; every example compiles as written."
aliases: [TeX, LaTeX reference]
---
# LaTeX

Agent reference for LaTeX in Outis: maths in chat and documents, what the sandbox TeX Live has, the export theme classes and their outis macros, TikZ, pgfplots, tables and boxes, compiling in the sandbox; every example compiles as written.

Read one section: `find_wiki` action `read`, target `Manual/Agent/LaTeX#<Section>`. Maths in Manim scenes: [[Manual/Agent/Manim#MathTex and Tex]].

## Maths in chat and documents

- Delimiters (chat, notes, wiki, documents): inline `$...$` or `\(...\)`, display `$$...$$` or `\[...\]`. The browser draws them with KaTeX; Word / PDF / LaTeX exports typeset the same source with TeX.
- Export typesetting loads amsmath, amssymb, mathtools and bm. `align`, `gather`, `multline`, `eqnarray` become their inner forms (`aligned`, `gathered`); `\label`, `\tag`, `\nonumber` are dropped.
- Refused (the maths stays as plain text): definitions and file or page commands: `\newcommand`, `\def`, `\let`, `\usepackage`, `\input`, `\include`, `\write`, `\catcode`, `\special`, `\font`, `\pdf...`, `\directlua`, `\outis...`; unbalanced braces; blank lines inside one formula; over 4000 characters.
- Write out what a macro would do (`\mathbf{v}` instead of a `\vec` redefinition). KaTeX and TeX share the common set: fractions, roots, sums, integrals, matrices (`pmatrix`, `bmatrix`, `cases`), `\operatorname{}`, `\text{}`, `\mathbb{}`, `\mathcal{}`, `\boldsymbol{}`, `\underbrace{}_{}`, `\overset{}{}`, `\xrightarrow{}`.

## Packages in the sandbox

TeX Live from Debian: latex-base, latex-recommended, latex-extra (pulls pictures and preview), fonts-recommended, xetex, science, bibtex-extra, plus latexmk, biber, dvisvgm, TeX Gyre and Latin Modern fonts. Check one with `kpsewhich name.sty` (empty = missing).

- Maths: amsmath, amssymb, mathtools, bm, mathrsfs, physics, siunitx, mhchem, braket, cancel, esint, unicode-math (XeLaTeX / LuaLaTeX).
- Graphics: tikz / pgf, pgfplots, tikz-cd, circuitikz, chemfig, xcolor, graphicx.
- Layout: geometry, fancyhdr, titlesec, enumitem, microtype, setspace, ragged2e, multicol, lastpage, marginnote, hyperref, url, standalone, preview.
- Boxes and tables: tcolorbox, tabularray, booktabs, longtable, array.
- Code: fvextra, listings. Not usable: minted (needs shell escape, which is off).
- References: biblatex + biber, natbib.
- Fonts: fontspec (XeLaTeX / LuaLaTeX), lmodern, TeX Gyre OpenType (by font name in fontspec: `TeX Gyre Pagella`, `TeX Gyre Heros`, `TeX Gyre Termes`), DejaVu, Liberation, Noto (system fonts).
- Missing: texlive-fonts-extra (dsfont, many font packages), tipa, minted. Ask the user before suggesting extra packages in the image (`extra-apt.txt` of the sandbox build, an admin change).

## Compile in the sandbox

- `latexmk -xelatex -interaction=nonstopmode -halt-on-error -no-shell-escape main.tex` (bash tool, in the folder); pdfLaTeX: `-pdf`; LuaLaTeX: `-lualatex`. latexmk reruns for references, contents and `LastPage`.
- Errors: `grep -n -A3 '^!' main.log | head -40` shows the first error with its line (`l.42`).
- One-page pictures (TikZ, a formula): `\documentclass[border=4pt]{standalone}`; PNG with `pdftoppm -png -r 200 -singlefile main.pdf out`; SVG with `dvisvgm --pdf main.pdf -o out.svg`.
- Show the PDF to the user as a file in the workspace or attachment; check a page yourself with `pdftoppm` + `inspect_media`.

## Theme classes

`manage_documents` action `export` with `format` `latex` (`theme` classic | modern | academic | tufte | memo, `variation` neutral | accent | app | print) writes a zip to the workspace: `main.tex`, the theme class, `outis-base.sty`, `outis-load.tex`, `fonts/`, `latexmkrc`, images and the PDF. To restyle or extend a document by hand, unzip it, edit `main.tex`, run `latexmk` in that folder (its `latexmkrc` picks XeLaTeX).

- Class line: `\documentclass[colour=accent,fonts=serif,density=comfortable,kind=document,paper=a4paper]{outis-modern}`; `colour` neutral | accent | app (+ `accent=RRGGBB`, `ink=RRGGBB`), `fonts` serif | sans | theme, `density` comfortable | compact | twocolumn, `kind` document | report, `paper` a4paper | letterpaper.
- Classes: `outis-classic`, `outis-modern`, `outis-academic`, `outis-tufte`, `outis-memo` (documents), `outis-briefing` (research reports). XeLaTeX or LuaLaTeX; fonts load from `fonts/` beside `main.tex`.
- Front matter (before `\begin{document}`): `\title{}`, `\date{}`, `\outisshorttitle{}` (running head), `\outiskicker{}` (small line above the title), `\outissubtitle{}`, `\outismeta{}`, `\outiscontents{1}` (contents block, reports); after `\begin{document}` call `\outismaketitle` (the theme's title block; plain `\maketitle` ignores kicker and subtitle).
- Colours to reuse: `outisink`, `outisaccent`, `outisheading`, `outismuted`, `outisrule`, `outistint`, `outiswarn`, `outisok`, `outisnote`.

## Outis macros

- Boxes: `\begin{outisbox}{lead|note|uncertain|bottomline|card}{Title} ... \end{outisbox}` (empty title allowed).
- Stat tiles: `\begin{outistiles}{3} \outisstat{42 \%}{of replies} ... \end{outistiles}`.
- Columns: `\begin{outiscols}{2} \begin{outiscol}{Pros} ... \end{outiscol} \begin{outiscol}{Cons} ... \end{outiscol} \end{outiscols}`.
- Quote: `\begin{outisquote} text \outisquoteby{Name} \end{outisquote}`; term heading: `\outisterm{Word}`.
- Code: `\begin{outiscode} ... \end{outiscode}` (fvextra, wraps); inline `\outisinlinecode{x}`.
- Tables: `\begin{outistblr}{colspec={X[l] Q[r] Q[r]}, width=\linewidth} Head & A & B \\ ... \end{outistblr}` (tabularray, header row styled, breaks across pages); `\outistablezebra` before it stripes rows; booktabs-style rules: `\toprule`, `\midrule`, `\bottomrule` inside.
- Pictures: `\outisimage{file.png}{0.8}{Caption}` (no floats; width as a fraction of the line).
- Small: `\outischeckbox{1}` (ticked) / `{0}`, `\outismark{highlight}`, `\outisstrike{text}`, `\outishr`, `\outispagebreak`.
- Sources: `\begin{outisrefs}{9} \outisref{s1}{Title}{https://example.org}{Publisher, 2026} \end{outisrefs}`, cite with `\outiscite{s1}`.

```latex
\documentclass[colour=accent,fonts=sans,density=comfortable,kind=document,paper=a4paper]{outis-modern}
\title{Quarter review}
\date{29 Nov 2026}
\outiskicker{Operations}
\outissubtitle{What changed and what comes next}
\outisshorttitle{Quarter review}
\begin{document}
\outismaketitle

\section{Summary}
\begin{outisbox}{lead}{In short}
Response times fell by a third while volume grew; two risks remain open.
\end{outisbox}

\begin{outistiles}{3}
\outisstat{-34\,\%}{median response time}
\outisstat{+12\,\%}{tickets handled}
\outisstat{2}{open risks}
\end{outistiles}

\section{Numbers}
\outistablezebra
\begin{outistblr}{colspec={X[l] Q[r] Q[r]}, width=\linewidth}
\toprule
Team & Q3 & Q4 \\
\midrule
Support & 1\,204 & 1\,350 \\
Billing & 310 & 342 \\
\bottomrule
\end{outistblr}

\begin{outiscols}{2}
\begin{outiscol}{Went well}
\outischeckbox{1} New triage rota\par
\outischeckbox{1} Shared replies
\end{outiscol}
\begin{outiscol}{Still open}
\outischeckbox{0} Night cover\par
\outischeckbox{0} Billing backlog
\end{outiscol}
\end{outiscols}

Growth follows $r = \ln(N_t / N_0) / t$ \outiscite{s1}.

\begin{outisrefs}{9}
\outisref{s1}{Growth rates explained}{https://example.org/growth}{Example Press, 2026}
\end{outisrefs}
\end{document}
```

## TikZ diagrams

- `\usetikzlibrary{arrows.meta, positioning, calc, shapes.geometric, decorations.pathmorphing}`; nodes `\node[draw, rounded corners, minimum width=2.4cm] (a) {Text};`, place with `right=1.5cm of a`; edges `\draw[-{Stealth[length=3mm]}, thick] (a) -- (b);`, labels `node[midway, above] {x}`.
- Styles once: `\tikzset{box/.style={draw, rounded corners=3pt, fill=blue!8, minimum height=9mm, minimum width=26mm}}`.
- Plots of formulas: `\draw[domain=0:4, samples=100, smooth] plot (\x, {sin(\x r)});` (`r` = radians); pgfplots for axes ([[#pgfplots]]).
- Commutative diagrams: tikz-cd `\begin{tikzcd} A \arrow[r, "f"] & B \end{tikzcd}`; circuits: circuitikz.

```latex
% engine: pdflatex
\documentclass[border=6pt]{standalone}
\usepackage{tikz}
\usetikzlibrary{arrows.meta, positioning}
\tikzset{box/.style={draw, rounded corners=3pt, fill=blue!8, minimum height=9mm, minimum width=26mm, font=\sffamily},
         arr/.style={-{Stealth[length=2.5mm]}, thick}}
\begin{document}
\begin{tikzpicture}
  \node[box] (in) {Request};
  \node[box, right=14mm of in] (check) {Check};
  \node[box, right=14mm of check, fill=green!10] (ok) {Run};
  \node[box, below=10mm of check, fill=red!8] (no) {Ask user};
  \draw[arr] (in) -- (check);
  \draw[arr] (check) -- node[above, font=\footnotesize\sffamily] {safe} (ok);
  \draw[arr] (check) -- node[right, font=\footnotesize\sffamily] {unsure} (no);
\end{tikzpicture}
\end{document}
```

## pgfplots

- `\usepackage{pgfplots}` `\pgfplotsset{compat=1.18}`; `\begin{axis}[xlabel=$x$, ylabel=$y$, grid=major, width=9cm, height=6cm, legend pos=north west]`.
- Functions: `\addplot[domain=-2:2, samples=200, thick, blue] {x^2};` (degrees in `sin(deg(x))`); data: `\addplot coordinates {(0,1) (1,3) (2,2)};` or `table[col sep=comma] {data.csv};`.
- Fill between needs `\usepgfplotslibrary{fillbetween}`; bars: `ybar`, `symbolic x coords`.

```latex
% engine: pdflatex
\documentclass[border=6pt]{standalone}
\usepackage{pgfplots}
\usepgfplotslibrary{fillbetween}
\pgfplotsset{compat=1.18}
\begin{document}
\begin{tikzpicture}
\begin{axis}[xlabel=$x$, ylabel=$y$, grid=major, width=9cm, height=6cm, legend pos=north west]
  \addplot[name path=f, domain=0:2, samples=100, thick, blue] {x^2};
  \addplot[name path=g, domain=0:2, samples=2, thick, red] {x};
  \addplot[blue!20] fill between[of=f and g];
  \legend{$x^2$, $x$}
\end{axis}
\end{tikzpicture}
\end{document}
```

## Maths packages

```latex
% engine: pdflatex
\documentclass{article}
\usepackage{amsmath, amssymb, mathtools, bm, siunitx}
\usepackage[version=4]{mhchem}
\begin{document}
\begin{align}
  \bm{F} &= m\bm{a} = \qty{12.5}{\newton} \\
  \frac{\mathrm{d}x}{\mathrm{d}t} &= -k x, \qquad x(t) = x_0 e^{-kt} \\
  \begin{pmatrix} a & b \\ c & d \end{pmatrix} \bm{v} &= \lambda \bm{v}
\end{align}
Speed \qty{3.0e8}{\metre\per\second}; \ce{2H2 + O2 -> 2H2O}.
\begin{equation*}
  f(x) = \begin{cases} x^2 & x \ge 0 \\ -x & x < 0 \end{cases}
\end{equation*}
\end{document}
```

## Pitfalls

- Special characters in text need escapes: `\& \% \$ \# \_ \{ \}`, `\textbackslash{}`, `\textasciitilde{}`; in Python strings use raw strings `r"..."`.
- XeLaTeX / LuaLaTeX only: fontspec, unicode-math, the outis theme classes; pdfLaTeX for plain documents is fastest.
- physics and siunitx both define `\qty`: with physics loaded, siunitx leaves its `\qty` out and `\qty{12.5}{\newton}` fails (`Undefined control sequence \newton`). Use one of them (siunitx for units) or `\SI{12.5}{\newton}`.
- Floats (`figure`, `table`) move; the outis classes place pictures where written (`\outisimage`).
- Overfull boxes from long URLs or code: `\url{}` (breaks with the hyphens option), `outiscode` wraps; tables: `X` columns.
- A failed run leaves `main.pdf` stale: always check the exit code and the log, not just that a PDF exists.
