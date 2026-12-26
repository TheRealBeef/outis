package dev.outis.app.core.network

import java.io.IOException
import java.nio.channels.UnresolvedAddressException
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.serialization.SerializationException

/** Shown when the server cannot be reached (no route, DNS, refused, timed out). */
const val UNREACHABLE_TEXT = "Can't reach the server"

/**
 * User-facing text for a failed call, one wording app-wide: the server's own message for an [ApiException],
 * [UNREACHABLE_TEXT] for network failures and timeouts, the app's own `error()` / `require()` messages,
 * else [fallback]. Never a class name.
 */
fun Throwable.userText(fallback: String = "Something went wrong"): String = when (this) {
    is ApiException -> message?.takeIf { it.isNotBlank() } ?: "Server answered $status"
    is SignedOutException -> message ?: "Signed out"
    is IOException, is UnresolvedAddressException, is TimeoutCancellationException -> UNREACHABLE_TEXT
    is SerializationException -> fallback
    is IllegalStateException, is IllegalArgumentException -> message?.takeIf { it.isNotBlank() } ?: fallback
    else -> fallback
}
