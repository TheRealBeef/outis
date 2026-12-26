package dev.outis.app.feature.tasks

import androidx.compose.foundation.layout.Box
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.SwitchRow

/** per-task TickTick mirror (web tasks/detail.js `_mirrorHtml`; server src/tasks/write.py `set_mirror`). Shown
 * only while TickTick is connected: an Outis-only list's task gets "Mirror to TickTick" (+ the synced list it
 * lives in there; default Inbox), a synced list's task "Keep out of TickTick". Leaving TickTick deletes the copy
 * there, so it asks first. */
object TasksMirror {
    enum class Mode { Mirror, KeepOut }

    fun mode(item: TodoItem, lists: List<TodoList>, sync: SyncStatus?): Mode? {
        if (sync?.configured != true || item.isNote) return null
        val list = lists.firstOrNull { it.id == item.listId } ?: return null
        return if (list.localOnly) Mode.Mirror else Mode.KeepOut
    }

    /** Switch state: mirrored (Mirror) or kept out (KeepOut). */
    fun checked(item: TodoItem, mode: Mode): Boolean = if (mode == Mode.Mirror) item.mirror == true else item.mirror == false

    /** PATCH value of `mirror` for a switch flip. */
    fun value(mode: Mode, on: Boolean): String = when {
        mode == Mode.Mirror && on -> "on"
        mode == Mode.KeepOut && on -> "off"
        else -> "list"
    }

    /** The flip takes it out of TickTick (its copy there is deleted): confirm first. */
    fun leavesTickTick(item: TodoItem, mode: Mode, on: Boolean): Boolean =
        item.inTicktick && ((mode == Mode.Mirror && !on) || (mode == Mode.KeepOut && on))

    /** Synced lists a mirrored task can live in (`mirror_list`: list id, "" = Inbox). */
    fun targets(lists: List<TodoList>): List<TodoList> = lists.filter { !it.localOnly && !it.closed && it.kind != "note" }

    fun targetName(item: TodoItem, lists: List<TodoList>): String =
        lists.firstOrNull { it.id == item.mirrorList && !it.isInbox }?.name ?: "Inbox"

    const val CONFIRM = "This deletes its copy in TickTick (the task stays here)."
}

@Composable
internal fun MirrorRow(vm: TasksViewModel, item: TodoItem) {
    val mode = TasksMirror.mode(item, vm.lists, vm.sync) ?: return
    var ask by remember { mutableStateOf<String?>(null) }
    var menu by remember { mutableStateOf(false) }
    val checked = TasksMirror.checked(item, mode)
    SwitchRow(
        if (mode == TasksMirror.Mode.Mirror) "Mirror to TickTick" else "Keep out of TickTick", checked,
        onCheckedChange = { on ->
            val v = TasksMirror.value(mode, on)
            if (TasksMirror.leavesTickTick(item, mode, on)) ask = v else vm.patch(item.id, TasksApi.body("mirror" to v))
        },
        subtitle = if (mode == TasksMirror.Mode.Mirror && !checked) "Outis only: this list is not in TickTick"
            else if (mode == TasksMirror.Mode.KeepOut && checked) "Outis only: not in TickTick although its list syncs" else null,
        icon = if (mode == TasksMirror.Mode.Mirror) TasksIcons.Mirrored else TasksIcons.OutisOnly, divider = true,
    )
    if (mode == TasksMirror.Mode.Mirror && checked) Box {
        ListRow("TickTick list", icon = TasksIcons.ListIcon, meta = TasksMirror.targetName(item, vm.lists), chevron = true,
            divider = true, onClick = { menu = true })
        DropdownMenu(menu, onDismissRequest = { menu = false }) {
            TasksMirror.targets(vm.lists).forEach { l ->
                DropdownMenuItem(text = { Text(if (l.isInbox) "Inbox" else l.name) }, onClick = {
                    menu = false
                    vm.patch(item.id, TasksApi.body("mirror_list" to if (l.isInbox) "" else l.id))
                })
            }
        }
    }
    ask?.let { v ->
        OutisDialog(
            onDismiss = { ask = null },
            title = "Remove from TickTick",
            text = { Text(TasksMirror.CONFIRM, style = MaterialTheme.typography.bodyMedium) },
            confirmButton = { DangerButton("Remove from TickTick", onClick = { ask = null; vm.patch(item.id, TasksApi.body("mirror" to v)) }, small = true) },
            dismissButton = { GhostButton("Cancel", onClick = { ask = null }, small = true) },
        )
    }
}
