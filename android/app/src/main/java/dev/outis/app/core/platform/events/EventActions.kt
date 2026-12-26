package dev.outis.app.core.platform.events

import dev.outis.app.core.ui.attempt
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import androidx.core.app.RemoteInput
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.Data
import androidx.work.ExistingWorkPolicy
import androidx.work.ForegroundInfo
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.OutOfQuotaPolicy
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import dev.outis.app.AppContainer
import dev.outis.app.OutisApp
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.SignedOutException
import dev.outis.app.core.platform.DeepLink
import dev.outis.app.core.platform.NotifyChannel
import dev.outis.app.core.platform.Notifier
import kotlinx.coroutines.withTimeoutOrNull

/**
 * Notification actions: inline reply, an ask_user option, an approval decision. The receiver updates the
 * notification at once (no endless spinner) and hands the request to [EventActionWorker] (expedited, network).
 */
class EventActionReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val op = intent.getStringExtra(X_OP) ?: return
        val nid = intent.getIntExtra(X_NID, 0)
        val typed = RemoteInput.getResultsFromIntent(intent)?.getCharSequence(EventNotifier.KEY_TEXT)?.toString()?.trim()
        val text = when (op) {
            OP_REPLY -> typed?.takeIf { it.isNotEmpty() } ?: return
            OP_OPTION -> intent.getStringExtra(X_TEXT) ?: return
            else -> typed
        }
        when (op) {
            OP_REPLY, OP_OPTION -> EventNotifier.appendReply(context, nid, text.orEmpty())
            OP_DECIDE -> EventNotifier.showResolved(context, nid, intent.getStringExtra(X_TITLE).orEmpty(), "Sending your answer", intent.getStringExtra(X_CHAT))
        }
        val data = Data.Builder()
            .putString(X_OP, op)
            .putInt(X_NID, nid)
            .putString(X_TEXT, text)
            .apply { listOf(X_CHAT, X_FEED, X_APPROVAL, X_DECISION, X_ROUTE, X_TITLE, X_QUESTION).forEach { k -> putString(k, intent.getStringExtra(k)) } }
            .build()
        val req = OneTimeWorkRequestBuilder<EventActionWorker>()
            .setInputData(data)
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .setExpedited(OutOfQuotaPolicy.RUN_AS_NON_EXPEDITED_WORK_REQUEST)
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork("event-action-$nid-$op", ExistingWorkPolicy.REPLACE, req)
    }

    companion object {
        const val X_OP = "x_op"
        const val X_NID = "x_nid"
        const val X_CHAT = "x_chat"
        const val X_TEXT = "x_text"
        const val X_FEED = "x_feed"
        const val X_APPROVAL = "x_approval"
        const val X_DECISION = "x_decision"
        const val X_ROUTE = "x_route"
        const val X_TITLE = "x_title"
        const val X_QUESTION = "x_question"
        const val OP_REPLY = "reply"
        const val OP_OPTION = "option"
        const val OP_DECIDE = "decide"

        private fun pi(context: Context, code: Int, i: Intent, mutable: Boolean): PendingIntent =
            PendingIntent.getBroadcast(context, code, i, PendingIntent.FLAG_UPDATE_CURRENT or
                if (mutable) PendingIntent.FLAG_MUTABLE else PendingIntent.FLAG_IMMUTABLE)

        private fun base(context: Context, op: String, nid: Int, chatId: String?, feedId: String?) =
            Intent(context, EventActionReceiver::class.java).setPackage(context.packageName)
                .putExtra(X_OP, op).putExtra(X_NID, nid).putExtra(X_CHAT, chatId).putExtra(X_FEED, feedId)

        fun reply(context: Context, nid: Int, chatId: String, feedId: String?, questionId: String? = null): PendingIntent =
            pi(context, nid * 31 + 1, base(context, OP_REPLY, nid, chatId, feedId).putExtra(X_QUESTION, questionId), mutable = true)

        fun option(context: Context, nid: Int, index: Int, chatId: String, text: String, feedId: String?,
                   questionId: String? = null): PendingIntent =
            pi(context, nid * 31 + 10 + index,
                base(context, OP_OPTION, nid, chatId, feedId).putExtra(X_TEXT, text).putExtra(X_QUESTION, questionId),
                mutable = false)

        fun decide(context: Context, nid: Int, a: AppEvent.Approval, d: Decision, route: ApprovalRoute): PendingIntent =
            pi(context, nid * 31 + 20 + d.ordinal,
                base(context, OP_DECIDE, nid, a.chatId, a.feedId)
                    .putExtra(X_APPROVAL, a.approvalId).putExtra(X_DECISION, d.wire).putExtra(X_ROUTE, route.name).putExtra(X_TITLE, a.title),
                mutable = d == Decision.DENY)
    }
}

class EventActionWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun getForegroundInfo(): ForegroundInfo {
        val n = androidx.core.app.NotificationCompat.Builder(applicationContext, NotifyChannel.OTHER.id)
            .setSmallIcon(dev.outis.app.R.drawable.ic_stat_outis)
            .setContentTitle("Sending your answer")
            .setSilent(true)
            .build()
        return ForegroundInfo(0x0A0B, n)
    }

    override suspend fun doWork(): Result {
        val c = (applicationContext as? OutisApp)?.container ?: return Result.failure()
        val i = inputData
        val op = i.getString(EventActionReceiver.X_OP) ?: return Result.failure()
        val nid = i.getInt(EventActionReceiver.X_NID, 0)
        val chat = i.getString(EventActionReceiver.X_CHAT)
        val feed = i.getString(EventActionReceiver.X_FEED)
        val text = i.getString(EventActionReceiver.X_TEXT)
        return try {
            when (op) {
                EventActionReceiver.OP_REPLY, EventActionReceiver.OP_OPTION -> {
                    chat ?: return Result.failure()
                    val r = EventRequests.answer(chat, text.orEmpty(), i.getString(EventActionReceiver.X_QUESTION))
                    c.api.postJson(r.path, r.json)
                }
                EventActionReceiver.OP_DECIDE -> decide(c, nid, chat, i)
            }
            if (feed != null) markRead(c, listOf(feed))
            Result.success()
        } catch (e: SignedOutException) {
            Result.failure()
        } catch (e: ApiException) {
            failed(op, nid, chat, i, e.message ?: "The server refused it (${e.status})")
            Result.failure()
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: Exception) {
            if (runAttemptCount < 3) Result.retry() else {
                failed(op, nid, chat, i, "Can't reach the server. Open the chat to answer.")
                Result.failure()
            }
        }
    }

    private suspend fun decide(c: AppContainer, nid: Int, chat: String?, i: Data) {
        val approval = i.getString(EventActionReceiver.X_APPROVAL) ?: return
        val d = Decision.from(i.getString(EventActionReceiver.X_DECISION)) ?: return
        val reason = i.getString(EventActionReceiver.X_TEXT)
        val title = i.getString(EventActionReceiver.X_TITLE).orEmpty()
        when (attempt { ApprovalRoute.valueOf(i.getString(EventActionReceiver.X_ROUTE).orEmpty()) }.getOrDefault(ApprovalRoute.DECIDE)) {
            ApprovalRoute.DECIDE -> {
                val r = EventRequests.decide(approval, d, reason)
                c.api.postJson(r.path, r.json)
            }
            ApprovalRoute.CHAT_STREAM -> {
                chat ?: return
                val toggles = attempt { dev.outis.app.core.network.ServerPrefs(c.api).get(dev.outis.app.core.network.ServerPrefs.TOOL_TOGGLES) }.getOrNull()
                    .let { dev.outis.app.core.network.SyncPrefShapes.toggles(it, dev.outis.app.core.network.SyncPrefShapes.Toggles(false, false, false, false)) }
                withTimeoutOrNull(STREAM_WAIT_MS) {
                    c.api.postMultipart("/api/chat_stream", EventRequests.chatStreamApproval(chat, approval, d, reason, web = toggles.webAgent, shell = toggles.shell))
                }
            }
            ApprovalRoute.OPEN_APP -> return
        }
        EventNotifier.showResolved(applicationContext, nid, title, d.done, chat)
    }

    private fun failed(op: String, nid: Int, chat: String?, i: Data, why: String) {
        if (op == EventActionReceiver.OP_DECIDE) {
            EventNotifier.showResolved(applicationContext, nid, why, "${i.getString(EventActionReceiver.X_TITLE) ?: "Approval"}: not answered", chat)
        } else {
            EventNotifier.appendReply(applicationContext, nid, i.getString(EventActionReceiver.X_TEXT).orEmpty(), "Not sent: $why")
            if (chat != null) Notifier.showText(applicationContext, nid + 7, NotifyChannel.OTHER, "Reply not sent", why, DeepLink.Chat(chat))
        }
    }

    private companion object {
        const val STREAM_WAIT_MS = 20_000L
    }
}

/** `POST /api/notifications/feed/read {ids}`, best effort, only when the server has it. */
suspend fun markRead(c: AppContainer, ids: List<String>) {
    if (ids.isEmpty()) return
    val f = c.api.serverFeatures()
    if (!EventCapabilities(f).markRead) return
    val r = EventRequests.markRead(ids)
    attempt { c.api.postJson(r.path, r.json) }
}

/** Marks [feedId] read off the main thread (a notification tap through MainActivity). */
class MarkReadWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val c = (applicationContext as? OutisApp)?.container ?: return Result.failure()
        val id = inputData.getString("id") ?: return Result.success()
        markRead(c, listOf(id))
        return Result.success()
    }

    companion object {
        fun enqueue(context: Context, feedId: String) {
            val req = OneTimeWorkRequestBuilder<MarkReadWorker>()
                .setInputData(workDataOf("id" to feedId))
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork("mark-read-$feedId", ExistingWorkPolicy.KEEP, req)
        }
    }
}
