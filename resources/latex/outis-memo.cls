% outis-memo.cls -- Outis export theme "Memo" (documents): a colour band with the title, a short
% detail table (date, subject), bold sans headings over a rule, compact open paragraphs.
% Options as outis-classic.cls.
\NeedsTeXFormat{LaTeX2e}[2022/11/01]
\ProvidesClass{outis-memo}[2026/11/28 Outis export theme: Memo]
\DeclareKeys{colour.store=\outis@colour,fonts.store=\outis@fonts,density.store=\outis@density,
  kind.store=\outis@kind,accent.store=\outis@accenthex,ink.store=\outis@inkhex,paper.store=\outis@paper}
\SetKeys{colour=neutral,fonts=sans,density=comfortable,kind=document,accent=C24E2C,ink=1C2A38,paper=a4paper}
\ProcessKeyOptions
\input{outis-load.tex}

\def\outis@themeaccent{B4441E}
\def\outis@serifchain{\outis@termes}
\def\outis@sanschain{\outis@heros}
\def\outis@sansheads{1}
\def\outis@parskip{1}
\RequirePackage{outis-base}

\setcounter{secnumdepth}{0}
\titleformat{\section}{\outisheadfont\normalsize\bfseries\color{outisheading}}{}{0em}{\MakeUppercase}
  [\vspace{-0.6ex}{\color{outisrule}\titlerule[0.6pt]}]
\titleformat{\subsection}{\outisheadfont\normalsize\bfseries\color{outisink}}{}{0em}{}
\titleformat{\subsubsection}{\outisheadfont\small\bfseries\color{outismuted}}{}{0em}{}
\titlespacing*{\section}{0pt}{1.3em}{0.5em}
\titlespacing*{\subsection}{0pt}{0.9em}{0.2em}
\renewcommand\outisrefsname{Sources}

% the band: full page width, title in white
\newcommand\outis@band{%
  \begin{tikzpicture}[remember picture,overlay]
    \fill[outisaccent!88!black] (current page.north west) rectangle ([yshift=-34mm]current page.north east);
    \node[anchor=south west,text=white,font=\outisheadfont\bfseries\ifoutis@compact\Large\else\LARGE\fi,
      text width=\dimexpr\paperwidth-2\oddsidemargin-2in-10mm\relax,align=left]
      at ([xshift=\dimexpr1in+\oddsidemargin\relax,yshift=-29mm]current page.north west) {\outistitle};
    \node[anchor=south west,text=white,font=\outisheadfont\bfseries\footnotesize]
      at ([xshift=\dimexpr1in+\oddsidemargin\relax,yshift=-12mm]current page.north west)
      {\MakeUppercase{\ifdefempty{\outis@kicker}{Memo}{\outis@kicker}}};
  \end{tikzpicture}}
\newcommand\outis@details{%
  \begingroup\small
  \def\outis@rows{\outis@dt{Date}{\outisdate}}%
  \ifdefempty{\outis@subtitle}{}{\appto\outis@rows{\outis@dt{About}{\outis@subtitle}}}%
  \ifdefempty{\outis@meta}{}{\appto\outis@rows{\outis@dt{Details}{\outis@meta}}}%
  \outis@rows\endgroup
  \smallskip{\color{outisrule}\rule{\linewidth}{0.6pt}}\par\medskip}
\newcommand\outis@dt[2]{\noindent\makebox[5em][l]{\outisheadfont\bfseries\color{outismuted}#1}%
  \parbox[t]{\dimexpr\linewidth-5em\relax}{#2}\par}
\newcommand\outis@titleblock{\noindent\outis@band\par\nointerlineskip\vspace*{\dimexpr45mm-1in-\topmargin-\headheight-\headsep-\baselineskip\relax}\outis@details}

\newcommand\outismaketitle{%
  \ifoutis@twocol\twocolumn[\outis@titleblock]\else\outis@titleblock\fi
  \ifoutis@report\ifnum\outis@contents=1 \outis@contentsblock\medskip\fi\fi
  \thispagestyle{outisplain}}
\endinput
