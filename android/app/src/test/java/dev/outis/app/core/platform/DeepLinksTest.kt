package dev.outis.app.core.platform

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class DeepLinksTest {
    private val known = setOf("today", "tasks", "notes", "email", "library", "entities", "memory", "gallery",
        "skills", "research", "automations", "trust", "workspace", "settings", "projects", "vault", "theme", "archive", "running")

    private fun p(s: String, hosts: Set<String> = emptySet()) = DeepLinks.parse(s, known, hosts)

    @Test fun serverHostFilter() {
        assertEquals(DeepLink.Feature("tasks", "1"), p("https://outis-host.tail.ts.net:7011/#todo-1", setOf("outis-host.tail.ts.net")))
        assertNull(p("https://evil.example/#todo-1", setOf("outis-host.tail.ts.net")))
    }
}
