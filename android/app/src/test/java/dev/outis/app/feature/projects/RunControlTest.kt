package dev.outis.app.feature.projects

import dev.outis.app.core.network.OutisJson
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Fixtures shaped like src/projects/guided.py `control`. */
class RunControlTest {
    private fun ctl(json: String) = OutisJson.decodeFromString(RunControl.serializer(), json)

    private val paused = ctl("""{"state":"paused","reason":"user","label":"Paused","detail":"","action":{"kind":"resume","label":"Continue"},"can_stop":true}""")
    private val ended = ctl("""{"state":"ended","reason":"stopped","label":"Ended · stopped by you","detail":"",
        "action":{"kind":"restart","label":"Restart"},"can_stop":false,"since":null,"secondary":[]}""")
    private val running = ctl("""{"state":"running","reason":"","label":"Running","action":{"kind":"pause","label":"Pause"},"can_stop":true}""")

    @Test fun composerKeepsTheTextOnlyForAnEndedRun() {
        assertTrue(RunSend.holds(ended, "go on"))
        assertFalse(RunSend.holds(ended, "  "))
        assertFalse(RunSend.holds(paused, "go on"))
        assertFalse(RunSend.holds(running, "hi"))
        assertFalse(RunSend.holds(null, "hi"))
    }
}
