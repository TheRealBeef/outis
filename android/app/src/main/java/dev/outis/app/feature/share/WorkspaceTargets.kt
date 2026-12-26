package dev.outis.app.feature.share

import dev.outis.app.feature.workspace.WorkspacePath

/**
 * "Save to Outis workspace" (share target alias `.feature.share.SaveToWorkspace`): the folder list of the
 * picker and the file a text-only share becomes. Pure, unit-tested on the JVM.
 */
object WorkspaceTargets {
    /** The share sheet's alias for the workspace (AndroidManifest `activity-alias`). */
    const val ALIAS = "dev.outis.app.feature.share.SaveToWorkspace"

    /** Default folder (src/constants.py SHARED_WORKSPACE_FOLDER). */
    const val SHARED = "Shared"

    private const val MOUNT = "/workspace"

    /** True when the share came in through the workspace alias. */
    fun isAlias(className: String?): Boolean = className == ALIAS || className?.endsWith(".SaveToWorkspace") == true

    /** Shared first, then the root, then every other folder by name (case-insensitive); bad paths dropped. */
    fun order(folders: List<String>): List<String> {
        val rest = folders.mapNotNull { WorkspacePath.normalize(it) }
            .filter { it.isNotEmpty() && it != SHARED }
            .distinct()
            .sortedWith(String.CASE_INSENSITIVE_ORDER)
        return listOf(SHARED, "") + rest
    }

    /** Agent path the user knows: `/workspace`, `/workspace/Shared`. */
    fun display(folder: String): String = if (folder.isEmpty()) MOUNT else "$MOUNT/$folder"

    /** File name for a text-only share: `shared-<yyyyMMdd-HHmmss>.md`. */
    fun textFileName(now: java.time.LocalDateTime = java.time.LocalDateTime.now()): String =
        "shared-" + now.format(java.time.format.DateTimeFormatter.ofPattern("yyyyMMdd-HHmmss")) + ".md"
}
