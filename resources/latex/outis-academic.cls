% outis-academic.cls -- Outis export theme "Academic": journal-style article, numbered sections,
% the lead as an abstract between rules, bracket citations and a References list.
% Options as outis-classic.cls.
\NeedsTeXFormat{LaTeX2e}[2022/11/01]
\ProvidesClass{outis-academic}[2026/11/28 Outis export theme: Academic]
\DeclareKeys{colour.store=\outis@colour,fonts.store=\outis@fonts,density.store=\outis@density,
  kind.store=\outis@kind,accent.store=\outis@accenthex,ink.store=\outis@inkhex,paper.store=\outis@paper}
\SetKeys{colour=neutral,fonts=serif,density=comfortable,kind=document,accent=C24E2C,ink=1C2A38,paper=a4paper}
\ProcessKeyOptions
\input{outis-load.tex}

\def\outis@themeaccent{7A1F2B}
\def\outis@serifchain{\outis@libertinus}
\def\outis@sanschain{\outis@heros}
\def\outis@sansheads{0}
\RequirePackage{outis-base}

\setcounter{secnumdepth}{3}
\titleformat{\section}{\outisheadfont\large\bfseries\color{outisheading}}{\thesection}{0.8em}{}
\titleformat{\subsection}{\outisheadfont\normalsize\bfseries\color{outisink}}{\thesubsection}{0.7em}{}
\titleformat{\subsubsection}[runin]{\outisheadfont\normalsize\itshape\color{outisink}}{}{0em}{}[.]
\titlespacing*{\section}{0pt}{1.4em}{0.5em}
\titlespacing*{\subsection}{0pt}{1em}{0.3em}
\renewcommand\outisrefsname{References}
% the lead reads as an abstract
\tcbset{outis/lead/.style={enhanced,breakable,boxrule=0pt,frame hidden,colback=white,
  borderline north={0.4pt}{0pt}{outisrule},borderline south={0.4pt}{0pt}{outisrule},
  left=6mm,right=6mm,top=1.5mm,bottom=1.5mm,before skip=0.8em,after skip=1em,
  coltitle=outisheading,fonttitle=\outisheadfont\bfseries\small\scshape,attach title to upper={\par\smallskip},
  fontupper=\small}}
\renewenvironment{outisbox}[2]{\outis@inboxtrue
  \def\outis@k{#1}\def\outis@l{lead}%
  \ifx\outis@k\outis@l
    \ifstrempty{#2}{\tcolorbox[outis/lead]}{\tcolorbox[outis/lead,title={#2}]}%
  \else
    \ifstrempty{#2}{\tcolorbox[outis/base={outisbox@#1}]}{\tcolorbox[outis/base={outisbox@#1},title={#2}]}%
  \fi}{\endtcolorbox}

\newcommand\outis@titleblock{%
  \begingroup\centering
  \ifdefempty{\outis@kicker}{}{{\small\scshape\color{outismuted}\outis@kicker\par}\smallskip}%
  {\outisheadfont\bfseries\ifoutis@compact\Large\else\LARGE\fi\color{outisheading}\outistitle\par}%
  \ifdefempty{\outis@subtitle}{}{\medskip{\normalsize\itshape\outis@subtitle\par}}%
  \medskip{\small\color{outismuted}\ifdefempty{\outis@meta}{\outisdate}{\outis@meta}\par}%
  \ifdefempty{\outis@choice}{}{{\footnotesize\color{outismuted}\outis@choice\par}}%
  \endgroup\medskip}

\newcommand\outismaketitle{%
  \ifoutis@report
    \ifoutis@twocol
      \twocolumn[\outis@titleblock\ifnum\outis@contents=1 \outis@contentsblock\fi\bigskip]%
    \else
      \outis@titleblock\ifnum\outis@contents=1 \outis@contentsblock\fi\bigskip
    \fi
  \else
    \ifoutis@twocol\twocolumn[\outis@titleblock\bigskip]\else\outis@titleblock\fi
  \fi\thispagestyle{outisplain}}
\endinput
