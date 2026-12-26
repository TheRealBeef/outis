package dev.outis.app.feature.shell

import dev.outis.app.core.platform.DeepLink
import dev.outis.app.core.platform.DeepLinks
import dev.outis.app.feature.today.NeedsItem
import dev.outis.app.feature.today.NeedsOpen
import dev.outis.app.feature.today.NeedsSource
import dev.outis.app.feature.today.NeedsTarget
import dev.outis.app.feature.today.NeedsYou

/** The one inbox: Needs you on top (decisions and unread failures, `GET /api/needs-you`; its total is the only
 * badge number), read-only Notifications under it. What needs action is the server's call
 * (src/notify/attention.py: feed `attention` / `alert`); pure, unit-tested. */
object InboxLogic {
    /** Needs-you rows in source order (sources with a count). */
    fun needsRows(n: NeedsYou?): List<Pair<NeedsSource, NeedsItem>> =
        n?.sources.orEmpty().filter { it.count > 0 }.flatMap { s -> s.items.map { s to it } }

    /** Notifications section: the feed but unread alerts (Needs you lists those). */
    fun notes(rows: List<FeedRow>): List<FeedRow> = rows.filterNot { it.item.alert && !it.read }

    /** Unread notices the section counts: routine rows never count. */
    fun unread(rows: List<FeedRow>): Int = notes(rows).count { !it.read && !it.item.routine }

    /** The bell's spoken label: what waits (the number), then own toasts missed. */
    fun bellLabel(waiting: Int, missed: Int): String = buildList {
        if (waiting > 0) add("$waiting waiting on you")
        if (missed > 0) add("$missed new")
    }.let { if (it.isEmpty()) "Inbox" else "Inbox, " + it.joinToString(", ") }

    /** A Needs-you tap as a shell link (Today is the fallback: its cards answer in place). */
    fun link(open: NeedsOpen, known: Set<String>): DeepLink = when (val t = open.target) {
        is NeedsTarget.Chat -> DeepLink.Chat(t.sessionId)
        is NeedsTarget.Feature -> DeepLink.Feature(t.key, t.arg)
        NeedsTarget.Lookout -> DeepLink.Feature("lookout", "review")
        NeedsTarget.Web -> DeepLink.Feature("today")
        is NeedsTarget.Href -> DeepLinks.parse(t.href, known) ?: DeepLink.Feature("today")
    }
}
