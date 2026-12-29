package dev.outis.app.core.platform.events

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class EventRulesTest {
    @Test fun chatStreamFallbackNeverLeavesToolsImplicit() {
        val f = EventRequests.chatStreamApproval("s1", "ap1", Decision.ALLOW_ONCE, null)
        assertEquals("", f["message"])
        assertEquals("s1", f["session"])
        assertEquals("ap1", f["tool_approval_id"])
        assertEquals("approve_task", f["tool_approval_decision"])
        assertEquals("false", f["allow_bash"])
        assertEquals("false", f["allow_web_search"])
        assertTrue(f["client_runtime_context"]!!.contains("outis-android"))
        assertNull(f["tool_approval_reason"])
        val g = EventRequests.chatStreamApproval("s1", "ap1", Decision.DENY, "no", web = true, shell = true)
        assertEquals("true", g["allow_bash"])
        assertEquals("true", g["allow_web_search"])
        assertEquals("no", g["tool_approval_reason"])
    }
}
