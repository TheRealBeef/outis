package dev.outis.app.feature.chat.list

import androidx.compose.runtime.Immutable

/**
 * What one chat row reads from [ChatListUiState]. Rows take this instead of the whole state, so a list
 * change (selection, unread, a refresh) re-runs only rows whose flags or [ChatRow] changed.
 */
@Immutable
data class RowFlags(
    val selecting: Boolean,
    val checked: Boolean,
    val unread: Boolean,
    val selected: Boolean,
    /** The meta line names the folder (not under folder sort). */
    val showFolder: Boolean,
) {
    companion object {
        fun of(state: ChatListUiState, row: ChatRow, selectedId: String?) = RowFlags(
            selecting = state.selecting,
            checked = row.id in state.selection,
            unread = row.id in state.unread,
            selected = row.id == selectedId,
            showFolder = state.sort != ChatSort.FOLDER,
        )
    }
}
