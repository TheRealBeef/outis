package dev.outis.app.core.platform

import kotlinx.coroutines.flow.MutableSharedFlow

/**
 * Text (and upload ids) to put in the chat composer, from the share sheet, quick capture and
 * widgets. Plumbing like `ChatNav`: the sender first opens the chat (ChatNav / DeepLinkBus),
 * then emits here; the composer of that chat collects and fills itself.
 *
 * `requests` emits (sessionId, text); a null session id means the new chat being opened.
 * Both flows replay their last value so a request survives the activity start; the composer
 * calls [clearText] / [clearAttachments] for the one it applied, so it is not applied twice and
 * the other, still waiting for its chat, is kept.
 */
object ComposerPrefill {
    val requests = MutableSharedFlow<Pair<String?, String>>(replay = 1, extraBufferCapacity = 4)

    /** (sessionId, upload ids from `/api/upload`) to attach as composer chips. */
    val attachments = MutableSharedFlow<Pair<String?, List<String>>>(replay = 1, extraBufferCapacity = 4)

    /** (ref_kind, id, label) to attach to the open chat's next message as a reference chip (the palette's Attach). */
    val refs = MutableSharedFlow<Triple<String, String, String>>(replay = 1, extraBufferCapacity = 4)

    /** Drops the replayed reference request (it was applied). */
    @OptIn(kotlinx.coroutines.ExperimentalCoroutinesApi::class)
    fun clearRefs() = refs.resetReplayCache()

    /** Drops the replayed text request (it was applied). */
    @OptIn(kotlinx.coroutines.ExperimentalCoroutinesApi::class)
    fun clearText() = requests.resetReplayCache()

    /** Drops the replayed attachments request (it was applied). */
    @OptIn(kotlinx.coroutines.ExperimentalCoroutinesApi::class)
    fun clearAttachments() = attachments.resetReplayCache()
}
