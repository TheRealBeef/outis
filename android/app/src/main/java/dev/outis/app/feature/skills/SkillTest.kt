package dev.outis.app.feature.skills

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.codeBg
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.feature.memory.HintText
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * "Test" a skill (web skills/index.js:1409-1460 `_testSkill`): a background agent run plus an LLM judge on the
 * server (`POST /api/skills/{id}/test`), followed through `/test-status` every 1.3 s. Attaches to a run
 * already going; Retry starts a fresh one. Held actions show Deny / Allow this time; the verdict has
 * Approve (publish), Retry, Copy and Edit.
 */
@Composable
internal fun SkillTestSheet(model: SkillsModel, skill: Skill, onDismiss: () -> Unit, onEdit: () -> Unit) {
    val api = model.api
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var job by remember { mutableStateOf<TestStatus?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var run by remember { mutableStateOf(0) }
    var force by remember { mutableStateOf(false) }
    var deciding by remember { mutableStateOf(false) }

    val pollLifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(run) {
        error = null
        try {
            var s = if (force) TestStatus() else api.testStatus(skill.key)
            if (s.status == "none") {
                job = TestStatus(status = "starting")
                api.startTest(skill.key)
                s = api.testStatus(skill.key)
            }
            job = s
            val poll = dev.outis.app.core.platform.events.JobPoll(1300)
            while (s.status == "running" || s.status == "awaiting_approval") {
                poll.pause()
                dev.outis.app.core.ui.awaitResumed(pollLifecycle)
                s = api.testStatus(skill.key)
                job = s
            }
        } catch (e: Exception) {
            error = "Test failed: " + e.userText()
        }
    }

    OutisSheet(onDismiss = onDismiss, title = "Test ${skill.key}", icon = SkillsIcons.Play, closeButton = true) {
        val j = job
        when {
            error != null -> ErrorState(error!!, onRetry = { force = true; run++ })
            j == null || j.status == "starting" -> { HintText("Starting test…"); LoadingState() }
            else -> {
                val lines = testLogLines(j.log)
                if (lines.isNotEmpty()) {
                    CardGroup(title = "Run") {
                        SelectionContainer {
                            Text(
                                lines.joinToString("\n"),
                                Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.codeBg).padding(Space.md),
                                style = MaterialTheme.typography.bodySmall.copy(fontFamily = FontFamily.Monospace),
                            )
                        }
                    }
                }
                if (j.status == "running") HintText("…running (you can close this — it keeps going)")
                val ap = j.approval
                if (j.status == "awaiting_approval" && ap != null) {
                    CardGroup(title = "Approval") {
                        Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                            Text(ap.question ?: "Allow this exact action once?", style = MaterialTheme.typography.bodyMedium)
                            ap.action?.let { a ->
                                fun f(k: String) = (a[k] as? kotlinx.serialization.json.JsonPrimitive)?.content.orEmpty()
                                Text(
                                    listOf(f("tool").ifBlank { "tool" }, f("content"), f("workspace").takeIf { it.isNotBlank() }?.let { "Workspace: $it" } ?: "")
                                        .filter { it.isNotBlank() }.joinToString("\n"),
                                    Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.codeBg, OutisShapes.control).padding(Space.sm),
                                    style = MaterialTheme.typography.bodySmall.copy(fontFamily = FontFamily.Monospace),
                                )
                            }
                            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                                fun decide(d: String) {
                                    deciding = true
                                    scope.launch {
                                        attempt { api.testApproval(skill.key, ap.approvalId, d) }
                                            .onSuccess { force = false; run++ }
                                            .onFailure { error = "Approval failed: " + it.userText() }
                                        deciding = false
                                    }
                                }
                                GhostButton("Deny", { decide("deny") }, enabled = !deciding)
                                PrimaryButton(dev.outis.app.core.network.AppSpecs.current.approvalLabel("approve_task", "Allow this time"), { decide("approve") }, enabled = !deciding)
                            }
                        }
                    }
                }
                if (j.status == "done" && j.verdict != null) {
                    val v = j.verdict
                    val tone = when (v.verdict) {
                        "pass" -> BadgeTone.Success
                        "fail" -> BadgeTone.Error
                        else -> BadgeTone.Warn
                    }
                    CardGroup(title = "Verdict") {
                        Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                            Badge(verdictLabel(v), tone = tone)
                            if (!v.summary.isNullOrBlank()) Text(v.summary, style = MaterialTheme.typography.bodyMedium)
                            v.issues.forEach { Text("- $it", style = MaterialTheme.typography.bodySmall) }
                        }
                    }
                    val published = model.find(skill.key)?.isPublished == true
                    Row(
                        Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = Space.gutter, vertical = Space.sm),
                        horizontalArrangement = Arrangement.spacedBy(Space.sm),
                    ) {
                        val s = model.find(skill.key) ?: skill
                        if (published) GhostButton("Approved", { model.togglePublish(s) })
                        else PrimaryButton("Approve", { model.togglePublish(s) })
                        GhostButton("Retry", { force = true; run++ })
                        GhostButton("Copy", {
                            val text = lines.joinToString("\n") + "\n\n=== Eval: ${verdictLabel(v)} ===\n" + v.summary.orEmpty() +
                                (if (v.issues.isNotEmpty()) "\nIssues:\n- " + v.issues.joinToString("\n- ") else "")
                            (context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager)
                                .setPrimaryClip(ClipData.newPlainText("Skill test", text))
                            model.toast("Copied")
                        })
                        GhostButton("Edit", onEdit)
                    }
                } else if (j.status == "done" || j.status == "error") {
                    Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter), horizontalArrangement = Arrangement.End) {
                        GhostButton("Retry", { force = true; run++ })
                    }
                }
            }
        }
    }
}
