package dev.outis.app.core.platform

import dev.outis.app.core.ui.attempt
import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.core.app.Person
import androidx.core.content.pm.ShortcutInfoCompat
import androidx.core.content.pm.ShortcutManagerCompat
import androidx.core.graphics.drawable.IconCompat
import dev.outis.app.MainActivity
import dev.outis.app.R
import dev.outis.app.core.network.OutisJson
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull

/**
 * Launcher shortcuts. Static ones (New chat, Voice, Quick task, Inbox, Today) are in
 * res/xml/shortcuts.xml; this pushes dynamic ones for recent chats, which are also direct-share
 * targets (category [SHARE_CATEGORY], `<share-target>` in shortcuts.xml → ShareActivity).
 */
object AppShortcuts {
    const val SHARE_CATEGORY = "dev.outis.app.category.SHARE_CHAT"
    const val CHAT_PREFIX = "chat_"
    private const val MAX_RECENT = 4

    data class RecentChat(val id: String, val name: String)

    /** Recent chats from a `GET /api/sessions` body (bare array, server order), automation chats skipped. */
    fun parseRecent(body: String, max: Int = MAX_RECENT): List<RecentChat> {
        val arr = attempt { OutisJson.parseToJsonElement(body) }.getOrNull() as? JsonArray ?: return emptyList()
        return arr.mapNotNull { el ->
            val o = el as? JsonObject ?: return@mapNotNull null
            val id = (o["id"] as? JsonPrimitive)?.contentOrNull ?: return@mapNotNull null
            if ((o["automation_chat"] as? JsonPrimitive)?.booleanOrNull == true) return@mapNotNull null
            if ((o["folder"] as? JsonPrimitive)?.contentOrNull == dev.outis.app.core.network.SyncPrefShapes.AUTOMATIONS_FOLDER) return@mapNotNull null
            val name = (o["name"] as? JsonPrimitive)?.contentOrNull?.takeIf { it.isNotBlank() } ?: "Chat"
            RecentChat(id, name)
        }.take(max)
    }

    fun chatIdFromShortcut(shortcutId: String?): String? =
        shortcutId?.takeIf { it.startsWith(CHAT_PREFIX) }?.removePrefix(CHAT_PREFIX)?.takeIf { it.isNotEmpty() }

    fun updateRecentChats(context: Context, chats: List<RecentChat>) {
        attempt {
            val existing = ShortcutManagerCompat.getDynamicShortcuts(context).map { it.id }.filter { it.startsWith(CHAT_PREFIX) }
            val keep = chats.map { CHAT_PREFIX + it.id }.toSet()
            val stale = existing.filter { it !in keep }
            if (stale.isNotEmpty()) ShortcutManagerCompat.removeDynamicShortcuts(context, stale)
            chats.forEachIndexed { rank, c ->
                val intent = Intent(Intent.ACTION_VIEW, Uri.parse(DeepLinks.build(DeepLink.Chat(c.id))), context, MainActivity::class.java)
                val label = c.name.take(40)
                val info = ShortcutInfoCompat.Builder(context, CHAT_PREFIX + c.id)
                    .setShortLabel(label.take(24))
                    .setLongLabel(label)
                    .setIcon(IconCompat.createWithResource(context, R.drawable.ic_sc_chat))
                    .setIntent(intent)
                    .setRank(rank)
                    .setLongLived(true)
                    .setCategories(setOf(SHARE_CATEGORY))
                    .setPerson(Person.Builder().setName(label).setKey(c.id).build())
                    .build()
                ShortcutManagerCompat.pushDynamicShortcut(context, info)
            }
        }
    }

    fun clear(context: Context) {
        attempt { ShortcutManagerCompat.removeAllDynamicShortcuts(context) }
    }
}
