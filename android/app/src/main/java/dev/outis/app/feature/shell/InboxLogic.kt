package dev.outis.app.feature.shell

import dev.outis.app.core.platform.DeepLink
import dev.outis.app.core.platform.DeepLinks
import dev.outis.app.feature.today.NeedsItem
import dev.outis.app.feature.today.NeedsOpen
import dev.outis.app.feature.today.NeedsSource
import dev.outis.app.feature.today.NeedsTarget
import dev.outis.app.feature.today.NeedsYou

/** The one inbox, three tabs as on the web: Needs you (decisions and unread failures, `GET /api/needs-you`), Messages,
 * read-only Notifications. The bell's badge = what waits; unread messages are on the Messages button. What needs action is the server's call
 * (src/notify/attention.py: feed `attention` / `alert`); pure. */
object InboxLogic {
    /** Needs-you rows in source order (sources with a count). */
    fun needsRows(n: NeedsYou?): List<Pair<NeedsSource, NeedsItem>> =
        n?.sources.orEmpty().filter { it.count > 0 }.flatMap { s -> s.items.map { s to it } }

    /** Notifications section: the feed but unread alerts (Needs you lists those). */
    fun notes(rows: List<FeedRow>): List<FeedRow> = rows.filterNot { it.item.alert && !it.read }

    /** Unread notices the section counts: routine rows never count. */
    fun unread(rows: List<FeedRow>): Int = notes(rows).count { !it.read && !it.item.routine }

    /** Tab to open on: [ARG_MESSAGES] or a message id → Messages, else Needs you. */
    fun firstTab(arg: String?): Int = if (arg.isNullOrBlank()) TAB_NEEDS else TAB_MESSAGES

    /** The message [arg] names, if any. */
    fun messageId(arg: String?): String? = arg?.takeIf { it.isNotBlank() && it != ARG_MESSAGES }

    /** `ctx.arg` of the Messages button. */
    const val ARG_MESSAGES = "tab:messages"

    const val TAB_NEEDS = 0
    const val TAB_MESSAGES = 1
    const val TAB_NOTES = 2

    /** The bell's spoken label: what waits (the number), then own toasts missed. */
    fun bellLabel(waiting: Int, missed: Int): String = buildList {
        if (waiting > 0) add("$waiting waiting for you")
        if (missed > 0) add("$missed new")
    }.let { if (it.isEmpty()) "Inbox" else "Inbox, " + it.joinToString(", ") }

    fun messagesLabel(unread: Int): String = if (unread > 0) "Messages, $unread unread" else "Messages"

    /** A Needs-you tap as a shell link (Today is the fallback: its cards answer in place). */
    fun link(open: NeedsOpen, known: Set<String>): DeepLink = when (val t = open.target) {
        is NeedsTarget.Chat -> DeepLink.Chat(t.sessionId)
        is NeedsTarget.Feature -> DeepLink.Feature(t.key, t.arg)
        NeedsTarget.Lookout -> DeepLink.Feature("lookout", "review")
        NeedsTarget.Web -> DeepLink.Feature("today")
        is NeedsTarget.Href -> DeepLinks.parse(t.href, known) ?: DeepLink.Feature("today")
    }
}
