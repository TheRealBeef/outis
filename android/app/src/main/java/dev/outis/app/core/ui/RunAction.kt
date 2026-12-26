package dev.outis.app.core.ui

import androidx.compose.material3.SnackbarHostState
import dev.outis.app.core.network.UNREACHABLE_TEXT
import dev.outis.app.core.network.userText
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.launch

/** Fallback line of a failed action ([userText]). */
const val ACTION_FAILED_TEXT = "Something went wrong"

/**
 * One user action, app-wide: launches [block]; a failure goes to [onError] as [userText] (never a raw
 * `e.message` or class name), optionally after [failPrefix]`: `. Cancellation (the screen closed) passes
 * through silently; a timeout reads as [UNREACHABLE_TEXT]. [always] runs last either way (busy flags, reloads).
 */
fun CoroutineScope.runAction(
    onError: suspend (String) -> Unit,
    failPrefix: String? = null,
    always: () -> Unit = {},
    block: suspend CoroutineScope.() -> Unit,
): Job = launch {
    try {
        block()
    } catch (e: TimeoutCancellationException) {
        onError(errorLine(e, failPrefix))
    } catch (e: CancellationException) {
        throw e
    } catch (e: Throwable) {
        onError(errorLine(e, failPrefix))
    } finally {
        always()
    }
}

/** [runAction] reporting in [snack]; [done] shows after a success. */
fun CoroutineScope.runAction(
    snack: SnackbarHostState,
    done: String? = null,
    failPrefix: String? = null,
    always: () -> Unit = {},
    block: suspend CoroutineScope.() -> Unit,
): Job = runAction({ snack.showSnackbar(it) }, failPrefix, always) {
    block()
    done?.let { snack.showSnackbar(it) }
}

/** The user line for [e]: [userText], after [failPrefix]`: ` when given. */
fun errorLine(e: Throwable, failPrefix: String? = null): String {
    val text = e.userText(ACTION_FAILED_TEXT)
    return if (failPrefix.isNullOrBlank()) text else "$failPrefix: $text"
}

/**
 * `runCatching` for a non-suspend platform callback (WebView `shouldInterceptRequest`, `onResume`): no coroutine
 * of the caller is cancelled there, so a [CancellationException] out of `runBlocking` / `Future.get` is a failure
 * too (letting it escape would crash that thread). Inside coroutines use [attempt].
 */
inline fun <T> attemptBlocking(block: () -> T): Result<T> = try {
    Result.success(block())
} catch (e: Throwable) {
    Result.failure(e)
}

/** `runCatching` for (suspend) work that lets cancellation through (a closed screen is not a failure). */
inline fun <T> attempt(block: () -> T): Result<T> = try {
    Result.success(block())
} catch (e: TimeoutCancellationException) {
    Result.failure(e)
} catch (e: CancellationException) {
    throw e
} catch (e: Throwable) {
    Result.failure(e)
}
