package dev.outis.app.feature.email

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.width
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.shell.FeatureEntry
import kotlinx.coroutines.launch

/**
 * Native Email.
 *
 * `ctx.arg` opens one message; formats (see [EmailTarget]):
 * - `email:<Message-ID>`: located with `GET /api/email/locate`;
 * - `<folder>:<uid>` (the web's `#email=<folder>:<uid>`): default account;
 * - `<account_id>::<folder>:<uid>`: that account.
 */
val emailFeature = FeatureEntry(
    key = "email",
    label = "Email",
    icon = EmailIcons.Mail,
    content = { ctx -> EmailRoot(ctx) },
)

@Composable
private fun EmailRoot(ctx: FeatureContext) {
    val appContext = LocalContext.current.applicationContext
    val vm: EmailViewModel = viewModel { EmailViewModel(ctx.container.api, appContext) }
    val snackHost = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    val serverUrl = ctx.account.serverUrl.orEmpty()

    vm.serverBase = serverUrl
    vm.openFeature = ctx.openFeature
    LaunchedEffect(ctx.arg) { vm.start(ctx.arg) }
    androidx.lifecycle.compose.LifecycleResumeEffect(vm) {
        vm.checkNewMail()
        onPauseOrDispose { }
    }
    LaunchedEffect(vm) {
        vm.snacks.collect { s ->
            scope.launch {
                val r = snackHost.showSnackbar(s.text, actionLabel = s.action, duration = if (s.action != null) SnackbarDuration.Long else SnackbarDuration.Short)
                if (r == SnackbarResult.ActionPerformed) s.onAction?.let(vm::runAction)
            }
        }
    }

    BackHandler(enabled = vm.stack.size > 1 || vm.selecting) {
        when {
            vm.selecting && vm.screen == EmailScreen.Inbox -> vm.selection.clear()
            else -> when (val s = vm.screen) {
                is EmailScreen.Compose -> vm.leaveCompose(s.state)
                else -> vm.pop()
            }
        }
    }

    BoxWithConstraints(Modifier.fillMaxSize()) {
        val wide = maxWidth >= 840.dp
        when (val s = vm.screen) {
            is EmailScreen.Compose -> ComposeScreen(vm, s.state, snackHost)
            EmailScreen.Settings -> EmailSettingsScreen(vm, snackHost, serverUrl) { vm.pop() }
            EmailScreen.Scheduled -> ScheduledScreen(vm, snackHost) { vm.pop() }
            EmailScreen.Unsubscribe -> UnsubscribeScreen(vm, snackHost) { vm.pop() }
            is EmailScreen.AccountForm -> AccountFormScreen(vm, s.id, snackHost, serverUrl) { vm.pop() }
            is EmailScreen.Reader -> if (wide) {
                TwoPane(vm, snackHost, serverUrl, ctx, s.item)
            } else {
                ReaderScreen(vm, s.item, snackHost, serverUrl, showBack = true) { vm.pop() }
            }
            EmailScreen.Inbox -> if (wide) TwoPane(vm, snackHost, serverUrl, ctx, null)
            else InboxScreen(vm, snackHost, serverUrl, ctx.onBack, null) { vm.push(EmailScreen.Reader(it)) }
        }
    }
}

/** Tablet / unfolded: list and reader side by side (840dp and wider). */
@Composable
private fun TwoPane(vm: EmailViewModel, snackHost: SnackbarHostState, serverUrl: String, ctx: FeatureContext, open: MailItem?) {
    Row(Modifier.fillMaxSize()) {
        Box(Modifier.width(380.dp).fillMaxHeight()) {
            InboxScreen(vm, snackHost, serverUrl, ctx.onBack, open?.key) { item ->
                if (vm.screen is EmailScreen.Reader) vm.pop()
                vm.push(EmailScreen.Reader(item))
            }
        }
        VerticalDivider()
        Box(Modifier.weight(1f).fillMaxHeight(), contentAlignment = Alignment.Center) {
            if (open != null) ReaderScreen(vm, open, remember { SnackbarHostState() }, serverUrl, showBack = false) { vm.pop() }
            else dev.outis.app.core.ui.components.EmptyState("Pick an email", icon = EmailIcons.Mail)
        }
    }
}
