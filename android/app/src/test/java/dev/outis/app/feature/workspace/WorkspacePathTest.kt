package dev.outis.app.feature.workspace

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
}
