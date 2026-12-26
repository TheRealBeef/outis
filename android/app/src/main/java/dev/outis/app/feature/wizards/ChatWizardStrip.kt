package dev.outis.app.feature.wizards

import dev.outis.app.core.ui.attempt
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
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
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import dev.outis.app.AppContainer
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * The chat wizard's progress chip above the composer (chatWizard.js:37-71 `_render`): "New skill · Step 3 of 4:
 * Draft"; its x ends the wizard (the chat stays). Re-read when the chat changes, after each turn and when a card
 * stops waiting (a saved draft card can end the wizard on the server, chatWizard.js:149-154).
 * The live preview is the chat's draft card ("Show in a sheet" opens it in a sheet: the phone's preview dock).
 */
@Composable
fun ChatWizardStrip(container: AppContainer, sessionId: String?, running: Boolean, cardPending: Boolean) {
    val api = remember(container) { WizardApi(container.api) }
    val scope = rememberCoroutineScope()
    var state by remember(sessionId) { mutableStateOf<ChatWizardState?>(null) }
    var ending by remember { mutableStateOf(false) }
    LaunchedEffect(sessionId, running, cardPending) {
        val sid = sessionId ?: run { state = null; return@LaunchedEffect }
        if (running) return@LaunchedEffect
        delay(300)
        if (ending) return@LaunchedEffect
        state = attempt { api.state(sid) }.getOrNull()
    }
    val st = state ?: return
    val sid = sessionId ?: return
    val title = st.title + (st.starterTitle?.let { " · $it" } ?: "")
    Row(Modifier.fillMaxWidth().padding(bottom = Space.xs), verticalAlignment = Alignment.CenterVertically) {
        Pill(
            title + " · " + WizardEngine.where(st.steps, st.index),
            modifier = Modifier.weight(1f, fill = false),
            variant = PillVariant.Input,
        )
        OutisIconButton(OutisIcons.Cross, contentDescription = "End the wizard", onClick = {
            ending = true
            state = null
            scope.launch {
                attempt { api.stop(sid) }.onFailure { dev.outis.app.feature.shell.ShellToasts.show("Could not end the wizard") }
                ending = false
            }
        })
    }
    Text(
        "The wizard reads your next message; the chat stays when you end it.",
        Modifier.padding(start = Space.xs, bottom = Space.xs),
        style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted, maxLines = 1, overflow = TextOverflow.Ellipsis,
    )
}
