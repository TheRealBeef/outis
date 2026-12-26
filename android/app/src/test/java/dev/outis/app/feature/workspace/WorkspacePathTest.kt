package dev.outis.app.feature.workspace

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class WorkspacePathTest {

    @Test fun refusesEscapes() {
        assertNull(WorkspacePath.normalize(".."))
        assertNull(WorkspacePath.normalize("Chats/../../etc"))
        assertNull(WorkspacePath.normalize("Chats/./a"))
        assertNull(WorkspacePath.normalize("..\\x"))
        assertNull(WorkspacePath.normalize("C:/Windows"))
        assertNull(WorkspacePath.normalize("Shared/.git/config"))
        assertNull(WorkspacePath.normalize("Shared/ a"))
        assertNull(WorkspacePath.normalize("Shared/a "))
        assertNull(WorkspacePath.normalize("Shared/a\u0000b"))
        assertNull(WorkspacePath.normalize("Shared/a\nb"))
    }

    @Test fun moveTargetsSkipOwnFolderAndInside() {
        val folders = listOf("A", "A/B", "C")
        assertEquals(listOf("", "A/B", "C"), WorkspacePath.moveTargets(folders, listOf("A/x.md")))
        assertEquals(listOf("C"), WorkspacePath.moveTargets(folders, listOf("A")))
        assertEquals(listOf("", "A", "A/B", "C"), WorkspacePath.moveTargets(folders, listOf("x.md", "A/B/y.md")))
    }
}
