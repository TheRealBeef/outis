package dev.outis.app.feature.chat.composer

import dev.outis.app.core.ui.attempt
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter

/** What a slash command does on the phone. */
sealed interface SlashAction {
    /** Handled by the composer itself. */
    data class Native(val what: NativeCmd) : SlashAction
    /**
     * Opens a native screen (feature key from feature/shell/Features.kt). [passArg]: the command's
     * argument goes to the screen as its `FeatureContext.arg` (`/settings <tab>`).
     */
    data class Feature(val key: String, val passArg: Boolean = false, val fixedArg: String? = null) : SlashAction
    /** Browser-only UI with no native screen: "Open in web", never sent to the model. */
    data object Web : SlashAction
    /** A skill: `POST /api/skills/{name}/invoke`, then its message is sent as a turn. */
    data class Skill(val name: String) : SlashAction
}

enum class NativeCmd {
    ATTACH, PLAN, ASK, GOAL, RESEARCH, SEARCH, TOGGLE_WEB, TOGGLE_SHELL, TOGGLE_SHOW, MODEL, WORKSPACE, NEW_CHAT,
    TODO, NOTE, MEMORY_ADD, TEMPLATE, RETRY, UNDO, COMPACT, LOOKOUT, THEME, HELP, OPEN_LIST, RELOAD_SKILLS,
    CHAT_RENAME, CHAT_DELETE, CHAT_ARCHIVE, CHAT_EXPORT, CHAT_FAVORITE, CHAT_UNFAVORITE, CHAT_SWITCH, CHAT_INFO, DAILY,
    CHAT_FORK, CHAT_SORT, SKILLS, MEMORY_LIST, MEMORY_SEARCH, MEMORY_DELETE, LEARN, REFINE, SETUP, PROMPT, FILE, TIDY,
    WIZARD, MCP, MODELS, USAGE, MESSAGES, RECAP, PING, PROBE,
}

/**
 * One command row. [category] is the web's (`COMMANDS[x].category`), shown as the popup's group header;
 * [hidden] commands resolve but are not listed (the web's easter eggs).
 */
data class SlashCommand(
    val token: String,
    val help: String,
    val action: SlashAction,
    val usage: String = "",
    val aliases: List<String> = emptyList(),
    val category: String = "",
    val hidden: Boolean = false,
)

/**
 * The web's whole command registry (static/js/chat/slashCommands.js:4365-4760 `COMMANDS`, flattened like
 * static/js/chat/slashAutocomplete.js:21-53, in the same order). Every web command is here, so none is
 * ever sent to the model by mistake: the ones the phone can't run show "Open in web".
 * In the web an unknown `/word` goes to the model (chat/slashCommands.js:4996); the app asks first
 * (ComposerViewModel.submit).
 */
object SlashCommands {
    private fun n(t: String, help: String, c: NativeCmd, cat: String, usage: String = "", aliases: List<String> = emptyList()) =
        SlashCommand(t, help, SlashAction.Native(c), usage, aliases, cat)
    private fun f(t: String, help: String, key: String, cat: String, usage: String = "", aliases: List<String> = emptyList(), passArg: Boolean = false) =
        SlashCommand(t, help, SlashAction.Feature(key, passArg), usage, aliases, cat)
    private fun w(t: String, help: String, cat: String, usage: String = "", aliases: List<String> = emptyList(), hidden: Boolean = false) =
        SlashCommand(t, help, SlashAction.Web, usage, aliases, cat, hidden)

    /** `/group sub` aliases: every group alias with every sub alias, minus the token itself. */
    private fun subAliases(group: String, groupAliases: List<String>, sub: String, aliases: List<String>): List<String> =
        (listOf(group) + groupAliases).flatMap { g -> (listOf(sub) + aliases).map { "$g $it" } } - "$group $sub"

    private const val CHATS = "Chats"
    private const val TOGGLES = "Quick toggles"
    private const val AGENT = "Agent"
    private const val MEMORY = "Memory"
    private const val SKILLS = "Skills"
    private const val PRODUCTIVITY = "Productivity"
    private const val START = "Getting started"
    private const val TOURS = "Tours"
    private const val SETTINGS = "Settings"
    private const val TOOLS = "Tools"
    private const val UTILITY = "Utility"

    private val chatsAlias = listOf("/s")

    /**
     * Web `/open <key>` targets: every window of static/js/ui/window/registry.js `WINDOWS`, in its order, with the native
     * (feature key, arg) it opens. Views of another window open that window at the view (calendar = Tasks `calendar`,
     * archive = Library `archive`); `plan` is the chat's right-drawer Plan tab (MainShell `openFeature("plan")`).
     */
    val openTargets: List<Triple<String, String, Pair<String, String?>>> = listOf(
        Triple("research", "Research", "research" to null),
        Triple("email", "Email", "email" to null),
        Triple("gallery", "Gallery", "gallery" to null),
        Triple("studio", "Studio", "studio" to null),
        Triple("library", "Library", "library" to null),
        Triple("projects", "Projects", "projects" to null),
        Triple("lookout", "Lookout", "lookout" to null),
        Triple("memory", "Memory", "memory" to null),
        Triple("wiki", "Wiki", "notes" to null),
        Triple("tasks", "Tasks", "tasks" to null),
        Triple("entities", "Entities", "entities" to null),
        Triple("skills", "Skills", "skills" to null),
        Triple("automations", "Automations", "automations" to null),
        Triple("trust", "Trust", "trust" to null),
        Triple("workspace", "Workspace", "workspace" to null),
        Triple("plan", "Plan", "plan" to null),
        Triple("model_settings", "Model settings", "settings" to "model_settings"),
        Triple("theme", "Theme", "theme" to null),
        Triple("vault", "Keys", "vault" to null),
        Triple("calendar", "Calendar", "tasks" to "calendar"),
        Triple("documents", "Documents", "library" to null),
        Triple("archive", "Archive", "library" to "archive"),
        Triple("trash", "Trash", "trash" to null),
    )

    val builtIn: List<SlashCommand> = buildList {
        add(n("/chats", "Show chat details", NativeCmd.CHAT_INFO, CHATS, "/chats", chatsAlias))
        add(n("/chats new", "Create new chat", NativeCmd.NEW_CHAT, CHATS, "/chats new [name]", subAliases("/chats", chatsAlias, "new", emptyList())))
        add(n("/chats delete", "Move a chat (or all) to the Trash", NativeCmd.CHAT_DELETE, CHATS, "/chats delete [id|all]", subAliases("/chats", chatsAlias, "delete", listOf("rm"))))
        add(n("/chats archive", "Archive chat", NativeCmd.CHAT_ARCHIVE, CHATS, "/chats archive", subAliases("/chats", chatsAlias, "archive", emptyList())))
        add(n("/chats rename", "Rename current chat", NativeCmd.CHAT_RENAME, CHATS, "/chats rename Name", subAliases("/chats", chatsAlias, "rename", emptyList())))
        add(n("/chats favorite", "Mark as favourite", NativeCmd.CHAT_FAVORITE, CHATS, "/chats favorite", subAliases("/chats", chatsAlias, "favorite", listOf("fav"))))
        add(n("/chats unfavorite", "Unmark favourite", NativeCmd.CHAT_UNFAVORITE, CHATS, "/chats unfavorite", subAliases("/chats", chatsAlias, "unfavorite", listOf("unfav"))))
        add(n("/chats fork", "Fork chat (keep first N msgs)", NativeCmd.CHAT_FORK, CHATS, "/chats fork [N]", subAliases("/chats", chatsAlias, "fork", emptyList())))
        add(n("/chats switch", "Switch to chat by name", NativeCmd.CHAT_SWITCH, CHATS, "/chats switch name", subAliases("/chats", chatsAlias, "switch", listOf("cd"))))
        add(n("/chats sort", "Auto-sort into folders", NativeCmd.CHAT_SORT, CHATS, "/chats sort", subAliases("/chats", chatsAlias, "sort", emptyList())))
        add(n("/chats info", "Show chat details", NativeCmd.CHAT_INFO, CHATS, "/chats info", subAliases("/chats", chatsAlias, "info", emptyList())))
        add(w("/chats clear", "Clear chat display", CHATS, "/chats clear", subAliases("/chats", chatsAlias, "clear", emptyList())))
        add(n("/chats export", "Share as markdown", NativeCmd.CHAT_EXPORT, CHATS, "/chats export", subAliases("/chats", chatsAlias, "export", emptyList())))
        add(n("/toggle", "Show all toggle states", NativeCmd.TOGGLE_SHOW, TOGGLES, "/toggle"))
        add(n("/toggle web", "Toggle web search", NativeCmd.TOGGLE_WEB, TOGGLES, "/toggle web", listOf("/toggle w")))
        add(n("/toggle bash", "Toggle bash/shell", NativeCmd.TOGGLE_SHELL, TOGGLES, "/toggle bash", listOf("/toggle b")))
        add(w("/toggle doc", "Toggle document editor", TOGGLES, "/toggle doc"))
        add(n("/workspace", "Set the folder the agent works in", NativeCmd.WORKSPACE, AGENT, "/workspace [set <path> | clear | pick]", listOf("/ws")))
        add(f("/memory", "Manage persistent memories", "memory", MEMORY, "/memory", listOf("/m")))
        add(n("/memory list", "List all memories", NativeCmd.MEMORY_LIST, MEMORY, "/memory list", subAliases("/memory", listOf("/m"), "list", listOf("ls"))))
        add(n("/memory add", "Save a memory", NativeCmd.MEMORY_ADD, MEMORY, "/memory add text", subAliases("/memory", listOf("/m"), "add", emptyList())))
        add(n("/memory delete", "Delete by ID", NativeCmd.MEMORY_DELETE, MEMORY, "/memory delete id", subAliases("/memory", listOf("/m"), "delete", listOf("rm"))))
        add(n("/memory search", "Search memories", NativeCmd.MEMORY_SEARCH, MEMORY, "/memory search q", subAliases("/memory", listOf("/m"), "search", emptyList())))
        add(n("/skills", "List, search, inspect, or run skills", NativeCmd.SKILLS, SKILLS, "/skills list | search query | view name | use name request", listOf("/skill")))
        add(n("/learn", "Save the last exchange as a skill", NativeCmd.LEARN, SKILLS, "/learn [focus]"))
        add(n("/refine", "Review one of your skills against the last exchange", NativeCmd.REFINE, SKILLS, "/refine [skill] [focus]"))
        add(n("/reload-skills", "Refresh the slash skill catalog", NativeCmd.RELOAD_SKILLS, SKILLS, "/reload-skills", listOf("/reload_skills")))
        add(n("/todo", "Add or list tasks (Tasks panel)", NativeCmd.TODO, PRODUCTIVITY, "/todo [when] Your task · /todo list · /todo open", listOf("/td")))
        add(n("/setup", "Set something up once: a model host, an email account, a tool server, TickTick", NativeCmd.SETUP, START, "/setup [host|local|cloud|email|mcp|ticktick]"))
        add(w("/demo", "Full guided product tour", TOURS, "/demo", listOf("/tour")))
        add(w("/tour-research", "Research tour", TOURS, "/tour-research", listOf("/research-tour")))
        add(w("/tour-library", "Library and document editor tour", TOURS, "/tour-library", listOf("/library-tour")))
        add(w("/tour-theme", "Theme editor tour", TOURS, "/tour-theme", listOf("/theme-tour")))
        add(w("/tour-settings", "Settings tour: models, integrations, appearance", TOURS, "/tour-settings", listOf("/settings-tour")))
        add(w("/tour-studio", "Studio tour: Create, Edit, Animation library", TOURS, "/tour-studio", listOf("/studio-tour")))
        add(w("/tour-brain", "Memory tour: memories, tidy, skills, settings", TOURS, "/tour-brain", listOf("/memory-tour")))
        add(w("/tour-automations-1", "Automations tour: built-ins, runs, pause controls", TOURS, "/tour-automations-1", listOf("/tour-automations")))
        add(w("/tour-automations-2", "Automations tour: adding and managing automations", TOURS, "/tour-automations-2"))
        add(n("/prompt", "Send a random starter prompt", NativeCmd.PROMPT, START, "/prompt"))
        add(n("/theme", "Open the Theme window, or apply a theme by name", NativeCmd.THEME, SETTINGS, "/theme [name]"))
        add(w("/layout", "Open Theme > Layout, or apply a layout preset by name", SETTINGS, "/layout [name]"))
        add(f("/settings", "Open the Settings panel", "settings", SETTINGS, "/settings [tab]", listOf("/cfg"), passArg = true))
        add(n("/open", "Open a window", NativeCmd.OPEN_LIST, TOOLS, "/open <window>"))
        openTargets.forEach { (key, label, native) ->
            add(SlashCommand("/open $key", "Open $label", SlashAction.Feature(native.first, fixedArg = native.second), "/open $key", emptyList(), TOOLS))
        }
        add(n("/file", "File this chat into the wiki", NativeCmd.FILE, TOOLS, "/file [focus]"))
        add(n("/tidy", "Tidy the wiki (or one folder)", NativeCmd.TIDY, TOOLS, "/tidy [folder]"))
        add(n("/template", "Fill a prompt template into the message box; /t alone lists them", NativeCmd.TEMPLATE, TOOLS, "/t [name] [args]", listOf("/t")))
        add(n("/daily", "Open today's daily note", NativeCmd.DAILY, TOOLS, "/daily [YYYY-MM-DD]", listOf("/today")))
        add(n("/ask", "The chat only looks and answers, and changes nothing; words after it are sent as the question", NativeCmd.ASK, CHATS, "/ask [question]"))
        add(n("/plan", "What the chat does with your messages: plan (makes a plan before it changes anything; the default), auto / off (the agent picks), ask, goal, research; words after it are sent as the request", NativeCmd.PLAN, CHATS, "/plan [plan|auto|off|ask|goal|research] [request]"))
        add(n("/goal", "Set a goal: the chat keeps working turn after turn until a checker confirms it is met (Stop ends it)", NativeCmd.GOAL, CHATS, "/goal <text>"))
        add(n("/research", "Start research: many sources are read and a report is written; the words after it are the question", NativeCmd.RESEARCH, CHATS, "/research <question>"))
        add(n("/wizard", "Start a wizard: automation, persona, skill, project, research, rule, wiki", NativeCmd.WIZARD, TOOLS, "/wizard [name] [what it should do]", listOf("/wizards")))
        add(n("/mcp", "Show MCP server status", NativeCmd.MCP, TOOLS, "/mcp"))
        add(n("/model", "Show or change the chat model", NativeCmd.MODEL, SETTINGS, "/model · /model list"))
        add(n("/models", "List available models", NativeCmd.MODELS, SETTINGS, "/models"))
        add(n("/search", "Web search (sends query with web enabled)", NativeCmd.SEARCH, UTILITY, "/search query"))
        add(n("/usage", "Show local usage for the current chat", NativeCmd.USAGE, UTILITY, "/usage", listOf("/cost")))
        add(n("/attach", "Attach a wiki page, task, document, chat, memory, workspace file or web page to your next message", NativeCmd.ATTACH, CHATS,
            "/attach [note|todo|doc|chat|memory|file|url] [search]", listOf("/ref")))
        add(n("/retry", "Send your last message again (replaces the answer after it)", NativeCmd.RETRY, CHATS, "/retry"))
        add(n("/undo", "Remove your last message and its answer; the text goes back into the box", NativeCmd.UNDO, CHATS, "/undo"))
        add(n("/messages", "List the messages you sent in this chat", NativeCmd.MESSAGES, CHATS, "/messages"))
        add(n("/recap", "Write a recap card of this chat", NativeCmd.RECAP, CHATS, "/recap [focus]", listOf("/catchup")))
        add(n("/lookout", "Have the Lookout review this chat now, or ask it a question", NativeCmd.LOOKOUT, CHATS, "/lookout [question]"))
        add(n("/compact", "Compact older chat messages", NativeCmd.COMPACT, UTILITY, "/compact"))
        add(w("/shortcuts", "Open Settings > Shortcuts", UTILITY, "/shortcuts", listOf("/keys")))
        add(n("/help", "This help", NativeCmd.HELP, UTILITY, "/help", listOf("/?")))
        add(n("/note", "Save a page to the wiki Inbox", NativeCmd.NOTE, PRODUCTIVITY, "/note text", listOf("/n")))
        // Hidden (:4742-4756): resolve (so they are not sent to the model), never listed.
        listOf(
            "/flip" to "/coin", "/roll" to "/dice", "/8ball" to "/8-ball", "/fortune" to "/cookie", "/odyssey" to "/homer",
            "/ascii" to "/banner", "/matrix" to null, "/cowsay" to "/moo", "/wisdom" to "/inspire", "/uptime" to null,
            "/color" to "/colour",
        ).forEach { (t, a) -> add(w(t, "", UTILITY, t, listOfNotNull(a), hidden = true)) }
        add(SlashCommand("/ping", "Check if model endpoints are alive", SlashAction.Native(NativeCmd.PING), "/ping", listOf("/pong"), UTILITY, hidden = true))
        add(SlashCommand("/probe", "Test which models actually respond", SlashAction.Native(NativeCmd.PROBE), "/probe [endpoint]", listOf("/test-models"), UTILITY, hidden = true))
    }

    /** Popup rows for a `/` query (chat/slashAutocomplete.js `_scoreMatch`: exact, prefix, alias, substring, help). */
    fun search(all: List<SlashCommand>, query: String, max: Int = 40): List<SlashCommand> {
        val listed = all.filterNot { it.hidden }
        val q = query.lowercase().trim()
        if (q.isEmpty() || q == "/") return listed.take(max)
        fun score(c: SlashCommand): Int {
            val t = c.token.lowercase()
            if (t == q) return 1000
            if (t.startsWith(q)) return 500 + (50 - minOf(50, t.length - q.length))
            for (a in c.aliases) {
                val al = a.lowercase()
                if (al == q) return 900
                if (al.startsWith(q)) return 400
            }
            if (t.contains(q)) return 100
            if (c.help.lowercase().contains(q.drop(1))) return 25
            return 0
        }
        return listed.map { it to score(it) }.filter { it.second > 0 }.sortedByDescending { it.second }.take(max).map { it.first }
    }

    /** The command a whole message names, and its argument text; null = not a known command. */
    fun resolve(all: List<SlashCommand>, message: String): Pair<SlashCommand, String>? {
        val text = message.trim()
        if (!text.startsWith("/")) return null
        // Longest token first, so "/toggle web" wins over a bare "/toggle".
        val byLen = all.flatMap { c -> (listOf(c.token) + c.aliases).map { it to c } }.sortedByDescending { it.first.length }
        for ((tok, cmd) in byLen) {
            if (text.equals(tok, ignoreCase = true) || text.lowercase().startsWith(tok.lowercase() + " ")) {
                return cmd to text.substring(tok.length).trim()
            }
        }
        return null
    }

    /**
     * `--help` / `-h` after a command (chat/slashCommands.js:4905-4960): a group lists its subcommands' usage, a
     * command shows its usage and help. Null when [message] asks for no help.
     */
    fun helpFor(all: List<SlashCommand>, message: String): List<String>? {
        val words = message.trim().split(Regex("""\s+"""))
        if (words.none { it == "--help" || it == "-h" }) return null
        val bare = words.filterNot { it == "--help" || it == "-h" }.joinToString(" ")
        val (cmd, _) = resolve(all, bare) ?: return null
        val subs = all.filter { !it.hidden && it.token.startsWith(cmd.token + " ") }
        if (subs.isNotEmpty() && bare.trim().equals(cmd.token, ignoreCase = true) || subs.isNotEmpty() && cmd.aliases.any { bare.trim().equals(it, true) }) {
            val head = cmd.help + if (cmd.aliases.isNotEmpty()) " (aliases: ${cmd.aliases.filterNot { it.contains(' ') }.joinToString(", ")})" else ""
            return listOf(head, "") + subs.map { "  " + it.usage.ifBlank { it.token }.padEnd(25) + it.help }
        }
        return listOf(cmd.usage.ifBlank { cmd.token }, cmd.help.ifBlank { "No help available." })
    }

    /** "Did you mean" (chat/slashCommands.js:4815-4824 `_fuzzyMatch`): command words 1 or 2 edits away from [token]. */
    fun suggestions(all: List<SlashCommand>, token: String, maxDist: Int = 2): List<String> {
        val typed = token.trim().removePrefix("/").lowercase()
        if (typed.isEmpty()) return emptyList()
        val words = all.flatMap { listOf(it.token) + it.aliases }.filterNot { it.contains(' ') }.map { it.removePrefix("/").lowercase() }.distinct()
        return words.filter { val d = levenshtein(typed, it); d in 1..maxDist }.map { "/$it" }
    }

    internal fun levenshtein(a: String, b: String): Int {
        val dp = Array(a.length + 1) { IntArray(b.length + 1) }
        for (i in 0..a.length) dp[i][0] = i
        for (j in 0..b.length) dp[0][j] = j
        for (i in 1..a.length) for (j in 1..b.length) {
            dp[i][j] = if (a[i - 1] == b[j - 1]) dp[i - 1][j - 1] else 1 + minOf(dp[i - 1][j], dp[i][j - 1], dp[i - 1][j - 1])
        }
        return dp[a.length][b.length]
    }

    /**
     * A message that looks like a command (`/word`, `/word args`) that [resolve] did not know. Paths such as
     * `/usr/bin` and plain text with a slash are not commands.
     */
    fun looksLikeCommand(message: String): Boolean = Regex("""^/[A-Za-z0-9?][\w-]*(\s|$)""").containsMatchIn(message.trim())

    /** `/workspace` argument (chat/slashCommands.js:547-580 `_cmdWorkspace`). */
    sealed interface WorkspaceArg {
        data object Show : WorkspaceArg
        data object Clear : WorkspaceArg
        data object Pick : WorkspaceArg
        data class Set(val path: String) : WorkspaceArg
        /** `set` with no path. */
        data object Usage : WorkspaceArg
    }

    fun workspaceArg(arg: String): WorkspaceArg {
        val words = arg.trim().split(Regex("""\s+""")).filter { it.isNotEmpty() }
        val sub = words.firstOrNull()?.lowercase() ?: return WorkspaceArg.Show
        val rest = words.drop(1).joinToString(" ").trim()
        return when (sub) {
            "show", "status", "info" -> WorkspaceArg.Show
            "set", "cd", "use" -> if (rest.isEmpty()) WorkspaceArg.Usage else WorkspaceArg.Set(rest)
            "clear", "off", "none", "unset" -> WorkspaceArg.Clear
            "pick", "browse", "open" -> WorkspaceArg.Pick
            else -> WorkspaceArg.Set(arg.trim())
        }
    }
}

/** The title / body of a quick-add text (static/js/chat/quickAdd.js `quickShape`). */
object QuickShape {
    const val TITLE_MAX = 80

    fun of(text: String): Pair<String, String> {
        val full = text.trim()
        val nl = full.indexOf('\n')
        val first = (if (nl < 0) full else full.substring(0, nl)).trim()
        if (first.length > TITLE_MAX) return (first.take(TITLE_MAX - 3).trimEnd() + "…") to full
        return first to (if (nl < 0) "" else full.substring(nl + 1).trim())
    }
}

/**
 * `/todo [when] task` (static/js/chat/slashCommands.js:995-1081 `_parseTimeSpec`, `_parseDaySpec`, `_todoBody`):
 * an explicit leading time makes a 1 h timed task, a leading day an all-day one; anything else is the
 * plain title. Only the command's argument is read, never free chat text.
 */
object TodoSpec {
    data class Body(val text: String, val fields: Map<String, String>, val whenLabel: String)

    private val ISO_MIN = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:00")

    fun parse(input: String, now: LocalDateTime = LocalDateTime.now()): Body {
        time(input, now)?.let { (at, rest) ->
            if (rest.isNotEmpty()) return Body(rest, mapOf("start" to at.format(ISO_MIN), "duration" to "1h"), dev.outis.app.core.ui.DateText.dateTime(at))
        }
        day(input, now.toLocalDate())?.let { (d, rest) -> return Body(rest, mapOf("start" to d, "due" to d), dev.outis.app.core.ui.DateText.isoDate(d)) }
        return Body(input.trim(), emptyMap(), "")
    }

    private fun time(input: String, now: LocalDateTime): Pair<LocalDateTime, String>? {
        val s = input.trim()
        Regex("""^in\s+(\d+)\s*(m|min|mins|minutes|h|hr|hrs|hours|d|day|days)\b\s*(?:to\s+)?(.*)$""", RegexOption.IGNORE_CASE).find(s)?.let { m ->
            val n = m.groupValues[1].toLong()
            val u = m.groupValues[2].lowercase()
            val d = when {
                u.startsWith("m") -> now.plusMinutes(n)
                u.startsWith("h") -> now.plusHours(n)
                else -> now.plusDays(n)
            }
            return d to m.groupValues[3].trim()
        }
        Regex("""^(\d{4})-(\d{2})-(\d{2})[T\s]+(\d{1,2}):(\d{2})\s*(?:to\s+)?(.*)$""", RegexOption.IGNORE_CASE).find(s)?.let { m ->
            val g = m.groupValues
            val d = attempt { LocalDateTime.of(g[1].toInt(), g[2].toInt(), g[3].toInt(), g[4].toInt(), g[5].toInt()) }.getOrNull() ?: return null
            return d to g[6].trim()
        }
        Regex("""^(today|tomorrow)\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*(?:to\s+)?(.*)$""", RegexOption.IGNORE_CASE).find(s)?.let { m ->
            val g = m.groupValues
            if (g[3].isEmpty() && g[4].isEmpty()) return null
            val hm = hourMinute(g[2], g[3], g[4]) ?: return null
            val base = if (g[1].equals("tomorrow", true)) now.plusDays(1) else now
            return base.withHour(hm.first).withMinute(hm.second).withSecond(0).withNano(0) to g[5].trim()
        }
        Regex("""^(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b\s*(?:to\s+)?(.*)$""", RegexOption.IGNORE_CASE).find(s)?.let { m ->
            val g = m.groupValues
            if (g[2].isEmpty() && g[3].isEmpty()) return null
            val hm = hourMinute(g[1], g[2], g[3]) ?: return null
            var d = now.withHour(hm.first).withMinute(hm.second).withSecond(0).withNano(0)
            if (!d.isAfter(now)) d = d.plusDays(1)
            return d to g[4].trim()
        }
        return null
    }

    private fun hourMinute(h: String, m: String, mer: String): Pair<Int, Int>? {
        var hh = h.toInt()
        val mm = m.ifEmpty { "0" }.toInt()
        val me = mer.lowercase()
        if (me == "pm" && hh < 12) hh += 12
        if (me == "am" && hh == 12) hh = 0
        if (hh > 23 || mm > 59) return null
        return hh to mm
    }

    private fun day(input: String, today: LocalDate): Pair<String, String>? {
        val m = Regex("""^(today|tomorrow|tmrw|\d{4}-\d{2}-\d{2})\s+(.+)$""", RegexOption.IGNORE_CASE).find(input.trim()) ?: return null
        val w = m.groupValues[1].lowercase()
        val d = when {
            w.first().isDigit() -> w
            w == "tomorrow" || w == "tmrw" -> today.plusDays(1).toString()
            else -> today.toString()
        }
        return d to m.groupValues[2].trim()
    }
}
