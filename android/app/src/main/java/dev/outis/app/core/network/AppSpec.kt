package dev.outis.app.core.network

import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.longOrNull

/**
 * Server tables the app reads instead of copying: `GET /api/app/spec` (src/app/spec.py; ETag, signed-in).
 * [FALLBACK] is the copy used before the first read and for a server without the route;
 * a changed server table: update it here too.
 * Each section of a served spec replaces its fallback only when it parses.
 */
data class AppSpec(
    val channels: List<Channel>,
    /** `NOTIFY_SOURCES` key -> channel id. */
    val sourceChannels: Map<String, String>,
    val securitySources: Set<String>,
    /** Needs-you link kind -> screen (src/constants.py NEEDS_YOU_APP_OPEN). */
    val needsOpen: Map<String, NeedsOpen>,
    /** Needs-you source target -> feature key ("chats" / "lookout": own screens). */
    val needsTargets: Map<String, String>,
    val wikiToolFolders: Set<String>,
    val emailPresets: List<EmailPreset>,
    /** Mail tags shown on rows: tag -> label. */
    val emailTags: Map<String, String>,
    /** List filters, in order: value -> label. */
    val emailFilters: List<Pair<String, String>>,
    val leadCaps: Triple<Int, Int, Int>,
    val leadStateWords: Map<String, String>,
    val heartbeatSeconds: Int,
    /** Persona field limits (`PERSONA_*_MAX`): name, intro, instructions, greeting, avoid, working_style, ... */
    val personaCaps: Map<String, Int> = emptyMap(),
    val personaIcons: List<String> = emptyList(),
    /** Most personas in one Organise step / review lens list. */
    val perspectivesMax: Int = 0,
    val researchStatus: Map<String, String> = emptyMap(),
    val researchPhases: Map<String, String> = emptyMap(),
    /** Research hub filters, in order: value -> label. */
    val researchFilters: List<Pair<String, String>> = emptyList(),
    /** Approval answer -> button words (`approve_task`, `approve`, `deny`). */
    val approvalAnswers: Map<String, String> = emptyMap(),
    val chatUploadMaxBytes: Long = 0,
    val shareMaxFileBytes: Long = 0,
    val shareMaxTotalBytes: Long = 0,
    /** MIME types the share inbox takes (a `type/` + star entry matches by prefix). */
    val shareTypes: List<String> = emptyList(),
    /** PDF margin in mm: min, max, default. */
    val pdfMarginMm: Triple<Int, Int, Int> = Triple(0, 0, 0),
    val pdfPageSizes: List<String> = emptyList(),
    /** Entity relation type -> (outgoing, incoming) words. */
    val relationLabels: Map<String, Pair<String, String>> = emptyMap(),
    /** Status record words (src/app/status.py; `status` section). */
    val status: StatusSpec = StatusSpec(),
    /** Inbox decisions (`inbox` section): Decide later length, seen lists, stale answer code. */
    val inbox: InboxSpec = InboxSpec(),
) {
    /** Whether the share inbox takes [mime] (star entries match by prefix). */
    fun shareAccepts(mime: String?): Boolean {
        val m = mime?.substringBefore(';')?.trim()?.lowercase().orEmpty()
        if (m.isEmpty()) return false
        return shareTypes.any { t -> if (t.endsWith("/*")) m.startsWith(t.dropLast(1)) else m == t }
    }

    /** Words of an approval answer, the server's or [fallback]. */
    fun approvalLabel(answer: String, fallback: String): String = approvalAnswers[answer] ?: fallback

    /** "works at" for an outgoing edge, "employs" read backwards; raw type with spaces when unknown. */
    fun relationText(type: String?, incoming: Boolean = false): String {
        val t = type?.ifBlank { null } ?: "related_to"
        val l = relationLabels[t] ?: return t.replace('_', ' ')
        return if (incoming) l.second else l.first
    }

    /**
     * Status record tables (src/constants.py `STATUS_*`): labels by `state` or `state:reason`, action words, live
     * states, the marker of the agent's own count, the ping area and the backstop poll.
     */
    data class StatusSpec(
        val kinds: List<String> = emptyList(),
        val states: List<String> = emptyList(),
        val liveStates: Set<String> = emptySet(),
        val labels: Map<String, String> = emptyMap(),
        val actions: Map<String, String> = emptyMap(),
        val sources: List<String> = emptyList(),
        val modelMark: String = "",
        val pingArea: String = "",
        val backstopSeconds: Int = 0,
    ) {
        /** Server words of [state] (`state:reason` first); the raw state when unknown. */
        fun label(state: String, reason: String = ""): String =
            (if (reason.isNotBlank()) labels["$state:$reason"] else null) ?: labels[state] ?: state
    }

    /**
     * Needs-you decisions (src/constants.py `DECIDE_LATER_*`, `SEEN_LISTS`, `DECISION_STALE_*`,
     * `NEEDS_YOU_DECISION_SOURCES`): one Decide later length for every kind; a 409 with [staleCode] closes a card.
     */
    data class InboxSpec(
        val decideLaterSeconds: Long = 0,
        val decideLaterLabel: String = "",
        val seenLists: List<String> = emptyList(),
        val staleCode: String = "",
        val staleText: String = "",
        val sources: List<String> = emptyList(),
    )

    data class Channel(val id: String, val label: String, val description: String, val important: Boolean)

    /** [arg]: fixed text or `{field}` placeholders from the link; a missing field: no arg, or the target screen when [needed]. */
    data class NeedsOpen(val feature: String, val arg: String?, val needed: Boolean) {
        fun argFor(link: JsonObject): Pair<Boolean, String?> {
            val tpl = arg ?: return true to null
            var missing = false
            val out = PLACEHOLDER.replace(tpl) { m ->
                val v = (link[m.groupValues[1]] as? JsonPrimitive)?.contentOrNull?.takeIf { it.isNotBlank() }
                if (v == null) missing = true
                v.orEmpty()
            }
            return if (missing) !needed to null else true to out
        }
    }

    data class Note(val title: String, val body: String, val url: String?, val linkLabel: String?)

    data class EmailPreset(
        val key: String, val label: String, val wizard: String?, val emailExample: String?,
        val imapHost: String, val imapPort: Int, val imapStartTls: Boolean,
        val smtpHost: String, val smtpPort: Int, val smtpSecurity: String,
        val oauth: String? = null, val note: Note? = null,
    )

    companion object {
        private val PLACEHOLDER = Regex("\\{([a-z_]+)\\}")

        private fun gmailNote() = Note("Gmail needs an App Password",
            "Your regular Google password won't work for IMAP. Generate a 16-character App Password (requires 2-Step Verification enabled) and paste it as the Password.",
            "https://myaccount.google.com/apppasswords", null)

        /** src/constants.py tables as of the snapshot; see the class comment. */
        val FALLBACK = AppSpec(
            channels = listOf(
                Channel("security", "Security", "Keys use, system status and Trust triage flags", true),
                Channel("turns", "Chat turns", "A chat turn finished while the app was closed", false),
                Channel("approvals", "Approvals", "A tool call waits for your OK", true),
                Channel("questions", "Questions", "The agent asked you something", true),
                Channel("plan_changes", "Plan changes", "A plan change waits for you", false),
                Channel("helpers", "Helpers and continuations", "Helpers, goals and project leads: finished, failed or stopped", false),
                Channel("automations", "Automations", "Automation results and failures", false),
                Channel("email", "Email", "New and urgent email", true),
                Channel("reminders", "Task reminders", "Reminders for your tasks", true),
                Channel("messages", "Messages", "Messages Outis sends you", true),
                Channel("other", "Other", "Research finished, reviews and other notices", false),
            ),
            sourceChannels = mapOf(
                "reminders" to "reminders", "automation_results" to "automations", "failures" to "automations",
                "approvals" to "approvals", "research_done" to "other", "urgent_email" to "email", "new_email" to "email",
                "mail_calendar" to "email",
                "system_review" to "other", "system_status" to "security", "trust_review" to "security",
                "plan_changes" to "plan_changes", "background_work" to "helpers", "goal" to "helpers", "project_lead" to "helpers",
                "turn_done" to "turns", "waiting_for_you" to "approvals", "queue" to "turns", "vault" to "security",
                "entity_questions" to "questions", "item_questions" to "questions", "forge" to "other", "projects" to "other", "ticktick_deletes" to "other", "model_hosts" to "other",
                "automation_done" to "automations", "knowledge_answers" to "questions", "messages" to "messages",
                "overnight" to "other",
            ),
            securitySources = setOf("vault", "system_status", "trust_review"),
            needsOpen = mapOf(
                "automation" to NeedsOpen("automations", "{automation_id}", false),
                "memory_conflicts" to NeedsOpen("memory", "conflicts", false),
                "entity_questions" to NeedsOpen("entities", "questions", false),
                "research" to NeedsOpen("research", "{project_id}", false),
                "todo" to NeedsOpen("tasks", "{id}", true),
                "email_pending" to NeedsOpen("email", "scheduled", false),
                "email_message" to NeedsOpen("email", "{folder}:{uid}", true),
                "trust_item" to NeedsOpen("trust", "{store}:{id}", true),
                "vault_proposal" to NeedsOpen("vault", "proposals", false),
                "vault_page" to NeedsOpen("notes", "{path}", true),
                "skill" to NeedsOpen("skills", "{name}", true),
            ),
            needsTargets = mapOf(
                "chats" to "chats", "automations" to "automations", "memory" to "memory",
                "entities" to "entities", "research" to "research", "tasks" to "tasks", "email" to "email", "projects" to "projects",
                "notes" to "notes", "trust" to "trust", "vault" to "vault", "lookout" to "lookout", "skills" to "skills",
                "notifications" to "today",
            ),
            wikiToolFolders = setOf("Entities", "Memory", "Manual", "Plans", "Skills"),
            emailPresets = listOf(
                EmailPreset("gmail", "Gmail", "Gmail", "you@gmail.com", "imap.gmail.com", 993, false, "smtp.gmail.com", 465, "ssl", note = gmailNote()),
                EmailPreset("google_workspace", "Google Workspace / .edu", null, "you@yourschool.edu", "imap.gmail.com", 993, false,
                    "smtp.gmail.com", 587, "starttls", oauth = "google"),
                EmailPreset("migadu", "Migadu", null, "you@yourdomain.com", "imap.migadu.com", 993, false, "smtp.migadu.com", 465, "ssl"),
                EmailPreset("icloud", "iCloud", "iCloud", "you@icloud.com", "imap.mail.me.com", 993, false, "smtp.mail.me.com", 587, "starttls",
                    note = Note("iCloud needs an App-Specific Password",
                        "Sign in to your Apple ID, go to Sign-In and Security → App-Specific Passwords, and generate one (requires 2FA on your Apple ID).",
                        "https://account.apple.com/account/manage", null)),
                EmailPreset("outlook", "Outlook / Office 365", "Outlook", "you@outlook.com", "outlook.office365.com", 993, false,
                    "smtp.office365.com", 587, "starttls",
                    note = Note("Outlook / Office 365 needs OAuth",
                        "Microsoft disables normal password login for IMAP/SMTP in most Outlook and Microsoft 365 accounts. Outis does not support Microsoft OAuth/Graph mail yet, so this preset is only a placeholder for future support.",
                        "https://learn.microsoft.com/exchange/clients-and-mobile-in-exchange-online/disable-basic-authentication-in-exchange-online",
                        "Read Microsoft note")),
                EmailPreset("fastmail", "Fastmail", "Fastmail", "you@fastmail.com", "imap.fastmail.com", 993, false, "smtp.fastmail.com", 465, "ssl"),
                EmailPreset("yahoo", "Yahoo", null, "you@yahoo.com", "imap.mail.yahoo.com", 993, false, "smtp.mail.yahoo.com", 465, "ssl",
                    note = Note("Yahoo needs an App Password",
                        "Generate an App Password from Yahoo Account Security (requires 2-Step Verification enabled) and paste it as the Password.",
                        "https://login.yahoo.com/account/security/app-passwords", null)),
                EmailPreset("dovecot", "Dovecot IMAP (no SMTP)", null, "you@example.com", "", 31143, false, "", 465, "ssl"),
            ),
            emailTags = linkedMapOf(
                "urgent" to "Urgent", "reply-soon" to "Reply soon", "action-needed" to "Action needed",
                "calendar" to "Calendar", "bills" to "Bills", "receipt" to "Receipt", "travel" to "Travel",
            ),
            emailFilters = listOf(
                "all" to "All", "unread" to "Unread", "favorites" to "Favourites", "undone" to "Undone",
                "reminders" to "Reminders", "unanswered" to "Unanswered", "pending_30d" to "Pending · 30d",
                "stale_30d" to "Stale · >30d", "tag:urgent" to "Urgent", "tag:reply-soon" to "Reply soon",
                "tag:action-needed" to "Action needed", "tag:calendar" to "Calendar", "tag:bills" to "Bills",
                "tag:receipt" to "Receipt", "tag:travel" to "Travel", "tag:spam" to "Spam",
            ),
            leadCaps = Triple(24 * 14, 5000, 500),
            leadStateWords = mapOf(
                "todo" to "to do", "running" to "in progress", "checking" to "being checked", "queued" to "waiting to start",
                "needs_you" to "needs you", "stuck" to "stuck", "done" to "done", "failed" to "failed", "stopped" to "stopped",
            ),
            heartbeatSeconds = 300,
            personaCaps = mapOf(
                "avoid" to 500, "greeting" to 300, "hand_back" to 300, "instructions" to 6000, "intro" to 500, "name" to 60,
                "review_lens" to 600, "skills" to 6, "tidy_lens" to 600, "use_when" to 400, "use_when_example_chars" to 120,
                "use_when_examples" to 4, "working_style" to 1200,
            ),
            personaIcons = listOf("compass", "search", "terminal", "book", "mail", "list", "eye", "pen", "brush", "user"),
            perspectivesMax = 6,
            researchStatus = mapOf(
                "awaiting_answers" to "Needs answers", "cancelled" to "Cancelled", "done" to "Done", "draft" to "Draft",
                "error" to "Failed", "running" to "Researching", "writing" to "Writing",
            ),
            researchPhases = mapOf(
                "check" to "Check", "consolidate" to "Consolidate", "done" to "Done", "outline" to "Outline", "proposals" to "Proposals",
                "questions" to "Questions", "questions2" to "Follow-up questions", "render" to "Render", "review" to "Review",
                "rounds" to "Research rounds", "scan" to "First scan", "write" to "Write",
            ),
            researchFilters = listOf(
                "all" to "All", "pinned" to "Saved", "awaiting_answers" to "Needs answers", "live" to "Running",
                "done" to "Done", "archived" to "Archived",
            ),
            approvalAnswers = mapOf("approve" to "Allow for this chat", "approve_task" to "Allow this time", "deny" to "Deny"),
            chatUploadMaxBytes = 20L * 1024 * 1024,
            shareMaxFileBytes = 25_000_000,
            shareMaxTotalBytes = 60_000_000,
            shareTypes = listOf(
                "image/*", "application/pdf", "text/plain", "text/markdown", "text/csv", "text/html",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                "application/vnd.oasis.opendocument.text", "application/epub+zip", "application/json",
            ),
            pdfMarginMm = Triple(5, 50, 20),
            pdfPageSizes = listOf("A4", "Letter", "Legal", "A5"),
            relationLabels = mapOf(
                "cares_for" to ("cares for" to "cared for by"), "client_of" to ("client of" to "has client"),
                "family" to ("family" to "family"), "hosted_by" to ("hosted by" to "hosts"),
                "identity_of" to ("identity of" to "has identity"), "kept_at" to ("kept at" to "keeps"),
                "knows" to ("knows" to "knows"), "lives_at" to ("lives at" to "home of"),
                "located_at" to ("located at" to "location of"), "member_of" to ("member of" to "has member"),
                "owns" to ("owns" to "owned by"), "part_of" to ("part of" to "includes"),
                "provided_by" to ("provided by" to "provides"), "registered_to" to ("registered to" to "has registered"),
                "registrar_of" to ("registrar of" to "registered with"), "related_to" to ("related to" to "related to"),
                "uses_service" to ("uses" to "used by"), "works_at" to ("works at" to "employs"),
            ),
            status = StatusSpec(
                kinds = listOf("chat_turn", "helper", "wakeup", "bg_job", "queue_item", "goal", "plan", "research",
                    "automation_run", "lead_run", "lookout_review", "model_host", "item_talk", "automation_reply",
                    "ticktick_sync", "doc_import", "image_gen", "gallery_tag", "reference_shelf", "skill_test", "wiki_rescan",
                    "research_queue", "embed_reindex", "data_export", "data_import", "trust_check", "speech_pack", "keys_scan",
                    "review_updates", "image_guard", "app_pause", "answer_intake", "video_render"),
                states = listOf("queued", "preparing", "running", "waiting", "waiting_you", "paused", "idle", "done", "failed", "stopped"),
                liveStates = setOf("queued", "preparing", "running", "waiting", "waiting_you", "paused"),
                labels = mapOf(
                    "done" to "Done", "failed" to "Failed", "idle" to "Not running", "paused" to "Paused",
                    "paused:answer" to "Waiting for you", "paused:app_pause" to "New work paused", "paused:archived" to "Parked: archived", "paused:limit" to "Paused at a limit", "paused:restart" to "Paused after restart", "paused:user" to "Paused",
                    "preparing" to "Preparing", "queued" to "Queued", "running" to "Running",
                    "running:claim" to "Checking the claim", "running:verify" to "Checking the result", "stopped" to "Stopped",
                    "waiting" to "Waiting", "waiting:cache" to "Waiting for the model cache", "waiting:fit" to "Fitting the model", "waiting:host" to "Waiting for the model host",
                    "waiting:model" to "Loading the model", "waiting:next_turn" to "Continues by itself", "waiting:other_chats" to "Waiting for other chats to finish", "waiting:time" to "Continues {when}",
                    "waiting:workers" to "Waiting for its workers", "waiting_you" to "Waiting for you",
                    "waiting_you:answer" to "Waiting for your answer", "waiting_you:approval" to "Waiting for your approval",
                    "waiting_you:card" to "Waiting for you", "waiting_you:image_model" to "Waiting for you: image-capable model", "waiting_you:plan" to "Waiting for your plan decision",
                ),
                actions = mapOf("answer" to "Answer", "cancel" to "Cancel", "open" to "Open", "pause" to "Pause", "resume" to "Resume",
                    "run_anyway" to "Run anyway", "stop" to "Stop"),
                sources = listOf("facts", "model"),
                modelMark = "agent reports",
                pingArea = "status",
                backstopSeconds = 60,
            ),
            inbox = InboxSpec(
                decideLaterSeconds = 3L * 86400,
                decideLaterLabel = "Decide later",
                seenLists = listOf("needs_you", "activity", "chats", "entities", "trust_new", "memory", "wiki", "documents", "skills"),
                staleCode = "stale",
                staleText = "Already changed",
                sources = listOf("alerts", "memory_conflicts", "tool_approvals", "plan_cards", "plan_changes", "draft_cards",
                    "wiki_rewrites", "review_proposals", "lookout_cards", "questions", "lead_questions",
                    "project_pulls", "project_purges", "held_automation_calls", "mcp_held", "research_waiting", "task_conflicts", "email_sends",
                    "mail_calendar_changes",
                    "review_cards", "relook_questions", "vault_proposals", "entity_questions",
                    "item_questions", "trust_flagged", "skill_tests", "knowledge_answers"),
            ),
        )

        /** A served spec over [base]: each section that parses replaces base's. */
        fun parse(root: JsonElement?, base: AppSpec = FALLBACK): AppSpec {
            val o = root as? JsonObject ?: return base
            val notify = o.obj("notify")
            val channels = notify?.arr("channels")?.mapNotNull { (it as? JsonObject)?.let { c ->
                Channel(c.s("id") ?: return@let null, c.s("label").orEmpty(), c.s("description").orEmpty(), c.b("important"))
            } }?.takeIf { it.isNotEmpty() }
            val sources = notify?.arr("sources")?.mapNotNull { it as? JsonObject }
            val sourceChannels = sources?.mapNotNull { s -> s.s("key")?.let { k -> s.s("channel")?.let { k to it } } }?.toMap()?.takeIf { it.isNotEmpty() }
            val security = sources?.filter { it.b("security") }?.mapNotNull { it.s("key") }?.toSet()
            val ny = o.obj("needs_you")
            val open = ny?.obj("open")?.mapNotNull { (k, v) -> (v as? JsonObject)?.let { e ->
                e.s("feature")?.let { f -> k to NeedsOpen(f, e.s("arg"), e.b("needed")) } } }?.toMap()?.takeIf { it.isNotEmpty() }
            val targets = ny?.obj("targets")?.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.contentOrNull?.let { k to it } }?.toMap()?.takeIf { it.isNotEmpty() }
            val folders = o.obj("wiki")?.arr("tool_folders")?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }?.toSet()?.takeIf { it.isNotEmpty() }
            val email = o.obj("email")
            val presets = email?.arr("presets")?.mapNotNull { (it as? JsonObject)?.let(::preset) }?.takeIf { it.isNotEmpty() }
            val tags = email?.arr("tags")?.mapNotNull { (it as? JsonObject)?.let { t -> t.s("tag")?.let { k -> k to (t.s("label") ?: k) } } }
                ?.let { linkedMapOf(*it.toTypedArray()) }?.takeIf { it.isNotEmpty() }
            val filters = email?.arr("filters")?.mapNotNull { (it as? JsonObject)?.let { f -> f.s("value")?.let { v -> v to (f.s("label") ?: v) } } }
                ?.takeIf { it.isNotEmpty() }
            val leads = o.obj("leads")
            val caps = leads?.obj("caps")?.let { c ->
                val h = c.i("hours"); val t = c.i("turns"); val ch = c.i("chats")
                if (h != null && t != null && ch != null) Triple(h, t, ch) else null
            }
            val words = leads?.obj("state_words")?.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.contentOrNull?.let { k to it } }?.toMap()?.takeIf { it.isNotEmpty() }
            val hb = o.obj("events")?.i("heartbeat_seconds")?.takeIf { it > 0 }
            val personas = o.obj("personas")
            val pCaps = personas?.obj("caps")?.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.intOrNull?.let { k to it } }?.toMap()?.takeIf { it.isNotEmpty() }
            val pIcons = personas?.arr("icons")?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }?.takeIf { it.isNotEmpty() }
            val pMax = personas?.i("perspectives_max")?.takeIf { it > 0 }
            val research = o.obj("research")
            val rStatus = research?.obj("status_labels")?.let(::words)
            val rPhases = research?.obj("phase_labels")?.let(::words)
            val rFilters = research?.arr("filters")?.mapNotNull { (it as? JsonObject)?.let { f -> f.s("value")?.let { v -> v to (f.s("label") ?: v) } } }
                ?.takeIf { it.isNotEmpty() }
            val answers = o.obj("approvals")?.obj("answers")?.let(::words)
            val up = o.obj("uploads")
            val chatMax = up?.l("chat_max_bytes")?.takeIf { it > 0 }
            val shareFile = up?.l("share_max_file_bytes")?.takeIf { it > 0 }
            val shareTotal = up?.l("share_max_total_bytes")?.takeIf { it > 0 }
            val shareTypes = up?.arr("share_types")?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }?.takeIf { it.isNotEmpty() }
            val docs = o.obj("documents")
            val margin = docs?.obj("pdf_margin_mm")?.let { m ->
                val lo = m.i("min"); val hi = m.i("max"); val d = m.i("default")
                if (lo != null && hi != null && lo <= hi) Triple(lo, hi, (d ?: lo).coerceIn(lo, hi)) else null
            }
            val sizes = docs?.arr("pdf_page_sizes")?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }?.takeIf { it.isNotEmpty() }
            val rel = o.obj("entities")?.obj("relation_labels")?.mapNotNull { (k, v) ->
                (v as? JsonObject)?.let { e -> e.s("out")?.let { out -> k to (out to (e.s("in") ?: out)) } }
            }?.toMap()?.takeIf { it.isNotEmpty() }
            val st = o.obj("status")?.let { j ->
                val labels = j.obj("labels")?.let(::words) ?: return@let null
                StatusSpec(
                    kinds = j.arr("kinds")?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.orEmpty(),
                    states = j.arr("states")?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.orEmpty(),
                    liveStates = j.arr("live_states")?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }?.toSet().orEmpty(),
                    labels = labels,
                    actions = j.obj("actions")?.let(::words).orEmpty(),
                    sources = j.arr("sources")?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.orEmpty(),
                    modelMark = j.s("model_mark").orEmpty(),
                    pingArea = j.s("ping_area").orEmpty(),
                    backstopSeconds = j.i("backstop_seconds") ?: 0,
                ).takeIf { it.liveStates.isNotEmpty() }
            }
            val inbox = o.obj("inbox")?.let { j ->
                InboxSpec(
                    decideLaterSeconds = j.l("decide_later_seconds") ?: return@let null,
                    decideLaterLabel = j.s("decide_later_label").orEmpty(),
                    seenLists = j.arr("seen_lists")?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.orEmpty(),
                    staleCode = j.s("stale_code") ?: return@let null,
                    staleText = j.s("stale_text").orEmpty(),
                    sources = j.arr("sources")?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.orEmpty(),
                ).takeIf { it.decideLaterSeconds > 0 && it.staleCode.isNotBlank() }
            }
            return AppSpec(
                channels = channels ?: base.channels,
                sourceChannels = sourceChannels ?: base.sourceChannels,
                securitySources = if (sourceChannels != null) security.orEmpty() else base.securitySources,
                needsOpen = open ?: base.needsOpen,
                needsTargets = targets ?: base.needsTargets,
                wikiToolFolders = folders ?: base.wikiToolFolders,
                emailPresets = presets ?: base.emailPresets,
                emailTags = tags ?: base.emailTags,
                emailFilters = filters ?: base.emailFilters,
                leadCaps = caps ?: base.leadCaps,
                leadStateWords = words ?: base.leadStateWords,
                heartbeatSeconds = hb ?: base.heartbeatSeconds,
                personaCaps = pCaps ?: base.personaCaps,
                personaIcons = pIcons ?: base.personaIcons,
                perspectivesMax = pMax ?: base.perspectivesMax,
                researchStatus = rStatus ?: base.researchStatus,
                researchPhases = rPhases ?: base.researchPhases,
                researchFilters = rFilters ?: base.researchFilters,
                approvalAnswers = answers ?: base.approvalAnswers,
                chatUploadMaxBytes = chatMax ?: base.chatUploadMaxBytes,
                shareMaxFileBytes = shareFile ?: base.shareMaxFileBytes,
                shareMaxTotalBytes = shareTotal ?: base.shareMaxTotalBytes,
                shareTypes = shareTypes ?: base.shareTypes,
                pdfMarginMm = margin ?: base.pdfMarginMm,
                pdfPageSizes = sizes ?: base.pdfPageSizes,
                relationLabels = rel ?: base.relationLabels,
                status = st ?: base.status,
                inbox = inbox ?: base.inbox,
            )
        }

        private fun preset(p: JsonObject): EmailPreset? {
            val imap = p.obj("imap") ?: return null
            val smtp = p.obj("smtp") ?: return null
            val note = p.obj("note")?.let { n -> Note(n.s("title").orEmpty(), n.s("body").orEmpty(), n.s("url"), n.s("link_label")) }
            return EmailPreset(
                key = p.s("key") ?: return null, label = p.s("label") ?: return null, wizard = p.s("wizard"), emailExample = p.s("email_example"),
                imapHost = imap.s("host").orEmpty(), imapPort = imap.i("port") ?: 993, imapStartTls = imap.b("starttls"),
                smtpHost = smtp.s("host").orEmpty(), smtpPort = smtp.i("port") ?: 465, smtpSecurity = smtp.s("security") ?: "ssl",
                oauth = p.s("oauth"), note = note,
            )
        }

        private fun JsonObject.obj(k: String) = this[k] as? JsonObject
        private fun JsonObject.arr(k: String) = this[k] as? JsonArray
        private fun JsonObject.s(k: String) = (this[k] as? JsonPrimitive)?.takeIf { it.isString }?.content
        private fun JsonObject.i(k: String) = (this[k] as? JsonPrimitive)?.intOrNull
        private fun JsonObject.b(k: String) = (this[k] as? JsonPrimitive)?.booleanOrNull == true
        private fun JsonObject.l(k: String) = (this[k] as? JsonPrimitive)?.longOrNull
        private fun words(o: JsonObject): Map<String, String>? =
            o.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.takeIf { it.isString }?.content?.let { k to it } }.toMap().takeIf { it.isNotEmpty() }
    }
}

/**
 * The spec in use: [AppSpec.FALLBACK] until [AppSpecStore] loads the cached or served copy.
 * Pure readers (channel of a source, needs-you target, wiki ranking) read [current]; open screens follow it.
 */
object AppSpecs {
    /** Snapshot state: composables that read it (directly or through a getter) recompose when a new copy lands. */
    var current: AppSpec by androidx.compose.runtime.mutableStateOf(AppSpec.FALLBACK)
}

object AppSpecPaths {
    const val SPEC = "/api/app/spec"
}
