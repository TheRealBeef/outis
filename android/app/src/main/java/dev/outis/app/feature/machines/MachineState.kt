package dev.outis.app.feature.machines

import dev.outis.app.core.ui.RelTime
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.intOrNull


/** `GET /api/machines/status` row. state: online | offline | unknown. */
data class MachineStatus(val state: String, val checkedAt: String = "", val address: String = "", val canWake: Boolean = false)

data class LastCommit(val sha: String, val at: String, val subject: String)

/** One repo's git state (gitstate.clean_state). */
data class GitState(
    val path: String, val name: String = "", val ok: Boolean = false, val error: String = "",
    val branch: String = "", val detached: Boolean = false, val upstream: String = "",
    val ahead: Int? = null, val behind: Int? = null, val uncommitted: Int = 0, val untracked: Int = 0,
    val lastCommit: LastCommit? = null, val checkedAt: String = "",
)

/** `GET /api/machines/{name}/git`: state ok | off | offline | error | unknown. */
data class MachineGit(val state: String, val message: String, val source: String, val repos: List<GitState>)

/** A run action stored in a PC's guard file; [locationId] only in a project view. */
data class RunAction(val machine: String, val action: String, val mode: String = "capture", val cwd: String = "",
                     val running: Boolean = false, val locationId: String = "")

/** `GET /api/machines/{name}/actions`. */
data class MachineActions(val actions: List<RunAction>, val allowActionPush: Boolean)

data class LocationState(val id: String, val machine: String, val path: String, val online: MachineStatus?, val git: GitState?)

/** `GET /api/machines/projects/{pid}`. */
data class ProjectMachinesView(val locations: List<LocationState>, val actions: List<RunAction>)

/** Guard `run` reply: capture (exit code + output) or tmux (attach line). */
data class ActionResult(val action: String, val mode: String, val already: Boolean, val attach: String,
                        val exitCode: Int?, val timedOut: Boolean, val seconds: Double?, val output: String, val outputCut: Boolean)

/** Pure reading of the MACHINES2 answers (JVM-tested). */
object MachineStateParse {
    private fun JsonObject.s(k: String) = (this[k] as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content.orEmpty()
    private fun JsonObject.b(k: String) = (this[k] as? JsonPrimitive)?.booleanOrNull == true
    private fun JsonObject.i(k: String) = (this[k] as? JsonPrimitive)?.takeIf { it !is JsonNull }?.intOrNull
    private fun JsonElement?.obj() = this as? JsonObject
    private fun JsonElement?.arr() = (this as? JsonArray).orEmpty()

    fun status(o: JsonObject): MachineStatus = MachineStatus(o.s("state").ifEmpty { "unknown" }, o.s("checked_at"), o.s("address"), o.b("can_wake"))

    fun statuses(root: JsonElement): Map<String, MachineStatus> =
        root.obj()?.get("machines").obj()?.mapNotNull { (k, v) -> v.obj()?.let { k to status(it) } }?.toMap().orEmpty()

    fun gitState(o: JsonObject): GitState {
        val lc = o["last_commit"].obj()?.let { LastCommit(it.s("sha"), it.s("at"), it.s("subject")) }?.takeIf { it.sha.isNotEmpty() }
        return GitState(o.s("path"), o.s("name"), o.b("ok"), o.s("error"), o.s("branch"), o.b("detached"), o.s("upstream"),
            o.i("ahead"), o.i("behind"), o.i("uncommitted") ?: 0, o.i("untracked") ?: 0, lc, o.s("checked_at"))
    }

    fun git(root: JsonElement): MachineGit {
        val o = root.obj() ?: JsonObject(emptyMap())
        return MachineGit(o.s("state").ifEmpty { "unknown" }, o.s("message"), o.s("source"), o["repos"].arr().mapNotNull { it.obj()?.let(::gitState) })
    }

    private fun action(o: JsonObject, machine: String) = RunAction(o.s("machine").ifEmpty { machine }, o.s("action"),
        if (o.s("mode") == "tmux") "tmux" else "capture", o.s("cwd"), o.b("running"), o.s("location_id"))

    fun actions(root: JsonElement, machine: String): MachineActions {
        val o = root.obj() ?: JsonObject(emptyMap())
        return MachineActions(o["actions"].arr().mapNotNull { it.obj()?.let { a -> action(a, machine) } }.filter { it.action.isNotEmpty() },
            o.b("allow_action_push"))
    }

    fun projectView(root: JsonElement): ProjectMachinesView {
        val o = root.obj() ?: JsonObject(emptyMap())
        val locs = o["locations"].arr().mapNotNull { it.obj() }.map { l ->
            LocationState(l.s("id"), l.s("machine"), l.s("path"), l["online"].obj()?.let(::status), l["git"].obj()?.let(::gitState))
        }
        return ProjectMachinesView(locs, o["actions"].arr().mapNotNull { it.obj()?.let { a -> action(a, "") } }.filter { it.action.isNotEmpty() })
    }

    fun runResult(root: JsonElement, action: String): ActionResult {
        val o = root.obj() ?: JsonObject(emptyMap())
        return ActionResult(o.s("action").ifEmpty { action }, if (o.s("mode") == "tmux") "tmux" else "capture", o.b("already"),
            o.s("attach"), o.i("exit_code"), o.b("timed_out"), (o["seconds"] as? JsonPrimitive)?.doubleOrNull, o.s("output"), o.b("output_cut"))
    }

    /** Words of the web's gitStateText: "main · 2 ahead · 3 changed" / "main · even with origin/main · clean". */
    fun gitText(st: GitState): String {
        if (!st.ok) return st.error.ifEmpty { "not readable" }
        val parts = mutableListOf(if (st.detached) "detached" else st.branch.ifEmpty { "?" })
        if (st.upstream.isNotEmpty() && st.ahead != null) {
            val a = st.ahead
            val b = st.behind ?: 0
            if (a == 0 && b == 0) parts += "even with ${st.upstream}"
            else parts += listOfNotNull(if (a > 0) "$a ahead" else null, if (b > 0) "$b behind" else null).joinToString(", ")
        } else if (!st.detached) parts += "no upstream"
        if (st.uncommitted > 0) parts += "${st.uncommitted} changed"
        if (st.untracked > 0) parts += "${st.untracked} untracked"
        if (st.uncommitted == 0 && st.untracked == 0) parts += "clean"
        return parts.joinToString(" · ")
    }

    /** Chip text: [gitText] + age of the last commit. */
    fun gitChip(st: GitState): String = gitText(st) + (st.lastCommit?.takeIf { st.ok }?.let { RelTime.of(it.at).takeIf { t -> t.isNotEmpty() }?.let { t -> " · $t" } } ?: "")

    fun statusWord(st: MachineStatus?): String = when (st?.state) {
        null -> "not checked"
        "online" -> "online"
        "offline" -> "offline (asleep or off)"
        else -> "no address to check"
    }

    fun runHead(machine: String, r: ActionResult): String =
        "${r.action} on $machine: " + (if (r.timedOut) "stopped after its time limit" else "exit ${r.exitCode ?: "?"}") +
            (r.seconds?.let { " · ${if (it == Math.floor(it)) it.toLong().toString() else it.toString()} s" } ?: "")

    /** Actions whose folder sits inside location [locId] of a project view. */
    fun actionsAt(v: ProjectMachinesView, locId: String): List<RunAction> = v.actions.filter { it.locationId == locId }
}

/** One `/api/machines/status` read per [TTL_MS], shared by every dot (web state.js POLL_MS); 403 = nothing shows. */
object MachineStatusCache {
    private const val TTL_MS = 60_000L
    private val lock = Mutex()
    private var at = 0L
    private var value: Map<String, MachineStatus>? = null
    @Volatile var denied = false
        private set
    /** Bumped on a forced read (after Wake): dots re-read. */
    val generation = androidx.compose.runtime.mutableIntStateOf(0)

    suspend fun get(fresh: Boolean = false, load: suspend () -> Map<String, MachineStatus>): Map<String, MachineStatus> = lock.withLock {
        if (denied) return@withLock emptyMap()
        val hit = value
        if (!fresh && hit != null && System.currentTimeMillis() - at < TTL_MS) return@withLock hit
        val v = try { load() } catch (e: dev.outis.app.core.network.ApiException) {
            if (e.status == 403) { denied = true; return@withLock emptyMap() } else throw e
        }
        value = v
        at = System.currentTimeMillis()
        v
    }

    fun bump() { at = 0L; generation.intValue++ }
}
