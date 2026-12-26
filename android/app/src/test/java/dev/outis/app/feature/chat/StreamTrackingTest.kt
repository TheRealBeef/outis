package dev.outis.app.feature.chat

import dev.outis.app.core.network.ChatForm
import dev.outis.app.core.network.ChatSend
import dev.outis.app.core.network.PlanState
import dev.outis.app.feature.chat.composer.SendInputs
import dev.outis.app.feature.chat.composer.ToolToggles
import dev.outis.app.feature.chat.composer.TurnFields
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

class StreamTrackingTest {

    // ── RunCursor (resume after + run_id) ───────────────────────────

    @Test fun aNewRunDropsTheOldSeq() {
        val c = RunCursor()
        c.started("r1"); c.seq("9")
        c.started("r2")
        assertEquals(null to null, c.resumeParams(true))
        assertEquals("r2", c.runId)
    }

    // ── stale reads and backoff ─────────────────────────────────────

    // ── VM-started sends use the composer's fields ──────────────────

    private fun composer(shell: Boolean, web: Boolean) = TurnFields.build(
        SendInputs(personaId = "coder", agentMode = true, planState = PlanState.AUTO, toggles = ToolToggles(web = web, shell = shell)),
    )

    @Test fun vmSendCarriesTheComposerToggles() {
        val f = ChatForm.build(ChatSend("s", "Continue", agentMode = true, fields = VmSendFields.merge(composer(shell = false, web = false)))).toMap()
        assertEquals("false", f["allow_bash"])
        assertEquals("false", f["allow_web_search"])
        assertEquals("persona:coder", f["preset_id"])
        // VM-started sends (Continue, resend, card answers) never send plan_state: the chat's stored one applies.
        assertFalse(f.containsKey("plan_state"))
    }

    // ── M2: heartbeat status ────────────────────────────────────────
}
