% outis-classic.cls -- Outis export theme "Classic": serif book face, centred title, small-caps headings.
% Options: colour=neutral|accent|app, fonts=serif|sans|theme, density=comfortable|compact|twocolumn,
%          kind=document|report, accent=<hex>, ink=<hex> (app colours), paper=a4paper|letterpaper.
\NeedsTeXFormat{LaTeX2e}[2022/11/01]
\ProvidesClass{outis-classic}[2026/11/28 Outis export theme: Classic]
\DeclareKeys{colour.store=\outis@colour,fonts.store=\outis@fonts,density.store=\outis@density,
  kind.store=\outis@kind,accent.store=\outis@accenthex,ink.store=\outis@inkhex,paper.store=\outis@paper}
\SetKeys{colour=neutral,fonts=serif,density=comfortable,kind=document,accent=C24E2C,ink=1C2A38,paper=a4paper}
\ProcessKeyOptions
\input{outis-load.tex}

\def\outis@themeaccent{1F3A5F}
\def\outis@serifchain{\outis@pagella}
\def\outis@sanschain{\outis@sourcesans}
\def\outis@sansheads{0}
\RequirePackage{outis-base}

\setcounter{secnumdepth}{\ifoutis@report 2\else 0\fi}
\titleformat{\section}{\outisheadfont\Large\scshape\color{outisheading}}{\thesection}{0.8em}{}
  [\vspace{0.2ex}{\color{outisrule}\titlerule[0.4pt]}]
\titleformat{\subsection}{\outisheadfont\large\itshape\color{outisheading}}{\thesubsection}{0.7em}{}
\titleformat{\subsubsection}{\outisheadfont\normalsize\bfseries\color{outisink}}{\thesubsubsection}{0.6em}{}
\titlespacing*{\section}{0pt}{\ifoutis@compact 1.1em\else 1.8em\fi}{0.7em}
\titlespacing*{\subsection}{0pt}{1.2em}{0.4em}
\renewcommand\outisrefsname{Sources}

\newcommand\outis@titleblock{%
  \begingroup\centering
  \ifdefempty{\outis@kicker}{}{{\outisheadfont\small\scshape\color{outisaccent}\outis@kicker\par}\medskip}%
  {\outisheadfont\ifoutis@compact\LARGE\else\huge\fi\color{outisheading}\outistitle\par}%
  \ifdefempty{\outis@subtitle}{}{\medskip{\large\itshape\color{outismuted}\outis@subtitle\par}}%
  \medskip{\small\color{outismuted}\ifdefempty{\outis@meta}{\outisdate}{\outis@meta}\par}%
  \ifdefempty{\outis@choice}{}{{\footnotesize\color{outismuted}\outis@choice\par}}%
  \smallskip{\color{outisrule}\rule{0.35\linewidth}{0.6pt}}\par\endgroup\bigskip}

\newcommand\outismaketitle{%
  \ifoutis@report
    \ifoutis@compact
      \ifoutis@twocol\twocolumn[\outis@titleblock\ifnum\outis@contents=1 \outis@contentsblock\bigskip\fi]%
      \else\outis@titleblock\ifnum\outis@contents=1 \outis@contentsblock\bigskip\fi\fi
    \else
      \begin{titlepage}\thispagestyle{empty}\vspace*{0.22\textheight}%
        \outis@titleblock\vfill
        {\centering\small\color{outismuted}\outisdate\par}%
      \end{titlepage}%
      \ifnum\outis@contents=1 \outis@contentsblock\clearpage\fi
    \fi
  \else
    \ifoutis@twocol\twocolumn[\outis@titleblock]\else\outis@titleblock\fi
  \fi\thispagestyle{outisplain}}
\endinput
