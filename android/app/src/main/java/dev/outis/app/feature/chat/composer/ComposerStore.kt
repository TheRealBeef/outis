package dev.outis.app.feature.chat.composer

import dev.outis.app.core.ui.attempt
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
    suspend fun setDraft(chat: String, text: String) = attempt {
        store.edit { if (text.isEmpty()) it.remove(stringPreferencesKey("draft:$chat")) else it[stringPreferencesKey("draft:$chat")] = text }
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

    data class Toggles(val webAgent: Boolean, val webChat: Boolean, val shell: Boolean, val research: Boolean)

    /** Defaults as the web: on in agent mode, off in chat mode (static/js/app.js:1701-1720). */
    suspend fun toggles(): Toggles {
        val p = prefs()
        return Toggles(p?.get(WEB_AGENT) ?: true, p?.get(WEB_CHAT) ?: false, p?.get(SHELL) ?: true, p?.get(RESEARCH) ?: false)
    }

    suspend fun setToggles(t: Toggles) = attempt {
        store.edit { it[WEB_AGENT] = t.webAgent; it[WEB_CHAT] = t.webChat; it[SHELL] = t.shell; it[RESEARCH] = t.research }
    }

    suspend fun workspace(): String = prefs()?.get(WORKSPACE).orEmpty()
    suspend fun setWorkspace(path: String) = attempt { store.edit { it[WORKSPACE] = path.trim() } }

    /** The web's `outis_prompt_command_used` (chat/slashCommands.js:3817): the first `/prompt` is a fixed one. */
    suspend fun promptUsed(): Boolean = prefs()?.get(PROMPT_USED) ?: false
    suspend fun setPromptUsed() = attempt { store.edit { it[PROMPT_USED] = true } }

    private companion object {
        val PROMPT_USED = booleanPreferencesKey("prompt_used")
        const val SEP = "\u001e"
        val RECENT_MSGS = stringPreferencesKey("recent_messages")
        val FAVS = stringPreferencesKey("model_favorites")
        val RECENTS = stringPreferencesKey("model_recents")
        val WEB_AGENT = booleanPreferencesKey("web_agent")
        val WEB_CHAT = booleanPreferencesKey("web_chat")
        val SHELL = booleanPreferencesKey("shell")
        val RESEARCH = booleanPreferencesKey("research")
        val WORKSPACE = stringPreferencesKey("workspace")
    }
}
