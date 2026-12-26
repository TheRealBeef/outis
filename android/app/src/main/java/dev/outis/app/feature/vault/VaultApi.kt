package dev.outis.app.feature.vault

import dev.outis.app.core.network.decode
import dev.outis.app.core.network.parsed
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsText
import io.ktor.http.encodeURLPathPart
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** A Vault entry as listed: names and metadata only, never the value (src/trust/keyvault/store.py:332 `_public`). */
@Serializable
data class VaultEntry(
    val name: String,
    val description: String? = null,
    /** Tool scopes the value may be used by: shell, http, ssh, mcp (src/trust/keyvault/store.py:69). */
    val tools: List<String> = emptyList(),
    val hosts: List<String> = emptyList(),
    @SerialName("use_without_asking") val useWithoutAsking: Boolean = false,
    @SerialName("agent_may_read") val agentMayRead: Boolean = false,
    @SerialName("created_at") val createdAt: String? = null,
    @SerialName("rotated_at") val rotatedAt: String? = null,
    @SerialName("last_used_at") val lastUsedAt: String? = null,
    /** login | key | ssh (src/trust/keyvault/store.py `kind_of`; older entries: key). */
    val kind: String = "key",
    val username: String? = null,
    val url: String? = null,
    @SerialName("has_passphrase") val hasPassphrase: Boolean = false,
)

/** Kind words as the web Vault (static/js/trust/keyVault.js `KIND_LABEL`). */
object VaultKinds {
    val ALL = listOf("login", "key", "ssh")
    fun label(kind: String?): String = when (kind) { "login" -> "Login"; "ssh" -> "SSH key"; else -> "Key / token" }
    fun valueLabel(kind: String?): String = when (kind) { "login" -> "Password"; "ssh" -> "Private key"; else -> "Value" }
    fun tools(kind: String): List<String> = when (kind) { "login" -> listOf("shell", "http"); "ssh" -> listOf("ssh"); else -> listOf("shell") }
}

/** A proposed entry (`manage_vault propose`, password check, Find passwords); never carries the value. */
@Serializable
data class VaultProposal(
    val id: String,
    val name: String = "",
    val kind: String = "key",
    val username: String? = null,
    val description: String? = null,
    val hosts: List<String> = emptyList(),
    val note: String? = null,
    val by: String? = null,
    @SerialName("created_at") val createdAt: String? = null,
    val source: kotlinx.serialization.json.JsonObject? = null,
    /** Set when auto-store kept it as an entry at once (entry name). */
    val stored: String? = null,
) {
    val sourceType: String get() = (source?.get("type") as? JsonPrimitive)?.content.orEmpty()
    val sourceLabel: String get() = (source?.get("label") as? JsonPrimitive)?.content.orEmpty()
    /** Page / memory finds: Approve moves the value out of the text. */
    val moves: Boolean get() = sourceType == "page" || sourceType == "memory"
}

@Serializable
data class VaultProposals(val proposals: List<VaultProposal> = emptyList())

@Serializable
data class VaultProposalState(val state: String = "gone", val name: String? = null, val auto: Boolean? = null)

@Serializable
data class VaultProposalsWithStates(val states: Map<String, VaultProposalState> = emptyMap())

/** `/api/keyvault/scan` status (src/trust/keyvault/guard.py `scan_status`). */
@Serializable
data class VaultScan(
    val running: Boolean = false,
    val checked: Int = 0,
    val total: Int = 0,
    val found: Int = 0,
    val skipped: Int = 0,
    val error: String? = null,
    @SerialName("done_at") val doneAt: Double? = null,
    val unchecked: Int = 0,
) {
    /** Bar text as the web Vault (static/js/trust/keyVault.js `_renderScanBar`). */
    fun line(): String {
        var text = when {
            running -> "Checking: $checked of $total texts…"
            !error.isNullOrBlank() -> error
            doneAt != null -> "Last check: $checked texts read ($skipped unchanged skipped), $found found."
            else -> "The Utility model reads your wiki pages and memories and lists any password or key it finds. Each find: Move to Keys (stored, the text points to the entry) or Ignore."
        }
        if (!running && unchecked > 0) text += " $unchecked saves were not checked when they were made (model not reachable); the next check reads them."
        return text
    }
}

/** Answer of a reveal route that needs the account password first (src/trust/keyvault/unlock.py). */
fun Throwable.needsVaultUnlock(): Boolean = (this as? dev.outis.app.core.network.ApiException)?.status == 428

@Serializable
data class VaultList(
    val entries: List<VaultEntry> = emptyList(),
    val scopes: List<String> = emptyList(),
    @SerialName("sign_in_off") val signInOff: Boolean = false,
)

@Serializable
data class VaultEntryResp(val entry: VaultEntry? = null)

@Serializable
data class VaultDeleted(@SerialName("trash_id") val trashId: String? = null, val name: String? = null)

/** `POST .../reveal` answer `{entry: name, value}` (src/trust/routes/keyvault.py:163). */
@Serializable
data class VaultRevealed(
    val entry: String? = null,
    val value: String = "",
    val kind: String? = null,
    val username: String? = null,
    val passphrase: String? = null,
) {
    override fun toString(): String = "VaultRevealed(entry=$entry)"  // never print values
}

@Serializable
data class VaultRevealState(val state: String = "expired", @SerialName("seconds_left") val secondsLeft: Int? = null)

@Serializable
data class VaultRevealStates(val states: Map<String, VaultRevealState> = emptyMap())

@Serializable
data class VaultMoveAll(val stored: List<String> = emptyList(), val replaced: Int = 0,
                        val failed: List<kotlinx.serialization.json.JsonObject> = emptyList())

/** A deleted entry (src/trust/keyvault/store.py:440-444 `list_trash`). */
@Serializable
data class VaultTrashItem(
    val id: String,
    val name: String = "",
    val description: String? = null,
    @SerialName("deleted_at") val deletedAt: String? = null,
)

@Serializable
data class VaultTrash(val trash: List<VaultTrashItem> = emptyList())

@Serializable
data class VaultAudit(
    val at: String? = null,
    val action: String? = null,
    val entry: String? = null,
    val tool: String? = null,
    val hosts: List<String> = emptyList(),
    val approved: String? = null,
    val by: String? = null,
    val changed: List<String> = emptyList(),
    val reason: String? = null,
    val detail: String? = null,
    val command: String? = null,
)

@Serializable
data class VaultAuditResp(val audit: List<VaultAudit> = emptyList())

object VaultAuditText {
    private val WORDS = mapOf(
        "create" to "added", "rotate" to "rotated", "update" to "changed", "delete" to "deleted to Trash", "restore" to "restored",
        "purge" to "deleted for good", "reveal" to "revealed", "reveal_card" to "reveal card sent", "use" to "used",
        "use_not_run" to "use refused, not run", "auto_store" to "stored: auto", "propose" to "proposed",
        "propose_denied" to "proposal denied", "unlock" to "unlocked", "unlock_failed" to "unlock refused (wrong password)", "rename" to "moved to the renamed user", "restore_backup" to "values restored from a backup",
    )

    fun word(action: String?): String = WORDS[action] ?: action.orEmpty()

    fun title(a: VaultAudit): String = "${a.entry ?: "Keys"} ${word(a.action)}".trim()

    fun parts(a: VaultAudit): List<String> = listOfNotNull(
        a.tool?.takeIf { it.isNotBlank() }?.let { "in $it" },
        a.hosts.takeIf { it.isNotEmpty() }?.let { "hosts ${it.joinToString(", ")}" },
        a.approved?.takeIf { it.isNotBlank() }?.let { "approved: $it" },
        a.by?.takeIf { it.isNotBlank() }?.let { "by $it" },
        a.changed.takeIf { it.isNotEmpty() }?.joinToString(", "),
        a.reason?.takeIf { it.isNotBlank() },
        a.detail?.takeIf { it.isNotBlank() },
    )

    /** "<when>: revealed in shell by user (reason)" (the entry pane's Recent activity, trust/keyVault.js:574-580). */
    fun entryLine(a: VaultAudit, whenText: String): String {
        val extra = listOfNotNull(
            a.changed.takeIf { it.isNotEmpty() }?.joinToString(", "),
            a.reason?.takeIf { it.isNotBlank() },
            a.detail?.takeIf { it.isNotBlank() },
        ).joinToString("; ")
        return "$whenText: ${word(a.action)}" + (a.tool?.let { " in $it" } ?: "") + (a.by?.let { " by $it" } ?: "") +
            (if (extra.isNotEmpty()) " ($extra)" else "")
    }
}

/** Fields the add / edit form sends. [value] is required on create; on edit it rotates when non-empty. */
data class VaultForm(
    val name: String,
    val value: String,
    val description: String,
    val tools: List<String>,
    val hosts: List<String>,
    val useWithoutAsking: Boolean,
    val agentMayRead: Boolean,
    val kind: String = "key",
    val username: String = "",
    val url: String = "",
    val passphrase: String = "",
)

/**
 * `/api/keyvault/...` (src/trust/routes/keyvault.py). The device token counts as a signed-in person
 * (`_person`, src/trust/routes/keyvault.py:60): it is not `Bearer` / `X-API-Key`, so `carries_api_token` passes it.
 * Entries are keyed by name.
 */
class VaultApi(private val api: OutisApi) {
    private fun seg(name: String) = name.encodeURLPathPart()

    /** `GET /api/keyvault/entries` (src/trust/routes/keyvault.py:136). */
    suspend fun list(): VaultList = api.get("/api/keyvault/entries").decode(VaultList.serializer())

    /** `POST /api/keyvault/entries` `{name, value, description, tools, hosts, use_without_asking, agent_may_read}` (src/trust/routes/keyvault.py:145, body :27). */
    suspend fun create(f: VaultForm): VaultEntry? {
        val body = buildJsonObject {
            put("name", f.name)
            put("value", f.value)
            put("description", f.description)
            put("tools", JsonArray(f.tools.map(::JsonPrimitive)))
            put("hosts", JsonArray(f.hosts.map(::JsonPrimitive)))
            put("use_without_asking", f.useWithoutAsking)
            put("agent_may_read", f.agentMayRead)
            put("kind", f.kind)
            put("username", f.username)
            put("url", f.url)
            put("passphrase", f.passphrase)
        }
        return api.postJson("/api/keyvault/entries", body).parsed { parseEntry(it) }
    }

    /** `PATCH /api/keyvault/entries/{name}` (src/trust/routes/keyvault.py:153, body :41); the value is changed only by [rotate]. */
    suspend fun update(f: VaultForm): VaultEntry? {
        val body = buildJsonObject {
            put("description", f.description)
            put("tools", JsonArray(f.tools.map(::JsonPrimitive)))
            put("hosts", JsonArray(f.hosts.map(::JsonPrimitive)))
            put("use_without_asking", f.useWithoutAsking)
            put("agent_may_read", f.agentMayRead)
            if (f.kind == "login") {
                put("username", f.username)
                put("url", f.url)
            }
        }
        return api.patchJson("/api/keyvault/entries/${seg(f.name)}", body).parsed { parseEntry(it) }
    }

    /** `POST /api/keyvault/entries/{name}/rotate` `{value}` (src/trust/routes/keyvault.py:158). */
    suspend fun rotate(name: String, value: String): VaultEntry? =
        api.postJson("/api/keyvault/entries/${seg(name)}/rotate", buildJsonObject { put("value", value) }).parsed { parseEntry(it) }

    /** `POST /api/keyvault/entries/{name}/reveal` -> `{entry, value}`; audited server-side (src/trust/routes/keyvault.py:163). */
    suspend fun reveal(name: String): String =
        api.postJson("/api/keyvault/entries/${seg(name)}/reveal").decode(VaultRevealed.serializer()).value

    /** `DELETE /api/keyvault/entries/{name}` -> `{trash_id, name}` (src/trust/routes/keyvault.py:168, src/trust/keyvault/store.py:436). */
    /**
     * A chat reveal card's one-time link: `POST /api/keyvault/reveal/{rid}` -> `{entry, value}`; refused once used
     * or after `expires_in` (src/trust/routes/keyvault.py:197-200, src/trust/keyvault/store.py:531-546 `claim_reveal`).
     */
    suspend fun claimReveal(rid: String): VaultRevealed =
        api.postJson("/api/keyvault/reveal/${seg(rid)}").decode(VaultRevealed.serializer())

    suspend fun delete(name: String): VaultDeleted =
        api.delete("/api/keyvault/entries/${seg(name)}").decode(VaultDeleted.serializer())

    /** Undo: `POST /api/keyvault/trash/{trash_id}/restore` (src/trust/routes/keyvault.py:178). */
    suspend fun restore(trashId: String) {
        api.postJson("/api/keyvault/trash/${seg(trashId)}/restore")
    }

    /** `GET /api/keyvault/trash` -> deleted entries, newest first (src/trust/routes/keyvault.py:177, src/trust/keyvault/store.py:440). */
    suspend fun trash(): List<VaultTrashItem> =
        api.get("/api/keyvault/trash").decode(VaultTrash.serializer()).trash

    /** Delete for good: `DELETE /api/keyvault/trash?id=` (one) or no id (empty the Trash) (src/trust/routes/keyvault.py:187). */
    suspend fun purge(trashId: String?) {
        api.send(io.ktor.http.HttpMethod.Delete, "/api/keyvault/trash", params = if (trashId != null) mapOf("id" to trashId) else emptyMap())
    }

    suspend fun audit(limit: Int, entry: String? = null): List<VaultAudit> =
        api.get("/api/keyvault/audit", mapOf("limit" to limit, "entry" to entry)).decode(VaultAuditResp.serializer()).audit

    /** `GET /api/keyvault/proposals` (src/trust/routes/keyvault.py `proposals`). */
    suspend fun proposals(): List<VaultProposal> =
        api.get("/api/keyvault/proposals").decode(VaultProposals.serializer()).proposals

    /** `POST /api/keyvault/proposals/{id}/approve` `{name?}`: stored (a page / memory find is replaced by a pointer). */
    suspend fun approveProposal(id: String, name: String? = null): VaultEntry? {
        val body = buildJsonObject { if (!name.isNullOrBlank()) put("name", name) }
        return api.postJson("/api/keyvault/proposals/${seg(id)}/approve", body).parsed { parseEntry(it) }
    }

    /** `POST /api/keyvault/proposals/{id}/deny`: dropped (Ignore for a find). */
    suspend fun denyProposal(id: String) {
        api.postJson("/api/keyvault/proposals/${seg(id)}/deny")
    }

    /** `GET /api/keyvault/proposals?ids=` -> {id: state} (pending | approved | denied | gone) for chat cards. */
    suspend fun proposalStates(ids: List<String>): Map<String, VaultProposalState> =
        api.get("/api/keyvault/proposals", mapOf("ids" to ids.joinToString(","))).decode(VaultProposalsWithStates.serializer()).states

    /** `GET /api/keyvault/reveal-states?ids=`: reveal cards after a reload (waiting / shown / expired). */
    suspend fun revealStates(ids: List<String>): Map<String, VaultRevealState> =
        api.get("/api/keyvault/reveal-states", mapOf("ids" to ids.joinToString(","))).decode(VaultRevealStates.serializer()).states

    /** `POST /api/keyvault/proposals/approve-all`: Move all (page / memory finds replaced by pointers). */
    suspend fun approveAll(): VaultMoveAll =
        api.postJson("/api/keyvault/proposals/approve-all").decode(VaultMoveAll.serializer())

    /** `POST /api/keyvault/unlock {password}`: the account password opens reveals on this phone for 5 minutes. */
    suspend fun unlock(password: String) {
        api.postJson("/api/keyvault/unlock", buildJsonObject { put("password", password) })
    }

    /** `POST /api/keyvault/scan`: "Find passwords in the wiki and memory" in the background. */
    suspend fun startScan(): VaultScan =
        api.postJson("/api/keyvault/scan").decode(VaultScan.serializer())

    /** `GET /api/keyvault/scan`: that pass's progress. */
    suspend fun scan(): VaultScan = api.get("/api/keyvault/scan").decode(VaultScan.serializer())

    private fun parseEntry(text: String): VaultEntry? = OutisJson.decodeFromString(VaultEntryResp.serializer(), text).entry
}

/** Splits the comma / newline list fields the form edits. */
fun splitList(text: String): List<String> =
    text.split(',', '\n').map { it.trim() }.filter { it.isNotEmpty() }.distinct()
