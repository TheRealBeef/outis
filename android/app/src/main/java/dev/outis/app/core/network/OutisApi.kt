package dev.outis.app.core.network

import dev.outis.app.core.ui.attempt
import kotlinx.coroutines.sync.withLock
import android.util.Log
import io.ktor.client.HttpClient
import io.ktor.client.call.body
import io.ktor.client.plugins.onUpload
import io.ktor.client.plugins.timeout
import io.ktor.client.request.HttpRequestBuilder
import io.ktor.client.request.forms.MultiPartFormDataContent
import io.ktor.client.request.forms.formData
import io.ktor.client.request.get
import io.ktor.client.request.header
import io.ktor.client.request.parameter
import io.ktor.client.request.post
import io.ktor.client.request.preparePost
import io.ktor.client.request.prepareGet
import io.ktor.client.request.request
import io.ktor.client.request.setBody
import io.ktor.client.statement.HttpResponse
import io.ktor.client.statement.HttpStatement
import io.ktor.client.statement.bodyAsChannel
import io.ktor.client.statement.bodyAsText
import io.ktor.client.statement.request
import io.ktor.http.ContentType
import io.ktor.http.HttpStatusCode
import io.ktor.http.contentType
import io.ktor.http.isSuccess
import io.ktor.utils.io.readUTF8Line
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.FlowCollector
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.map
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** [body]: the raw error body (e.g. a 409's current version), when the server sent one. */
class ApiException(val status: Int, message: String, val body: String? = null) : Exception(message)

/** Thrown after a 401 on an authed call; the token has already been cleared. */
class SignedOutException : Exception("This device was signed out")

/** "What should this chat do?": the chat's type, sent as `/api/chat_stream` `plan_state` (src/plans/state.py). */
enum class PlanState(val wire: String, val label: String, val about: String) {
    AUTO("auto", "Auto", "The agent picks what fits"),
    ASK("ask", "Ask", "Only looks and answers; changes nothing"),
    PLAN("plan", "Plan", "Makes a plan before it changes anything"),
    GOAL("goal", "Goal", "Keeps working until it is done and checked"),
    RESEARCH("research", "Research", "Reads many sources and writes a report");

    companion object {
        /** `autoplan`: queued messages stored before Plan became one type. */
        fun fromWire(s: String?): PlanState? = if (s == "autoplan") PLAN else entries.firstOrNull { it.wire == s }
    }
}

/**
 * What a chat send carries. Mirrors the web body (static/js/chat/index.js:2746-2866; server src/chat/routes/chat.py:1974-2056).
 * [fields] are the composer's extra form fields (sent verbatim) plus any card-resume fields
 * (`tool_approval_id` / `tool_approval_decision` / `tool_approval_reason`, `resume_kind` / `resume_id`).
 */
data class ChatSend(
    val sessionId: String,
    val message: String,
    val agentMode: Boolean,
    /**
     * The chat's type, sent as `plan_state`; the server saves it as the chat's.
     * Null omits the field: the turn runs with the type the server has for the chat.
     */
    val planState: PlanState? = null,
    /** Upload ids; sent as `attachments` = JSON list (chat/index.js:2766, src/chat/routes/chat.py:2570-2572). */
    val attachmentIds: List<String> = emptyList(),
    val fields: Map<String, String> = emptyMap(),
)

/** Pure form building for `/api/chat_stream` (unit-tested). Later entries win; [ChatSend.fields] override the defaults. */
object ChatForm {
    fun build(send: ChatSend): List<Pair<String, String>> {
        val runtimeContext = buildJsonObject {
            put("surface", "outis-android")
        }
        val m = LinkedHashMap<String, String>()
        m["message"] = send.message
        m["session"] = send.sessionId
        m["mode"] = if (send.agentMode) "agent" else "chat"
        send.planState?.let { m["plan_state"] = it.wire }
        // Off unless the composer's Web / Shell toggles say otherwise in [fields] (a send without them must never
        // widen what the user switched off).
        m["allow_web_search"] = "false"
        m["allow_bash"] = "false"
        m["active_doc_state"] = "none"
        m["client_runtime_context"] = runtimeContext.toString()
        if (send.attachmentIds.isNotEmpty()) {
            m["attachments"] = kotlinx.serialization.json.JsonArray(send.attachmentIds.map { kotlinx.serialization.json.JsonPrimitive(it) }).toString()
        }
        send.fields.forEach { (k, v) -> m[k] = v }
        return m.entries.map { it.key to it.value }
    }
}

/**
 * The app-facing API. [baseUrl] and [token] are read per call so a re-login takes effect at once.
 * Any 401 on an authed call runs [onUnauthorized] (clears the token, routes to login).
 */
class OutisApi(
    private val httpLazy: Lazy<HttpClient>,
    private val baseUrl: suspend () -> String?,
    private val token: suspend () -> String?,
    private val onUnauthorized: suspend () -> Unit,
) {
    constructor(http: HttpClient, baseUrl: suspend () -> String?, token: suspend () -> String?, onUnauthorized: suspend () -> Unit) :
        this(lazyOf(http), baseUrl, token, onUnauthorized)

    private val http: HttpClient get() = httpLazy.value

    private suspend fun url(path: String): String =
        (baseUrl() ?: throw ApiException(0, "No server configured")) + path

    private suspend fun HttpRequestBuilder.auth() = outisHeaders(token())

    private suspend fun check(resp: HttpResponse): HttpResponse {
        if (resp.request.method != io.ktor.http.HttpMethod.Get && NO_STATE_WRITES.none { resp.request.url.encodedPath.endsWith(it) }) {
            prefsRead.invalidate(); NeedsYouShared.read.invalidate()
        }
        if (resp.status == HttpStatusCode.Unauthorized) {
            onUnauthorized()
            throw SignedOutException()
        }
        if (!resp.status.isSuccess()) {
            val raw = attempt { resp.bodyAsText() }.getOrNull()
            throw ApiException(resp.status.value, errorMessage(raw, resp.status.value), raw)
        }
        return resp
    }

    private suspend fun errorMessage(resp: HttpResponse): String =
        errorMessage(attempt { resp.bodyAsText() }.getOrDefault(""), resp.status.value)

    private fun errorMessage(raw: String?, status: Int): String {
        val text = raw.orEmpty()
        val obj = attempt { OutisJson.parseToJsonElement(text) as? JsonObject }.getOrNull()
        val detail = obj?.get("detail")
        return (detail as? JsonObject)?.let { it.str("message") ?: it.str("error") }
            ?: detail?.asText()
            ?: obj?.str("error")
            ?: "Server answered $status"
    }

    // ── Auth (src/app/routes/auth.py:365-398) ───────────────────────

    suspend fun deviceLogin(base: String, req: DeviceLoginRequest): DeviceLoginResponse {
        val resp = http.post("$base/api/auth/device/login") {
            outisHeaders(null)
            contentType(ContentType.Application.Json)
            setBody(req)
        }
        val parsed = attempt { resp.decode<DeviceLoginResponse>() }.getOrNull()
        if (parsed != null) {
            if (!resp.status.isSuccess() && parsed.error == null) {
                return parsed.copy(ok = false, error = parsed.detail?.asText() ?: "Server answered ${resp.status.value}")
            }
            return parsed
        }
        return DeviceLoginResponse(ok = false, error = "Server answered ${resp.status.value}")
    }

    /** Best effort: the token is dropped locally whatever the server says. */
    suspend fun deviceLogout() {
        attempt { http.post(url("/api/auth/device/logout")) { auth() } }
    }

    // ── Sessions ────────────────────────────────────────────────────

    /** `GET /api/sessions` — bare array (src/chat/routes/sessions.py:352-494). */
    suspend fun sessions(): List<SessionSummary> =
        check(http.get(url("/api/sessions")) { auth() }).decode()

    /** `GET /api/default-chat` (src/models/routes/models.py:2776-2836). */
    suspend fun defaultChat(): DefaultChat =
        check(http.get(url("/api/default-chat")) { auth() }).decode()

    /**
     * `POST /api/session` form `name, endpoint_url, model, skip_validation, endpoint_id`
     * (src/chat/routes/sessions.py:496-644), as the web's materializePendingSession does (static/js/chat/sessions.js:2792).
     */
    /** [private]: a Nobody chat, never stored. [mcp]: MCP servers picked for it, `{"id": on}`. */
    suspend fun createSession(name: String, def: DefaultChat, private: Boolean = false, mcp: String? = null): CreatedSession {
        val form = formData {
            if (mcp != null) append("mcp", mcp)
            if (private) append("incognito", "true")
            append("name", name)
            append("endpoint_url", def.endpointUrl.orEmpty())
            append("model", def.model.orEmpty())
            if (!def.endpointUrl.isNullOrBlank() && !def.model.isNullOrBlank()) append("skip_validation", "true")
            if (!def.endpointId.isNullOrBlank()) append("endpoint_id", def.endpointId)
        }
        return check(http.post(url("/api/session")) { auth(); setBody(MultiPartFormDataContent(form)) }).decode()
    }

    /** `GET /api/history/{id}?limit=N` — newest page (src/chat/routes/history.py:415-463). */
    suspend fun history(sessionId: String, limit: Int = 100, offset: Int? = null): HistoryPage =
        check(
            http.get(url("/api/history/$sessionId")) {
                auth()
                parameter("limit", limit)
                if (offset != null) parameter("offset", offset)
            },
        ).decode()

    // ── Turns (src/chat/routes/chat.py) ─────────────────────────────

    /** Is the message sent with `client_message_id` = [id] in the chat? Waits while it is being prepared; null = the server can't be reached. */
    suspend fun received(sessionId: String, id: String): Boolean? = try {
        suspend fun ask() = get("/api/chat/received/$sessionId", mapOf("id" to id)).jsonElement() as? JsonObject
        var o = ask()
        while (o?.get("preparing")?.toString() == "true") {
            kotlinx.coroutines.delay(RECEIVED_ASK_MS)
            o = ask()
        }
        o?.get("received")?.toString() == "true"
    } catch (e: kotlinx.coroutines.CancellationException) {
        throw e
    } catch (e: ApiException) {
        if (e.status == 404) false else null
    } catch (e: Exception) {
        null
    }

    /**
     * `POST /api/chat_stream` as multipart (form-only fields such as `mode` are ignored over JSON,
     * src/chat/routes/chat.py:1979-2056). The run is detached server-side, so cancelling this flow (leaving the
     * screen, backgrounding) does not stop the turn; reattach with [resume].
     */
    fun chatStream(send: ChatSend): Flow<StreamEvent> = chatStreamSeq(send).map { it.event }

    /** [chatStream] with each event's SSE `id:` (for `resume?after=`). */
    fun chatStreamSeq(send: ChatSend): Flow<SeqEvent> = flow {
        val form = formData { ChatForm.build(send).forEach { (k, v) -> append(k, v) } }
        val stmt = http.preparePost(url("/api/chat_stream")) {
            auth()
            streamTimeout()
            setBody(MultiPartFormDataContent(form))
        }
        emitSeqStream(stmt)
    }

    /**
     * `GET /api/chat/resume/{sid}`: replays the run buffer, then streams live; 404 when idle (src/chat/routes/chat.py:4470-4486).
     * [after] asks for only the events after that sequence id; send it only when `/api/version` features has
     * `resume_after`. [runId] names the run that [after] counts in: when another run is active now, the
     * server replays that one from the start (src/chat/routes/chat.py:4496-4515), so both go together.
     */
    fun resume(sessionId: String, after: String? = null, runId: String? = null): Flow<StreamEvent> =
        resumeSeq(sessionId, after, runId).map { it.event }

    /** [resume] with each event's SSE `id:`. */
    fun resumeSeq(sessionId: String, after: String? = null, runId: String? = null): Flow<SeqEvent> = flow {
        val stmt = http.prepareGet(url("/api/chat/resume/$sessionId")) {
            auth()
            streamTimeout()
            if (!after.isNullOrBlank()) {
                parameter("after", after)
                if (!runId.isNullOrBlank()) parameter("run_id", runId)
            }
        }
        emitSeqStream(stmt, idleIs404 = true)
    }

    /** `PATCH /api/session/{sid}` form `name` -> the server's note when the chat is private. */
    suspend fun renameSession(sessionId: String, name: String): String? =
        patchForm("/api/session/$sessionId", mapOf("name" to name)).jsonOrEmpty().s("note")

    /**
     * The one reader of `GET /api/version` `features` (src/app/handshake.py: `web_session`,
     * `thinking_split`, `resume_after`, `sessions_running`, `share_api`, `web_push`,
     * `notifications_feed`, ...). Cached per server for [FEATURES_TTL_MS]; [refresh] reads again.
     * A failed read is not cached: it returns the last known set (empty when none).
     */
    suspend fun serverFeatures(refresh: Boolean = false): Set<String> =
        serverFeaturesOrNull(refresh) ?: featuresRead.peek(Long.MAX_VALUE)?.second.orEmpty()

    /** As [serverFeatures], but null when the server could not be read (no cached copy either). */
    suspend fun serverFeaturesOrNull(refresh: Boolean = false): Set<String>? {
        val base = baseUrlNow() ?: return null
        val asked = System.currentTimeMillis()
        val kept = featuresRead.peek(Long.MAX_VALUE)
        if (kept != null && kept.first != base) featuresRead.invalidate()
        val read: suspend () -> Pair<String, Set<String>> = {
            base to check(http.get(url("/api/version")) { auth() }).decode<VersionInfo>().features.toSet()
        }
        return try {
            var got = featuresRead.get(readSince = if (refresh) asked else Long.MIN_VALUE, fetch = read)
            if (got.first != base) { featuresRead.invalidate(); got = featuresRead.get(readSince = asked, fetch = read) }
            if (got.first != base) got = read()
            got.second
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: Exception) {
            kept?.takeIf { it.first == base }?.second
        }
    }

    /** `GET /api/version` features per server ([FEATURES_TTL_MS]); a failed read is not kept. */
    private val featuresRead = SharedRead<Pair<String, Set<String>>>(FEATURES_TTL_MS)

    /** `GET /api/prefs` (all user-editable keys), shared by [ServerPrefs.get] callers at start; writes drop it. */
    val prefsRead = SharedRead<kotlinx.serialization.json.JsonObject>(ServerPrefs.PREFS_FRESH_MS)

    /** `GET /api/needs-you` body, one read shared by the badge, chat drawer, Today, widgets and the poll worker. */
    suspend fun needsYouBody(): String = NeedsYouShared.read.get { get("/api/needs-you").bodyAsText() }


    private suspend fun FlowCollector<StreamEvent>.emitStream(stmt: HttpStatement, idleIs404: Boolean = false) {
        FlowCollector<SeqEvent> { emit(it.event) }.emitSeqStream(stmt, idleIs404)
    }

    private suspend fun FlowCollector<SeqEvent>.emitSeqStream(stmt: HttpStatement, idleIs404: Boolean = false) {
        suspend fun put(ev: StreamEvent, seq: String? = null) = emit(SeqEvent(ev, seq))
        stmt.execute { resp ->
            if (resp.status == HttpStatusCode.Unauthorized) {
                onUnauthorized()
                throw SignedOutException()
            }
            if (idleIs404 && resp.status == HttpStatusCode.NotFound) {
                put(StreamEvent.Done)
                return@execute
            }
            if (!resp.status.isSuccess()) {
                put(StreamEvent.Error(resp.status.value, errorMessage(resp)))
                put(StreamEvent.Done)
                return@execute
            }
            val run = resp.headers["X-Outis-Run-Id"]
            put(StreamEvent.Started(run, resp.headers["X-Outis-Message"]?.let { it == "stored" } ?: (run != null)))
            val channel = resp.bodyAsChannel()
            val parser = SseParser()
            while (true) {
                val line = channel.readUTF8Line() ?: break
                val msg = parser.feedLine(line) ?: continue
                val ev = StreamEvent.decode(msg)
                if (ev is StreamEvent.Unknown) Log.d(TAG, "ignored stream event type=${ev.type}")
                put(ev, msg.id)
                if (ev is StreamEvent.Done) return@execute
            }
            parser.finish()?.let { put(StreamEvent.decode(it), it.id) }
            put(StreamEvent.Done)
        }
    }

    /** A JSON POST answered as text/event-stream: each SSE message as it arrives (Tell / Ask, `/api/items/.../talk`). */
    fun postJsonSse(path: String, json: kotlinx.serialization.json.JsonElement): Flow<SseMessage> = flow {
        val stmt = http.preparePost(url(path)) {
            auth()
            streamTimeout()
            header("Accept", "text/event-stream")
            contentType(ContentType.Application.Json)
            setBody(json.toString())
        }
        stmt.execute { resp ->
            check(resp)
            val channel = resp.bodyAsChannel()
            val parser = SseParser()
            while (true) {
                val line = channel.readUTF8Line() ?: break
                parser.feedLine(line)?.let { emit(it) }
            }
            parser.finish()?.let { emit(it) }
        }
    }

    /** `POST /api/chat/stop/{sid}` with the run id header; partial rounds are kept (src/chat/routes/chat.py:4492-4503). */
    suspend fun stop(sessionId: String, runId: String?): StopResult =
        check(
            http.post(url("/api/chat/stop/$sessionId")) {
                auth()
                if (!runId.isNullOrBlank()) header("X-Outis-Run-Id", runId)
            },
        ).decode()

    /** `POST /api/chat/run_anyway/{sid}`: a request waiting for another chat's cache goes now. */
    suspend fun runAnyway(sessionId: String) {
        check(http.post(url("/api/chat/run_anyway/$sessionId")) { auth() })
    }

    /** `GET /api/chat/stream_status/{sid}` (src/chat/routes/chat.py:4516-4538). */
    suspend fun streamStatus(sessionId: String): StreamStatus =
        check(http.get(url("/api/chat/stream_status/$sessionId")) { auth() }).decode()

    // ── Generic REST for feature packages ───────────────────────────

    /** The server base URL now (for WebViews, links); null before setup. */
    suspend fun baseUrlNow(): String? = baseUrl()

    suspend fun get(path: String, params: Map<String, Any?> = emptyMap()): HttpResponse =
        check(http.get(url(path)) { auth(); params.forEach { (k, v) -> if (v != null) parameter(k, v) } })

    /** The first [bytes] bytes of a file (Range request; a server without ranges sends it whole). */
    suspend fun head(path: String, bytes: Int = 256): ByteArray {
        val all = check(http.get(url(path)) { auth(); header("Range", "bytes=0-${bytes - 1}") }).body<ByteArray>()
        return if (all.size > bytes) all.copyOf(bytes) else all
    }

    /** `GET /api/app/spec` revalidated with [etag]: (body, new ETag), or null when unchanged (304). */
    suspend fun appSpec(etag: String?): Pair<String, String?>? {
        val resp = http.get(url(AppSpecPaths.SPEC)) { auth(); if (!etag.isNullOrBlank()) header("If-None-Match", etag) }
        if (resp.status == HttpStatusCode.NotModified) return null
        check(resp)
        return resp.bodyAsText() to resp.headers["ETag"]
    }

    /**
     * Any JSON call. [timeoutMs] replaces the REST timeouts ([HttpTimeouts.REST_REQUEST_MS] /
     * [HttpTimeouts.REST_SOCKET_MS]) for calls that wait on the model, e.g. [HttpTimeouts.LONG_CALL_MS].
     */
    suspend fun send(
        method: io.ktor.http.HttpMethod,
        path: String,
        json: kotlinx.serialization.json.JsonElement? = null,
        params: Map<String, Any?> = emptyMap(),
        timeoutMs: Long? = null,
    ): HttpResponse = check(
        http.request(url(path)) {
            this.method = method
            auth()
            if (timeoutMs != null) longCallTimeout(timeoutMs)
            params.forEach { (k, v) -> if (v != null) parameter(k, v) }
            if (json != null) {
                contentType(ContentType.Application.Json)
                setBody(json.toString())
            }
        },
    )

    suspend fun postJson(path: String, json: kotlinx.serialization.json.JsonElement? = null): HttpResponse =
        send(io.ktor.http.HttpMethod.Post, path, json)

    /** A POST whose body is [text] as [mime] (e.g. `text/vcard` for `/api/entities/import`, src/entities/routes.py:216). */
    suspend fun postText(path: String, text: String, mime: String): HttpResponse = check(
        http.request(url(path)) {
            this.method = io.ktor.http.HttpMethod.Post
            auth()
            contentType(ContentType.parse(mime))
            setBody(text)
        },
    )

    /** A POST whose raw body is [bytes] as [mime] with extra [headers] (e.g. `/api/data/import/upload`, src/data/routes/data.py:206). No request limit. */
    suspend fun postBytes(path: String, bytes: ByteArray, mime: String, headers: Map<String, String> = emptyMap()): HttpResponse = check(
        http.request(url(path)) {
            this.method = io.ktor.http.HttpMethod.Post
            auth()
            timeout {
                requestTimeoutMillis = HttpTimeouts.INFINITE
                socketTimeoutMillis = HttpTimeouts.UPLOAD_SOCKET_MS
            }
            headers.forEach { (k, v) -> header(k, v) }
            contentType(ContentType.parse(mime))
            setBody(bytes)
        },
    )

    /** A PUT whose raw body is [bytes] as [mime] (e.g. a project file, `PUT /api/projects/{pid}/files/{path}`, src/projects/routes.py:202). */
    suspend fun putBytes(path: String, bytes: ByteArray, mime: String): HttpResponse = check(
        http.request(url(path)) {
            this.method = io.ktor.http.HttpMethod.Put
            auth()
            timeout {
                requestTimeoutMillis = HttpTimeouts.INFINITE
                socketTimeoutMillis = HttpTimeouts.UPLOAD_SOCKET_MS
            }
            contentType(ContentType.parse(mime))
            setBody(bytes)
        },
    )

    suspend fun putJson(path: String, json: kotlinx.serialization.json.JsonElement? = null): HttpResponse =
        send(io.ktor.http.HttpMethod.Put, path, json)

    suspend fun patchJson(path: String, json: kotlinx.serialization.json.JsonElement? = null): HttpResponse =
        send(io.ktor.http.HttpMethod.Patch, path, json)

    suspend fun delete(path: String, json: kotlinx.serialization.json.JsonElement? = null): HttpResponse =
        send(io.ktor.http.HttpMethod.Delete, path, json)

    /** A file part for [postMultipart]. */
    class FilePart(val field: String, val fileName: String, val mime: String, val bytes: ByteArray)

    /** Multipart form POST (many Outis routes take forms, not JSON). [onProgress] gets upload progress 0..1. */
    suspend fun postMultipart(
        path: String,
        fields: Map<String, String> = emptyMap(),
        files: List<FilePart> = emptyList(),
        onProgress: ((Float) -> Unit)? = null,
    ): HttpResponse {
        if (onProgress != null || files.isNotEmpty()) {
            return uploadForm(path, onProgress = onProgress?.let { p -> { sent, total -> if (total != null && total > 0) p((sent.toFloat() / total).coerceIn(0f, 1f)) } }) {
                fields.forEach { (k, v) -> append(k, v) }
                files.forEach { f -> appendFile(f.field, f.fileName, f.mime, f.bytes) }
            }
        }
        val form = formData { fields.forEach { (k, v) -> append(k, v) } }
        return check(http.post(url(path)) { auth(); setBody(MultiPartFormDataContent(form)) })
    }

    /**
     * Multipart upload with progress: [build] appends the parts in order (use [appendFile] for files,
     * or a `ChannelProvider` to stream from disk). [method] is POST unless a route wants PUT. No request
     * limit (a big file on a slow link takes long); [HttpTimeouts.UPLOAD_SOCKET_MS] of silence still ends it.
     * [onProgress] gets (bytes sent, total or null). Same auth and 401 / error handling as every call.
     */
    suspend fun uploadForm(
        path: String,
        method: io.ktor.http.HttpMethod = io.ktor.http.HttpMethod.Post,
        onProgress: ((sent: Long, total: Long?) -> Unit)? = null,
        build: io.ktor.client.request.forms.FormBuilder.() -> Unit,
    ): HttpResponse = check(
        http.request(url(path)) {
            this.method = method
            auth()
            timeout {
                requestTimeoutMillis = HttpTimeouts.INFINITE
                socketTimeoutMillis = HttpTimeouts.UPLOAD_SOCKET_MS
            }
            setBody(MultiPartFormDataContent(formData(build)))
            if (onProgress != null) onUpload { sent, total -> onProgress(sent, total) }
        },
    )

    /** `PATCH` with a multipart form (routes that read `Form(...)`, e.g. `PATCH /api/session/{sid}`). */
    suspend fun patchForm(path: String, fields: Map<String, String>): HttpResponse =
        sendForm(io.ktor.http.HttpMethod.Patch, path, fields)

    /** `PUT` with a multipart form (e.g. `PUT /api/memory/{id}`). */
    suspend fun putForm(path: String, fields: Map<String, String>): HttpResponse =
        sendForm(io.ktor.http.HttpMethod.Put, path, fields)

    suspend fun sendForm(method: io.ktor.http.HttpMethod, path: String, fields: Map<String, String>): HttpResponse = check(
        http.request(url(path)) {
            this.method = method
            auth()
            setBody(MultiPartFormDataContent(formData { fields.forEach { (k, v) -> append(k, v) } }))
        },
    )

    /**
     * Any SSE endpoint (research progress, email AI reply, ...): GET, or POST with a JSON body.
     * [streamTimeoutMs] is the most silence allowed between bytes (default [HttpTimeouts.STREAM_SOCKET_MS],
     * enough for servers that send a heartbeat); pass [HttpTimeouts.INFINITE] for a stream that may stay
     * quiet for long and has its own liveness check. The whole call never times out.
     */
    fun stream(
        path: String,
        postJson: kotlinx.serialization.json.JsonElement? = null,
        params: Map<String, Any?> = emptyMap(),
        streamTimeoutMs: Long = HttpTimeouts.STREAM_SOCKET_MS,
    ): Flow<StreamEvent> = flow {
        val stmt = if (postJson == null) {
            http.prepareGet(url(path)) { auth(); streamTimeout(streamTimeoutMs); params.forEach { (k, v) -> if (v != null) parameter(k, v) } }
        } else {
            http.preparePost(url(path)) {
                auth()
                streamTimeout(streamTimeoutMs)
                params.forEach { (k, v) -> if (v != null) parameter(k, v) }
                contentType(ContentType.Application.Json)
                setBody(postJson.toString())
            }
        }
        emitStream(stmt)
    }

    /**
     * A long-lived GET SSE stream as raw [SseMessage]s (the app's events connection,
     * core/platform/events). Same auth headers; 401 runs [onUnauthorized] and throws [SignedOutException];
     * other errors throw [ApiException]. [onOpen] runs once the response headers are in.
     * The flow ends when the server closes the stream.
     * [socketTimeoutMs]: the most silence allowed; [HttpTimeouts.INFINITE] by default, because the
     * events connection runs its own ping watchdog. The whole call never times out.
     */
    fun sse(
        path: String,
        params: Map<String, Any?> = emptyMap(),
        headers: Map<String, String> = emptyMap(),
        onOpen: () -> Unit = {},
        /** Runs for every line read, comments included (a liveness signal for a watchdog). */
        onLine: () -> Unit = {},
        socketTimeoutMs: Long = HttpTimeouts.INFINITE,
    ): Flow<SseMessage> = flow {
        val stmt = http.prepareGet(url(path)) {
            auth()
            streamTimeout(socketTimeoutMs)
            header(io.ktor.http.HttpHeaders.Accept, "text/event-stream")
            timeout {
                requestTimeoutMillis = Long.MAX_VALUE
                socketTimeoutMillis = Long.MAX_VALUE
            }
            headers.forEach { (k, v) -> header(k, v) }
            params.forEach { (k, v) -> if (v != null) parameter(k, v) }
        }
        stmt.execute { resp ->
            check(resp)
            onOpen()
            val channel = resp.bodyAsChannel()
            val parser = SseParser()
            while (true) {
                val line = channel.readUTF8Line() ?: break
                onLine()
                parser.feedLine(line)?.let { emit(it) }
            }
            parser.finish()?.let { emit(it) }
        }
    }

    private companion object {
        const val TAG = "OutisApi"
        const val FEATURES_TTL_MS = 5 * 60_000L
        private const val RECEIVED_ASK_MS = 1000L
        /** Writes that change neither prefs nor needs-you (sent at every start / reconnect). */
        val NO_STATE_WRITES = setOf("/api/events/presence")
    }
}

/** A file part for [OutisApi.uploadForm]: `field`, `filename`, content type and bytes. */
fun io.ktor.client.request.forms.FormBuilder.appendFile(field: String, fileName: String, mime: String, bytes: ByteArray) {
    append(field, bytes, io.ktor.http.Headers.build {
        append(io.ktor.http.HttpHeaders.ContentType, mime)
        append(io.ktor.http.HttpHeaders.ContentDisposition, "filename=\"${fileName.replace("\"", "_")}\"")
    })
}

/** Name of a chat started from the app: "[base] HH:mm:ss" (24 h always: a machine stamp, as the web's). */
fun stampedChatName(base: String, now: java.time.LocalTime = java.time.LocalTime.now()): String =
    "$base ${now.format(java.time.format.DateTimeFormatter.ofPattern("HH:mm:ss"))}"

/** The shared `/api/needs-you` read; any write or change event drops it (OutisApi.check, LiveEvents.publish). */
object NeedsYouShared {
    const val FRESH_MS = 3_000L
    val read = SharedRead<String>(FRESH_MS)
}
