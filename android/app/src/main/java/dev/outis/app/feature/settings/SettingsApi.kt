package dev.outis.app.feature.settings

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsText
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** A device row of `GET /api/auth/devices` (core/device_sessions.py:121-135 `list_devices`). */
data class DeviceRow(
    val id: String,
    val name: String,
    val platform: String,
    val appVersion: String,
    val createdAt: String?,
    val lastSeenAt: String?,
    val lastIp: String,
    val current: Boolean,
)

/** `POST /api/auth/2fa/setup` (src/app/routes/auth.py:503-524): secret, otpauth URI, QR as a data URL. */
data class TotpSetup(val secret: String, val uri: String, val qrDataUrl: String?)

class SettingsApi(private val api: OutisApi) {
    val http: OutisApi get() = api


    private suspend fun json(path: String, params: Map<String, Any?> = emptyMap()): JsonElement = api.get(path, params).jsonElement()

    /** `GET /api/auth/settings/specs` — any signed-in user (src/app/routes/auth.py:1108-1118). */
    suspend fun specs(): List<SettingSpec> = SettingsParse.specs(json("/api/auth/settings/specs"))

    /** `GET /api/auth/settings` — admins all keys, others scrubbed without ADMIN_ONLY keys (src/app/routes/auth.py:976-989). */
    suspend fun values(): Map<String, JsonElement> = SettingsParse.values(json("/api/auth/settings"))

    /** `GET /api/auth/settings/sections` — admin only; null on 403 (src/app/routes/auth.py:1097-1105). */
    suspend fun sections(): List<SettingsSection>? = try {
        SettingsParse.sections(json("/api/auth/settings/sections"))
    } catch (e: ApiException) {
        if (e.status == 403) null else throw e
    }

    /**
     * `POST /api/auth/settings` with `{key: value}` — admin only; each key checked by
     * settings_schema.validate, 400 with the message when refused (src/app/routes/auth.py:1002-1056).
     * One key per save, as the web cards do (static/js/settings/cards.js). Returns the saved settings.
     */
    suspend fun save(key: String, value: JsonElement): Map<String, JsonElement> = save(mapOf(key to value))

    /** Several keys in one POST (a provider change resets its voice and model, as cardDefs.js `_tts`). */
    suspend fun save(patch: Map<String, JsonElement>): Map<String, JsonElement> =
        SettingsParse.values(api.postJson("/api/auth/settings", JsonObject(patch)).jsonElement())

    /**
     * `GET /api/auth/settings/changes?since=rev` (admin; src/app/routes/auth.py:1190) -> the revision and the
     * changed keys (null = reload everything). The first call (since 0) only sets the baseline (settings/bus.js:74-89).
     */
    suspend fun changes(since: Long): Pair<Long, List<String>?> {
        val o = json("/api/auth/settings/changes", mapOf("since" to since)) as? JsonObject
        val rev = (o?.get("revision") as? JsonPrimitive)?.content?.toDoubleOrNull()?.toLong() ?: since
        val keys = (o?.get("keys") as? kotlinx.serialization.json.JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.content }
        return rev to keys
    }

    // ── Account (src/app/routes/auth.py) ────────────────────────────

    /** `GET /api/auth/2fa/status` -> `{enabled}` (src/app/routes/auth.py:552-559). */
    suspend fun totpEnabled(): Boolean =
        ((json("/api/auth/2fa/status") as? JsonObject)?.get("enabled") as? JsonPrimitive)?.booleanOrNull ?: false

    /** `POST /api/auth/2fa/setup` (src/app/routes/auth.py:503-524); 400 when already on. */
    suspend fun totpSetup(): TotpSetup {
        val o = api.postJson("/api/auth/2fa/setup").jsonElement() as JsonObject
        return TotpSetup(o.str("secret").orEmpty(), o.str("uri").orEmpty(), o.str("qr_code"))
    }

    /** `POST /api/auth/2fa/confirm {code}` -> `{ok, backup_codes}` (src/app/routes/auth.py:526-538). */
    suspend fun totpConfirm(code: String): List<String> {
        val o = api.postJson("/api/auth/2fa/confirm", buildJsonObject { put("code", code.trim()) }).jsonElement() as? JsonObject
        return (o?.get("backup_codes") as? kotlinx.serialization.json.JsonArray).orEmpty()
            .mapNotNull { (it as? JsonPrimitive)?.content }
    }

    /** `POST /api/auth/2fa/disable {password}` (src/app/routes/auth.py:540-550). */
    suspend fun totpDisable(password: String) {
        api.postJson("/api/auth/2fa/disable", buildJsonObject { put("password", password) })
    }

    /** `GET /api/auth/devices` -> `{devices: [...]}`, `current` marks this device (src/app/routes/auth.py:410-416). */
    suspend fun devices(): List<DeviceRow> {
        val arr = (json("/api/auth/devices") as? JsonObject)?.get("devices") as? kotlinx.serialization.json.JsonArray
        return arr.orEmpty().mapNotNull { d ->
            val o = d as? JsonObject ?: return@mapNotNull null
            val id = (o["id"] as? JsonPrimitive)?.content ?: return@mapNotNull null
            DeviceRow(
                id = id,
                name = o.str("name") ?: "Device",
                platform = o.str("platform").orEmpty(),
                appVersion = o.str("app_version").orEmpty(),
                createdAt = o.str("created_at"),
                lastSeenAt = o.str("last_seen_at"),
                lastIp = o.str("last_ip").orEmpty(),
                current = (o["current"] as? JsonPrimitive)?.booleanOrNull ?: false,
            )
        }
    }

    /** `DELETE /api/auth/devices/{id}`; 404 when not found (src/app/routes/auth.py:427-433). */
    suspend fun revokeDevice(id: String) {
        api.delete("/api/auth/devices/$id")
    }

    /**
     * `PATCH /api/auth/devices/{id}` `{name}` -> `{ok, id, name}` (src/app/routes/auth.py
     * `rename_device`; own devices only, 400 blank, 404 not found). Returns the stored name.
     */
    suspend fun renameDevice(id: String, name: String): String {
        val body = kotlinx.serialization.json.buildJsonObject { put("name", JsonPrimitive(name)) }
        val o = api.patchJson("/api/auth/devices/$id", body).jsonElement() as? JsonObject
        return (o?.get("name") as? JsonPrimitive)?.content ?: name
    }

    /** `POST /api/auth/devices/revoke_others` -> `{ok, revoked}` (src/app/routes/auth.py:418-425). */
    suspend fun revokeOthers(): Int {
        val o = api.postJson("/api/auth/devices/revoke_others").jsonElement() as? JsonObject
        return (o?.get("revoked") as? JsonPrimitive)?.content?.toIntOrNull() ?: 0
    }

    /**
     * `POST /api/auth/settings/sections/{id}/reset` (admin; src/app/routes/auth.py:1199-1234): every key of the
     * section back to its default, as the web's per-section "Reset to defaults". Returns the reset keys.
     */
    suspend fun resetSection(id: String): List<String> {
        val o = api.postJson("/api/auth/settings/sections/$id/reset", JsonObject(emptyMap())).jsonElement() as? JsonObject
        return (o?.get("reset") as? kotlinx.serialization.json.JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.content }
    }

    // ── Per-user preferences (src/settings/routes/prefs.py; any signed-in user) ───

    /** `GET /api/prefs`: only the keys the user may edit (src/settings/routes/prefs.py:174-178). */
    suspend fun prefs(): Map<String, JsonElement> = SettingsExtrasParse.prefs(json("/api/prefs"))

    /** `PUT /api/prefs/{key}` `{value}` -> `{key, value}`; 404 unknown key, 422 refused (src/settings/routes/prefs.py:187-206). */
    suspend fun setPref(key: String, value: JsonElement): JsonElement {
        val o = api.putJson("/api/prefs/$key", JsonObject(mapOf("value" to value))).jsonElement() as? JsonObject
        return o?.get("value") ?: value
    }

    /** `GET /api/auth/policy` -> `password_min_length` (src/app/routes/auth.py `auth_policy`; public). */
    suspend fun passwordMin(): Int = attempt { SettingsExtrasParse.passwordMin(json("/api/auth/policy")) }.getOrDefault(8)

    /** `POST /api/auth/change-password {current_password, new_password}`; 400 wrong / too short (src/app/routes/auth.py:523-543). Other devices sign in again. */
    suspend fun changePassword(current: String, new: String) {
        api.postJson("/api/auth/change-password", buildJsonObject { put("current_password", current); put("new_password", new) })
    }

    // ── Notifications (src/notify/routes/notifications.py; admin) ───

    /** `GET /api/notifications/status` (src/notify/routes/notifications.py:116-135). */
    suspend fun notifyStatus(): NotifyStatus = SettingsExtrasParse.notifyStatus(json("/api/notifications/status"))

    /** `POST /api/notifications/test {}`: the web's result line and whether any channel failed (src/notify/routes/notifications.py:137-151). */
    suspend fun notifyTest(): Pair<String, Boolean> =
        SettingsExtrasParse.testResult(api.postJson("/api/notifications/test", JsonObject(emptyMap())).jsonElement())

    /** `GET /api/automations/notification-logs?limit=500` (src/automations/routes/automations.py:1437-1462), the caller's own. */
    suspend fun notifyLog(): List<NotifyLogEntry> = SettingsExtrasParse.notifyLog(json("/api/automations/notification-logs", mapOf("limit" to 500)))

    // ── Security (src/trust/routes/trust.py, src/trust/routes/approval_review.py) ───

    /** `GET /api/trust/sources` (src/trust/routes/trust.py:91-95): one row per source with its state. */
    suspend fun trustSources(): List<TrustSourceRow> = SettingsExtrasParse.trustSources(json("/api/trust/sources"))

    /** `PUT /api/trust/sources {source, state}` (admin; src/trust/routes/trust.py:97-120) -> the rows after. */
    suspend fun setTrustSource(source: String, trusted: Boolean): List<TrustSourceRow> = SettingsExtrasParse.trustSources(
        api.putJson("/api/trust/sources", buildJsonObject { put("source", source); put("state", if (trusted) "trusted" else "untrusted") }).jsonElement(),
    )

    /** `GET /api/approval-reviews/trust-options` (admin; src/trust/routes/approval_review.py:142-175). */
    suspend fun trustOptions(): TrustOptions = SettingsExtrasParse.trustOptions(json("/api/approval-reviews/trust-options"))

    companion object {
        /** The value to send for a reset: the spec's default (null for secrets, which have none). */
        fun defaultOf(spec: SettingSpec): JsonElement = spec.default ?: JsonNull
    }
}
