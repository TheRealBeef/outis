package dev.outis.app.core.platform

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.combinedClickable
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback

/**
 * Click + long-press with the long-press haptic (design §3.4). Features use this for rows whose
 * long-press opens an action sheet, so every long-press feels the same.
 */
@OptIn(ExperimentalFoundationApi::class)
fun Modifier.clickWithLongPress(onClick: () -> Unit, onLongPress: () -> Unit): Modifier = composed {
    val haptic = LocalHapticFeedback.current
    combinedClickable(
        onClick = onClick,
        onLongClick = {
            haptic.performHapticFeedback(HapticFeedbackType.LongPress)
            onLongPress()
        },
    )
}

/** One haptic tick (send, approve). */
@Composable
fun rememberHapticTick(): () -> Unit {
    val haptic = LocalHapticFeedback.current
    return { haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove) }
}
