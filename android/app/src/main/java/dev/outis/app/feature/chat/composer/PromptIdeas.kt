package dev.outis.app.feature.chat.composer

/**
 * `/prompt` starters: every prompt of the web's chat, code, agent and html idea lists
 * (static/js/chat/promptIdeas.js `PROMPT_IDEAS`, read by chat/slashCommands.js:3807-3831 `_cmdPrompt`), in that order.
 */
object PromptIdeas {
    /** The web's first `/prompt` ever (`outis_prompt_command_used` unset). */
    const val FIRST = "i have no imagination help me"

    val all: List<String> = listOf(
        "Compute the sum of the decimal digits of 2^100. Do NOT use code execution — work it out by reasoning about the number. Show every step, then end with the final number on its own line.",
        "You have three jugs of capacities 7, 5, and 3 liters. The 7-liter jug starts full; the others empty. Using only pouring (no markings), produce the shortest sequence of pours that leaves exactly 2 liters in the 3-liter jug. Output each step as `pour A → B` on its own line. Then state the total number of pours on a final line.",
        "At exactly 7:20, what is the smaller angle between the hour hand and minute hand of an analog clock? Explain the movement of both hands precisely. End with only the angle, including the degree symbol, on its own line.",
        "A 4×4×4 cube is painted on every outside face, then cut into 64 unit cubes. How many unit cubes have exactly two painted faces? Explain how you count them, then end with the final number on its own line.",
        "Output a complete self-contained HTML file (```html block, no explanation, no other text) that centers a single SVG illustration on a simple background. The SVG must use only inline shapes — no <img>, no external assets, no JavaScript. Make it expressive and detailed. The SVG should depict: a friendly robot",
        "Output one complete self-contained HTML file in a single ```html block with no prose outside it. Visually explain a TCP connection from client to server using a clear inline SVG sequence: SYN, SYN-ACK, ACK, data transfer, and FIN. Show packet direction, sequence/acknowledgment numbers, and a short plain-language annotation at every step. Use theme-aware CSS variables with a readable dark default, responsive layout, no external assets, and no JavaScript.",
        "Output a complete HTML file (```html block, no explanation outside the code) that visually explains how a black hole forms. Use four labeled \"frames\" laid out left-to-right (or stacked on small screens) showing: 1) a glowing massive star, 2) the star going supernova with shockwave rings, 3) collapse into a singularity, 4) the final black hole with a curved accretion disk and bent light around it. Use only vanilla HTML, CSS, and inline SVG — no JavaScript, no images. Each frame should have a one-sentence caption.",
        "Explain the butterfly lifecycle using ASCII art. Produce four separate frames in fenced code blocks, in order: egg, caterpillar, chrysalis, adult butterfly. Each frame must be drawn with monospace ASCII characters only and be visually recognizable as the creature/stage. Below each frame add one playful one-line caption (no longer than 15 words) describing what is happening at that stage.",
        "Implement an LRU cache with O(1) get and put operations. Support a configurable max capacity. Write it in any language with full comments.",
        "This Go code has a race condition. Find it, explain why it happens, and fix it:\n\nvar counter int\nfunc increment(wg *sync.WaitGroup) {\n    defer wg.Done()\n    for i := 0; i < 1000; i++ {\n        counter++\n    }\n}",
        "Review this code for bugs, security issues, and performance problems:\n\napp.get(\"/user/:id\", (req, res) => {\n  const query = `SELECT * FROM users WHERE id = \${req.params.id}`;\n  db.query(query, (err, result) => {\n    res.json(result[0]);\n  });\n});",
        "Design a URL shortener service. Cover the API, database schema, and how you would handle 1000 requests per second.",
        "Refactor this code to be more idiomatic and efficient:\n\nresults = []\nfor i in range(len(data)):\n    if data[i][\"status\"] == \"active\":\n        if data[i][\"score\"] > 50:\n            results.append(data[i][\"name\"].upper())",
        "Search the web for the current population of the 3 largest cities in the world, then calculate what percentage of the world's total population lives in those cities.",
        "Fact-check these claims: 1) The Great Wall of China is visible from space. 2) Humans only use 10% of their brains. 3) Lightning never strikes the same place twice. Cite sources.",
        "Find and compare the pricing, features, and limitations of the top 3 cloud GPU providers for machine learning training. Create a markdown comparison table.",
        "Find the latest official release notes for Python and summarize the most important developer-facing changes. Prefer the official Python documentation over blogs. Include source links.",
        "Find a reliable source for the latest stable Chrome version, then verify it against at least one secondary source. Explain any mismatch clearly and cite both sources.",
        "Find two recent papers about long-context language models, extract each paper's claimed contribution, and compare the evidence quality in a short table. Cite the papers.",
        "Research whether AI coding assistants improve developer productivity. Reject shallow listicles, use at least one empirical study, and state the strongest caveat.",
        "Write a Python script that generates a bar chart of the 5 most common programming languages in 2025 and save it as chart.png. Then run it.",
        "Create a minimal failing test for a function that should parse ISO dates, implement the parser, then run the test and report the result.",
        "Inspect the current project files, identify the main frontend entry point, and summarize the boot order with exact file names.",
        "Use shell commands to find the 10 largest JavaScript files in this repo and explain which one looks most worth splitting first.",
        "Prove that the square root of 2 is irrational. Then write a Python program that approximates it using Newton's method to 50 decimal places and verify.",
        "Estimate pi with a Monte Carlo simulation in Python, run it, then explain how sample size changes the error.",
        "Output a complete HTML file (```html block) for a Snake game. ONLY use vanilla HTML, CSS, and JavaScript — no libraries, no Python, no imports, no external files. Canvas-based, neon green snake on dark grid, glowing food, score counter, speed increases, game over + restart. Skip any explanation, just output the code.",
        "Output a complete HTML file (```html block) for a Breakout brick breaker game. ONLY use vanilla HTML, CSS, and JavaScript — no libraries, no Python, no imports, no external files. Canvas-based, colorful gradient brick rows, glowing paddle, ball with trail, score + lives, particle explosions on break. Skip any explanation, just output the code.",
        "Output a complete HTML file (```html block) for an animated solar system. ONLY use vanilla HTML, CSS, and JavaScript — no libraries, no Python, no imports, no external files. Canvas-based, glowing Sun center, 8 planets orbiting at correct relative speeds with real colors, orbit trails, starfield background, labels on hover. Skip any explanation, just output the code.",
        "Output a complete HTML file (```html block) for the Matrix digital rain effect. ONLY use vanilla HTML, CSS, and JavaScript — no libraries, no Python, no imports, no external files. Full-screen canvas, green katakana characters falling at varying speeds, glowing heads, fading trails, scan-line overlay. Skip any explanation, just output the code.",
        "Output a complete HTML file (```html block) for an interactive fractal tree. ONLY use vanilla HTML, CSS, and JavaScript — no libraries, no Python, no imports, no external files. Canvas-based, tree grows from bottom with recursive branches, sliders for angle/depth/length/wind, gradient colors from brown trunk to green leaves. Skip any explanation, just output the code.",
    )
}
