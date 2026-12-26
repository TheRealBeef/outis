package dev.outis.app.core.platform.events

import dev.outis.app.core.ui.attempt
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.app.Person
import androidx.core.app.RemoteInput
import androidx.core.content.LocusIdCompat
import androidx.core.content.pm.ShortcutInfoCompat
import androidx.core.content.pm.ShortcutManagerCompat
import androidx.core.graphics.drawable.IconCompat
import dev.outis.app.AppContainer
import dev.outis.app.MainActivity
import dev.outis.app.R
import dev.outis.app.core.platform.AppShortcuts
import dev.outis.app.core.platform.DeepLink
import dev.outis.app.core.platform.DeepLinks
import dev.outis.app.core.platform.NotifyChannel
import dev.outis.app.core.platform.Notifier

/**
 * Notifications from [AppEvent]s. Reuses the per-source channels ([NotifyChannel]) and the per-chat groups.
 * - `notification`: [Notifier.show] (tap opens its deep link).
 * - `message` / `ask_user`: one MessagingStyle conversation per chat, with a long-lived conversation shortcut
 *   (people / conversation section on Android 11+), inline Reply ([EventCapabilities.reply]) and up to 3 option
 *   buttons for `ask_user`.
 * - `approval`: summary + effects, Allow this time / Allow for this chat / Deny (+ optional reason). The buttons need
 *   the device unlocked (API 31+); on older versions they open the chat instead.
 * Every tap carries [MainActivity] extra [EXTRA_FEED_ID] so the feed item is marked read.
 */
object EventNotifier {
    const val EXTRA_FEED_ID = "outis_feed_id"
    const val KEY_TEXT = "outis_reply_text"
    private const val ME_KEY = "me"

    fun chatNotificationId(chatId: String): Int = ("chat-conv|$chatId").hashCode()
    fun approvalNotificationId(approvalId: String): Int = ("approval|$approvalId").hashCode()

    fun show(context: Context, c: AppContainer, e: AppEvent, caps: EventCapabilities, picture: android.graphics.Bitmap? = null) {
        if (!Notifier.canPost(context)) return
        Notifier.ensureChannels(context)
        when (e) {
            is AppEvent.Notification -> Notifier.show(context, e.item, c.featureKeys(), picture)
            is AppEvent.Message -> conversation(context, e.chatId, e.title, e.preview, NotifyChannel.forSource(e.source), e.feedId, caps, emptyList())
            is AppEvent.AskUser -> conversation(context, e.chatId, e.title ?: "Question", e.question, NotifyChannel.QUESTIONS, e.feedId, caps, e.options,
                e.questionId)
            is AppEvent.Approval -> approval(context, e, caps)
            else -> Unit
        }
    }

    /** Tap: open [link] in MainActivity, marking [feedId] read. */
    fun openIntent(context: Context, link: DeepLink, requestCode: Int, feedId: String?): PendingIntent {
        val intent = Intent(Intent.ACTION_VIEW, Uri.parse(DeepLinks.build(link)), context, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
        if (feedId != null) intent.putExtra(EXTRA_FEED_ID, feedId)
        return PendingIntent.getActivity(context, requestCode, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    }

    private fun outis(name: String) = Person.Builder().setName(name.take(60).ifBlank { "Outis" }).setKey("outis").setBot(true).build()
    private fun me() = Person.Builder().setName("You").setKey(ME_KEY).build()

    /** A long-lived shortcut per chat, so the notification is a conversation (Android 11+). Same id as AppShortcuts. */
    private fun conversationShortcut(context: Context, chatId: String, title: String): String {
        val id = AppShortcuts.CHAT_PREFIX + chatId
        attempt {
            val intent = Intent(Intent.ACTION_VIEW, Uri.parse(DeepLinks.build(DeepLink.Chat(chatId))), context, MainActivity::class.java)
            val label = title.take(40).ifBlank { "Chat" }
            ShortcutManagerCompat.pushDynamicShortcut(context, ShortcutInfoCompat.Builder(context, id)
                .setShortLabel(label.take(24))
                .setLongLabel(label)
                .setIcon(IconCompat.createWithResource(context, R.drawable.ic_sc_chat))
                .setIntent(intent)
                .setLongLived(true)
                .setLocusId(LocusIdCompat(id))
                .setCategories(setOf(AppShortcuts.SHARE_CATEGORY))
                .setPerson(Person.Builder().setName(label).setKey(chatId).build())
                .build())
        }
        return id
    }

    private fun activeNotification(context: Context, id: Int): android.app.Notification? =
        attempt { context.getSystemService(NotificationManager::class.java)?.activeNotifications?.firstOrNull { it.id == id }?.notification }.getOrNull()

    @android.annotation.SuppressLint("MissingPermission")
    private fun conversation(
        context: Context,
        chatId: String,
        title: String,
        text: String,
        channel: NotifyChannel,
        feedId: String?,
        caps: EventCapabilities,
        options: List<String>,
        questionId: String? = null,
    ) {
        val nid = chatNotificationId(chatId)
        val shortcut = conversationShortcut(context, chatId, title)
        val style = activeNotification(context, nid)?.let { NotificationCompat.MessagingStyle.extractMessagingStyleFromNotification(it) }
            ?: NotificationCompat.MessagingStyle(me())
        style.setConversationTitle(title).setGroupConversation(false)
        style.addMessage(text.ifBlank { title }, System.currentTimeMillis(), outis(title))
        while (style.messages.size > 8) style.messages.removeAt(0)
        val open = openIntent(context, DeepLink.Chat(chatId), nid, feedId)
        val b = NotificationCompat.Builder(context, channel.id)
            .setSmallIcon(R.drawable.ic_stat_outis)
            .setStyle(style)
            .setContentTitle(title)
            .setContentText(text)
            .setContentIntent(open)
            .setAutoCancel(true)
            .setShortcutId(shortcut)
            .setLocusId(LocusIdCompat(shortcut))
            .setGroup("chat:$chatId")
            .setCategory(NotificationCompat.CATEGORY_MESSAGE)
        val opts = if (caps.reply) options.take(3) else emptyList()
        opts.forEachIndexed { i, label ->
            b.addAction(NotificationCompat.Action.Builder(0, label.take(40),
                EventActionReceiver.option(context, nid, i, chatId, label, feedId, questionId)).build())
        }
        if (caps.reply && opts.size < 3) {
            val input = RemoteInput.Builder(KEY_TEXT).setLabel("Reply").build()
            b.addAction(NotificationCompat.Action.Builder(0, "Reply", EventActionReceiver.reply(context, nid, chatId, feedId, questionId))
                .addRemoteInput(input)
                .setAllowGeneratedReplies(false)
                .setSemanticAction(NotificationCompat.Action.SEMANTIC_ACTION_REPLY)
                .setShowsUserInterface(false)
                .build())
        } else if (!caps.reply) {
            b.addAction(0, "Open chat", open)
        }
        NotificationManagerCompat.from(context).notify(nid, b.build())
    }

    /** After an inline reply: add it to the conversation and quiet the spinner. */
    @android.annotation.SuppressLint("MissingPermission")
    fun appendReply(context: Context, nid: Int, text: String, note: String? = null) {
        if (!Notifier.canPost(context)) return
        val active = activeNotification(context, nid) ?: return
        val style = NotificationCompat.MessagingStyle.extractMessagingStyleFromNotification(active) ?: NotificationCompat.MessagingStyle(me())
        style.addMessage(text, System.currentTimeMillis(), null as Person?)
        if (note != null) style.addMessage(note, System.currentTimeMillis(), outis("Outis"))
        val b = NotificationCompat.Builder(context, active).setStyle(style).setOnlyAlertOnce(true).setSilent(true)
        NotificationManagerCompat.from(context).notify(nid, b.build())
    }

    @android.annotation.SuppressLint("MissingPermission")
    private fun approval(context: Context, a: AppEvent.Approval, caps: EventCapabilities) {
        val nid = approvalNotificationId(a.approvalId)
        val link = a.chatId?.let { DeepLink.Chat(it) } ?: DeepLink.Feature("today")
        val open = openIntent(context, link, nid, a.feedId)
        val body = buildString {
            append(a.summary.ifBlank { a.title })
            if (a.effects.isNotEmpty()) {
                append("\n")
                a.effects.take(6).forEach { append("\n- ").append(it) }
            }
        }
        val b = NotificationCompat.Builder(context, NotifyChannel.APPROVALS.id)
            .setSmallIcon(R.drawable.ic_stat_outis)
            .setContentTitle(a.title)
            .setContentText(a.summary.ifBlank { a.effects.firstOrNull().orEmpty() })
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setContentIntent(open)
            .setAutoCancel(true)
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setCategory(NotificationCompat.CATEGORY_MESSAGE)
        a.chatId?.let { b.setGroup("chat:$it") }
        val route = caps.approvalRoute(a)
        if (route == ApprovalRoute.OPEN_APP || Build.VERSION.SDK_INT < 31) {
            // Without setAuthenticationRequired an Allow from the lock screen would skip the unlock: open the chat
            // instead.
            b.addAction(0, "Open to answer", open)
        } else {
            for (d in listOf(Decision.ALLOW_ONCE, Decision.ALLOW_CHAT)) {
                if (d == Decision.ALLOW_CHAT && a.chatId.isNullOrBlank()) continue
                b.addAction(NotificationCompat.Action.Builder(0, d.label, EventActionReceiver.decide(context, nid, a, d, route))
                    .setAuthenticationRequired(true).build())
            }
            val reason = RemoteInput.Builder(KEY_TEXT).setLabel("Reason (optional)").build()
            b.addAction(NotificationCompat.Action.Builder(0, Decision.DENY.label, EventActionReceiver.decide(context, nid, a, Decision.DENY, route))
                .addRemoteInput(reason)
                .setAuthenticationRequired(true)
                .setShowsUserInterface(false)
                .build())
        }
        NotificationManagerCompat.from(context).notify(nid, b.build())
    }

    /** Replaces an answered approval with "Allowed" / "Denied" (or the error line). */
    @android.annotation.SuppressLint("MissingPermission")
    fun showResolved(context: Context, nid: Int, title: String, text: String, chatId: String?) {
        if (!Notifier.canPost(context)) return
        val link = chatId?.let { DeepLink.Chat(it) } ?: DeepLink.Feature("today")
        val n = NotificationCompat.Builder(context, NotifyChannel.APPROVALS.id)
            .setSmallIcon(R.drawable.ic_stat_outis)
            .setContentTitle(text)
            .setContentText(title)
            .setContentIntent(openIntent(context, link, nid, null))
            .setAutoCancel(true)
            .setOnlyAlertOnce(true)
            .setSilent(true)
            .setTimeoutAfter(RESOLVED_TIMEOUT_MS)
            .build()
        NotificationManagerCompat.from(context).notify(nid, n)
    }

    private const val RESOLVED_TIMEOUT_MS = 15_000L
}
