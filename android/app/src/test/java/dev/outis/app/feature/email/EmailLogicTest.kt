package dev.outis.app.feature.email

import org.junit.Assert.assertEquals
import org.junit.Test

class QuotingTest {

    @Test fun replyAllExcludesMe() {
        val (to, cc) = Quoting.replyRecipients(
            Quoting.Mode.REPLY_ALL, "ann@x.org", "Me <me@y.org>, Bob <bob@z.org>", "carl@z.org", listOf("ME@y.org"),
        )
        assertEquals("ann@x.org", to)
        assertEquals("Bob <bob@z.org>, carl@z.org", cc)
    }
}

class ImagePolicyTest {
    private val remote = "https://tracker.example/p.gif"

    @Test fun remoteBlockedByDefault() {
        assertEquals(ImagePolicy.Decision.Block, ImagePolicy.decide(remote, remoteAllowed = false, inlineAllowed = true))
        assertEquals(ImagePolicy.Decision.Block, ImagePolicy.decide("http://x.org/a.png", remoteAllowed = false, inlineAllowed = true))
        assertEquals(ImagePolicy.Decision.PassThrough, ImagePolicy.decide(remote, remoteAllowed = true, inlineAllowed = false))
    }
}

class EmailTargetTest {

    @Test fun emailDocRoundTrip() {
        val m = OutgoingMail(null, "a@x.org", "c@x.org", "", "Hi", "Body\n---\nmore", "<m@x>", null, emptyList(), "7", "INBOX", null, null)
        val content = EmailDoc.build(m)
        assertEquals("To: a@x.org\nCc: c@x.org\nSubject: Hi\nIn-Reply-To: <m@x>\nX-Source-UID: 7\nX-Source-Folder: INBOX\n---\nBody\n---\nmore", content)
        val p = EmailDoc.parse(content)
        assertEquals("a@x.org", p.to); assertEquals("c@x.org", p.cc); assertEquals("Hi", p.subject)
        assertEquals("<m@x>", p.inReplyTo); assertEquals("7", p.sourceUid); assertEquals("Body\n---\nmore", p.body)
        assertEquals(EmailDoc.Parsed(body = "just text"), EmailDoc.parse("just text"))
        assertEquals(EmailTarget.DocDraft("d1"), EmailTarget.parse("doc:d1"))
    }
}
