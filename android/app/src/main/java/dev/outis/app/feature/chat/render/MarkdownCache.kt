package dev.outis.app.feature.chat.render

import com.mikepenz.markdown.model.State

/** Parsed markdown (the library's `State.Success`: AST + reference links) per text, so a chat row scrolled back
 * into view renders it without re-parsing. LRU; streamed text is never put here. */
object MarkdownCache {
    const val MAX = 200

    private val map = object : LinkedHashMap<String, State.Success>(64, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, State.Success>?) = size > MAX
    }

    @Synchronized fun get(markdown: String): State.Success? = map[markdown]

    /** Kept only when [s] is the parse of [markdown] (a retained state may still show an older text). */
    @Synchronized fun put(markdown: String, s: State.Success) {
        if (s.content == markdown) map[markdown] = s
    }

    @Synchronized fun size(): Int = map.size

    @Synchronized fun clear() = map.clear()
}
