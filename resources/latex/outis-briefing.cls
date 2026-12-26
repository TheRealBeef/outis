% outis-briefing.cls -- Outis export theme "Briefing" (research reports): a colour band with kicker and
% title, the question and draft line under it, an "In this briefing" contents box, numbered sections
% with accent numerals and strong bottom-line boxes. Options as outis-classic.cls.
\NeedsTeXFormat{LaTeX2e}[2022/11/01]
\ProvidesClass{outis-briefing}[2026/11/28 Outis export theme: Briefing]
\DeclareKeys{colour.store=\outis@colour,fonts.store=\outis@fonts,density.store=\outis@density,
  kind.store=\outis@kind,accent.store=\outis@accenthex,ink.store=\outis@inkhex,paper.store=\outis@paper}
\SetKeys{colour=neutral,fonts=sans,density=comfortable,kind=report,accent=C24E2C,ink=1C2A38,paper=a4paper}
\ProcessKeyOptions
\input{outis-load.tex}

\def\outis@themeaccent{1D4E89}
\def\outis@serifchain{\outis@pagella}
\def\outis@sanschain{\outis@sourcesans}
\def\outis@sansheads{1}
\def\outis@parskip{1}
\RequirePackage{outis-base}
\outistablezebra

\setcounter{secnumdepth}{1}
\titleformat{\section}{\outisheadfont\large\bfseries\color{outisink}}
  {\llap{\color{outisaccent}\thesection\hspace{0.6em}}}{0em}{}
\titleformat{\subsection}{\outisheadfont\normalsize\bfseries\color{outisheading}}{}{0em}{}
\titleformat{\subsubsection}{\outisheadfont\small\bfseries\color{outismuted}}{}{0em}{}
\titlespacing*{\section}{0pt}{1.4em}{0.4em}
\titlespacing*{\subsection}{0pt}{0.9em}{0.2em}
\renewcommand\outisrefsname{Sources}
\renewcommand\outiscontentsname{In this briefing}
\colorlet{outisbox@bottomline}{outisaccent}

\newcommand\outis@band{%
  \begin{tikzpicture}[remember picture,overlay]
    \fill[outisaccent!85!black] (current page.north west) rectangle ([yshift=-40mm]current page.north east);
    \fill[outisaccent!55!white] ([yshift=-40mm]current page.north west) rectangle ([yshift=-41.5mm]current page.north east);
    \node[anchor=north west,text=white,font=\outisheadfont\bfseries\footnotesize]
      at ([xshift=\dimexpr1in+\oddsidemargin\relax,yshift=-10mm]current page.north west)
      {\MakeUppercase{\ifdefempty{\outis@kicker}{Briefing}{\outis@kicker}}};
    \node[anchor=south west,text=white,font=\outisheadfont\bfseries\ifoutis@compact\Large\else\LARGE\fi,
      text width=\dimexpr\paperwidth-2\oddsidemargin-2in-10mm\relax,align=left]
      at ([xshift=\dimexpr1in+\oddsidemargin\relax,yshift=-35mm]current page.north west) {\outistitle};
  \end{tikzpicture}}
\newcommand\outis@titleblock{%
  \noindent\outis@band\par\nointerlineskip\vspace*{\dimexpr48mm-1in-\topmargin-\headheight-\headsep-\baselineskip\relax}%
  \begingroup\raggedright
  \ifdefempty{\outis@subtitle}{}{{\large\outisheadfont\color{outisheading}\outis@subtitle\par}\smallskip}%
  {\small\outisheadfont\color{outismuted}\ifdefempty{\outis@meta}{\outisdate}{\outis@meta}\par}%
  \ifdefempty{\outis@choice}{}{{\footnotesize\color{outismuted}\outis@choice\par}}%
  \endgroup\medskip}
\newcommand\outis@contentsbox{%
  \begin{tcolorbox}[enhanced,boxrule=0pt,arc=1mm,colback=outistint,colframe=outistint,left=3mm,right=3mm,
    top=1.5mm,bottom=1mm,title=\outiscontentsname,coltitle=outisheading,fonttitle=\outisheadfont\bfseries\small,
    attach title to upper={\par}]
  \begingroup\small\setcounter{tocdepth}{1}\@starttoc{toc}\endgroup
  \end{tcolorbox}}

\newcommand\outismaketitle{%
  \ifoutis@twocol
    \twocolumn[\outis@titleblock\ifoutis@report\ifnum\outis@contents=1 \outis@contentsbox\fi\fi\medskip]%
  \else
    \outis@titleblock\ifoutis@report\ifnum\outis@contents=1 \outis@contentsbox\fi\fi\medskip
  \fi\thispagestyle{outisplain}}
\endinput
