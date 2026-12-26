package dev.outis.app.feature.share

/**
 * What another app shared, read from an `ACTION_SEND` / `ACTION_SEND_MULTIPLE` intent.
 * Pure data + rules so they are unit-tested on the JVM.
 */
data class SharedContent(
    val subject: String?,
    val text: String?,
    /** Set when the shared text is just a link (browsers share "Title\nhttps://..."). */
    val url: String?,
    val files: List<SharedFile>,
) {
    data class SharedFile(val uri: String, val name: String, val mime: String, val size: Long?)

    val isEmpty: Boolean get() = text.isNullOrBlank() && url.isNullOrBlank() && files.isEmpty()

    /** What goes in the composer / note body. */
    fun bodyText(): String = listOfNotNull(
        subject?.takeIf { it.isNotBlank() && text?.contains(it) != true },
        text?.takeIf { it.isNotBlank() },
        url?.takeIf { text?.contains(it) != true },
    ).joinToString("\n\n")

    /** A short title for a task / note: the subject, else the first line of the text, else the link, else a file name. */
    fun title(max: Int = 120): String {
        val t = subject?.takeIf { it.isNotBlank() }
            ?: text?.lineSequence()?.map { it.trim() }?.firstOrNull { it.isNotBlank() && !isJustTheLink(it) }
            ?: url
            ?: files.firstOrNull()?.name
            ?: "Shared"
        return if (t.length > max) t.take(max - 1).trimEnd() + "…" else t
    }

    private fun isJustTheLink(line: String): Boolean = url != null && line.contains(url) && line.length <= url.length + 2

    companion object {
        private val URL_RE = Regex("""https?://\S+""")

        /** Builds the content; finds a link inside [text] when the text is short and mostly that link. */
        fun of(subject: String?, text: String?, files: List<SharedFile>): SharedContent {
            val trimmed = text?.trim()
            val links = trimmed?.let { URL_RE.findAll(it).map { m -> m.value.trimEnd('.', ',', ')', ']') }.toList() }.orEmpty()
            val url = links.singleOrNull()?.takeIf { trimmed != null && trimmed.length <= it.length + 200 }
            return SharedContent(subject?.trim()?.takeIf { it.isNotEmpty() }, trimmed?.takeIf { it.isNotEmpty() }, url, files)
        }

        const val MAX_FILES = 10

        /**
         * null when the files fit the server's share limits (app spec `uploads`), else the reason.
         * [anyType]: the workspace takes every file type (sizes still count).
         */
        fun limitError(
            files: List<SharedFile>,
            spec: dev.outis.app.core.network.AppSpec = dev.outis.app.core.network.AppSpecs.current,
            anyType: Boolean = false,
        ): String? {
            val big = files.firstOrNull { (it.size ?: 0L) > spec.shareMaxFileBytes }
            val odd = if (anyType) null else files.firstOrNull { !spec.shareAccepts(it.mime) }
            return when {
                files.size > MAX_FILES -> "At most $MAX_FILES files at once"
                odd != null -> "${odd.name}: this file type can't be shared to Outis"
                big != null -> "${big.name} is too large (${mb(spec.shareMaxFileBytes)} at most per file)"
                files.sumOf { it.size ?: 0L } > spec.shareMaxTotalBytes -> "The files are too large (${mb(spec.shareMaxTotalBytes)} at most)"
                else -> null
            }
        }

        private fun mb(bytes: Long): String = "${bytes / 1_000_000} MB"
    }
}

/** Where a share goes. */
sealed interface ShareDestination {
    data object NewChat : ShareDestination
    data class ExistingChat(val sessionId: String, val name: String) : ShareDestination
    data object Wiki : ShareDestination
    data object Task : ShareDestination
    /** A workspace folder ("" = root), picked in the sheet. */
    data class Workspace(val folder: String) : ShareDestination
    /** A Library document per file (the import routes), or one Markdown document of the text. */
    data object Library : ShareDestination
}
