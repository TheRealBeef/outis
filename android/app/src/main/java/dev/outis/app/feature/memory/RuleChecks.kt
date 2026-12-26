package dev.outis.app.feature.memory

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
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
import dev.outis.app.AppContainer
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.launch
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** code-checked rules (src/vault/rule_checks.py `view`; web static/js/memory/ruleChecks.js). One rule line's
 * compiled form; the phone shows it read-only with Recompile. */
@Serializable
data class RuleCheck(
    val key: String = "",
    val item: String = "",
    val text: String = "",
    val scope: String = "",
    val path: String = "",
    val form: String = "pending",
    val words: String = "",
    val by: String = "",
    val error: String = "",
)

@Serializable
data class RuleCheckList(val rules: List<RuleCheck> = emptyList(), val enabled: Boolean = true)

@Serializable
data class RuleCheckOne(val rule: RuleCheck? = null)

/** Checked forms count as "checked" in the card title (check: code, llm_check: the reviewer). */
fun RuleCheck.isChecked(): Boolean = form == "check" || form == "llm_check"

/** `GET /api/memory/rule-checks`, `POST /api/memory/rule-checks/recompile` (src/memory/routes.py). */
class RuleChecksApi(private val container: AppContainer) {
    suspend fun list(): RuleCheckList = container.api.get("/api/memory/rule-checks").decode(RuleCheckList.serializer())

    suspend fun recompile(key: String): RuleCheck? =
        container.api.postJson("/api/memory/rule-checks/recompile", buildJsonObject { put("key", key) })
            .decode(RuleCheckOne.serializer()).rule
}

/** Compiled forms by line id (= [RuleLine.id]); reloaded when [key] changes; [recompile] updates one. */
class RuleChecksState(val byKey: Map<String, RuleCheck>, val recompile: (String) -> Unit, val note: String?)

@Composable
internal fun rememberRuleChecks(container: AppContainer, key: Any?): RuleChecksState {
    val api = remember(container) { RuleChecksApi(container) }
    var checks by remember { mutableStateOf<Map<String, RuleCheck>>(emptyMap()) }
    var note by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    LaunchedEffect(api, key) {
        attempt { api.list().rules }.onSuccess { list -> checks = list.associateBy { it.key }; note = null }
            .onFailure { note = it.userText() }
    }
    return RuleChecksState(checks, { k ->
        scope.launch {
            attempt { api.recompile(k) }
                .onSuccess { got -> if (got != null) checks = checks + (got.key to got) }
                .onFailure { note = it.userText() }
        }
    }, note)
}

/** One rule row's compiled form in words (read-only) + Recompile (web memory/ruleChecks.js `ruleCheckLine`). */
@Composable
internal fun RuleCheckRow(check: RuleCheck, onRecompile: () -> Unit) {
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Text(check.words, style = OutisText.meta,
            color = if (check.isChecked()) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.muted)
        GhostButton("Recompile", onRecompile, small = true)
    }
}
