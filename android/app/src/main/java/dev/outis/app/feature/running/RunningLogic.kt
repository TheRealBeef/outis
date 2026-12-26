package dev.outis.app.feature.running

import dev.outis.app.core.platform.DeepLinks
import dev.outis.app.feature.status.StatusRecord

/**
 * Words and grouping of the Running window (pure, JVM-tested); the web's static/js/running/index.js
 * `KIND`, `KIND_GROUP`, `GROUPS` and `groupRecords`.
 */
object RunningLogic {
    enum class Tab(val label: String) { RUNNING("Running"), ACTIVITY("Activity") }

    /** `activity` opens the Activity tab; anything else Running. */
    fun tab(arg: String?): Tab = if (arg?.trim() == DeepLinks.ACTIVITY_ARG) Tab.ACTIVITY else Tab.RUNNING

    /** The arg that opens [tab]. */
    fun arg(tab: Tab): String? = if (tab == Tab.ACTIVITY) DeepLinks.ACTIVITY_ARG else null

    /** What a record is, in the web's words (running/index.js `KIND`); unknown kinds read "Work". */
    val KIND_NAMES: Map<String, String> = mapOf(
        "chat_turn" to "Chat turn", "helper" to "Helper", "wakeup" to "Continuation", "bg_job" to "Background job",
        "queue_item" to "Queued chat", "goal" to "Goal", "plan" to "Plan", "research" to "Research",
        "automation_run" to "Automation", "lead_run" to "Project lead", "lookout_review" to "Lookout",
        "item_talk" to "Answer check", "automation_reply" to "Automation reply", "model_host" to "Model server",
        "ticktick_sync" to "TickTick sync", "doc_import" to "Document conversion", "image_gen" to "Image generation",
        "gallery_tag" to "Gallery tagging", "reference_shelf" to "Reference shelf", "skill_test" to "Skill test",
        "wiki_rescan" to "Wiki rescan", "research_queue" to "Research queue", "embed_reindex" to "Re-index",
        "data_export" to "Export", "data_import" to "Import", "trust_check" to "Trust check",
        "speech_pack" to "Speech pack", "keys_scan" to "Keys scan", "review_updates" to "Review for updates",
        "app_pause" to "All new work", "image_guard" to "Image model", "answer_intake" to "Answer",
    )

    fun kindName(kind: String): String = KIND_NAMES[kind] ?: "Work"

    /** Records with no chat: group by kind (unlisted kinds go to Other). */
    val KIND_GROUP: Map<String, String> = mapOf(
        "automation_run" to "automations", "automation_reply" to "automations", "review_updates" to "automations",
        "research" to "research", "research_queue" to "research",
        "ticktick_sync" to "tasks",
        "doc_import" to "knowledge", "reference_shelf" to "knowledge", "skill_test" to "knowledge", "wiki_rescan" to "knowledge", "answer_intake" to "knowledge",
        "model_host" to "models", "embed_reindex" to "models", "speech_pack" to "models",
        "data_export" to "data", "data_import" to "data",
        "trust_check" to "trust", "keys_scan" to "trust",
    )

    /** Group kind -> (title, rank); projects rank 0, chats 1. */
    val GROUPS: Map<String, Pair<String, Int>> = mapOf(
        "automations" to ("Automations" to 2), "research" to ("Research" to 3), "tasks" to ("Tasks" to 4),
        "knowledge" to ("Knowledge" to 5), "models" to ("Models" to 6), "data" to ("Data" to 7),
        "trust" to ("Trust" to 8), "other" to ("Other" to 9),
    )

    /** One chat's records under its heading (its turn first). */
    data class ChatGroup(val sid: String, val title: String, val href: String, val items: List<StatusRecord>)

    /** [kind] = `project`, `chats` or a [GROUPS] key; [href] = the heading's link (projects only). */
    data class Group(val key: String, val kind: String, val title: String, val href: String?, val items: List<StatusRecord>, val chats: List<ChatGroup>)

    /**
     * Records -> groups: projects first (by name), then chats with no project, then records with no chat by kind
     * group ([GROUPS] order). A chat's title is its turn record's title, else [chatNames], else "Untitled chat".
     */
    fun group(
        records: List<StatusRecord>,
        projectNames: Map<String, String> = emptyMap(),
        chatNames: Map<String, String> = emptyMap(),
    ): List<Group> {
        class G(val key: String, val kind: String, val title: String, val href: String?) {
            val items = mutableListOf<StatusRecord>()
            val chats = LinkedHashMap<String, Pair<MutableList<StatusRecord>, Array<String>>>()
        }
        val groups = LinkedHashMap<String, G>()
        fun group(key: String, kind: String, title: String, href: String?) = groups.getOrPut(key) { G(key, kind, title, href) }
        for (r in records) {
            if (r.key.isBlank()) continue
            val sid = r.sessionId.orEmpty()
            val pid = r.projectId.orEmpty()
            val g = when {
                pid.isNotEmpty() -> group("project:$pid", "project", projectNames[pid]?.ifBlank { null } ?: "Project", "#open=project:$pid")
                sid.isNotEmpty() -> group("chats", "chats", "Chats", null)
                else -> {
                    val k = KIND_GROUP[r.kind] ?: "other"
                    group(k, k, GROUPS.getValue(k).first, null)
                }
            }
            if (sid.isEmpty()) { g.items += r; continue }
            val (items, title) = g.chats.getOrPut(sid) { mutableListOf<StatusRecord>() to arrayOf("") }
            if (r.kind == "chat_turn") { items.add(0, r); if (r.title.isNotBlank()) title[0] = r.title } else items += r
        }
        fun rank(kind: String): Int = when (kind) { "project" -> 0; "chats" -> 1; else -> GROUPS[kind]?.second ?: 99 }
        return groups.values
            .map { g ->
                Group(g.key, g.kind, g.title, g.href, g.items.toList(), g.chats.map { (sid, v) ->
                    ChatGroup(sid, v.second[0].ifBlank { chatNames[sid]?.ifBlank { null } ?: "Untitled chat" }, "#open=chat:$sid", v.first.toList())
                })
            }
            .sortedWith(compareBy<Group> { rank(it.kind) }.thenBy { if (it.kind == "project") it.title.lowercase() else "" })
    }

    /** A row needs its title when the heading above does not already name it (a chat's turn, a lead under its project). */
    fun named(rec: StatusRecord, inChat: Boolean, heads: List<String>): Boolean =
        (inChat && rec.kind == "chat_turn") || (rec.title.isNotBlank() && rec.title in heads)

    /** Record actions that run in place; the rest (answer, open) follow the record's link. */
    val IN_PLACE_ACTIONS: Set<String> = setOf("stop", "cancel", "resume", "pause")

    /** Where a row tap goes: the record's link, else its chat (`#open=chat:<sid>`), else nowhere. */
    fun target(rec: StatusRecord): String? =
        rec.href?.takeIf { it.isNotBlank() } ?: rec.sessionId?.takeIf { it.isNotBlank() }?.let { "#open=chat:$it" }
}
