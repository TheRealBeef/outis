package dev.outis.app.feature.skills

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.toast
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.network.userText
import androidx.compose.material3.SnackbarDuration
import dev.outis.app.feature.trash.trashUndo
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch
import kotlinx.serialization.json.put

/** List state and the row actions shared by the list and the detail screen. */
class SkillsModel(
    val api: SkillsApi,
    private val scope: CoroutineScope,
    val snackbar: SnackbarHostState,
) {
    var skills by mutableStateOf<List<Skill>>(emptyList())
        private set
    var loading by mutableStateOf(false)
        private set
    var error by mutableStateOf<String?>(null)
        private set
    var loaded by mutableStateOf(false)
        private set

    fun find(key: String): Skill? = skills.firstOrNull { it.key == key || it.id == key }

    /** Opens another feature (Automations, Settings, a chat); set by the feature root. */
    var openFeature: (String, String?) -> Unit = { _, _ -> }

    // ── per-user prefs (memory/index.js:291-298 syncPrefToggle; unset = on) ───
    var prefs by mutableStateOf<Map<String, Boolean>>(emptyMap())
        private set
    private val serverPrefs = dev.outis.app.core.network.ServerPrefs(api.outis)

    fun loadPrefs() {
        scope.launch {
            val out = mutableMapOf<String, Boolean>()
            for (k in listOf("skills_enabled", "auto_skills", "auto_approve_skills")) {
                attempt { serverPrefs.get(k) }.onSuccess { v ->
                    out[k] = (v as? kotlinx.serialization.json.JsonPrimitive)?.content != "false"
                }
            }
            prefs = out
        }
    }

    /** `PUT /api/prefs/{key}` with the web's toasts (memory/index.js:295-298); reverts on failure. */
    fun setPref(key: String, on: Boolean) {
        val label = when (key) { "skills_enabled" -> "Skills"; "auto_skills" -> "Auto-extract skills"; else -> "Auto-approve skills" }
        val before = prefs[key]
        prefs = prefs + (key to on)
        scope.launch {
            try {
                serverPrefs.put(key, kotlinx.serialization.json.JsonPrimitive(on))
                snackbar.showSnackbar("$label ${if (on) "enabled" else "disabled"}")
            } catch (e: Exception) {
                prefs = if (before == null) prefs - key else prefs + (key to before)
                snackbar.showSnackbar("Failed to save preference")
            }
        }
    }

    /** Copy: the skill page text (skills/index.js:838-855 "Copy skill"). */
    suspend fun markdownOf(s: Skill): String? = try { api.markdown(s.key).markdown } catch (e: Exception) {
        snackbar.showSnackbar("Could not load the skill: ${e.userText()}"); null
    }

    /** Bin several (skills/index.js:2002-2022 `_binMany`): to the Trash, one Undo for all. */
    fun binMany(names: List<String>) {
        if (names.isEmpty()) { toast("Nothing to move to the Trash"); return }
        scope.launch {
            val moved = mutableListOf<String>()
            var firstError: String? = null
            for (n in names) {
                try { api.trash(n); moved += n } catch (e: Exception) { if (firstError == null) firstError = e.userText() }
            }
            refresh()
            val failed = names.size - moved.size
            if (failed > 0) snackbar.showSnackbar("$failed skill${if (failed == 1) "" else "s"} not moved: $firstError")
            if (moved.isNotEmpty()) {
                if (snackbar.trashUndo(
                    if (moved.size == 1) "Skill \"${moved[0]}\" moved to Trash" else "${moved.size} skills moved to Trash", "skills",
                )) {
                    moved.forEach { attempt { api.untrash(it) } }
                    refresh()
                }
            }
        }
    }

    var auditRun by mutableStateOf<kotlinx.serialization.json.JsonObject?>(null)
    var auditRunId by mutableStateOf<String?>(null)

    fun startAudit(names: List<String>?) {
        scope.launch {
            try {
                val r = api.startAudit(names)
                val id = (r["run_id"] as? kotlinx.serialization.json.JsonPrimitive)?.content
                auditRunId = id
                auditRun = kotlinx.serialization.json.buildJsonObject {
                    put("id", id.orEmpty()); put("status", "queued")
                    r["automation_id"]?.let { put("automation_id", it) }; r["automation_name"]?.let { put("automation_name", it) }
                }
                snackbar.showSnackbar("Skills audit started")
            } catch (e: Exception) { snackbar.showSnackbar("Audit failed to start: ${e.userText()}") }
        }
    }

    /** A run already going (also a scheduled one) shows its card when Skills opens (skills/index.js:1856-1865). */
    fun showActiveAudit() {
        if (auditRunId != null) return
        scope.launch {
            attempt { api.auditRun(null) }.getOrNull()?.let { run ->
                val id = (run["id"] as? kotlinx.serialization.json.JsonPrimitive)?.content
                if (id != null && auditRunId == null) { auditRunId = id; auditRun = run }
            }
        }
    }

    fun dismissAudit() { auditRunId = null; auditRun = null }

    /** [quiet]: a live reload, no spinner. */
    fun refresh(quiet: Boolean = false) {
        scope.launch {
            if (!quiet) loading = true
            try {
                skills = api.list().skills
                error = null
            } catch (e: Exception) {
                error = e.userText()
            } finally {
                loading = false
                loaded = true
            }
        }
    }

    fun toast(text: String) {
        snackbar.toast(scope, text, long = false)
    }

    private fun act(failPrefix: String, block: suspend () -> String?) {
        scope.runAction(snackbar, failPrefix = failPrefix, always = { refresh() }) { block()?.let { snackbar.showSnackbar(it) } }
    }

    /** Publish / Unpublish (web skills/index.js:1300-1309 wording). */
    fun togglePublish(s: Skill) = act("Update failed") {
        val to = if (s.isPublished) "draft" else "published"
        api.setStatus(s.key, to)
        if (to == "published") "Skill approved" else "Skill moved to draft"
    }

    fun togglePin(s: Skill) = act("Pin failed") {
        api.setPinned(s.key, !s.pinned)
        if (!s.pinned) "Skill pinned" else "Skill unpinned"
    }

    /** Mark trusted / untrusted, with Undo (manual "Mark trusted (owner, Undo)"). */
    fun toggleTrust(s: Skill) {
        scope.launch {
            val trusting = !s.userTrusted
            try {
                api.setTrusted(s.key, trusting, s.trustKey)
                refresh()
                val r = snackbar.showSnackbar(
                    if (trusting) "Marked trusted" else "Marked untrusted",
                    actionLabel = "Undo", duration = SnackbarDuration.Short,
                )
                if (r == SnackbarResult.ActionPerformed) {
                    // Undo of a trust mark is "untrusted"; re-trusting needs the fresh key from the list.
                    val fresh = attempt { api.list().skills.firstOrNull { it.key == s.key } }.getOrNull()
                    api.setTrusted(s.key, !trusting, fresh?.trustKey ?: s.trustKey)
                    refresh()
                }
            } catch (e: Exception) {
                snackbar.showSnackbar("Could not change trust: ${e.userText()}")
                refresh()
            }
        }
    }

    /** Move to Trash with Undo (web skills/index.js:1236-1268; undo is the shared Trash restore). */
    fun trash(s: Skill, after: () -> Unit = {}) {
        scope.launch {
            try {
                api.trash(s.key)
                skills = skills.filterNot { it.key == s.key }
                after()
                refresh()
                if (snackbar.trashUndo("Skill \"${s.key}\" moved to Trash", "skills")) {
                    api.untrash(s.key)
                    snackbar.showSnackbar("Restored")
                    refresh()
                }
            } catch (e: Exception) {
                snackbar.showSnackbar("Delete failed: ${e.userText()}")
                refresh()
            }
        }
    }

    /** Archive (the editor's button; skills/editor.js:899-917 "Skill archived"). */
    fun archive(s: Skill) = act("Archive failed") {
        api.archive(s.key)
        "Skill archived"
    }

    /** Restore an archived skill as a draft (skills/editor.js:899-917 "Skill restored as a draft"). */
    fun restoreArchived(s: Skill) = act("Restore failed") {
        api.restoreArchived(s.key)
        "Skill restored as a draft"
    }

    /** Delete an archived skill for good, after the UI's confirm (skills/editor.js:919-933). */
    fun deleteForever(s: Skill, after: () -> Unit = {}) = act("Delete failed") {
        api.deleteForever(s.key)
        after()
        "Skill deleted"
    }

    /** Import from a GitHub / skills.sh URL (skills/index.js:2073-2100); returns the new skill's name. */
    suspend fun importUrl(url: String): String? = try {
        val r = api.importUrl(url.trim())
        refresh()
        val name = r.skill?.name ?: "skill"
        snackbar.showSnackbar("Imported $name (${r.files} file(s))")
        r.skill?.name
    } catch (e: Exception) {
        snackbar.showSnackbar("Import failed: ${e.userText()}")
        null
    }
}
