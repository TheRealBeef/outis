package dev.outis.app.feature.chat.render

/** rendered-text segments per message, so a row scrolled back into the chat list does not rerun the mention /
 * more-list / emoji / censor rewrites and the segment split (pure; streamed text is not cached). */
object RichTextCache {
    const val MAX = 200

    data class Key(val markdown: String, val openMore: Set<String>, val revealed: Set<Int>, val blur: Boolean, val textEmojis: Boolean)

    private val map = object : LinkedHashMap<Key, List<Segment>>(64, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<Key, List<Segment>>?) = size > MAX
    }

    @Synchronized
    fun segments(key: Key, compute: (Key) -> List<Segment>): List<Segment> = map.getOrPut(key) { compute(key) }

    @Synchronized
    fun size(): Int = map.size

    @Synchronized
    fun clear() = map.clear()
}
