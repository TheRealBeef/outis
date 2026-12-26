package dev.outis.app.e2e

import androidx.test.uiautomator.By
import androidx.test.uiautomator.Direction
import androidx.test.uiautomator.BySelector
import androidx.test.uiautomator.UiObject2
import androidx.test.uiautomator.Until
import dev.outis.app.OutisApp
import dev.outis.app.core.platform.ServerFeatures
import dev.outis.app.core.platform.events.AppEvent
import dev.outis.app.core.platform.events.ConnectionState
import dev.outis.app.core.platform.events.LiveEvents
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put
import org.junit.After
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.util.concurrent.atomic.AtomicReference
import java.util.regex.Pattern

/** The app's own connection to Outis: a server-side notification shows in the shade, inline Reply starts a turn,
 * and Allow once on an approval resumes it. Parts that need the new server routes are skipped (assumption) when
 * `/api/version` lacks the feature flag. API calls go through the app's own container (the instrumentation runs
 * in the app's process, device token). */
class EventsTest : E2eTest() {
    private val c get() = (targetContext.applicationContext as OutisApp).container
    private val scope = CoroutineScope(Dispatchers.IO)
    private val systemUi: Pattern = Pattern.compile("com\\.android\\.systemui")

    @After
    fun closeShade() {
        device.pressBack()
        device.pressHome()
    }

    private fun features(): Set<String> = runBlocking { c.api.serverFeatures(refresh = true) }

    private fun assumeFeatures(vararg f: String) {
        val have = features()
        f.forEach { assumeTrue("server lacks feature '$it' (events contract not deployed)", it in have) }
    }

    /** Waits until the events connection says Connected. */
    private fun awaitConnected() {
        val ok = runBlocking { withTimeoutOrNull(LONG) { LiveEvents.state.first { it is ConnectionState.Connected } } }
        check(ok != null) { "events connection not up: ${LiveEvents.state.value}" }
    }

    private fun json(text: String): JsonObject = dev.outis.app.core.network.OutisJson.parseToJsonElement(text) as JsonObject

    private fun automationId(): String = runBlocking {
        val automations = json(c.api.get("/api/automations").bodyAsText())["automations"] as JsonArray
        automations.mapNotNull { it as? JsonObject }.firstOrNull { (it["name"] as? JsonPrimitive)?.contentOrNull == "E2E Automation" }
            ?.let { (it["id"] as JsonPrimitive).content } ?: error("seeded automation missing")
    }

    /** Records the first chat-related live event, so a test learns the chat the server used. */
    private fun recordChat(): AtomicReference<String?> {
        val ref = AtomicReference<String?>(null)
        scope.launch { ref.set(LiveEvents.messages.first { it.chat != null }.chat) }
        return ref
    }

    private fun shadeObject(sel: BySelector, timeoutMs: Long = LONG): UiObject2? = device.wait(Until.findObject(sel), timeoutMs)

    private fun historyText(chatId: String): String = runBlocking { c.api.get("/api/history/$chatId", mapOf("limit" to 50)).bodyAsText() }

    private fun waitHistory(chatId: String, needle: String, timeoutMs: Long = 90_000): Boolean {
        val end = System.currentTimeMillis() + timeoutMs
        while (System.currentTimeMillis() < end) {
            if (runCatching { historyText(chatId) }.getOrDefault("").contains(needle)) return true
            Thread.sleep(1_000)
        }
        return false
    }

    private fun triggerAutomation(): AtomicReference<String?> {
        val chat = recordChat()
        runBlocking { c.api.postJson("/api/automations/${automationId()}/run?force=true") }
        return chat
    }

    @Test
    fun serverNotificationShowsInShade() {
        assumeFeatures(ServerFeatures.EVENTS_STREAM)
        awaitConnected()
        device.pressHome()
        triggerAutomation()
        device.openNotification()
        val n = shadeObject(By.pkg(systemUi).text(Pattern.compile(".*(E2E Automation|Fake model reply).*", Pattern.DOTALL)), 90_000)
        shot("shade")
        check(n != null) { "no Outis notification in the shade" }
    }

    @Test
    fun inlineReplyStartsATurn() {
        assumeFeatures(ServerFeatures.EVENTS_STREAM, ServerFeatures.CHAT_REPLY)
        awaitConnected()
        device.pressHome()
        val chat = triggerAutomation()
        device.openNotification()
        val reply = shadeObject(By.pkg(systemUi).text(Pattern.compile("Reply|REPLY")), 90_000)
        shot("message-notification")
        check(reply != null) { "no Reply action on the message notification" }
        reply.click()
        val field = shadeObject(By.pkg(systemUi).clazz("android.widget.EditText"), SHORT) ?: error("reply field did not open")
        field.text = "hello"
        shot("reply-typed")
        (device.findObject(By.pkg(systemUi).desc(Pattern.compile("Send|send"))) ?: error("no Send button")).click()
        val chatId = chat.get()
        assumeTrue("no chat-bound event seen; cannot check the turn", chatId != null)
        check(waitHistory(chatId!!, "Hello from the")) { "the reply did not start a turn in $chatId" }
        shot("after-reply")
    }

    @Test
    fun approvalAllowOnceResumesTheTurn() {
        assumeFeatures(ServerFeatures.EVENTS_STREAM, ServerFeatures.CHAT_REPLY, ServerFeatures.APPROVAL_DECIDE)
        awaitConnected()
        val sid = runBlocking { c.api.createSession("E2E approval via notification", c.api.defaultChat()).id }
        device.pressHome()
        runBlocking { c.api.postJson("/api/chat/$sid/reply", buildJsonObject { put("text", "approve") }) }
        val waitingEvent = runBlocking { withTimeoutOrNull(90_000) { LiveEvents.messages.first { it is AppEvent.Approval && it.chat == sid } } }
        device.openNotification()
        var allow = shadeObject(By.pkg(systemUi).text(Pattern.compile("Allow once|ALLOW ONCE")), SHORT)
        if (allow == null) {
            shadeObject(By.pkg(systemUi).text(Pattern.compile(".*E2E approval via notification.*")), 60_000)
                ?.swipe(Direction.DOWN, 0.8f)
            allow = shadeObject(By.pkg(systemUi).text(Pattern.compile("Allow once|ALLOW ONCE")), SHORT)
        }
        shot("approval-notification")
        check(allow != null) { "no 'Allow once' on the approval notification (event: $waitingEvent)" }
        allow.click()
        dismissSystemDialogs()
        check(waitHistory(sid, "Added [E2E approved task]")) { "Allow once did not resume the turn" }
        shot("approval-resolved")
    }
}
