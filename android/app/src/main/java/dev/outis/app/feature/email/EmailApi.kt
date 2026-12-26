package dev.outis.app.feature.email

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.network.StreamEvent
import io.ktor.client.call.body
import io.ktor.client.statement.readRawBytes
import io.ktor.http.HttpMethod
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.mapNotNull
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.put

/** What the composer sends to `/send`, `/draft` and `/schedule`. */
data class OutgoingMail(
    val accountId: String?,
    val to: String,
    val cc: String,
    val bcc: String,
    val subject: String,
    /** Markdown; the server renders the html part from it (`body_html` absent, src/mail/route_helpers.py:2113-2116). */
    val body: String,
    val inReplyTo: String?,
    val references: String?,
    val attachments: List<String>,
    val sourceUid: String?,
    val sourceFolder: String?,
    val draftUid: String?,
    val draftFolder: String?,
)

/** AI reply stream: partial text frames, then the result. */
sealed interface AiReplyEvent {
    data class Partial(val text: String) : AiReplyEvent
    data class Done(val result: AiReplyResult) : AiReplyEvent
    data class Failed(val message: String) : AiReplyEvent
}

/** Endpoint calls for Email. All paths are under `/api/email` (src/mail/routes.py:1933). */
class EmailApi(private val api: OutisApi) {

    private fun loc(folder: String, accountId: String?, extra: Map<String, Any?> = emptyMap()): Map<String, Any?> =
        mapOf("folder" to folder, "account_id" to accountId?.ifBlank { null }) + extra

    /** `GET /api/email/accounts` (src/mail/routes.py:7222). */
    suspend fun accounts(): AccountsResponse = api.get("/api/email/accounts").decode()

    /** `GET /api/email/folders` (src/mail/routes.py:5283). */
    suspend fun folders(accountId: String?): FoldersResponse =
        api.get("/api/email/folders", mapOf("account_id" to accountId?.ifBlank { null })).decode()

    /** `GET /api/email/list` (src/mail/routes.py:2998-3094). The web pages by 100 (mail/index.js:1191). */
    suspend fun list(folder: String, accountId: String?, filter: String, offset: Int, limit: Int = PAGE, refresh: Boolean = false,
                     options: SearchOptions = SearchOptions()): EmailListResponse =
        api.get(
            "/api/email/list",
            loc(folder, accountId, mapOf("filter" to filter, "offset" to offset, "limit" to limit, "refresh" to if (refresh) 1 else null) + options.params()),
        ).decode()

    /** `GET /api/email/search` (src/mail/routes.py:3667): subject, from and body; `scope=all` widens to All Mail. */
    suspend fun search(q: String, folder: String, accountId: String?, limit: Int = PAGE): EmailListResponse =
        api.get("/api/email/search", loc(folder, accountId, mapOf("q" to q, "limit" to limit, "scope" to "all"))).decode()

    /** `GET /api/email/unread-state` (src/mail/routes.py:3096). */
    suspend fun unreadState(accountId: String?, folder: String = "INBOX"): UnreadState =
        api.get("/api/email/unread-state", loc(folder, accountId)).decode()

    /** `GET /api/email/read/{uid}` (src/mail/routes.py:4127); marks seen by default. */
    suspend fun read(uid: String, folder: String, accountId: String?, full: Boolean = false): ReadEmail =
        api.get("/api/email/read/$uid", loc(folder, accountId, mapOf("full" to if (full) "true" else null))).decode()

    /** `GET /api/email/attachments/{uid}` (src/mail/routes.py:4236), when the read was deferred. */
    suspend fun attachments(uid: String, folder: String, accountId: String?): AttachmentsResponse =
        api.get("/api/email/attachments/$uid", loc(folder, accountId)).decode()

    /** `GET /api/email/attachment/{uid}/{index}` (src/mail/routes.py:4264): the file bytes. */
    suspend fun attachmentBytes(uid: String, index: Int, folder: String, accountId: String?): ByteArray {
        val resp = api.get("/api/email/attachment/$uid/$index", loc(folder, accountId))
        val ct = resp.headers["Content-Type"].orEmpty()
        if (ct.startsWith("application/json")) {
            val err = attempt { resp.jsonElement().jsonObject["error"] }.getOrNull()
            throw IllegalStateException((err as? JsonPrimitive)?.content ?: "Attachment not found")
        }
        return resp.readRawBytes()
    }

    /** `GET /api/email/inline-image/{uid}?cid=` (src/mail/routes.py:4493): bytes and type. */
    suspend fun inlineImage(uid: String, cid: String, folder: String, accountId: String?): Pair<ByteArray, String> {
        val resp = api.get("/api/email/inline-image/$uid", loc(folder, accountId, mapOf("cid" to cid)))
        return resp.readRawBytes() to (resp.headers["Content-Type"] ?: "image/png")
    }

    private suspend fun mutate(method: HttpMethod, path: String, params: Map<String, Any?>): MutationResult =
        api.send(method, path, params = params).decode()

    /** `POST mark-read` / `mark-unread` (src/mail/routes.py:4941-4993). */
    suspend fun setRead(uid: String, folder: String, accountId: String?, read: Boolean): MutationResult =
        mutate(HttpMethod.Post, "/api/email/${if (read) "mark-read" else "mark-unread"}/$uid", loc(folder, accountId))

    /** `POST /api/email/flag/{uid}?on=` (src/mail/routes.py:4956): Favorite. */
    suspend fun setFlag(uid: String, folder: String, accountId: String?, on: Boolean): MutationResult =
        mutate(HttpMethod.Post, "/api/email/flag/$uid", loc(folder, accountId, mapOf("on" to on)))

    /** `POST mark-answered` / `clear-answered` (src/mail/routes.py:5360-5389): Done / Not done. */
    suspend fun setDone(uid: String, folder: String, accountId: String?, done: Boolean): MutationResult =
        mutate(HttpMethod.Post, "/api/email/${if (done) "mark-answered" else "clear-answered"}/$uid", loc(folder, accountId))

    /** `POST /api/email/archive/{uid}` (src/mail/routes.py:4995); no Undo run is recorded. */
    suspend fun archive(uid: String, folder: String, accountId: String?): MutationResult =
        mutate(HttpMethod.Post, "/api/email/archive/$uid", loc(folder, accountId))

    /** `DELETE /api/email/delete/{uid}` (src/mail/routes.py:5015): to Trash; `run` carries the Undo. */
    suspend fun delete(uid: String, folder: String, accountId: String?, messageId: String?): MutationResult =
        mutate(HttpMethod.Delete, "/api/email/delete/$uid", loc(folder, accountId, mapOf("message_id" to messageId?.ifBlank { null })))

    /** `POST /api/email/delete-bulk` (src/mail/routes.py:5085): `allow_permanent` only after the user confirmed. */
    suspend fun deleteBulk(uids: List<String>, folder: String, accountId: String?, allowPermanent: Boolean): BulkDeleteResult =
        api.postJson("/api/email/delete-bulk", buildJsonObject {
            put("folder", folder)
            if (!accountId.isNullOrBlank()) put("account_id", accountId)
            put("uids", JsonArray(uids.map(::JsonPrimitive)))
            if (allowPermanent) put("allow_permanent", true)
        }).decode()

    /** `POST /api/automations/housekeeping-runs/{id}/undo` (src/automations/routes/automations.py:1697), as static/js/data/housekeepingRuns.js:77. */
    suspend fun undoRun(runId: String) {
        api.postJson("/api/automations/housekeeping-runs/$runId/undo")
    }

    /** `GET /api/email/locate?ref=email:<Message-ID>` (src/mail/routes.py:3659) -> account, folder, uid. */
    suspend fun locate(ref: String): EmailTarget.Location {
        return EmailTarget.locationOf(api.get("/api/email/locate", mapOf("ref" to ref)).decode<JsonObject>())
    }

    /** `POST /api/email/summarize` (src/mail/routes.py:6368), body as the web sends it (mail/reader.js:481-495). */
    suspend fun summarize(mail: ReadEmail, folder: String, accountId: String?): SummaryResult =
        api.postJson("/api/email/summarize", buildJsonObject {
            put("body", mail.body ?: Quoting.originalText(null, mail.bodyHtml))
            put("subject", mail.subject)
            put("from", "${mail.fromName} <${mail.fromAddress}>")
            put("uid", mail.uid)
            put("folder", folder)
            put("message_id", mail.messageId)
            put("account_id", accountId.orEmpty())
        }).decode()

    /** `POST /api/email/translate` (src/mail/routes.py:6485). */
    suspend fun translate(mail: ReadEmail, targetLanguage: String): TranslateResult =
        api.postJson("/api/email/translate", buildJsonObject {
            put("body", Quoting.originalText(mail.body, mail.bodyHtml))
            put("subject", mail.subject)
            put("from", "${mail.fromName} <${mail.fromAddress}>")
            put("target_language", targetLanguage)
        }).decode()

    /** `GET /api/email/ai-ready` (src/mail/routes.py:6632). */
    suspend fun aiReady(): AiReady = api.get("/api/email/ai-ready").decode()

    /**
     * `POST /api/email/ai-reply` with `stream: true` (src/mail/routes.py:6666-6687): frames
     * `{"type":"reply","text":...}` then `{"type":"result",...}` (src/mail/reply_stream.py:34-64).
     * Body fields as static/js/documents/index.js:6884-6900.
     */
    fun aiReply(
        to: String, subject: String, originalBody: String, messageId: String?, uid: String?,
        folder: String?, accountId: String?, userHint: String, fast: Boolean,
    ): Flow<AiReplyEvent> = api.stream("/api/email/ai-reply", buildJsonObject {
        put("to", to)
        put("subject", subject)
        put("original_body", originalBody.ifBlank { "(no prior email -- compose from the user instructions)" })
        put("stream", true)
        put("message_id", messageId.orEmpty())
        put("uid", uid.orEmpty())
        put("folder", folder ?: "INBOX")
        put("account_id", accountId.orEmpty())
        put("fast", fast)
        put("user_hint", userHint)
    }, streamTimeoutMs = dev.outis.app.core.network.HttpTimeouts.LONG_CALL_MS).mapNotNull { ev ->
        when (ev) {
            is StreamEvent.Unknown -> {
                val o = attempt { OutisJson.parseToJsonElement(ev.raw).jsonObject }.getOrNull() ?: return@mapNotNull null
                when (ev.type) {
                    "reply" -> AiReplyEvent.Partial((o["text"] as? JsonPrimitive)?.content.orEmpty())
                    "result" -> AiReplyEvent.Done(OutisJson.decodeFromJsonElement(AiReplyResult.serializer(), o))
                    else -> null
                }
            }
            is StreamEvent.Error -> AiReplyEvent.Failed(ev.message)
            else -> null
        }
    }

    private fun mailJson(m: OutgoingMail): JsonObject = buildJsonObject {
        fun opt(k: String, v: String?) = put(k, if (v.isNullOrBlank()) JsonNull else JsonPrimitive(v))
        put("to", m.to)
        opt("cc", m.cc)
        opt("bcc", m.bcc)
        put("subject", m.subject)
        put("body", m.body)
        put("body_html", JsonNull)
        opt("in_reply_to", m.inReplyTo)
        opt("references", m.references)
        put("attachments", if (m.attachments.isEmpty()) JsonNull else JsonArray(m.attachments.map(::JsonPrimitive)))
        opt("account_id", m.accountId)
        opt("draft_uid", m.draftUid)
        opt("draft_folder", m.draftFolder)
    }

    /** `POST /api/email/send` with `wait_for_delivery` as the web does (static/js/documents/index.js:6456-6473). */
    suspend fun send(m: OutgoingMail): SendResult {
        val base = mailJson(m)
        val body = JsonObject(base + mapOf(
            "source_uid" to (m.sourceUid?.let(::JsonPrimitive) ?: JsonNull),
            "source_folder" to (m.sourceFolder?.let(::JsonPrimitive) ?: JsonNull),
            "wait_for_delivery" to JsonPrimitive(true),
        ))
        return api.postJson("/api/email/send", body).decode()
    }

    /** `POST /api/email/draft` (src/mail/routes.py:6177): IMAP APPEND, replacing `draft_uid` when given. */
    suspend fun saveDraft(m: OutgoingMail): DraftResult = api.postJson("/api/email/draft", mailJson(m)).decode()

    /** `POST /api/email/schedule` (src/mail/routes.py:5666); [sendAtUtc] ISO8601. */
    suspend fun schedule(m: OutgoingMail, sendAtUtc: String): ScheduleResult =
        api.postJson("/api/email/schedule", JsonObject(mailJson(m) + mapOf("send_at" to JsonPrimitive(sendAtUtc)))).decode()

    /** `GET /api/email/scheduled` (src/mail/routes.py:5732). */
    suspend fun scheduled(): ScheduledResponse = api.get("/api/email/scheduled").decode()

    /** `DELETE /api/email/scheduled/{sid}` (src/mail/routes.py:5755). */
    suspend fun cancelScheduled(id: String) { api.delete("/api/email/scheduled/$id") }

    /** `POST /api/email/compose-upload` multipart `file` (src/mail/routes.py:5391). */
    suspend fun upload(name: String, mime: String, bytes: ByteArray): UploadResult =
        api.postMultipart("/api/email/compose-upload", files = listOf(OutisApi.FilePart("file", name, mime, bytes))).decode()

    /** `POST /api/email/compose-from-attachment/{uid}/{index}` (src/mail/routes.py:5564): Forward keeps real attachments. */
    suspend fun stageAttachment(uid: String, index: Int, folder: String, accountId: String?): UploadResult =
        api.send(HttpMethod.Post, "/api/email/compose-from-attachment/$uid/$index", params = loc(folder, accountId)).decode()

    /** `DELETE /api/email/compose-upload/{token}` (src/mail/routes.py:5604). */
    suspend fun removeUpload(token: String) { attempt { api.delete("/api/email/compose-upload/$token") } }

    /** People for recipient chips: person entities (static/js/mail/shared.js:36-45). */
    suspend fun people(q: String): List<PersonEntity> =
        api.get("/api/entities", mapOf("kind" to "person", "q" to q.ifBlank { null })).decode<EntitiesResponse>().entities

    /** Saves a sent-to address as a person unless one has it (static/js/mail/shared.js:48-61). */
    suspend fun savePerson(name: String, address: String): Boolean {
        val key = address.trim().lowercase()
        if (people(address).any { p -> p.emails.any { it.lowercase() == key } }) return false
        api.postJson("/api/entities", buildJsonObject {
            put("kind", "person")
            put("name", name.ifBlank { address.substringBefore('@') })
            put("emails", JsonArray(listOf(JsonPrimitive(address))))
        })
        return true
    }

    /** `GET /api/email/config?account_id=` (src/mail/routes.py:7058): preferences such as inline images and translate language. */
    suspend fun config(accountId: String?): JsonObject =
        api.get("/api/email/config", mapOf("account_id" to accountId?.ifBlank { null })).decode()

    /** `PUT /api/email/config?account_id=` (src/mail/routes.py:7099). */
    suspend fun putConfig(accountId: String?, values: JsonObject) {
        api.send(HttpMethod.Put, "/api/email/config", values, mapOf("account_id" to accountId?.ifBlank { null }))
    }

    /** `PUT /api/email/accounts/{id}` `{enabled}` (src/mail/routes.py:7334). */
    suspend fun setAccountEnabled(id: String, enabled: Boolean) {
        api.putJson("/api/email/accounts/$id", buildJsonObject { put("enabled", enabled) })
    }

    /** `POST /api/email/accounts/{id}/set-default` (src/mail/routes.py:7649). */
    suspend fun setDefaultAccount(id: String) { api.postJson("/api/email/accounts/$id/set-default") }

    /** Automations (`GET /api/automations`, src/automations/routes/automations.py:1029), filtered to email rules by [isEmailRule]. */
    suspend fun emailRules(): List<AutomationRow> =
        api.get("/api/automations").decode<AutomationsResponse>().automations.filter(::isEmailRule)

    /** `POST /api/automations/{id}/pause` / `resume` (src/automations/routes/automations.py:2030-2078). */
    suspend fun setRuleActive(id: String, active: Boolean) {
        api.postJson("/api/automations/$id/${if (active) "resume" else "pause"}")
    }

    /** `POST /api/email/move/{uid}?folder=&dest=` (src/mail/routes.py:5263): Move to Spam sends `dest=Junk` (mail/menus.js:266-274). */
    suspend fun move(uid: String, folder: String, accountId: String?, dest: String): MutationResult =
        mutate(HttpMethod.Post, "/api/email/move/$uid", loc(folder, accountId, mapOf("dest" to dest)))

    /** `DELETE /api/email/delete-permanent/{uid}` (src/mail/routes.py:5069): no Trash, the web confirms first (menus.js:296-320). */
    suspend fun deletePermanent(uid: String, folder: String, accountId: String?): MutationResult =
        mutate(HttpMethod.Delete, "/api/email/delete-permanent/$uid", loc(folder, accountId))

    /** `POST /api/email/{uid}/unflag-spam` (src/mail/routes.py:3193): clears the AI spam verdict; the mail stays where it is. */
    suspend fun unflagSpam(uid: String, folder: String, accountId: String?) {
        api.send(HttpMethod.Post, "/api/email/$uid/unflag-spam", params = loc(folder, accountId))
    }

    /** `GET /api/email/pending` (src/mail/routes.py:5781): the agent's emails waiting for the user's OK. */
    suspend fun pending(): PendingResponse = api.get("/api/email/pending").decode()

    /** `POST /api/email/pending/{id}/approve` (src/mail/routes.py:5790): send it now. */
    suspend fun approvePending(id: String): MutationResult = api.send(HttpMethod.Post, "/api/email/pending/$id/approve").decode()

    /** `DELETE /api/email/pending/{id}` (src/mail/routes.py:5824): Discard, and Edit after the composer took it over. */
    suspend fun deletePending(id: String): MutationResult = api.send(HttpMethod.Delete, "/api/email/pending/$id").decode()

    /** `POST /api/email/pending/{id}/restore` (src/mail/routes.py:5845): the Undo of Discard. */
    suspend fun restorePending(id: String): MutationResult = api.send(HttpMethod.Post, "/api/email/pending/$id/restore").decode()

    /**
     * "Remind me": `POST /api/todos/items` with the body static/js/mail/shared.js:67-86 `createReplyReminder` sends
     * (title "Reply: <subject>", the open-email link, `due` local "YYYY-MM-DDTHH:MM", `reminders: ["at time"]`, tag email).
     */
    suspend fun createReplyReminder(body: JsonObject) { api.postJson("/api/todos/items", body) }

    /** Save to wiki: `POST /api/automations/notebook-runs` {kind: "email", params} (src/automations/routes/automations.py:1563; static/js/sandbox/notebookJobs.js:509). */
    suspend fun fileToWiki(uid: String, folder: String, accountId: String?) {
        api.postJson("/api/automations/notebook-runs", buildJsonObject {
            put("kind", "email")
            put("params", buildJsonObject {
                put("uid", uid); put("folder", folder); put("focus", "")
                if (!accountId.isNullOrBlank()) put("account_id", accountId)
            })
        })
    }

    /** `GET /api/email/unsubscribe/scan` (src/mail/routes.py:3379): newsletters with List-Unsubscribe headers. */
    suspend fun unsubscribeScan(accountId: String?, folder: String = "INBOX"): UnsubscribeScan =
        api.get("/api/email/unsubscribe/scan", loc(folder, accountId, mapOf("limit" to 25, "max_scan" to 500))).decode()

    /** `POST /api/email/unsubscribe/execute` (src/mail/routes.py:3398): sends the mailto unsubscribe, then the mail goes to Trash (`run` = Undo). */
    suspend fun unsubscribeExecute(uid: String, folder: String, accountId: String?, methodIndex: Int): UnsubscribeResult =
        api.postJson("/api/email/unsubscribe/execute", buildJsonObject {
            put("uid", uid); put("folder", folder)
            if (!accountId.isNullOrBlank()) put("account_id", accountId)
            put("method_index", methodIndex); put("move_to_spam", false)
        }).decode()

    /** `GET /api/email/style?account_id=` (src/mail/routes.py:7031): Email Reply Writing Style. */
    suspend fun style(accountId: String?): String =
        (api.get("/api/email/style", mapOf("account_id" to accountId?.ifBlank { null })).decode<JsonObject>()["style"] as? JsonPrimitive)?.content.orEmpty()

    /** `PUT /api/email/style?account_id=` (src/mail/routes.py:7042). */
    suspend fun putStyle(accountId: String?, style: String) {
        api.send(HttpMethod.Put, "/api/email/style", buildJsonObject { put("style", style) }, mapOf("account_id" to accountId?.ifBlank { null }))
    }

    /** `POST /api/email/extract-style` `{sample_count: 15}` (src/mail/routes.py:6258, settingsPage.js:854): the style text, or throws. */
    suspend fun extractStyle(accountId: String?): String {
        val o = api.send(HttpMethod.Post, "/api/email/extract-style", buildJsonObject { put("sample_count", 15) },
            mapOf("account_id" to accountId?.ifBlank { null }), timeoutMs = dev.outis.app.core.network.HttpTimeouts.LONG_CALL_MS).decode<JsonObject>()
        val style = (o["style"] as? JsonPrimitive)?.content
        val ok = (o["success"] as? JsonPrimitive)?.content == "true"
        if (!ok || style.isNullOrBlank()) throw IllegalStateException((o["error"] as? JsonPrimitive)?.content ?: "Extract failed")
        return style
    }

    /** `DELETE /api/email/outis/reminders?permanent=1` (src/mail/routes.py:5184): the Reminders filter's Clear; returns how many. */
    suspend fun clearReminderMails(accountId: String?): Int {
        val o = api.send(HttpMethod.Delete, "/api/email/outis/reminders", params = mapOf("permanent" to 1, "account_id" to accountId?.ifBlank { null })).decode<JsonObject>()
        return (o["deleted"] as? JsonPrimitive)?.content?.toIntOrNull() ?: 0
    }

    /** `GET /api/email/attachments-download/{uid}` (src/mail/routes.py:4305): every visible attachment as one zip. */
    suspend fun attachmentsZip(uid: String, folder: String, accountId: String?): ByteArray =
        api.get("/api/email/attachments-download/$uid", loc(folder, accountId)).readRawBytes()

    /**
     * `POST /api/email/attachments-download-bulk` (src/mail/routes.py:4358): the selected mails' attachments as one zip, body as
     * mail/index.js:969-984 + 1038-1046. Returns (file name from Content-Disposition, bytes).
     */
    suspend fun attachmentsZipBulk(items: List<MailItem>, category: String): Pair<String, ByteArray> {
        val resp = api.postJson("/api/email/attachments-download-bulk", buildJsonObject {
            put("messages", JsonArray(items.map { m ->
                buildJsonObject {
                    put("uid", m.row.uid); put("folder", m.folder); put("account_id", m.accountId.orEmpty()); put("subject", m.row.subject)
                    put("date", if (m.row.dateEpoch > 0) java.time.Instant.ofEpochMilli((m.row.dateEpoch * 1000).toLong()).toString().take(10) else "")
                }
            }))
            put("category", category)
        })
        val cd = resp.headers["Content-Disposition"].orEmpty()
        val name = Regex("filename\\*?=(?:UTF-8'')?\"?([^\";]+)").find(cd)?.groupValues?.get(1)?.let { java.net.URLDecoder.decode(it, "UTF-8") }
        return (name ?: "selected-email-attachments.zip") to resp.readRawBytes()
    }

    /** `POST /api/email/attachment-as-doc/{uid}/{index}` (src/mail/routes.py:4544): the attachment as a Library document; its id. */
    suspend fun attachmentAsDoc(uid: String, index: Int, folder: String, accountId: String?): String {
        val o = api.send(HttpMethod.Post, "/api/email/attachment-as-doc/$uid/$index", params = loc(folder, accountId),
            timeoutMs = 55_000L).decode<JsonObject>()
        return (o["doc_id"] as? JsonPrimitive)?.content?.ifBlank { null }
            ?: throw IllegalStateException((o["error"] as? JsonPrimitive)?.content ?: "Could not open it as a document")
    }

    /**
     * An `.ics` attachment onto the calendar: `POST /api/todos/import-ics` multipart `file` with the zone headers
     * (mail/attachments.js:100-130; the app sends no zone headers, so the server's own zone applies,
     * src/tasks/routes/tasks.py:74-86). Returns (added, skipped).
     */
    suspend fun importIcs(name: String, bytes: ByteArray): Pair<Int, Int> {
        val resp = api.postMultipart("/api/todos/import-ics", files = listOf(OutisApi.FilePart("file", name, "text/calendar", bytes)))
        val o = resp.decode<JsonObject>()
        if ((o["ok"] as? JsonPrimitive)?.content != "true") throw IllegalStateException((o["detail"] as? JsonPrimitive)?.content ?: (o["error"] as? JsonPrimitive)?.content ?: "Import failed")
        return ((o["added"] as? JsonPrimitive)?.content?.toIntOrNull() ?: 0) to ((o["skipped"] as? JsonPrimitive)?.content?.toIntOrNull() ?: 0)
    }

    /** "Wiki page" in Remind me: a page in the wiki's Inbox with the text and a link to the mail (mail/aiReply.js). */
    suspend fun saveReplyPage(subject: String, text: String, link: String) {
        api.postJson("/api/vault/page", buildJsonObject {
            put("folder", dev.outis.app.feature.widgets.QuickAdd.WIKI_FOLDER)
            put("title", "Reply: ${subject.ifBlank { "(no subject)" }}")
            put("body", "$text\n\n[Open email]($link)")
        })
    }

    /** Away-period task lookup for Auto Reply (settingsPage.js:180-195): `GET /api/todos/items?view=all&q=`. */
    suspend fun todoItems(q: String): List<JsonObject> {
        val o = api.get("/api/todos/items", mapOf("view" to "all", "q" to q)).decode<JsonObject>()
        return (o["items"] as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
    }

    suspend fun createTodo(body: JsonObject): String? =
        (api.postJson("/api/todos/items", body).decode<JsonObject>()["id"] as? JsonPrimitive)?.content

    suspend fun updateTodo(id: String, body: JsonObject) { api.patchJson("/api/todos/items/$id", body) }

    suspend fun deleteTodo(id: String) { api.delete("/api/todos/items/$id") }

    /** `POST /api/email/accounts` (src/mail/routes.py:7278) / `PUT /api/email/accounts/{id}` (7334): `{ok, id}` or `{ok:false, error}`. */
    suspend fun saveAccount(id: String?, body: JsonObject): JsonObject =
        if (id == null) api.postJson("/api/email/accounts", body).decode() else api.putJson("/api/email/accounts/$id", body).decode()

    /** `GET /api/email/oauth/google/authorize?client=app` (src/mail/routes.py:7683): the Google sign-in URL
     * for the browser; the server callback then returns to `outis://email/oauth/<status>`. */
    suspend fun googleAuthorizeUrl(accountId: String): String =
        (api.get("/api/email/oauth/google/authorize", mapOf("account_id" to accountId, "client" to "app")).decode<JsonObject>()["url"] as? JsonPrimitive)
            ?.content.orEmpty()

    /** `POST /api/document {title, content, language: "email"}` (src/documents/routes/documents.py:214; no chat: it lives in the Library). Returns the id. */
    suspend fun createEmailDoc(title: String, content: String): String =
        (api.postJson("/api/document", buildJsonObject { put("title", title); put("content", content); put("language", "email") })
            .decode<JsonObject>()["id"] as? JsonPrimitive)?.content.orEmpty()

    /** `GET /api/document/{id}`: (title, current_content). */
    suspend fun document(id: String): Pair<String, String> {
        val o = api.get("/api/document/" + java.net.URLEncoder.encode(id, "UTF-8").replace("+", "%20")).decode<JsonObject>()
        fun s(k: String) = (o[k] as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content.orEmpty()
        return s("title") to s("current_content")
    }

    /** `GET /api/email/accounts/{id}/pending` (src/mail/routes/accounts.py): (scheduled, drafts) removing it stops. */
    suspend fun accountPending(id: String): Pair<Int, Int> {
        val o = api.get("/api/email/accounts/$id/pending").decode<JsonObject>()
        fun n(k: String) = (o[k] as? JsonPrimitive)?.content?.toIntOrNull() ?: 0
        return n("scheduled") to n("drafts")
    }

    /** `DELETE /api/email/accounts/{id}` (src/mail/routes.py:7373). */
    suspend fun deleteAccount(id: String) { api.delete("/api/email/accounts/$id") }

    /** `POST /api/email/accounts/test` (src/mail/routes.py:7565): `{ok, imap:{ok,error}, smtp:{ok,error}?}`. */
    suspend fun testAccount(body: JsonObject): JsonObject =
        api.send(HttpMethod.Post, "/api/email/accounts/test", body, timeoutMs = dev.outis.app.core.network.HttpTimeouts.LONG_CALL_MS).decode()

    /** `GET /api/email/accounts` raw rows (the edit form needs the host / port fields [EmailAccount] leaves out). */
    suspend fun accountRows(): List<JsonObject> =
        (api.get("/api/email/accounts").decode<JsonObject>()["accounts"] as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()

    /**
     * `POST /api/email/unsubscribe/cleanup` (src/mail/routes.py:3513): `junk`, `delete` or `junk_delete` the reviewed mails
     * (unsubscribe.js:518-565). Returns (changed, Undo run id).
     */
    suspend fun unsubscribeCleanup(action: String, uids: List<String>, folder: String, accountId: String?): Pair<Int, String?> {
        val o = api.send(HttpMethod.Post, "/api/email/unsubscribe/cleanup", buildJsonObject {
            put("action", action); put("uids", JsonArray(uids.map(::JsonPrimitive))); put("folder", folder); put("account_id", accountId.orEmpty())
        }, mapOf("account_id" to accountId?.ifBlank { null })).decode<JsonObject>()
        if ((o["success"] as? JsonPrimitive)?.content != "true") throw IllegalStateException((o["error"] as? JsonPrimitive)?.content ?: "Cleanup failed")
        val run = ((o["run"] as? JsonObject)?.get("id") as? JsonPrimitive)?.content
        return ((o["changed"] as? JsonPrimitive)?.content?.toIntOrNull() ?: 0) to run
    }

    companion object {
        const val PAGE = 50
    }
}
