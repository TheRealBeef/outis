package dev.outis.app.feature.chat.composer

/**
 * The composer's trigger grammar, ported from the web providers of static/js/chat/triggerPopup.js:
 * - `/` (static/js/chat/slashAutocomplete.js:134-150): only a one-line message that starts with "/";
 * - `#` notes / to-dos / documents, `+` workspace files, `~` chats (static/js/chat/contextRefs.js:278-339):
 *   the symbol at the start or after whitespace, typed as a keystroke (paste never arms it), then 1-40
 *   characters up to the caret;
 * - `@` entities (static/js/entities/mention.js:14, 133-141): "@" at the start or after whitespace or an
 *   opening bracket, then up to three words.
 *
 * Nothing else in the text acts: words are never parsed for meaning (no text triggers).
 */
enum class TriggerKind(val symbol: Char, val label: String, val refKinds: List<String>) {
    SLASH('/', "Commands", emptyList()),
    HASH('#', "Wiki, tasks, documents", listOf("note", "todo", "doc")),
    PLUS('+', "Workspace files", listOf("file")),
    TILDE('~', "Chats", listOf("chat")),
    AT('@', "Entities", emptyList());

    companion object {
        val symbols: Set<Char> = setOf('#', '+', '~')
        fun ofSymbol(c: Char): TriggerKind? = entries.firstOrNull { it.symbol == c }
    }
}

/** A live trigger: replace text[start, end) on pick. [query] excludes the trigger char (except for `/`). */
data class TriggerMatch(val kind: TriggerKind, val start: Int, val end: Int, val query: String)

/** Where a `#` / `+` / `~` was typed as a single keystroke (chat/contextRefs.js `armed`). */
data class ArmedSymbol(val pos: Int, val symbol: Char)

object Triggers {
    private val SYMBOL_TRIGGER = Regex("""(^|\s)([#+~])([^\s#+~]{1,40})$""")
    private val AT_TRIGGER = Regex("""(^|[\s(\["'])@([^\s@\[\]()]{0,40}(?: [^\s@\[\]()]{1,40}){0,2})$""")

    /**
     * Updates the armed symbol for an edit from [old] to [new] (caret at [caret] after the edit).
     * Only a one-character insertion of a symbol arms. A plain insertion of other text keeps the arm
     * (web: any `insertText` keeps it, so a swiped or suggestion-committed word after a typed `#` still
     * queries); a replacement (autocorrect, select-and-type) disarms. A symbol inside a multi-character
     * insertion (paste) never arms.
     */
    fun arm(prev: ArmedSymbol?, old: String, new: String, caret: Int): ArmedSymbol? {
        if (new.isEmpty()) return null
        val inserted = new.length - old.length
        if (inserted >= 1 && caret in inserted..new.length) {
            val start = caret - inserted
            if (old == new.removeRange(start, caret)) {
                val c = new[start]
                if (inserted == 1 && c in TriggerKind.symbols) return ArmedSymbol(start, c)
                return prev?.let { if (start <= it.pos) it.copy(pos = it.pos + inserted) else it }
            }
        }
        if (inserted < 0) {
            return prev?.takeIf { it.pos < new.length && new[it.pos] == it.symbol }
        }
        return if (inserted == 0 && old == new) prev else null
    }

    /** The trigger at the caret, or null. [selStart] != [selEnd] (a selection) never triggers. */
    fun match(text: String, selStart: Int, selEnd: Int, armed: ArmedSymbol?): TriggerMatch? {
        if (selStart != selEnd || selStart < 0 || selStart > text.length) return null
        val before = text.substring(0, selStart)
        if (armed != null) {
            SYMBOL_TRIGGER.find(before)?.let { m ->
                val q = m.groupValues[3]
                val sym = m.groupValues[2][0]
                val start = selStart - q.length - 1
                if (start == armed.pos && sym == armed.symbol) {
                    return TriggerMatch(TriggerKind.ofSymbol(sym)!!, start, selStart, q)
                }
            }
        }
        AT_TRIGGER.find(before)?.let { m ->
            val q = m.groupValues[2]
            return TriggerMatch(TriggerKind.AT, selStart - q.length - 1, selStart, q)
        }
        if (text.startsWith("/") && '\n' !in text) {
            return TriggerMatch(TriggerKind.SLASH, 0, text.length, text.trim())
        }
        return null
    }

    /**
     * Removes a picked `#query` / `+query` / `~query` from the text and one doubled space
     * (chat/contextRefs.js:323-333). Returns the new text and caret.
     */
    fun removeTyped(text: String, m: TriggerMatch): Pair<String, Int> {
        var start = m.start
        var end = m.end
        if (end < text.length && text[end] == ' ' && (start == 0 || text[start - 1] == ' ')) end += 1
        else if (start > 0 && text[start - 1] == ' ' && end == text.length) start -= 1
        return (text.substring(0, start) + text.substring(end)) to start
    }

    /** Inserts a picked entity as `@Name ` (compact form, entities/mention.js:144-163). */
    fun insertMention(text: String, m: TriggerMatch, name: String): Triple<String, Int, PickedMention> {
        val clean = cleanName(name)
        val token = "@$clean "
        val next = text.substring(0, m.start) + token + text.substring(m.end)
        return Triple(next, m.start + token.length, PickedMention(clean, "", m.start, m.start + 1 + clean.length))
    }

    fun cleanName(name: String): String = name.replace(Regex("""[\[\]\n]"""), " ").replace(Regex("""\s+"""), " ").trim().take(200)

    /** `/attach [kind] [query]` → the picker's tab and query (slashCommands `attach`, chat/contextRefs.js `kindOf`). */
    fun parseAttach(command: String): Pair<String, String>? {
        val parts = command.trim().split(Regex("""\s+"""), limit = 3)
        if (parts.isEmpty() || parts[0].lowercase() != "/attach") return null
        val kind = parts.getOrNull(1)?.let(::kindOf)
        return if (kind != null && kind.isNotEmpty()) kind to parts.getOrElse(2) { "" }
        else "note" to parts.drop(1).joinToString(" ")
    }

    private val KINDS = listOf("note", "todo", "doc", "chat", "memory", "file", "url")
    private val KIND_ALIAS = mapOf(
        "notes" to "note", "todos" to "todo", "task" to "todo", "tasks" to "todo", "document" to "doc", "docs" to "doc",
        "documents" to "doc", "chats" to "chat", "session" to "chat", "files" to "file", "page" to "url", "web" to "url",
        "link" to "url", "memories" to "memory", "mem" to "memory",
    )

    /** chat/contextRefs.js:39-43. */
    fun kindOf(word: String): String {
        val w = word.lowercase()
        return if (w in KINDS) w else KIND_ALIAS[w].orEmpty()
    }
}

/** An entity picked with `@`: the span of `@Name` in the text (entities/mention.js compact mode). */
data class PickedMention(val name: String, val id: String, val start: Int, val end: Int)

object Mentions {
    /** Moves picked spans for an edit from [old] to [new]; drops spans the edit touched (entities/mention.js:59-75). */
    fun track(list: List<PickedMention>, old: String, new: String): List<PickedMention> {
        if (new.isEmpty()) return emptyList()
        if (list.isEmpty() || old == new) return list
        var pre = 0
        val max = minOf(old.length, new.length)
        while (pre < max && old[pre] == new[pre]) pre++
        var suf = 0
        while (suf < max - pre && old[old.length - 1 - suf] == new[new.length - 1 - suf]) suf++
        val oldEnd = old.length - suf
        val delta = new.length - old.length
        return list.mapNotNull { m ->
            when {
                m.end <= pre -> m
                m.start >= oldEnd -> m.copy(start = m.start + delta, end = m.end + delta)
                else -> null
            }
        }.filter { it.end <= new.length && new.substring(it.start, it.end) == "@${it.name}" }
    }

    /** `@[Name](entity:<id>)` with the id %-encoded except [A-Za-z0-9_-] (entities/mention.js:22-35). */
    fun token(name: String, id: String): String {
        val enc = id.toByteArray(Charsets.UTF_8).joinToString("") { b ->
            val c = (b.toInt() and 0xff)
            val ch = c.toChar()
            if (c < 128 && (ch.isLetterOrDigit() || ch == '_' || ch == '-')) ch.toString() else "%" + c.toString(16).uppercase().padStart(2, '0')
        }
        return "@[${Triggers.cleanName(name)}](entity:$enc)"
    }

    /** The text with each picked `@Name` span replaced by its exact token (entities/mention.js:80-90). */
    fun expand(text: String, list: List<PickedMention>): String {
        var out = text
        for (m in list.sortedByDescending { it.start }) {
            if (m.end > out.length || out.substring(m.start, m.end) != "@${m.name}") continue
            out = out.substring(0, m.start) + token(m.name, m.id) + out.substring(m.end)
        }
        return out
    }
}
