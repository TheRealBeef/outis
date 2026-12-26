% outis-tufte.cls -- Outis export theme "Tufte": wide outer margin, notes in the margin, italic
% unnumbered headings, small-caps title. Two-column print drops the margin and keeps ordinary footnotes.
% Options as outis-classic.cls.
\NeedsTeXFormat{LaTeX2e}[2022/11/01]
\ProvidesClass{outis-tufte}[2026/11/28 Outis export theme: Tufte]
\DeclareKeys{colour.store=\outis@colour,fonts.store=\outis@fonts,density.store=\outis@density,
  kind.store=\outis@kind,accent.store=\outis@accenthex,ink.store=\outis@inkhex,paper.store=\outis@paper}
\SetKeys{colour=neutral,fonts=serif,density=comfortable,kind=document,accent=C24E2C,ink=1C2A38,paper=a4paper}
\ProcessKeyOptions
\input{outis-load.tex}

\def\outis@themeaccent{8A4B2A}
\def\outis@serifchain{\outis@garamond}
\def\outis@sanschain{\outis@sourcesans}
\def\outis@sansheads{0}
\def\outis@tmp{twocolumn}
\ifx\outis@density\outis@tmp\else
  \def\outis@tmp{compact}
  \ifx\outis@density\outis@tmp
    \def\outis@geometry{top=20mm,bottom=22mm,left=18mm,right=62mm,marginparwidth=48mm,marginparsep=6mm}
  \else
    \def\outis@geometry{top=24mm,bottom=26mm,left=22mm,right=70mm,marginparwidth=52mm,marginparsep=7mm}
  \fi
\fi
\RequirePackage{outis-base}
\RequirePackage{marginnote}

\setcounter{secnumdepth}{0}
\titleformat{\section}{\outisheadfont\Large\itshape\color{outisheading}}{}{0em}{}
\titleformat{\subsection}{\outisheadfont\large\itshape\color{outisink}}{}{0em}{}
\titleformat{\subsubsection}{\outisheadfont\normalsize\itshape\color{outismuted}}{}{0em}{}
\titlespacing*{\section}{0pt}{1.6em}{0.5em}
\renewcommand\outisrefsname{Sources}
\renewcommand\outisreffont{\footnotesize}

% notes in the margin, numbered like footnotes; inside boxes and two-column pages they stay footnotes
\ifoutis@twocol\else
  \let\outis@origfootnote\footnote
  \renewcommand\footnote[1]{%
    \ifoutis@inbox\outis@origfootnote{#1}\else
      \refstepcounter{footnote}\textsuperscript{\color{outisaccent}\thefootnote}%
      \marginnote{\raggedright\footnotesize\textsuperscript{\color{outisaccent}\thefootnote}\,#1}%
    \fi}
  \fancypagestyle{outis}{%
    \fancyhf{}\fancyheadoffset[R]{\dimexpr\marginparwidth+\marginparsep\relax}%
    \fancyhead[R]{\footnotesize\scshape\color{outismuted}\MakeLowercase{\outis@short}\quad\thepage}%
    \renewcommand{\headrulewidth}{0pt}\renewcommand{\footrulewidth}{0pt}}
  \pagestyle{outis}
\fi

\newcommand\outis@titleblock{%
  \begingroup\raggedright
  {\outisheadfont\ifoutis@compact\LARGE\else\huge\fi\scshape\color{outisheading}\MakeLowercase{\outistitle}\par}%
  \ifdefempty{\outis@subtitle}{}{\medskip{\large\itshape\color{outismuted}\outis@subtitle\par}}%
  \medskip{\small\scshape\color{outismuted}\MakeLowercase{\ifdefempty{\outis@kicker}{}{\outis@kicker\enspace}}%
    \upshape\ifdefempty{\outis@meta}{\outisdate}{\outis@meta}\par}%
  \ifdefempty{\outis@choice}{}{{\footnotesize\itshape\color{outismuted}\outis@choice\par}}%
  \endgroup\bigskip}

\newcommand\outismaketitle{%
  \ifoutis@report
    \ifoutis@compact
      \ifoutis@twocol\twocolumn[\outis@titleblock\ifnum\outis@contents=1 \outis@contentsblock\fi\bigskip]%
      \else\outis@titleblock\ifnum\outis@contents=1 \outis@contentsblock\bigskip\fi\fi
    \else
      \begin{titlepage}\thispagestyle{empty}\vspace*{0.18\textheight}\outis@titleblock\vfill
        {\small\itshape\color{outismuted}\outisdate\par}\end{titlepage}%
      \ifnum\outis@contents=1 \outis@contentsblock\clearpage\fi
    \fi
  \else
    \ifoutis@twocol\twocolumn[\outis@titleblock]\else\outis@titleblock\fi
  \fi\thispagestyle{outisplain}}
\endinput
