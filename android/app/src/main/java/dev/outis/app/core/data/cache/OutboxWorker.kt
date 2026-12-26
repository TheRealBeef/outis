package dev.outis.app.core.data.cache

import dev.outis.app.core.network.userText
import android.content.Context
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import dev.outis.app.OutisApp
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.network.SignedOutException
import dev.outis.app.core.platform.Notifier
import io.ktor.http.HttpMethod
import java.util.concurrent.TimeUnit

/** Replays the [Outbox] when the network is back; reports conflicts as a notification. */
class OutboxWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {

    override suspend fun doWork(): Result {
        val container = (applicationContext as? OutisApp)?.container ?: return Result.failure()
        if (!container.store.current().isSignedIn) return Result.success()
        val report = container.outbox.replay { entry -> send(container.api, entry) }
        val problems = report.conflicts + report.failed
        if (problems.isNotEmpty()) Notifier.showOutboxProblems(applicationContext, problems)
        return if (report.retryLater) Result.retry() else Result.success()
    }

    private suspend fun send(api: dev.outis.app.core.network.OutisApi, entry: OutboxEntry): SendOutcome = try {
        val body = entry.bodyJson?.let { OutisJson.parseToJsonElement(it) }
        api.send(HttpMethod.parse(entry.method), entry.path, body)
        SendOutcome.Sent
    } catch (e: ApiException) {
        Outbox.outcomeFor(e.status, e.message ?: "")
    } catch (e: SignedOutException) {
        SendOutcome.Retry("Signed out")
    } catch (e: kotlinx.coroutines.CancellationException) {
        throw e
    } catch (e: Exception) {
        SendOutcome.Retry(e.userText())
    }

    companion object {
        private const val NAME = "outis-outbox"

        /** Run the replay once the network is up (after an enqueue, on app open, on push). */
        fun kick(context: Context) {
            val req = OneTimeWorkRequestBuilder<OutboxWorker>()
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(NAME, ExistingWorkPolicy.KEEP, req)
        }
    }
}
