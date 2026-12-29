package dev.outis.app.feature.chat.composer

import dev.outis.app.core.ui.attempt
import dev.outis.app.feature.chat.list.IncognitoChats
import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.first

private val Context.composerStore: DataStore<Preferences> by preferencesDataStore(name = "composer")

/**
 * The composer's DataStore. Toggles, workspace, model favourites and recents are the first-paint
 * cache of the server prefs `tool_toggles`, `workspace`, `model_favorites`, `model_recents`
 * (core/network/ServerPrefs.kt; the web's `outis-toggles`, `outis-workspace`,
 * `outis-model-favorites`, `outis-model-recent`, mirrored by static/js/ui/boot/prefsMirror.js); the
 * ComposerViewModel syncs them. Drafts and recent messages stay on this device.
 * Drafts survive the process being killed.
 */
class ComposerStore(context: Context) {
    private val store = context.applicationContext.composerStore

    private suspend fun prefs(): Preferences? = attempt { store.data.first() }.getOrNull()

    suspend fun draft(chat: String): String = prefs()?.get(stringPreferencesKey("draft:$chat")).orEmpty()

    /** Never for a Nobody chat; the oldest go past [MAX_DRAFTS]. */
    suspend fun setDraft(chat: String, text: String) = attempt {
        if (text.isNotEmpty() && IncognitoChats.contains(chat)) return@attempt
        store.edit { p ->
            val order = p[DRAFT_ORDER]?.split('\n').orEmpty().filter { it != chat && it.isNotEmpty() }
            if (text.isEmpty()) p.remove(stringPreferencesKey("draft:$chat")) else p[stringPreferencesKey("draft:$chat")] = text.take(MAX_DRAFT_CHARS)
            val next = if (text.isEmpty()) order else order + chat
            next.dropLast(MAX_DRAFTS).forEach { p.remove(stringPreferencesKey("draft:$it")) }
            p[DRAFT_ORDER] = next.takeLast(MAX_DRAFTS).joinToString("\n")
        }
    }

    /** A deleted chat's drafts, its helpers' included; returns them for Undo. */
    suspend fun dropDrafts(chat: String): Map<String, String> {
        val had = mutableMapOf<String, String>()
        attempt {
            store.edit { p ->
                p.asMap().keys.map { it.name }.filter { it == "draft:$chat" || it.startsWith("draft:${helperKey(chat, "")}") }.forEach { k ->
                    p.remove(stringPreferencesKey(k))?.let { had[k.removePrefix("draft:")] = it }
                }
                p[DRAFT_ORDER] = p[DRAFT_ORDER]?.split('\n').orEmpty().filter { it !in had }.joinToString("\n")
            }
        }
        return had
    }

    suspend fun recentMessages(): List<String> = prefs()?.get(RECENT_MSGS)?.split(SEP)?.filter { it.isNotBlank() }.orEmpty()
    suspend fun pushRecentMessage(text: String) {
        val t = text.trim()
        if (t.isEmpty()) return
        val next = (listOf(t) + recentMessages().filter { it != t }).take(20)
        attempt { store.edit { it[RECENT_MSGS] = next.joinToString(SEP) } }
    }

    suspend fun favorites(): List<String> = prefs()?.get(FAVS)?.split('\n')?.filter { it.isNotBlank() }.orEmpty()
    suspend fun setFavorites(list: List<String>) = attempt { store.edit { it[FAVS] = list.joinToString("\n") } }
    /** Raw recents in the web's form (`<endpoint>::<model>` or a bare model id), newest first. */
    suspend fun recents(): List<String> = prefs()?.get(RECENTS)?.split('\n')?.filter { it.isNotBlank() }.orEmpty()
    suspend fun setRecents(list: List<String>) = attempt { store.edit { it[RECENTS] = list.joinToString("\n") } }

    data class Toggles(val webAgent: Boolean, val webChat: Boolean, val shell: Boolean)

    /** Defaults as the web: on in agent mode, off in chat mode (static/js/app.js:1701-1720). */
    suspend fun toggles(): Toggles {
        val p = prefs()
        return Toggles(p?.get(WEB_AGENT) ?: true, p?.get(WEB_CHAT) ?: false, p?.get(SHELL) ?: true)
    }

    suspend fun setToggles(t: Toggles) = attempt {
        store.edit { it[WEB_AGENT] = t.webAgent; it[WEB_CHAT] = t.webChat; it[SHELL] = t.shell }
    }

    suspend fun workspace(): String = prefs()?.get(WORKSPACE).orEmpty()
    suspend fun setWorkspace(path: String) = attempt { store.edit { it[WORKSPACE] = path.trim() } }

    /** The web's `outis_prompt_command_used` (chat/slashCommands.js:3817): the first `/prompt` is a fixed one. */
    suspend fun promptUsed(): Boolean = prefs()?.get(PROMPT_USED) ?: false
    suspend fun setPromptUsed() = attempt { store.edit { it[PROMPT_USED] = true } }

    companion object {
        fun helperKey(chat: String, helper: String) = "helper:$chat:$helper"

        private const val MAX_DRAFTS = 50
        private const val MAX_DRAFT_CHARS = 20_000
        private val DRAFT_ORDER = stringPreferencesKey("draft_order")
        private val PROMPT_USED = booleanPreferencesKey("prompt_used")
        private const val SEP = "\u001e"
        private val RECENT_MSGS = stringPreferencesKey("recent_messages")
        private val FAVS = stringPreferencesKey("model_favorites")
        private val RECENTS = stringPreferencesKey("model_recents")
        private val WEB_AGENT = booleanPreferencesKey("web_agent")
        private val WEB_CHAT = booleanPreferencesKey("web_chat")
        private val SHELL = booleanPreferencesKey("shell")
        private val WORKSPACE = stringPreferencesKey("workspace")
    }
}
