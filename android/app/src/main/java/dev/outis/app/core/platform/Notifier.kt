package dev.outis.app.core.platform

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import dev.outis.app.MainActivity
import dev.outis.app.R
import dev.outis.app.core.data.cache.OutboxEntry

/**
 * Posts Outis notifications: one channel per [NotifyChannel], grouped per chat, tap → deep link.
 * Approval notifications get "Allow this time" / "Deny" when [FeedItem.isChatApproval]; every one gets "Open".
 */
object Notifier {
    private const val SUMMARY_PREFIX = "summary|"
    private const val OUTBOX_ID = 0x0B0B
    private const val NEEDS_YOU_ID = 0x0E0E

    fun ensureChannels(context: Context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val nm = context.getSystemService(NotificationManager::class.java) ?: return
        NotifyChannel.entries.forEach { c ->
            val ch = NotificationChannel(
                c.id, c.label,
                if (c.important) NotificationManager.IMPORTANCE_HIGH else NotificationManager.IMPORTANCE_DEFAULT,
            )
            ch.description = c.description
            nm.createNotificationChannel(ch)
        }
    }

    fun canPost(context: Context): Boolean =
        (Build.VERSION.SDK_INT < 33 ||
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) &&
            NotificationManagerCompat.from(context).areNotificationsEnabled()

    /** PendingIntent that opens [link] in MainActivity. */
    fun openIntent(context: Context, link: DeepLink, requestCode: Int): PendingIntent {
        val intent = Intent(Intent.ACTION_VIEW, Uri.parse(DeepLinks.build(link)), context, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
        return PendingIntent.getActivity(context, requestCode, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    }

    @android.annotation.SuppressLint("MissingPermission")
    fun show(context: Context, p: FeedItem, knownFeatures: Set<String>, picture: android.graphics.Bitmap? = null) {
        if (!canPost(context)) return
        ensureChannels(context)
        val nm = NotificationManagerCompat.from(context)
        val id = p.notificationId
        val open = dev.outis.app.core.platform.events.EventNotifier.openIntent(context, p.link(knownFeatures), id, p.id)
        val b = NotificationCompat.Builder(context, p.channel.id)
            .setSmallIcon(R.drawable.ic_stat_outis)
            .setContentTitle(p.title)
            .setContentText(p.shortText)
            .setStyle(
                if (picture != null) NotificationCompat.BigPictureStyle().bigPicture(picture).setSummaryText(p.shortText)
                else NotificationCompat.BigTextStyle().bigText(p.shortText),
            )
            .also { if (picture != null) it.setLargeIcon(picture) }
            .setContentIntent(open)
            .setAutoCancel(true)
            .setGroup(p.group)
            .setCategory(
                when (p.channel) {
                    NotifyChannel.REMINDERS -> NotificationCompat.CATEGORY_REMINDER
                    NotifyChannel.EMAIL -> NotificationCompat.CATEGORY_EMAIL
                    NotifyChannel.APPROVALS, NotifyChannel.QUESTIONS, NotifyChannel.MESSAGES -> NotificationCompat.CATEGORY_MESSAGE
                    else -> NotificationCompat.CATEGORY_STATUS
                },
            )
            .addAction(0, "Open", open)
        nm.notify(id, b.build())
        val summary = NotificationCompat.Builder(context, p.channel.id)
            .setSmallIcon(R.drawable.ic_stat_outis)
            .setContentTitle(p.title)
            .setGroup(p.group)
            .setGroupSummary(true)
            .setAutoCancel(true)
            .setContentIntent(open)
            .build()
        nm.notify((SUMMARY_PREFIX + p.group).hashCode(), summary)
    }

    @android.annotation.SuppressLint("MissingPermission")
    fun showText(context: Context, id: Int, channel: NotifyChannel, title: String, body: String, link: DeepLink) {
        if (!canPost(context)) return
        ensureChannels(context)
        val n = NotificationCompat.Builder(context, channel.id)
            .setSmallIcon(R.drawable.ic_stat_outis)
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setContentIntent(openIntent(context, link, id))
            .setAutoCancel(true)
            .build()
        NotificationManagerCompat.from(context).notify(id, n)
    }

    fun cancel(context: Context, id: Int) = NotificationManagerCompat.from(context).cancel(id)

    /** Polling fallback: Needs-you went up. */
    fun showNeedsYou(context: Context, total: Int, lines: List<String>) =
        showText(context, NEEDS_YOU_ID, NotifyChannel.APPROVALS, "Needs you: $total",
            lines.joinToString("\n").ifBlank { "Something is waiting for you" }, DeepLink.Feature("today"))

    fun showOutboxProblems(context: Context, entries: List<OutboxEntry>) {
        val conflicts = entries.count { it.state == OutboxEntry.STATE_CONFLICT }
        val title = if (conflicts > 0) "Offline changes conflict" else "Offline changes not saved"
        val body = entries.joinToString("\n") { "${it.label}: ${it.lastError ?: it.state}" }
        showText(context, OUTBOX_ID, NotifyChannel.OTHER, title, body, DeepLink.Feature("settings"))
    }
}
