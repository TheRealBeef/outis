package dev.outis.app.feature.library

/** Reference shelf links `[label](doc:<id>)` / `[label](doc:<id>#page=N)` (src/vault/doc_links.py). The Library
 * feature arg carries the page as `<id>#page=N`. */
object DocLinks {
    data class Target(val id: String, val page: Int?)

    private val uri = Regex("""^doc:([A-Za-z0-9][A-Za-z0-9-]{3,63})(?:#page=(\d{1,5}))?$""")
    private val arg = Regex("""^([A-Za-z0-9][A-Za-z0-9-]{3,63})(?:#page=(\d{1,5}))?$""")

    /** A tapped link's uri, or null when not a doc: link. */
    fun parse(link: String): Target? = uri.matchEntire(link.trim())?.let { Target(it.groupValues[1], it.groupValues[2].toIntOrNull()?.takeIf { p -> p > 0 }) }

    /** Library feature arg for [t]. */
    fun arg(t: Target): String = t.id + (t.page?.let { "#page=$it" } ?: "")

    /** Document id + page from a Library feature arg (plain id: no page). */
    fun fromArg(value: String): Target = arg.matchEntire(value.trim())
        ?.let { Target(it.groupValues[1], it.groupValues[2].toIntOrNull()?.takeIf { p -> p > 0 }) }
        ?: Target(value.trim(), null)
}
