package dev.outis.app.feature.machines

import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.jsonElement
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.put

/* Settings > Integrations > Machines and the Claude Code session button (src/machines/routes.py; web
   static/js/machines/ccButton.js + settingsCard.js). Every route is admin-only and refuses API tokens and agent
   tools; the app's device session is a human session, so an admin's phone may use them. */

/** One trusted or scanned host key (`host_keys[]` / `keys[]`). */
data class HostKey(val type: String, val fingerprint: String, val trusted: Boolean = true)

/** One row of the `machines` setting (src/machines/store.py `clean_row`). */
data class Machine(
    val name: String,
    val kind: String,
    val sshTarget: String,
    val port: Int,
    val key: String,
    val notes: String,
    val hostKeys: List<HostKey>,
    val mac: String = "",
    val wolBroadcast: String = "",
    val wolVia: String = "auto",
    val runOnHost: Boolean = false,
) {
    val sshLine: String get() = if (sshTarget.isEmpty()) "No SSH" else sshTarget + (if (port > 0) ":$port" else "") + " · " + key.ifEmpty { "no Keys entry" }
}

/** Guard `list`: session -> running, and whether Push commands is allowed. */
data class CcSessions(val running: Map<String, Boolean>, val allowPush: Boolean)

object MachinesParse {
    val KINDS = listOf("server" to "Server", "desktop" to "Desktop", "laptop" to "Laptop", "other" to "Other")
    /** Wake sender (store.MACHINE_WOL_VIA), web settingsCard.js WOL_VIA. */
    val WOL_VIA = listOf("auto" to "Automatic", "outis" to "Outis container (host networking)", "host" to "Run on host machine")

    private fun JsonObject.s(k: String) = (this[k] as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content.orEmpty()
    private fun JsonObject.b(k: String) = (this[k] as? JsonPrimitive)?.booleanOrNull == true

    private fun keys(e: JsonElement?, trusted: Boolean?): List<HostKey> = (e as? JsonArray).orEmpty().mapNotNull {
        val o = it as? JsonObject ?: return@mapNotNull null
        HostKey(o.s("type"), o.s("fingerprint"), trusted ?: o.b("trusted"))
    }

    fun machines(root: JsonElement): List<Machine> = ((root as? JsonObject)?.get("machines") as? JsonArray).orEmpty().mapNotNull {
        val o = it as? JsonObject ?: return@mapNotNull null
        Machine(o.s("name"), o.s("kind"), o.s("ssh_target"), (o["port"] as? JsonPrimitive)?.intOrNull ?: 0,
            o.s("key"), o.s("notes"), keys(o["host_keys"], true), o.s("mac"), o.s("wol_broadcast"),
            o.s("wol_via").ifEmpty { "auto" }, o.b("run_on_host"))
    }

    fun scan(root: JsonElement): List<HostKey> = keys((root as? JsonObject)?.get("keys"), null)

    fun sessions(root: JsonElement): CcSessions {
        val o = root as? JsonObject
        val map = (o?.get("sessions") as? JsonArray).orEmpty().mapNotNull {
            val s = it as? JsonObject ?: return@mapNotNull null
            s.s("session") to s.b("running")
        }.toMap()
        return CcSessions(map, o?.b("allow_push") == true)
    }

    fun row(name: String, kind: String, target: String, port: Int, key: String, notes: String, replace: String?,
            mac: String = "", wolBroadcast: String = "", wolVia: String = "auto", runOnHost: Boolean = false): JsonObject = buildJsonObject {
        put("name", name.trim()); put("kind", kind); put("ssh_target", target.trim()); put("port", port)
        put("key", key.trim()); put("notes", notes)
        put("mac", mac.trim()); put("wol_broadcast", wolBroadcast.trim()); put("wol_via", wolVia); put("run_on_host", runOnHost)
        if (replace != null) put("replace", replace)
    }
}

class MachinesApi(private val api: OutisApi) {
    private fun seg(s: String) = java.net.URLEncoder.encode(s, "UTF-8").replace("+", "%20")
    private fun base(machine: String) = "/api/machines/${seg(machine)}"

    suspend fun list(): List<Machine> = MachinesParse.machines(api.get("/api/machines").jsonElement())
    suspend fun save(row: JsonObject) { api.postJson("/api/machines", row) }
    suspend fun remove(name: String) { api.delete(base(name)) }
    /** Scan only: the admin compares the fingerprint on the machine before trusting it. */
    suspend fun scanHostKey(name: String): List<HostKey> = MachinesParse.scan(api.get(base(name) + "/host-key").jsonElement())
    suspend fun trustHostKey(name: String, fingerprints: List<String>) {
        api.postJson(base(name) + "/host-key", buildJsonObject { put("fingerprints", buildJsonArray { fingerprints.forEach { add(JsonPrimitive(it)) } }) })
    }
    suspend fun forgetHostKey(name: String) { api.delete(base(name) + "/host-key") }

    suspend fun sessions(machine: String, fresh: Boolean = false): CcSessions = CcSessionCache.get(machine, fresh) {
        MachinesParse.sessions(api.get(base(machine) + "/sessions").jsonElement())
    }
    suspend fun start(machine: String, session: String): JsonObject = verb(machine, session, "start", null)
    suspend fun stop(machine: String, session: String): JsonObject = verb(machine, session, "stop", null)
    /** Guard `put`: the location's folder + Claude Code commands (needs allow_push on the PC). */
    suspend fun push(machine: String, session: String, cwd: String, commands: List<String>): JsonObject =
        verb(machine, session, "push", buildJsonObject {
            put("cwd", cwd); put("commands", buildJsonArray { commands.forEach { add(JsonPrimitive(it)) } })
        })

    suspend fun statuses(fresh: Boolean = false): Map<String, MachineStatus> =
        MachineStatusCache.get(fresh) { MachineStateParse.statuses(api.get("/api/machines/status").jsonElement()) }

    /** `{machine, sent, via, broadcast}`; the dots re-read soon after. */
    suspend fun wake(machine: String): String {
        val o = api.postJson(base(machine) + "/wake", JsonObject(emptyMap())).jsonElement() as? JsonObject
        return ((o?.get("via") as? JsonPrimitive)?.content).orEmpty()
    }

    /** refresh: never | stale | force. */
    suspend fun git(machine: String, refresh: String = "stale"): MachineGit =
        MachineStateParse.git(api.get(base(machine) + "/git", mapOf("refresh" to refresh)).jsonElement())

    suspend fun actions(machine: String): MachineActions =
        MachineStateParse.actions(api.get(base(machine) + "/actions").jsonElement(), machine)

    suspend fun runAction(machine: String, action: String): ActionResult =
        MachineStateParse.runResult(api.postJson("${base(machine)}/actions/${seg(action)}/run", JsonObject(emptyMap())).jsonElement(), action)

    suspend fun stopAction(machine: String, action: String) {
        api.postJson("${base(machine)}/actions/${seg(action)}/stop", JsonObject(emptyMap()))
    }

    suspend fun project(pid: String, refresh: String = "stale"): ProjectMachinesView =
        MachineStateParse.projectView(api.get("/api/machines/projects/${seg(pid)}", mapOf("refresh" to refresh)).jsonElement())

    private suspend fun verb(machine: String, session: String, verb: String, body: JsonObject?): JsonObject {
        try {
            return api.postJson("${base(machine)}/sessions/${seg(session)}/$verb", body ?: JsonObject(emptyMap())).jsonElement() as? JsonObject
                ?: JsonObject(emptyMap())
        } finally {
            CcSessionCache.drop(machine)
        }
    }
}

/** One guard `list` per machine per [TTL_MS], shared by every button (web ccButton.js LIST_TTL_MS). */
object CcSessionCache {
    private const val TTL_MS = 15_000L
    private val lock = Mutex()
    private val hits = HashMap<String, Pair<Long, CcSessions>>()
    private val locks = HashMap<String, Mutex>()
    /** Bumped on every drop: buttons re-read when it changes. */
    val generation = androidx.compose.runtime.mutableIntStateOf(0)

    suspend fun get(machine: String, fresh: Boolean, load: suspend () -> CcSessions): CcSessions {
        val m = lock.withLock { locks.getOrPut(machine) { Mutex() } }
        return m.withLock {
            val hit = lock.withLock { hits[machine] }
            if (!fresh && hit != null && System.currentTimeMillis() - hit.first < TTL_MS) return@withLock hit.second
            val v = load()
            lock.withLock { hits[machine] = System.currentTimeMillis() to v }
            v
        }
    }

    suspend fun drop(machine: String) {
        lock.withLock { hits.remove(machine) }
        generation.intValue++
    }
}
