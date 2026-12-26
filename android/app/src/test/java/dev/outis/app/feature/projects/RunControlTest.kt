package dev.outis.app.feature.projects

import dev.outis.app.core.network.OutisJson
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Fixtures shaped like src/agent/lead/control.py `run_control`. */
class RunControlTest {
    private fun ctl(json: String) = OutisJson.decodeFromString(RunControl.serializer(), json)

    private val limit = ctl("""{"state":"paused","reason":"limit","label":"Paused · turns limit reached","detail":"400 of 400 turns used",
        "action":{"kind":"reset","label":"Reset & resume"},"can_stop":true,"since":"2026-11-14T10:00:00Z",
        "limit":{"which":"turns","used":400,"limit":400}}""")
    private val host = ctl("""{"state":"paused","reason":"host","label":"Paused · model host unavailable",
        "detail":"Resumes by itself when the model host answers again.","action":{"kind":"resume","label":"Resume"},"can_stop":true,"auto_resume":true}""")
    private val ended = ctl("""{"state":"ended","reason":"goal_met","label":"Ended · goal met","detail":"",
        "action":{"kind":"hand_off","label":"Hand off again"},"can_stop":false,"since":null,"secondary":[{"kind":"restart","label":"Restart"}]}""")
    private val running = ctl("""{"state":"running","reason":"","label":"Running","action":{"kind":"pause","label":"Pause"},"can_stop":true}""")
    private val waiting = ctl("""{"state":"waiting","reason":"question","label":"Waiting on you","detail":"Which folder?",
        "action":{"kind":"answer","label":"Answer","question":"q1","tab":"review"},"can_stop":true}""")
    private val start = ctl("""{"state":"waiting","reason":"start","label":"Waiting on you","action":{"kind":"start","label":"Start"},"can_stop":true}""")

    @Test fun composerKeepsTheTextUntilAHeldSendGoesOut() {
        assertTrue(SendChoice.holds("lead", limit, "go on"))
        assertTrue(SendChoice.holds("lead", ended, "new goal"))
        assertFalse(SendChoice.holds("lead", limit, "  "))
        assertFalse(SendChoice.holds("lead", running, "hi"))
        assertFalse(SendChoice.holds("worker", limit, "hi"))
        assertTrue(SendChoice.clearsComposer(held = true, outcome = SendOutcome.Sent))
        assertFalse(SendChoice.clearsComposer(held = true, outcome = SendOutcome.Cancelled))
        assertFalse(SendChoice.clearsComposer(held = true, outcome = SendOutcome.Failed))
        assertFalse(SendChoice.clearsComposer(held = false, outcome = SendOutcome.Sent))
    }
}
