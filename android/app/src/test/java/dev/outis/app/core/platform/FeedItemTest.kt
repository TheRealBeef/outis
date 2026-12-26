package dev.outis.app.core.platform

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class FeedItemTest {
    @Test fun approvalActionsNeedChatItemAndKind() {
        val base = """"source":"waiting_for_you","title":"Allow?","body":"bash","chat_id":"s1","item_id":"ap1""""
        assertTrue(FeedItem.parse("{$base,\"kind\":\"approval\"}")!!.isChatApproval)
        assertTrue(FeedItem.parse("{$base,\"action\":\"tool_approval\"}")!!.isChatApproval)
        assertFalse(FeedItem.parse("{$base}")!!.isChatApproval)
        assertFalse(FeedItem.parse("""{"source":"approvals","title":"x","body":"y","item_id":"a","kind":"approval"}""")!!.isChatApproval)
    }
}
