package dev.outis.app.feature.share

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.provider.OpenableColumns
import android.widget.Toast
import androidx.fragment.app.FragmentActivity
import androidx.compose.runtime.produceState
import dev.outis.app.core.ui.AppLockGate
import dev.outis.app.core.ui.LockOverlay
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.core.content.IntentCompat
import androidx.core.content.pm.ShortcutManagerCompat
import dev.outis.app.AppContainer
import dev.outis.app.MainActivity
import dev.outis.app.OutisApp
import dev.outis.app.R
import dev.outis.app.core.data.cache.CacheKeys
import dev.outis.app.core.platform.AppShortcuts
import dev.outis.app.core.platform.ComposerPrefill
import dev.outis.app.core.platform.DeepLink
import dev.outis.app.core.platform.DeepLinks
import dev.outis.app.core.platform.ServerFeatures
import dev.outis.app.core.ui.OutisTheme
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.SheetTitle
import dev.outis.app.feature.workspace.WorkspaceApi
import androidx.compose.foundation.border
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Share target (design §6): text, links, images and files from other apps. A sheet asks where it
 * goes: new chat, a recent chat (also offered as direct-share shortcuts), the wiki, Tasks or a
 * Workspace folder. Chats open with the composer filled ([ComposerPrefill]); nothing is sent by itself.
 * Through the alias "Save to Outis workspace" ([WorkspaceTargets.ALIAS], any file type) it opens on the folder picker.
 */
class ShareActivity : FragmentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val container = (application as OutisApp).container
        AppLockGate.watch(this, container)
        val shared = intent
        val directChat = AppShortcuts.chatIdFromShortcut(shared.getStringExtra(ShortcutManagerCompat.EXTRA_SHORTCUT_ID))
        val workspaceOnly = WorkspaceTargets.isAlias(shared.component?.className)
        setContent {
            OutisTheme {
                LockOverlay(this) {
                    val content by produceState<SharedContent?>(null) { value = withContext(Dispatchers.IO) { readShare(this@ShareActivity, shared) } }
                    content?.let { ShareSheet(container, it, directChat, workspaceOnly, onDone = { finish() }) }
                }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        AppLockGate.onResume(this, (application as OutisApp).container)
    }
}

internal fun readShare(context: Context, intent: Intent?): SharedContent {
    intent ?: return SharedContent(null, null, null, emptyList())
    val uris = when (intent.action) {
        Intent.ACTION_SEND_MULTIPLE ->
            IntentCompat.getParcelableArrayListExtra(intent, Intent.EXTRA_STREAM, Uri::class.java).orEmpty()
        Intent.ACTION_SEND -> listOfNotNull(IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java))
        else -> emptyList()
    }
    val files = uris.map { uri ->
        var name = uri.lastPathSegment?.substringAfterLast('/') ?: "file"
        var size: Long? = null
        attempt {
            context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { c ->
                if (c.moveToFirst()) {
                    c.getString(0)?.let { name = it }
                    if (!c.isNull(1)) size = c.getLong(1)
                }
            }
        }
        val mime = context.contentResolver.getType(uri) ?: intent.type ?: "application/octet-stream"
        SharedContent.SharedFile(uri.toString(), name, mime, size)
    }
    val text = intent.getCharSequenceExtra(Intent.EXTRA_TEXT)?.toString()
    val subject = intent.getStringExtra(Intent.EXTRA_SUBJECT) ?: intent.getStringExtra(Intent.EXTRA_TITLE)
    return SharedContent.of(subject, text, files)
}

private suspend fun readBytes(context: Context, files: List<SharedContent.SharedFile>): List<ShareBytes> = withContext(Dispatchers.IO) {
    files.map { f ->
        val bytes = context.contentResolver.openInputStream(Uri.parse(f.uri))?.use { it.readBytes() }
            ?: throw IllegalStateException("Can't read ${f.name}")
        ShareBytes(f.name, f.mime, bytes)
    }
}

@Composable
private fun ShareSheet(container: AppContainer, content: SharedContent, directChat: String?, workspaceOnly: Boolean, onDone: () -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf<String?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var recent by remember { mutableStateOf<List<AppShortcuts.RecentChat>>(emptyList()) }
    var signedIn by remember { mutableStateOf<Boolean?>(null) }
    var picking by remember { mutableStateOf(workspaceOnly) }
    var folders by remember { mutableStateOf<List<String>?>(null) }

    LaunchedEffect(Unit) {
        signedIn = container.store.account.first().isSignedIn
        if (signedIn != true) return@LaunchedEffect
        container.cache.get(CacheKeys.CHATS, CacheKeys.LIST)?.let { recent = AppShortcuts.parseRecent(it, 8) }
        attempt {
            val body = container.api.get("/api/sessions").bodyAsText()
            container.cache.put(CacheKeys.CHATS, CacheKeys.LIST, body)
            recent = AppShortcuts.parseRecent(body, 8)
        }
    }

    fun go(dest: ShareDestination) {
        if (busy != null) return
        SharedContent.limitError(content.files, anyType = dest is ShareDestination.Workspace)?.let { error = it; return }
        busy = when (dest) {
            ShareDestination.NewChat, is ShareDestination.ExistingChat -> "Opening the chat"
            ShareDestination.Wiki -> "Saving to the wiki"
            ShareDestination.Task -> "Adding the task"
            is ShareDestination.Workspace -> "Saving to ${WorkspaceTargets.display(dest.folder)}"
            ShareDestination.Library -> "Importing into the Library"
        }
        error = null
        scope.launch {
            val result = attempt { deliver(ctx, container, content, dest) }
            busy = null
            result.onSuccess { msg ->
                msg?.let { Toast.makeText(ctx, it, Toast.LENGTH_SHORT).show() }
                onDone()
            }.onFailure { error = it.userText("Couldn't share") }
        }
    }

    LaunchedEffect(picking, signedIn) {
        if (!picking || signedIn != true || folders != null) return@LaunchedEffect
        attempt { WorkspaceApi(container.api).tree().folders }
            .onSuccess { folders = WorkspaceTargets.order(it) }
            .onFailure { error = it.userText("Couldn't list the workspace folders") }
    }

    LaunchedEffect(directChat, signedIn) {
        if (directChat != null && signedIn == true) go(ShareDestination.ExistingChat(directChat, ""))
    }

    Box(
        Modifier.fillMaxSize().background(MaterialTheme.colorScheme.scrim.copy(alpha = 0.32f))
            .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null, onClick = onDone),
        contentAlignment = Alignment.BottomCenter,
    ) {
        Column(
            Modifier.fillMaxWidth().heightIn(max = 560.dp)
                .background(MaterialTheme.colorScheme.surface, OutisShapes.sheet)
                .border(Borders.width, MaterialTheme.colorScheme.border, OutisShapes.sheet)
                .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) {}
                .navigationBarsPadding().padding(vertical = Space.md),
        ) {
            SheetTitle(if (picking) "Save to Outis workspace" else "Share to Outis", subtitle = preview(content))
            busy?.let {
                LinearProgressIndicator(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm))
                Text(it, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(horizontal = Space.gutter))
            }
            error?.let { Banner(it, tone = BannerTone.Error, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)) }
            when {
                signedIn == false -> {
                    Text("Sign in to Outis first, then share again.", modifier = Modifier.padding(Space.gutter))
                    GhostButton("Open Outis", onClick = {
                        ctx.startActivity(Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); onDone()
                    }, modifier = Modifier.padding(horizontal = Space.gutter))
                }
                content.isEmpty -> EmptyState("Nothing to share")
                picking -> LazyColumn {
                    item {
                        if (!workspaceOnly) GhostButton("Other destinations", onClick = { picking = false; error = null },
                            modifier = Modifier.padding(horizontal = Space.gutter))
                    }
                    val list = folders
                    if (list == null) {
                        if (error == null) item { LinearProgressIndicator(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm)) }
                    } else item {
                        CardGroup(title = "Pick a folder") {
                            list.forEachIndexed { i, f ->
                                DestRow(R.drawable.ic_sc_folder, WorkspaceTargets.display(f), divider = i < list.lastIndex) {
                                    go(ShareDestination.Workspace(f))
                                }
                            }
                        }
                    }
                }
                else -> LazyColumn {
                    item {
                        CardGroup(title = null) {
                            DestRow(R.drawable.ic_sc_chat, "New chat", divider = true) { go(ShareDestination.NewChat) }
                            DestRow(R.drawable.ic_sc_note, "Save to wiki", divider = true) { go(ShareDestination.Wiki) }
                            DestRow(R.drawable.ic_sc_task, "Tasks", divider = true) { go(ShareDestination.Task) }
                            DestRow(R.drawable.ic_sc_note, "Library", divider = content.files.isNotEmpty() || !content.text.isNullOrBlank()) { go(ShareDestination.Library) }
                            if (content.files.isNotEmpty() || !content.text.isNullOrBlank()) {
                                DestRow(R.drawable.ic_sc_folder, "Workspace") { picking = true; error = null }
                            }
                        }
                    }
                    if (recent.isNotEmpty()) {
                        item {
                            CardGroup(title = "Recent chats") {
                                recent.forEachIndexed { i, c -> DestRow(R.drawable.ic_sc_chat, c.name, divider = i < recent.lastIndex) { go(ShareDestination.ExistingChat(c.id, c.name)) } }
                            }
                        }
                    }
                }
            }
        }
    }
}

private fun preview(c: SharedContent): String {
    val files = when (c.files.size) {
        0 -> null
        1 -> c.files[0].name
        else -> "${c.files.size} files"
    }
    return listOfNotNull(c.title(80).takeIf { files == null || c.text != null }, files).joinToString(" · ")
}

@Composable
private fun DestRow(icon: Int, label: String, divider: Boolean = false, onClick: () -> Unit) {
    ListRow(label, leading = { Icon(painterResource(icon), null, tint = MaterialTheme.colorScheme.accent) }, divider = divider, onClick = onClick)
}

/** Does the share; returns a toast line (or null). Throws with a readable message on failure. */
private suspend fun deliver(ctx: Context, c: AppContainer, content: SharedContent, dest: ShareDestination): String? {
    val api = ShareApi(c.api)
    val bytes = readBytes(ctx, content.files)
    return when (dest) {
        ShareDestination.NewChat, is ShareDestination.ExistingChat -> {
            val sid = (dest as? ShareDestination.ExistingChat)?.sessionId
            val ids = api.upload(bytes, sid)
            open(ctx, DeepLink.Chat(sid))
            if (ids.isNotEmpty()) ComposerPrefill.attachments.emit(sid to ids)
            ComposerPrefill.requests.emit(sid to content.bodyText())
            null
        }
        ShareDestination.Wiki -> {
            val features = c.shellPrefs.featuresNow().ifEmpty { ServerFeatures.refresh(c) }
            val page = if (ServerFeatures.SHARE_API in features) {
                api.shareToWiki(api.createShare(content, bytes))
            } else {
                val links = api.upload(bytes, null).zip(bytes).joinToString("\n") { (id, f) -> "- [${f.name}](/api/upload/$id)" }
                api.createPage(content.title(), listOf(content.bodyText(), links).filter { it.isNotBlank() }.joinToString("\n\n"))
            }
            if (page != null) open(ctx, DeepLink.Feature("notes", page))
            "Saved to the wiki"
        }
        ShareDestination.Task -> {
            val links = api.upload(bytes, null).zip(bytes).joinToString("\n") { (id, f) -> "[${f.name}](/api/upload/$id)" }
            val body = listOf(content.bodyText().takeIf { it != content.title() }.orEmpty(), links).filter { it.isNotBlank() }.joinToString("\n\n")
            api.createTask(content.title(), body)
            "Task added"
        }
        is ShareDestination.Workspace -> {
            val files = bytes.ifEmpty { listOf(ShareBytes(WorkspaceTargets.textFileName(), "text/markdown", content.bodyText().toByteArray())) }
            api.toWorkspace(files, dest.folder)
            "Saved to ${WorkspaceTargets.display(dest.folder)}"
        }
        ShareDestination.Library -> {
            val id = api.toLibrary(content, bytes)
            if (id != null) open(ctx, DeepLink.Feature("library", id))
            "Imported into the Library"
        }
    }
}

private fun open(ctx: Context, link: DeepLink) {
    ctx.startActivity(
        Intent(Intent.ACTION_VIEW, Uri.parse(DeepLinks.build(link)), ctx, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP),
    )
}
