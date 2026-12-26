% outis-modern.cls -- Outis export theme "Modern": sans headings, left-aligned title with an accent bar,
% numbered tiles before report sections, zebra tables, open paragraphs.
% Options as outis-classic.cls.
\NeedsTeXFormat{LaTeX2e}[2022/11/01]
\ProvidesClass{outis-modern}[2026/11/28 Outis export theme: Modern]
\DeclareKeys{colour.store=\outis@colour,fonts.store=\outis@fonts,density.store=\outis@density,
  kind.store=\outis@kind,accent.store=\outis@accenthex,ink.store=\outis@inkhex,paper.store=\outis@paper}
\SetKeys{colour=neutral,fonts=sans,density=comfortable,kind=document,accent=C24E2C,ink=1C2A38,paper=a4paper}
\ProcessKeyOptions
\input{outis-load.tex}

\def\outis@themeaccent{0F766E}
\def\outis@serifchain{\outis@libertinus}
\def\outis@sanschain{\outis@sourcesans}
\def\outis@sansheads{1}
\def\outis@parskip{1}
\RequirePackage{outis-base}
\outistablezebra

\setcounter{secnumdepth}{\ifoutis@report 1\else 0\fi}
\newcommand\outis@numtile[1]{\tikz[baseline=(n.base)]\node[fill=outisaccent,text=white,font=\outisheadfont\bfseries\small,
  minimum width=1.5em,minimum height=1.5em,inner sep=0pt,rounded corners=0.8pt](n){#1};}
\titleformat{\section}{\outisheadfont\Large\bfseries\color{outisheading}}{\outis@numtile{\thesection}}{0.6em}{}
\titleformat{\subsection}{\outisheadfont\large\bfseries\color{outisink}}{\thesubsection}{0.6em}{}
\titleformat{\subsubsection}{\outisheadfont\normalsize\bfseries\color{outismuted}}{}{0em}{}
\titlespacing*{\section}{0pt}{\ifoutis@compact 1.2em\else 2em\fi}{0.5em}
\titlespacing*{\subsection}{0pt}{1.1em}{0.3em}
\renewcommand\outisrefsname{Sources}

\newcommand\outis@titleblock{%
  \begingroup\raggedright
  \noindent\begin{tikzpicture}\fill[outisaccent](0,0)rectangle(1.6,0.12);\end{tikzpicture}\par\medskip
  \ifdefempty{\outis@kicker}{}{{\outisheadfont\small\bfseries\MakeUppercase{\outis@kicker}\par}\smallskip}%
  {\outisheadfont\bfseries\ifoutis@compact\LARGE\else\Huge\fi\color{outisheading}\outistitle\par}%
  \ifdefempty{\outis@subtitle}{}{\medskip{\large\color{outismuted}\outis@subtitle\par}}%
  \medskip{\small\outisheadfont\color{outismuted}\ifdefempty{\outis@meta}{\outisdate}{\outis@meta}\par}%
  \ifdefempty{\outis@choice}{}{{\footnotesize\color{outismuted}\outis@choice\par}}%
  \endgroup\bigskip}

\newcommand\outismaketitle{%
  \ifoutis@report
    \ifoutis@compact
      \ifoutis@twocol\twocolumn[\outis@titleblock]\else\outis@titleblock\fi
      \ifnum\outis@contents=1 \outis@contentsblock\bigskip\fi
    \else
      \begin{titlepage}\thispagestyle{empty}%
        \begin{tikzpicture}[remember picture,overlay]
          \fill[outisaccent] (current page.north west) rectangle ([yshift=-9mm]current page.north east);
        \end{tikzpicture}%
        \vspace*{0.3\textheight}\outis@titleblock\vfill
        {\small\outisheadfont\color{outismuted}\outisdate\par}%
      \end{titlepage}%
      \ifnum\outis@contents=1 \outis@contentsblock\clearpage\fi
    \fi
  \else
    \ifoutis@twocol\twocolumn[\outis@titleblock]\else\outis@titleblock\fi
  \fi\thispagestyle{outisplain}}
\endinput
