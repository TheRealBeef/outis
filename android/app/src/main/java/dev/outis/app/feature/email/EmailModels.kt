package dev.outis.app.feature.email

import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.descriptors.PrimitiveKind
import kotlinx.serialization.descriptors.PrimitiveSerialDescriptor
import kotlinx.serialization.descriptors.SerialDescriptor
import kotlinx.serialization.encoding.Decoder
import kotlinx.serialization.encoding.Encoder
import kotlinx.serialization.json.JsonDecoder
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

/**
 * A string the server sometimes sends as a number: IMAP UIDs are strings from
 * `_uid_from_fetch_meta` (src/mail/routes.py:777) but fixture rows carry ints.
 */
object LooseStringSerializer : KSerializer<String> {
    override val descriptor: SerialDescriptor = PrimitiveSerialDescriptor("LooseString", PrimitiveKind.STRING)
    override fun deserialize(decoder: Decoder): String {
        if (decoder !is JsonDecoder) return decoder.decodeString()
        return when (val el = decoder.decodeJsonElement()) {
            is JsonNull -> ""
            is JsonPrimitive -> el.contentOrNull.orEmpty()
            else -> el.toString()
        }
    }
    override fun serialize(encoder: Encoder, value: String) = encoder.encodeString(value)
}

/**
 * One list / search row. Shape: `_parse_email_list_record` (src/mail/routes.py:940-990)
 * plus `tags`, `is_spam_verdict` (2795-2799), `calendar_event_uids` (2860) and `cached_summary` (2906).
 * Search rows also carry `folder` (3797, 3823) because a global search may answer from All Mail.
 */
@Serializable
data class EmailRow(
    @Serializable(with = LooseStringSerializer::class) val uid: String = "",
    @SerialName("message_id") val messageId: String = "",
    val subject: String = "",
    @SerialName("from_name") val fromName: String = "",
    @SerialName("from_address") val fromAddress: String = "",
    val to: String = "",
    val cc: String = "",
    val date: String = "",
    @SerialName("date_epoch") val dateEpoch: Double = 0.0,
    val size: Long = 0,
    @SerialName("is_read") val isRead: Boolean = false,
    @SerialName("is_answered") val isAnswered: Boolean = false,
    @SerialName("is_flagged") val isFlagged: Boolean = false,
    @SerialName("has_attachments") val hasAttachments: Boolean = false,
    val tags: List<String> = emptyList(),
    @SerialName("is_spam_verdict") val isSpam: Boolean = false,
    @SerialName("cached_summary") val cachedSummary: String? = null,
    val folder: String? = null,
    @SerialName("account_id") val accountId: String? = null,
)

/** `GET /api/email/list` and `GET /api/email/search` (src/mail/routes.py:2915-2934, 3667-3848). */
@Serializable
data class EmailListResponse(
    val emails: List<EmailRow> = emptyList(),
    val total: Int = 0,
    val folder: String? = null,
    val offset: Int = 0,
    val error: String? = null,
)

/** One attachment: `_list_attachments_from_msg` (src/mail/route_helpers.py:1679-1686). */
@Serializable
data class EmailAttachment(
    val index: Int = 0,
    val filename: String = "",
    @SerialName("content_type") val contentType: String = "application/octet-stream",
    val size: Long = 0,
    @SerialName("is_inline") val isInline: Boolean = false,
    @SerialName("content_id") val contentId: String = "",
)

/** `GET /api/email/read/{uid}` (src/mail/routes.py:4127-4189, body at 4066-4093). */
@Serializable
data class ReadEmail(
    @Serializable(with = LooseStringSerializer::class) val uid: String = "",
    val folder: String = "INBOX",
    @SerialName("message_id") val messageId: String = "",
    val subject: String = "",
    @SerialName("from_name") val fromName: String = "",
    @SerialName("from_address") val fromAddress: String = "",
    val to: String = "",
    val cc: String = "",
    val date: String = "",
    @SerialName("in_reply_to") val inReplyTo: String = "",
    val references: String = "",
    val body: String? = null,
    @SerialName("body_html") val bodyHtml: String? = null,
    val attachments: List<EmailAttachment> = emptyList(),
    @SerialName("attachments_deferred") val attachmentsDeferred: Boolean = false,
    @SerialName("related_attachments") val relatedAttachments: List<EmailAttachment> = emptyList(),
    @SerialName("cached_summary") val cachedSummary: String? = null,
    @SerialName("cached_ai_reply") val cachedAiReply: String? = null,
    @SerialName("mark_seen_failed") val markSeenFailed: Boolean = false,
    @SerialName("account_id") val accountId: String? = null,
    val error: String? = null,
)

/** `GET /api/email/attachments/{uid}` (src/mail/routes.py:4236-4262). */
@Serializable
data class AttachmentsResponse(val attachments: List<EmailAttachment> = emptyList(), val error: String? = null)

/** One row of `GET /api/email/accounts` (src/mail/routes.py:7222-7276). */
@Serializable
data class EmailAccount(
    val id: String = "",
    val name: String = "",
    @SerialName("is_default") val isDefault: Boolean = false,
    val enabled: Boolean = true,
    @SerialName("from_address") val fromAddress: String = "",
    @SerialName("display_name") val displayName: String = "",
    @SerialName("imap_user") val imapUser: String = "",
    @SerialName("imap_host") val imapHost: String = "",
    @SerialName("smtp_host") val smtpHost: String = "",
    @SerialName("oauth_provider") val oauthProvider: String = "",
    @SerialName("last_check") val lastCheck: JsonElement? = null,
) {
    val label: String get() = name.ifBlank { fromAddress.ifBlank { imapUser.ifBlank { id } } }
    val address: String get() = fromAddress.ifBlank { imapUser }
}

@Serializable
data class AccountsResponse(
    val accounts: List<EmailAccount> = emptyList(),
    @SerialName("can_send") val canSend: Boolean = false,
    val configured: Boolean = true,
)

/** `GET /api/email/folders` (src/mail/routes.py:5283-5358). */
@Serializable
data class FoldersResponse(val folders: List<String> = emptyList(), val error: String? = null)

/** `GET /api/email/unread-state` (src/mail/routes.py:3096-3176). */
@Serializable
data class UnreadState(
    @SerialName("unread_count") val unreadCount: Int = 0,
    @SerialName("max_uid") val maxUid: Long = 0,
    val configured: Boolean = true,
)

/**
 * Single-message mutations (`mark-read`, `archive`, `delete`, ...): `{success, error?}`;
 * delete adds `run` (the Undo record, src/mail/routes.py:5015-5067) or `already_deleted`.
 */
@Serializable
data class MutationResult(
    val success: Boolean = false,
    val error: String? = null,
    val run: JsonObject? = null,
    @SerialName("already_deleted") val alreadyDeleted: Boolean = false,
)

/** `POST /api/email/delete-bulk` (src/mail/routes.py:5085-5182). */
@Serializable
data class BulkDeleteResult(
    val success: Boolean = false,
    val error: String? = null,
    @SerialName("deleted_uids") val deletedUids: List<String> = emptyList(),
    @SerialName("failed_uids") val failedUids: List<String> = emptyList(),
    @SerialName("permanent_uids") val permanentUids: List<String> = emptyList(),
    @SerialName("needs_permanent_uids") val needsPermanentUids: List<String> = emptyList(),
    val run: JsonObject? = null,
)

/** `POST /api/email/send` (src/mail/routes.py:5924-6175). */
@Serializable
data class SendResult(
    val success: Boolean = false,
    val error: String? = null,
    @SerialName("error_code") val errorCode: String? = null,
    @SerialName("account_id") val accountId: String? = null,
    @SerialName("sent_folder") val sentFolder: String? = null,
    @SerialName("sent_uid") val sentUid: JsonElement? = null,
)

/** `POST /api/email/draft` (src/mail/routes.py:6177-6256): `{success, draft_folder, draft_uid}`. */
@Serializable
data class DraftResult(
    val success: Boolean = false,
    val error: String? = null,
    @SerialName("draft_folder") val draftFolder: String? = null,
    @SerialName("draft_uid") val draftUid: JsonElement? = null,
)

/** `POST /api/email/compose-upload` and `compose-from-attachment` (src/mail/routes.py:5391-5410, 5564-5602). */
@Serializable
data class UploadResult(
    val success: Boolean = false,
    val token: String? = null,
    val filename: String? = null,
    val size: Long = 0,
    val error: String? = null,
)

/** `POST /api/email/schedule` (src/mail/routes.py:5666-5730). */
@Serializable
data class ScheduleResult(val success: Boolean = false, val id: String? = null, val error: String? = null)

/** One row of `GET /api/email/scheduled` (src/mail/routes.py:5732-5753). */
@Serializable
data class ScheduledEmail(
    val id: String = "",
    val to: String = "",
    val cc: String? = null,
    val subject: String = "",
    @SerialName("send_at") val sendAt: String = "",
    val status: String = "",
    val error: String? = null,
)

@Serializable
data class ScheduledResponse(val scheduled: List<ScheduledEmail> = emptyList(), val error: String? = null)

/** `POST /api/email/summarize` (src/mail/routes.py:6368-6483). */
@Serializable
data class SummaryResult(
    val success: Boolean = false,
    val summary: String? = null,
    val error: String? = null,
    @SerialName("error_code") val errorCode: String? = null,
)

/** `POST /api/email/translate` (src/mail/routes.py:6485-6630). */
@Serializable
data class TranslateResult(
    val success: Boolean = false,
    val translation: String? = null,
    @SerialName("same_language") val sameLanguage: Boolean = false,
    val language: String? = null,
    val error: String? = null,
)

/** `GET /api/email/ai-ready` (src/mail/routes.py:6632-6664). */
@Serializable
data class AiReady(val ready: Boolean = true, val error: String? = null, @SerialName("error_code") val errorCode: String? = null)

/** Final `{"type":"result", ...}` frame or plain JSON of `POST /api/email/ai-reply` (src/mail/routes.py:6666-7030). */
@Serializable
data class AiReplyResult(
    val success: Boolean = false,
    val reply: String? = null,
    val error: String? = null,
    @SerialName("error_code") val errorCode: String? = null,
    @SerialName("model_used") val modelUsed: String? = null,
    val retryable: Boolean = false,
)

/** A person entity (`GET /api/entities?kind=person&q=`, src/entities/routes.py:127-140). */
@Serializable
data class PersonEntity(val id: String = "", val name: String = "", val emails: List<String> = emptyList())

@Serializable
data class EntitiesResponse(val entities: List<PersonEntity> = emptyList())

/** An automation (`GET /api/automations`, src/automations/routes/automations.py:461-512). Email rules are `email_received` ones. */
@Serializable
data class AutomationRow(
    val id: String = "",
    val name: String = "",
    val status: String = "",
    val action: String? = null,
    @SerialName("automation_type") val automationType: String = "llm",
    @SerialName("trigger_type") val triggerType: String = "schedule",
    @SerialName("trigger_event") val triggerEvent: String? = null,
    @SerialName("is_builtin") val isBuiltin: Boolean = false,
) {
    val active: Boolean get() = status != "paused"
}

@Serializable
data class AutomationsResponse(val automations: List<AutomationRow> = emptyList())

/** A list row plus where it lives (account and folder), which every mutation needs. */
data class MailItem(val accountId: String?, val folder: String, val row: EmailRow) {
    val key: String get() = "${accountId.orEmpty()}|$folder|${row.uid}"
}


/** The search options of the list (mail/index.js:2217-2232, 4803-4839): `has_attachments`, `date_from`, `date_to`. */
data class SearchOptions(val attachments: Boolean = false, val dateFrom: String? = null, val dateTo: String? = null) {
    val active: Boolean get() = attachments || dateFrom != null || dateTo != null
    fun params(): Map<String, Any?> = mapOf("has_attachments" to if (attachments) 1 else null, "date_from" to dateFrom, "date_to" to dateTo)
}

/** One agent email waiting for the user's OK (src/mail/pending.py `waiting`). */
@Serializable
data class PendingEmail(
    val id: String = "",
    val kind: String = "send",
    val subject: String = "",
    @SerialName("to_addr") val to: String = "",
    val cc: String? = null,
    val bcc: String? = null,
    val body: String = "",
    @SerialName("account_id") val accountId: String? = null,
    @SerialName("in_reply_to") val inReplyTo: String? = null,
    val references: String? = null,
    @SerialName("created_at") val createdAt: String = "",
    @SerialName("expires_at") val expiresAt: String = "",
) {
    /** The web's tag (mail/index.js:4876). */
    val tag: String get() = when (kind) { "reply" -> "AGENT REPLY"; "unsubscribe" -> "AGENT UNSUBSCRIBE"; else -> "AGENT DRAFT" }
}

@Serializable
data class PendingResponse(val pending: List<PendingEmail> = emptyList(), val error: String? = null)

@Serializable
data class UnsubscribeMethod(val kind: String = "", val target: String = "", @SerialName("one_click") val oneClick: Boolean = false, val executable: Boolean = false)

@Serializable
data class UnsubscribeCandidate(
    @Serializable(with = LooseStringSerializer::class) val uid: String = "",
    val folder: String = "INBOX",
    val subject: String = "",
    @SerialName("from_name") val fromName: String = "",
    @SerialName("from_address") val fromAddress: String = "",
    val reasons: List<String> = emptyList(),
    val methods: List<UnsubscribeMethod> = emptyList(),
    @SerialName("duplicate_uids") val duplicateUids: List<@Serializable(with = LooseStringSerializer::class) String> = emptyList(),
) {
    val mailtoIndex: Int get() = methods.indexOfFirst { it.kind == "mailto" }
    /** The method the agent can finish without a browser: mailto, then a one-click link (unsubscribe.js:141-147). */
    val agentIndex: Int get() = methods.indexOfFirst { it.kind == "mailto" && it.executable }.takeIf { it >= 0 }
        ?: methods.indexOfFirst { it.kind == "url" && it.oneClick }
    /** This mail and its duplicates (`_unsubscribeCandidateUids`). */
    val allUids: List<String> get() = (listOf(uid) + duplicateUids).filter { it.isNotBlank() }.distinct()
    val link: String? get() = methods.firstOrNull { it.kind == "url" }?.target
}

@Serializable
data class UnsubscribeScan(val success: Boolean = true, val candidates: List<UnsubscribeCandidate> = emptyList(), val scanned: Int = 0, val error: String? = null)

@Serializable
data class UnsubscribeResult(val success: Boolean = false, val error: String? = null, val run: JsonObject? = null, @SerialName("delete_error") val deleteError: String? = null)
