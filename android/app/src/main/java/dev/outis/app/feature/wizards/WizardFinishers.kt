package dev.outis.app.feature.wizards

import dev.outis.app.core.network.jsonOrEmpty
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.userText
import android.content.Context
import dev.outis.app.AppContainer
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsText
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/**
 * The finish payloads of each wizard, as static/js/settings/wizards/finishers.js builds them (pure, for the JVM tests).
 * Each function cites the finisher it mirrors.
 */
object WizardPayloads {
    /** The wizard's provider option -> its preset (GET /api/app/spec `email.presets`, `wizard` = option label). */
    fun emailPreset(provider: String): dev.outis.app.core.network.AppSpec.EmailPreset? =
        dev.outis.app.core.network.AppSpecs.current.emailPresets.firstOrNull { it.wizard == provider }

    private fun t(a: Answers, k: String) = WizardEngine.text(a[k])

    /** finishers.js:307-314 `persona`: `POST /api/personas` (src/chat/routes/presets.py:145, PersonaEditRequest). */
    fun persona(a: Answers): JsonObject {
        val tone = t(a, "tone")
        val instructions = listOf(if (tone.isNotEmpty()) "Tone: ${tone.lowercase()}." else "", t(a, "instructions")).filter { it.isNotEmpty() }.joinToString("\n")
        return buildJsonObject {
            put("name", t(a, "name"))
            put("description", t(a, "description"))
            put("intro", t(a, "intro"))
            put("instructions", instructions)
            put("mode", if (t(a, "mode").lowercase() == "chat") "chat" else "agent")
            put("plan_default", t(a, "plan") == "Yes")
        }
    }

    /** finishers.js:324-333 `research_project`: `POST /api/research/projects {question, spec, title?}`. */
    fun research(def: WizardDef, a: Answers): JsonObject = buildJsonObject {
        put("question", t(a, "question"))
        put("spec", buildJsonObject {
            WizardEngine.optionValue(def, "format", t(a, "format"))?.let { put("format", it) }
            WizardEngine.optionValue(def, "depth", t(a, "depth"))?.let { put("depth", it) }
            if (t(a, "sources").isNotEmpty()) put("sources", t(a, "sources").lowercase())
        })
        if (t(a, "title").isNotEmpty()) put("title", t(a, "title"))
    }

    /**
     * finishers.js:415-428 `email_account`: the account body for `POST /api/email/accounts/test` and
     * `POST /api/email/accounts` (src/mail/routes/). The password is both IMAP and SMTP's.
     */
    fun emailAccount(a: Answers): JsonObject {
        val preset = emailPreset(t(a, "provider"))
        val address = t(a, "address")
        val password = (a["password"] as? JsonPrimitive)?.content.orEmpty()
        if (address.isEmpty()) throw WizardError("Which address? Go back and fill it in.")
        if (password.isEmpty()) throw WizardError("The password is missing (it is not kept across a reload). Go back and enter it.")
        val imapHost = preset?.imapHost ?: t(a, "imap_host")
        if (imapHost.isEmpty()) throw WizardError("Which IMAP server? Go back and fill it in.")
        return buildJsonObject {
            put("name", t(a, "name").ifEmpty { address })
            put("from_address", address)
            put("display_name", t(a, "display_name"))
            put("imap_user", address)
            put("smtp_user", address)
            put("imap_password", password)
            put("smtp_password", password)
            put("imap_port", preset?.imapPort ?: 993)
            put("smtp_port", preset?.smtpPort ?: 465)
            put("imap_host", imapHost)
            put("smtp_host", preset?.smtpHost ?: t(a, "smtp_host"))
            if (preset != null) { put("imap_starttls", preset.imapStartTls); put("smtp_security", preset.smtpSecurity) }
        }
    }

    /** finishers.js:441-445: why the connection test failed, or null when it passed. */
    fun emailTestFailure(test: JsonObject): String? {
        if (WizardJson.b(test, "ok")) return null
        val why = mutableListOf<String>()
        WizardJson.o(test["imap"])?.takeIf { !WizardJson.b(it, "ok") }?.let { why += "incoming (IMAP): " + (WizardJson.s(it, "error") ?: "no answer") }
        WizardJson.o(test["smtp"])?.takeIf { !WizardJson.b(it, "ok") }?.let { why += "outgoing (SMTP): " + (WizardJson.s(it, "error") ?: "no answer") }
        return "The connection test failed${if (why.isNotEmpty()) " - " + why.joinToString("; ") else ""}. Nothing was saved; go back to fix it."
    }

    /** finishers.js:381-396 `mcp_server`: the `POST /api/mcp/servers` form (src/mcp_host/routes.py:244). */
    fun mcpServer(a: Answers): Map<String, String> {
        val tr = t(a, "transport")
        val transport = when { tr.startsWith("HTTP") -> "http"; tr.startsWith("SSE") -> "sse"; else -> "stdio" }
        val out = linkedMapOf("name" to t(a, "name"), "transport" to transport)
        if (transport == "stdio") {
            val parts = t(a, "command").split(Regex("\\s+")).filter { it.isNotEmpty() }
            if (parts.isEmpty()) throw WizardError("Which command? Go back and fill it in.")
            out["command"] = parts[0]
            out["args"] = JsonArray(parts.drop(1).map(::JsonPrimitive)).toString()
        } else {
            if (t(a, "url").isEmpty()) throw WizardError("Which address? Go back and fill it in.")
            out["url"] = t(a, "url")
            if (t(a, "token").isNotEmpty()) out["token"] = t(a, "token")
        }
        return out
    }

    /** finishers.js:401-409: the MCP done screen's title and message. */
    fun mcpOutcome(out: JsonObject): Pair<String, String> {
        val name = WizardJson.s(out, "name").orEmpty()
        val needs = WizardJson.b(out, "needs_oauth") || WizardJson.b(out, "needs_auth")
        val connected = WizardJson.b(out, "connected")
        val title = if (needs || !connected) "Added, not connected yet" else "Tool server connected"
        val err = WizardJson.s(out, "error")
        val msg = when {
            needs -> "\"$name\" needs you to sign in: open it in Settings > Integrations."
            connected -> "\"$name\" is connected with ${WizardJson.s(out, "tool_count") ?: "0"} tools. Turn them on or off on Agent Tools."
            else -> "\"$name\" did not connect${if (!err.isNullOrEmpty()) ": $err" else ""}. Check it in Settings > Integrations."
        }
        return title to msg
    }

    /** finishers.js:535-540: the TickTick interval ("Manual only" = 0, "2 min" = 2; null = not a number). */
    fun ticktickMinutes(a: Answers): Int? {
        val v = t(a, "interval")
        if (Regex("^manual", RegexOption.IGNORE_CASE).containsMatchIn(v)) return 0
        return Regex("^\\s*(\\d+)").find(v)?.groupValues?.get(1)?.toIntOrNull()?.coerceIn(0, 1440)
    }
}

/** The finish handlers (finishers.js `FINISHERS`), calling the same endpoints. */
class WizardFinishers(private val container: AppContainer, private val context: Context) {
    private val api get() = container.api
    private val wapi = WizardApi(container.api)

    /** The handler named by the definition's `finish.handler` (src/settings/wizards.FINISH_HANDLERS). */
    suspend fun finish(def: WizardDef, answers: Answers): WizardOutcome = when (def.finishHandler) {
        "chat" -> chat(def.id, def.title, WizardEngine.fillKickoff(def.kickoff, answers), answers)
        "automation_chat" -> chat("automation", "New automation", WizardEngine.fillKickoff(def.kickoff, answers), null)
        "persona" -> persona(answers)
        "research_project" -> research(def, answers)
        "mcp_server" -> mcpServer(answers)
        "email_account" -> emailAccount(answers)
        "ticktick" -> ticktick(answers)
        "none" -> WizardOutcome()
        else -> throw WizardError("This cannot finish here.")
    }

    /**
     * finishers.js:294-305 `chat` / `automation_chat` -> chatWizard.js:120-145 `startChatWizard`: a new chat with
     * the default model, `POST /api/wizards/state`, then the kickoff is sent there ([ChatKickoff]).
     */
    suspend fun chat(wizardId: String, title: String, text: String, answers: Answers?): WizardOutcome {
        val created = try {
            api.createSession(title, api.defaultChat())
        } catch (e: Exception) {
            if (e is kotlinx.coroutines.CancellationException) throw e
            throw WizardError("The chat could not be started. " + errorText(e))
        }
        try {
            wapi.start(created.id, wizardId, answers)
        } catch (e: Exception) {
            if (e is kotlinx.coroutines.CancellationException) throw e
            throw WizardError("Could not start the wizard. " + errorText(e))
        }
        ChatKickoff.post(created.id, text.trim().ifEmpty { KICKOFF })
        return WizardOutcome(message = "", after = WizardAfter.Chat(created.id))
    }

    private suspend fun persona(a: Answers): WizardOutcome {
        val out = api.postJson("/api/personas", WizardPayloads.persona(a)).jsonOrEmpty()
        val id = WizardJson.s(WizardJson.o(out["persona"]), "id")
        return WizardOutcome(
            title = "Persona created",
            message = "\"${WizardEngine.text(a["name"])}\" is in the persona chooser. Open it to fine-tune its tools, model and greeting.",
            afterLabel = "Open persona",
            after = WizardAfter.Persona(id),
        )
    }

    private suspend fun research(def: WizardDef, a: Answers): WizardOutcome {
        val out = api.postJson("/api/research/projects", WizardPayloads.research(def, a)).jsonOrEmpty()
        val id = WizardJson.s(out, "id")
        return WizardOutcome(
            title = "Research started",
            message = "The run has started; it keeps going when you close this. Progress and the report are in Research.",
            afterLabel = "Open research",
            after = WizardAfter.Feature("research", id?.let { "topic:$it" }),
        )
    }

    private suspend fun mcpServer(a: Answers): WizardOutcome {
        val out = api.postMultipart("/api/mcp/servers", WizardPayloads.mcpServer(a)).jsonOrEmpty()
        val (title, msg) = WizardPayloads.mcpOutcome(out)
        return WizardOutcome(title, msg, "Open Integrations", WizardAfter.Feature("settings", "integrations"))
    }

    /** finishers.js:415-464: test IMAP and SMTP, add it turned on; a failed test offers "Save it turned off". */
    private suspend fun emailAccount(a: Answers): WizardOutcome {
        val body = WizardPayloads.emailAccount(a)
        val address = WizardEngine.text(a["address"])
        suspend fun add(enabled: Boolean) {
            val out = api.postJson("/api/email/accounts", JsonObject(body + ("enabled" to JsonPrimitive(enabled)))).jsonOrEmpty()
            if ((out["ok"] as? JsonPrimitive)?.content == "false") throw WizardError(WizardJson.s(out, "error") ?: "The account was not added.")
        }
        val test = try {
            api.postJson("/api/email/accounts/test", body).jsonOrEmpty()
        } catch (e: Exception) {
            if (e is kotlinx.coroutines.CancellationException) throw e
            buildJsonObject { put("ok", false); put("imap", buildJsonObject { put("ok", false); put("error", errorText(e)) }) }
        }
        WizardPayloads.emailTestFailure(test)?.let { why ->
            throw WizardError(why, listOf(WizardAction("Save it turned off") {
                add(false)
                WizardOutcome(
                    "Saved, turned off",
                    "The account is saved but off. Fix it in Settings > Integrations, test it there, then turn it on.",
                    "Open Integrations", WizardAfter.Feature("settings", "integrations"),
                )
            }))
        }
        add(true)
        return WizardOutcome(
            "Email connected",
            "$address answered on both incoming and outgoing mail and is turned on.",
            "Open Email settings", WizardAfter.Feature("settings", "email"),
        )
    }

    /** finishers.js:532-551: `POST /api/integrations/ticktick/token` (first sync), then `POST /api/integrations/ticktick/settings`. */
    private suspend fun ticktick(a: Answers): WizardOutcome {
        api.postJson("/api/integrations/ticktick/token", buildJsonObject { put("token", WizardEngine.text(a["token"])) })
        var note = ""
        WizardPayloads.ticktickMinutes(a)?.let { m ->
            try {
                api.postJson("/api/integrations/ticktick/settings", buildJsonObject { put("interval_minutes", m) })
            } catch (e: Exception) {
                if (e is kotlinx.coroutines.CancellationException) throw e
                note = " The sync interval was not saved (${errorText(e)}); set it on Settings > Integrations > TickTick."
            }
        }
        return WizardOutcome("TickTick connected", "The first sync ran; your lists are in Tasks.$note", "Open Tasks", WizardAfter.Feature("tasks"))
    }

    companion object {
        /** chatWizard.js:17: the kickoff when there is no text. */
        const val KICKOFF = "I want to set up a new automation. Walk me through it."

        fun errorText(e: Throwable): String = e.userText()
    }
}

/**
 * The kickoff a chat wizard sends in its new chat (chatWizard.js:143 `sendKeepingDraft(text)`): the runner posts
 * it, the chat composer of that chat sends it once it is shown ([take]). Consume-once like ChatNav.
 */
object ChatKickoff {
    /** [goal]: sent with Goal mode on. */
    data class Kickoff(val sessionId: String, val text: String, val goal: Boolean = false)

    private val _pending = kotlinx.coroutines.flow.MutableStateFlow<Kickoff?>(null)
    val pending: kotlinx.coroutines.flow.StateFlow<Kickoff?> = _pending

    fun post(sessionId: String, text: String, goal: Boolean = false) { _pending.value = Kickoff(sessionId, text, goal) }

    /** What waits for [sessionId], taken (null when none). */
    fun take(sessionId: String): Kickoff? {
        val p = _pending.value ?: return null
        if (p.sessionId != sessionId) return null
        return if (_pending.compareAndSet(p, null)) p else null
    }
}

/** The kind-less answer value of a typed question (used by the runner and tests). */
internal fun answerOf(values: List<String>, multi: Boolean): JsonElement =
    if (multi) JsonArray(values.map(::JsonPrimitive)) else JsonPrimitive(values.firstOrNull().orEmpty())
