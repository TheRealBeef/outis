package dev.outis.app.feature.settings

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull


/**
 * One per-user switch in `/api/prefs/{key}` (src/settings/routes/prefs.py `USER_EDITABLE_PREF_KEYS`),
 * any signed-in user. [defaultOn]: what an unset value means on the server
 * (src/chat/request.py `uprefs.get("memory_enabled", True)`, trust_badge off by default).
 */
data class PrefSwitch(val key: String, val label: String, val hint: String, val defaultOn: Boolean)

/** A per-user preference group (the card it sits on in the web). */
data class PrefGroup(val title: String, val switches: List<PrefSwitch>)

object UserPrefs {
    /** Memory and Skills window header switches + Settings > Memory & Skills cards (static/js/memory/index.js:291-298, index.html:1975-2025). */
    val GROUPS = listOf(
        PrefGroup(
            "Memory & Skills",
            listOf(
                PrefSwitch("memory_enabled", "Include memories in chat context", "Recall saved memories in your chats.", true),
                PrefSwitch("auto_memory", "Auto-extract memories", "Save durable knowledge from your chats as memories: about you, your things, places, projects, topics, tools.", true),
                PrefSwitch("skills_enabled", "Skills in chats", "Skills index and how-tos whose When to use matches the request.", true),
                PrefSwitch(
                    "auto_skills", "Auto-extract skills",
                    "Draft reusable skills from your workflows. The library can grow; cleanup retires weak or duplicate skills only after review.", true,
                ),
                PrefSwitch(
                    "auto_approve_skills", "Auto-approve skills",
                    "On: the audit publishes skills at or above Minimum confidence. Off: they stay drafts and aren't picked automatically; skills you approve and publish still reach requests.", true,
                ),
            ),
        ),
        // Settings > Security, the Trust window's gear (static/js/settings/cardDefs.js `_trustWindowRows`).
        PrefGroup(
            "Trust",
            listOf(
                PrefSwitch("trust_badge", "Show count", "Show the number of untrusted items to review on the Trust button.", false),
            ),
        ),
    )

    /** Settings > Tasks "Week starts on" (cardDefs.js `_tasksCalendar`, pref `calendar_week_start`). */
    const val WEEK_START_KEY = "calendar_week_start"

    /** Switch state of [s] from the `GET /api/prefs` object: an unset value means [PrefSwitch.defaultOn]. */
    fun isOn(prefs: Map<String, JsonElement>, s: PrefSwitch): Boolean {
        val v = prefs[s.key]
        if (v == null || v is JsonNull) return s.defaultOn
        val b = (v as? JsonPrimitive)?.booleanOrNull
        return if (s.defaultOn) b != false else b == true
    }

    fun weekStart(prefs: Map<String, JsonElement>): String =
        if ((prefs[WEEK_START_KEY] as? JsonPrimitive)?.contentOrNull == "sun") "sun" else "mon"
}

/** One channel of `GET /api/notifications/status` `channels` (src/notify/routes/notifications.py `_channel_status`). */
data class NotifyChannel(val id: String, val label: String, val hint: String, val available: Boolean, val reason: String)

/** One row of `status.sources`: `{id, label, value, on}`; value true / false / "auto" (reminders). */
data class NotifySource(val id: String, val label: String, val value: JsonElement?, val on: Boolean, val group: String = "") {
    val automatic: Boolean get() = (value as? JsonPrimitive)?.contentOrNull == "auto"
    val security: Boolean get() = group == "security"
}

/** Warning while a security source is off or no channel is on (web settings/notificationsPage.js `_securityWarning`). */
fun NotifyStatus.securityWarning(): String? {
    if (picked.isEmpty()) return "No channel is on: security alerts (Keys reveals, wrong passwords, system status) reach you nowhere. Their records stay in the Keys audit log and System status."
    val off = sources.filter { it.security && !it.on }
    if (off.isEmpty()) return null
    val names = off.joinToString(", ") { it.label.substringBefore(":") }
    return "Off: $names. " + if (off.any { it.id == "vault" })
        "A Keys value shown or copied, or a wrong unlock password, will not reach you (the Keys audit log still lists it)."
    else "You will not be told when these change."
}

data class NotifyStatus(
    val channels: List<NotifyChannel>,
    val picked: List<String>,
    val sources: List<NotifySource>,
    val appNotice: String,
)

/** A `GET /api/automations/notification-logs` row (src/automations/routes/automations.py:1437-1462). */
data class NotifyLogEntry(val id: String, val name: String, val automationId: String, val status: String, val body: String, val timestamp: String?) {
    val failed: Boolean get() = status.equals("error", ignoreCase = true)

    /** "notify:<source>" ids name the source; any other id is an automation (notificationsPage.js `_sourceOf`). */
    val source: String get() = when {
        automationId.startsWith("notify:") -> automationId.removePrefix("notify:")
        automationId.isNotEmpty() -> "automation"
        else -> ""
    }
}

/** A `GET /api/trust/sources` row (src/trust/source_trust.py `rows`). */
data class TrustSourceRow(val source: String, val label: String, val state: String, val default: String, val locked: Boolean) {
    val trusted: Boolean get() = state == "trusted"
}

/** `GET /api/approval-reviews/trust-options` (src/trust/routes/approval_review.py:142-175). */
data class TrustOptions(val mcpServers: List<Pair<String, Int>>, val integrations: List<Pair<String, String>>, val env: Map<String, String>)

object SettingsExtrasParse {
    /** Channel order and labels of index.html's Notifications card (2705-2752). */
    private val CHANNELS = listOf(
        Triple("browser", "Browser", "pop-ups in the web app (allow notifications in the browser)"),
        Triple("app", "Outis app", "the Android app, over its own connection to Outis (no Google services)"),
        Triple("email", "Email", "sent from your email account"),
        Triple("webhook", "Webhook", "POST to a Discord webhook or an API service from Integrations"),
    )

    fun prefs(root: JsonElement): Map<String, JsonElement> = (root as? JsonObject).orEmpty()

    fun notifyStatus(root: JsonElement): NotifyStatus {
        val o = root as? JsonObject ?: return NotifyStatus(emptyList(), emptyList(), emptyList(), "")
        val ch = o["channels"] as? JsonObject
        val channels = CHANNELS.map { (id, label, hint) ->
            val c = ch?.get(id) as? JsonObject
            NotifyChannel(
                id, label, hint,
                available = (c?.get("available") as? JsonPrimitive)?.booleanOrNull ?: false,
                reason = c?.str("reason").orEmpty(),
            )
        }
        val picked = (o["picked"] as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.contentOrNull }
        val sources = (o["sources"] as? JsonArray).orEmpty().mapNotNull { s ->
            val so = s as? JsonObject ?: return@mapNotNull null
            val id = so.str("id") ?: return@mapNotNull null
            NotifySource(id, so.str("label") ?: humanise(id), so["value"], (so["on"] as? JsonPrimitive)?.booleanOrNull ?: false,
                so.str("group").orEmpty())
        }
        return NotifyStatus(channels, picked, sources, o.str("app_notice").orEmpty())
    }

    fun notifyLog(root: JsonElement): List<NotifyLogEntry> =
        ((root as? JsonObject)?.get("notifications") as? JsonArray).orEmpty().mapNotNull { n ->
            val o = n as? JsonObject ?: return@mapNotNull null
            NotifyLogEntry(
                id = (o["id"] as? JsonPrimitive)?.contentOrNull.orEmpty(),
                name = o.str("automation_name") ?: "Notification",
                automationId = o.str("automation_id").orEmpty(),
                status = o.str("status") ?: "success",
                body = o.str("body").orEmpty(),
                timestamp = o.str("timestamp"),
            )
        }

    /** `POST /api/notifications/test` -> `{sent: [...], errors: {channel: why}}`: the web's one-line result. */
    fun testResult(root: JsonElement): Pair<String, Boolean> {
        val o = root as? JsonObject
        val sent = (o?.get("sent") as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.contentOrNull }
        val errors = (o?.get("errors") as? JsonObject).orEmpty().map { (k, v) -> "$k (${v.display()})" }
        val parts = mutableListOf<String>()
        if (sent.isNotEmpty()) parts += "Sent to " + sent.joinToString(", ")
        if (errors.isNotEmpty()) parts += "Not sent: " + errors.joinToString("; ")
        if (parts.isEmpty()) parts += "No channel is on."
        return parts.joinToString(". ") to errors.isNotEmpty()
    }

    /** The checklist after one switch: the saved map with [id] set (the web merges into the latest copy). */
    fun withSource(saved: JsonElement?, id: String, value: JsonElement): JsonObject =
        JsonObject(LinkedHashMap((saved as? JsonObject).orEmpty()).apply { put(id, value) })

    /** `notify_channels` after one channel switch, in the card's order. */
    fun withChannel(picked: List<String>, id: String, on: Boolean): List<String> {
        val set = if (on) picked + id else picked - id
        val order = CHANNELS.map { it.first }
        return order.filter { it in set } + set.filter { it !in order }.distinct()
    }

    fun trustSources(root: JsonElement): List<TrustSourceRow> =
        ((root as? JsonObject)?.get("sources") as? JsonArray).orEmpty().mapNotNull { r ->
            val o = r as? JsonObject ?: return@mapNotNull null
            val src = o.str("source") ?: return@mapNotNull null
            TrustSourceRow(
                src, o.str("label") ?: src, o.str("state") ?: "untrusted", o.str("default") ?: "untrusted",
                (o["locked"] as? JsonPrimitive)?.booleanOrNull ?: false,
            )
        }

    fun trustOptions(root: JsonElement): TrustOptions {
        val o = root as? JsonObject ?: return TrustOptions(emptyList(), emptyList(), emptyMap())
        val servers = (o["mcp_servers"] as? JsonArray).orEmpty().mapNotNull { s ->
            val so = s as? JsonObject ?: return@mapNotNull null
            val name = so.str("name") ?: return@mapNotNull null
            name to ((so["tools"] as? JsonArray)?.size ?: 0)
        }
        val ints = (o["integrations"] as? JsonArray).orEmpty().mapNotNull { s ->
            val so = s as? JsonObject ?: return@mapNotNull null
            val id = so.str("id") ?: return@mapNotNull null
            id to (so.str("name")?.takeIf(String::isNotBlank) ?: id)
        }
        val env = (o["env"] as? JsonObject).orEmpty().mapValues { it.value.display() }.filterValues(String::isNotBlank)
        return TrustOptions(servers, ints, env)
    }

    /** `GET /api/auth/policy` `password_min_length` (core/auth.py policy); 8 when absent. */
    fun passwordMin(root: JsonElement): Int =
        ((root as? JsonObject)?.get("password_min_length") as? JsonPrimitive)?.intOrNull ?: 8
}

/**
 * The trusted MCP servers / integrations checklist (cardDefs.js `_trustLists`): connected options,
 * then names saved but not connected now (kept so they can be ticked again). Case-insensitive like the web.
 */
object TrustedLists {
    data class Row(val value: String, val label: String, val detail: String, val checked: Boolean)

    fun rows(saved: JsonElement?, options: List<Pair<String, String>>, offlineDetail: String): List<Row> {
        val on = (saved as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.contentOrNull }
        val lower = on.map(String::lowercase).toSet()
        val known = mutableSetOf<String>()
        val out = options.map { (value, label) ->
            known += value.lowercase()
            known += label.lowercase()
            Row(value, label, "", value.lowercase() in lower || label.lowercase() in lower)
        }.toMutableList()
        for (name in on) if (name.lowercase() !in known) out += Row(name, name, offlineDetail, true)
        return out
    }

    /** The saved list after ticking / unticking [value]. */
    fun toggled(saved: JsonElement?, value: String, label: String, on: Boolean): JsonArray {
        val cur = (saved as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.contentOrNull }
        val rest = cur.filter { !it.equals(value, true) && !it.equals(label, true) }
        return JsonArray((if (on) rest + value else rest).map { JsonPrimitive(it) })
    }
}

/** Change password checks, as static/js/settings/index.js:756-760 does before the POST. */
object PasswordChange {
    fun check(current: String, new: String, confirm: String, min: Int): String? = when {
        current.isEmpty() || new.isEmpty() -> "Fill in all fields"
        new.length < min -> "Min $min characters"
        new != confirm -> "Passwords don't match"
        else -> null
    }
}

/** Keys drawn by a native widget on their page instead of the generic row. */
object NativeKeys {
    /** Settings > Notifications draws these in its Channels / What sends notifications cards. */
    val NOTIFICATIONS = setOf("notify_channels", "notify_sources", "notify_phone_when_desktop_active")
    /** Settings > Security: the Sources card replaces `source_trust` (and its uploads row). */
    val TRUST = setOf("source_trust", "chat_uploads_trusted")
    /** Checklists of connected servers / integrations (cardDefs.js `_trustLists`). */
    val TRUSTED_LISTS = setOf("trusted_mcp_servers", "trusted_integrations")
    /** Settings > Decision log edits these (its Keep card). */
    val DECISION_LOG = setOf("approval_decision_log_enabled", "approval_decision_log_max_mb")
    /** Voice: the "Voice for this provider" pills, drawn for an `endpoint:` provider. */
    val TTS_PILLS = setOf("tts_voice", "tts_model")
}
