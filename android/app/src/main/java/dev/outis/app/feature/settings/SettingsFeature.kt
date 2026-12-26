package dev.outis.app.feature.settings

import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.feature.shell.FeatureEntry

/**
 * Settings (More > Settings): App, Account, Theme and every server settings page.
 * `arg` opens a page directly: "app", "account", "theme" or a server section id.
 */
val settingsFeature = FeatureEntry(
    key = "settings",
    label = "Settings",
    icon = OutisIcons.Settings,
    content = { ctx -> SettingsHome(ctx.container, ctx.account, onBack = ctx.onBack, startAt = ctx.arg, openFeature = ctx.openFeature) },
)
