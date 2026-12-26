package dev.outis.app.feature.chat.composer

import dev.outis.app.feature.chat.ChatItem
import dev.outis.app.feature.chat.ChatViewModel

/**
 * What the chat-level slash commands (`/retry`, `/undo`, `/compact`, `/chats rename|delete`) need from the
 * open chat. The chat screen passes [chatCommandHost] of its view model to [ChatComposer]; without a host
 * those commands say they need an open chat.
 */
interface ChatCommandHost {
    /** A turn is running (retry / undo wait for it, as the web's `_isStreamingFn`). */
    val running: Boolean
    /** Resend the last message you sent, replacing what came after it; false = nothing to retry. */
    fun retry(): Boolean
    /** Remove the last message you sent and its answer (with Undo); returns its text, null = nothing to undo. */
    fun undo(): String?
    fun compact()
    fun rename(name: String)
    /** Move this chat to the Trash (Undo in the chat's snackbar). */
    fun trash()
    /** The messages you sent in this chat, oldest first, minus command echoes (`/messages`, chat/slashCommands.js `_sentUserBubbles`). */
    fun sentMessages(): List<ChatItem.User>
    /** Send [item] again, replacing what came after it (Messages > Retry). */
    fun resend(item: ChatItem.User)
    /** Reload the transcript from the server (after `/messages` Rewind). */
    fun reload()
    /** Re-read the chat's side facts (the recap card after `/recap`). */
    fun refreshSideFacts()
    /** `/chats fork [N]` through the chat's own fork (opens the fork); false = not handled here. */
    fun fork(keep: Int): Boolean = false
    /** `/recap [focus]` through the chat's "Write a recap" (the recap card); false = not handled here. */
    fun writeRecap(focus: String): Boolean = false
}

/** The last user message the web's `/retry` and `/undo` act on: not a slash-command echo (chat/slashCommands.js:1188-1197). */
internal fun lastSentUser(items: List<ChatItem>): ChatItem.User? =
    items.asReversed().filterIsInstance<ChatItem.User>().firstOrNull { !it.text.trimStart().startsWith("/") && !it.text.trimStart().startsWith("!") }

/** A [ChatCommandHost] over the chat screen's view model: only its public actions (resend, delete, compact, rename, deleteChat). */
fun chatCommandHost(vm: ChatViewModel): ChatCommandHost = object : ChatCommandHost {
    override val running: Boolean get() = vm.state.value.running

    override fun retry(): Boolean {
        val u = lastSentUser(vm.state.value.items) ?: return false
        vm.resend(u)
        return true
    }

    override fun undo(): String? {
        val u = lastSentUser(vm.state.value.items) ?: return null
        vm.delete(u)
        return u.text
    }

    override fun sentMessages(): List<ChatItem.User> =
        vm.state.value.items.filterIsInstance<ChatItem.User>().filterNot { it.text.trimStart().startsWith("/") || it.text.trimStart().startsWith("!") }

    override fun resend(item: ChatItem.User) = vm.resend(item)
    override fun reload() = vm.reloadHistory()
    override fun refreshSideFacts() = vm.refreshSideFacts()
    override fun compact() = vm.compact()
    override fun rename(name: String) = vm.rename(name)
    override fun trash() = vm.deleteChat()
    override fun fork(keep: Int): Boolean { vm.fork(keep); return true }
    override fun writeRecap(focus: String): Boolean { vm.writeRecap(focus); return true }
}
