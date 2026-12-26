package dev.outis.app.feature.projects

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.RelTime
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.CollapsibleSectionHeader
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put


@Serializable
data class ForgeCi(val state: String = "", val branch: String? = null, val run: Int? = null, val title: String? = null,
                   val url: String? = null, val streak: Int? = null, @SerialName("checked_at") val checkedAt: String? = null,
                   val error: String = "")

@Serializable
data class ForgeMilestone(val title: String = "", val due: String? = null, val done: Int = 0, val total: Int = 0,
                          val source: String = "forge", val url: String? = null, val finished: String? = null)

@Serializable
data class DepOutdated(val name: String = "", val pinned: String = "", val latest: String = "")

@Serializable
data class DepVuln(val name: String = "", val version: String = "", val id: String = "",
                   @SerialName("fixed_in") val fixedIn: List<String> = emptyList(), val summary: String = "", val link: String = "")

@Serializable
data class ForgeDeps(@SerialName("checked_at") val checkedAt: String = "", val files: List<String> = emptyList(),
                     val packages: Int = 0, val pinned: Int = 0, val outdated: List<DepOutdated> = emptyList(),
                     val vulns: List<DepVuln> = emptyList())

@Serializable
data class ForgeWatchSwitches(val ci: Boolean = true)

@Serializable
data class ForgeOverview(val repo: String = "", val ci: ForgeCi? = null, val milestones: List<ForgeMilestone> = emptyList(),
                         val deps: ForgeDeps? = null, @SerialName("deps_error") val depsError: String = "",
                         val watch: ForgeWatchSwitches = ForgeWatchSwitches())

/** Pure words (forgeBits.js ciText / milestoneText). */
object ForgeText {
    private val CI_WORDS = mapOf("success" to "CI passing", "failure" to "CI failing", "running" to "CI running",
        "cancelled" to "CI cancelled", "none" to "No CI runs", "unknown" to "CI unknown")

    fun ci(ci: ForgeCi?): String {
        if (ci == null || ci.state.isEmpty()) return ""
        var t = CI_WORDS[ci.state] ?: "CI ${ci.state}"
        if (ci.state == "failure" && (ci.streak ?: 0) > 1) t += " (${ci.streak} in a row)"
        return t
    }

    fun ciTone(ci: ForgeCi): BadgeTone = when (ci.state) {
        "failure" -> BadgeTone.Error
        "success" -> BadgeTone.Success
        else -> BadgeTone.Neutral
    }

    /** Chip only for a real state. */
    fun showCi(ci: ForgeCi?): Boolean = ci != null && ci.state.isNotEmpty() && ci.state != "none"

    fun day(iso: String?): String = iso?.takeIf { it.length >= 10 }?.let {
        dev.outis.app.core.ui.attempt { DateText.date(java.time.LocalDate.parse(it.take(10))) }.getOrNull() } ?: iso.orEmpty()

    fun milestone(m: ForgeMilestone): String =
        if (m.source == "forge") "${m.title}: ${m.done}/${m.total}" else "${m.title}: ${day(m.due)}"

    fun milestoneDue(m: ForgeMilestone): String = if (m.source == "forge" && !m.due.isNullOrBlank()) "due ${day(m.due)}" else ""

    /** "3 pinned of 12 packages in requirements.txt · checked 2 h ago". */
    fun depsHead(d: ForgeDeps): String = "${d.pinned} pinned of ${d.packages} package${if (d.packages == 1) "" else "s"}" +
        (if (d.files.isNotEmpty()) " in ${d.files.joinToString(", ")}" else "") +
        RelTime.of(d.checkedAt).takeIf { it.isNotEmpty() }.let { if (it == null) "" else " · checked $it" }
}

class ProjectForgeApi(private val api: OutisApi) {
    suspend fun get(pid: String): ForgeOverview = api.get("/api/projects/$pid/forge").decode(ForgeOverview.serializer())
    suspend fun check(pid: String, deps: Boolean): ForgeOverview =
        api.postJson("/api/projects/$pid/forge/check", buildJsonObject { put("deps", deps) }).decode(ForgeOverview.serializer())
}

/** Code card part: CI line, milestones, dependencies, Check now / Check dependencies. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ProjectForgeBits(api: OutisApi, pid: String, readOnly: Boolean, refreshKey: Int, notify: (String) -> Unit) {
    val forge = remember { ProjectForgeApi(api) }
    val scope = rememberCoroutineScope()
    val uri = LocalUriHandler.current
    var data by remember(pid) { mutableStateOf<ForgeOverview?>(null) }
    var error by remember(pid) { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var outdatedOpen by remember { mutableStateOf(false) }
    LaunchedEffect(pid, refreshKey) {
        try { data = forge.get(pid); error = null } catch (e: Exception) { error = e.userText() }
    }
    val muted = MaterialTheme.colorScheme.muted
    Text("CI and releases", style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(top = Space.sm))
    val d = data
    if (d == null) {
        Text(error ?: "Loading…", style = MaterialTheme.typography.bodySmall, color = muted)
        return
    }
    val ci = d.ci
    if (ci == null) Text(if (!d.watch.ci) "CI watch is off (Settings > Integrations > Git forge)." else "Not checked yet.",
        style = MaterialTheme.typography.bodySmall, color = muted)
    else FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
        if (ForgeText.showCi(ci)) {
            val url = ci.url
            if (!url.isNullOrBlank() && (url.startsWith("https://") || url.startsWith("http://")))
                GhostButton(ForgeText.ci(ci), { uri.openUri(url) }, icon = OutisIcons.ExternalLink, small = true)
            else Badge(ForgeText.ci(ci), tone = ForgeText.ciTone(ci))
        } else Text(ForgeText.ci(ci), style = MaterialTheme.typography.bodySmall, color = muted)
        ci.run?.let { Text("#$it ${ci.title.orEmpty()}", style = MaterialTheme.typography.bodySmall, color = muted) }
        RelTime.of(ci.checkedAt).takeIf { it.isNotEmpty() }?.let { Text("checked $it", style = MaterialTheme.typography.bodySmall, color = muted) }
        if (ci.error.isNotBlank()) Text(ci.error, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
    }
    Text("Milestones", style = MaterialTheme.typography.labelSmall, color = muted, modifier = Modifier.padding(top = Space.xs))
    if (d.milestones.isEmpty()) Text("No open milestones.", style = MaterialTheme.typography.bodySmall, color = muted)
    d.milestones.forEach { m ->
        Text(ForgeText.milestone(m) + ForgeText.milestoneDue(m).let { if (it.isEmpty()) "" else " · $it" } +
            (if (m.source == "project" && !m.finished.isNullOrBlank()) " · done" else ""), style = MaterialTheme.typography.bodySmall)
    }
    Text("Dependencies", style = MaterialTheme.typography.labelSmall, color = muted, modifier = Modifier.padding(top = Space.xs))
    val deps = d.deps
    if (deps == null) Text(d.depsError.ifBlank { "Dependencies not checked yet (weekly)." }, style = MaterialTheme.typography.bodySmall, color = muted)
    else Column(verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
        Text(ForgeText.depsHead(deps), style = MaterialTheme.typography.bodySmall, color = muted)
        if (d.depsError.isNotBlank()) Text(d.depsError, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
        if (deps.vulns.isNotEmpty()) {
            Text("${deps.vulns.size} security finding${if (deps.vulns.size == 1) "" else "s"}", style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.error)
            deps.vulns.forEach { v ->
                val line = "${v.name} ${v.version}: ${v.id}" + (v.fixedIn.firstOrNull()?.let { " · fixed in $it" } ?: "")
                if (v.link.startsWith("https://") || v.link.startsWith("http://")) GhostButton(line, { uri.openUri(v.link) }, icon = OutisIcons.ExternalLink, small = true)
                else Text(line, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                if (v.summary.isNotBlank()) Text(v.summary, style = MaterialTheme.typography.bodySmall, color = muted)
            }
        }
        if (deps.outdated.isNotEmpty()) {
            CollapsibleSectionHeader("${deps.outdated.size} outdated", expanded = outdatedOpen, onToggle = { outdatedOpen = !outdatedOpen }, gutter = 0.dp)
            if (outdatedOpen) deps.outdated.forEach { o -> Text("${o.name} ${o.pinned} → ${o.latest}", style = MaterialTheme.typography.bodySmall) }
        }
        if (deps.vulns.isEmpty() && deps.outdated.isEmpty() && deps.pinned > 0)
            Text("All pinned packages current, no known findings.", style = MaterialTheme.typography.bodySmall, color = muted)
    }
    if (!readOnly) FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
        fun run(withDeps: Boolean) {
            busy = true
            scope.launch {
                try { data = forge.check(pid, withDeps) } catch (e: Exception) { notify(e.userText()) } finally { busy = false }
            }
        }
        GhostButton("Check now", { run(false) }, icon = OutisIcons.RefreshCw, small = true, enabled = !busy)
        GhostButton("Check dependencies", { run(true) }, icon = OutisIcons.ShieldCheck, small = true, enabled = !busy)
    }
}
