package dev.outis.app.feature.chat.list

import dev.outis.app.core.ui.attempt
import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.core.stringSetPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.first

private val Context.chatListStore: DataStore<Preferences> by preferencesDataStore(name = "chat_list")

/**
 * Chat-list view state cache. Sort, folder order / collapsed folders and the tag filter are the
 * first-paint copy of the server prefs `chat_sort`, `chat_folders`, `chat_tag_filter` (synced by
 * ChatListViewModel through core/network/ServerPrefs.kt). Done dots are the server's (`unread`, seen list `chats`).
 */
class ChatListPrefs(context: Context) {
    private val store = context.applicationContext.chatListStore

    data class Snapshot(val sort: ChatSort, val folderOrder: List<String>, val tagFilter: Set<String>, val collapsed: Set<String>)

    suspend fun load(): Snapshot {
        val p = attempt { store.data.first() }.getOrNull()
        return Snapshot(
            sort = ChatSort.of(p?.get(SORT)),
            folderOrder = p?.get(FOLDER_ORDER)?.split('\n')?.filter { it.isNotBlank() }.orEmpty(),
            tagFilter = p?.get(TAGS).orEmpty(),
            collapsed = p?.get(COLLAPSED).orEmpty(),
        )
    }

    suspend fun setSort(s: ChatSort) = attempt { store.edit { it[SORT] = s.key } }
    suspend fun setFolderOrder(list: List<String>) = attempt { store.edit { it[FOLDER_ORDER] = list.joinToString("\n") } }
    suspend fun setTagFilter(tags: Set<String>) = attempt { store.edit { it[TAGS] = tags } }
    suspend fun setCollapsed(names: Set<String>) = attempt { store.edit { it[COLLAPSED] = names } }

    private companion object {
        val SORT = stringPreferencesKey("sort")
        val FOLDER_ORDER = stringPreferencesKey("folder_order")
        val TAGS = stringSetPreferencesKey("tag_filter")
        val COLLAPSED = stringSetPreferencesKey("collapsed_folders")
    }
}
