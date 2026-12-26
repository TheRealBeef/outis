package dev.outis.app.core.network

/** One server-sent event: `event:` name (default "message"), joined `data:` lines, last `id:`. */
data class SseMessage(val event: String, val data: String, val id: String? = null)

/**
 * Incremental text/event-stream parser (WHATWG rules): `data:` lines accumulate and join with `\n`,
 * a blank line dispatches, `:` lines are comments, one optional space after the colon is stripped,
 * and `\r\n` / `\r` line ends are accepted. Feed it lines as they arrive.
 */
class SseParser {
    private var event: String? = null
    private val data = StringBuilder()
    private var hasData = false
    private var lastId: String? = null

    /** Feed one line (without its terminator). Returns a message when the line completes one. */
    fun feedLine(rawLine: String): SseMessage? {
        val line = rawLine.removeSuffix("\r")
        if (line.isEmpty()) return dispatch()
        if (line.startsWith(":")) return null
        val colon = line.indexOf(':')
        val field: String
        var value: String
        if (colon < 0) {
            field = line
            value = ""
        } else {
            field = line.substring(0, colon)
            value = line.substring(colon + 1)
            if (value.startsWith(" ")) value = value.substring(1)
        }
        when (field) {
            "event" -> event = value
            "data" -> {
                if (hasData) data.append('\n')
                data.append(value)
                hasData = true
            }
            "id" -> if (!value.contains('\u0000')) lastId = value
            else -> Unit
        }
        return null
    }

    /** Call at end of stream: dispatches a final event the server did not terminate with a blank line. */
    fun finish(): SseMessage? = dispatch()

    private fun dispatch(): SseMessage? {
        if (!hasData) {
            event = null
            return null
        }
        val msg = SseMessage(event ?: "message", data.toString(), lastId)
        event = null
        data.setLength(0)
        hasData = false
        return msg
    }

    companion object {
        /** Parse a whole buffered body (tests, replay). */
        fun parseAll(body: String): List<SseMessage> {
            val p = SseParser()
            val out = mutableListOf<SseMessage>()
            body.split("\r\n", "\n", "\r").forEach { line -> p.feedLine(line)?.let(out::add) }
            p.finish()?.let(out::add)
            return out
        }
    }
}
