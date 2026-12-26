package dev.outis.app.feature.research

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.OutisJson
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull

/**
 * One event of `GET /api/research/stream/{sid}` (src/research/routes.py:687-731):
 * `{...progress, status, category, mode, project_id?}` while running (progress keys from
 * src/research/pipeline.py:185-212 and the engine: phase, round, queries, total_sources,
 * total_findings, message, model), then `{status, final:true, error?, stopped_reason?}`; `{status:"not_found"}`
 * when the run is gone.
 */
data class ResearchProgress(
    val status: String = "running",
    val phase: String? = null,
    val round: Int? = null,
    val queries: Int? = null,
    val totalSources: Int? = null,
    val totalFindings: Int? = null,
    val message: String? = null,
    val model: String? = null,
    val projectId: String? = null,
    val final: Boolean = false,
    val error: String? = null,
    val stoppedReason: String? = null,
) {
    val notFound: Boolean get() = status == "not_found"
    /** True once nothing more will come (final event, gone, or failed). */
    val ended: Boolean get() = final || notFound || (status != "running" && status.isNotBlank())

    /** Mirrors the web's formatPhase (static/js/research/jobs.js:319-332), plus project phases' message. */
    fun label(maxRounds: Int? = null): String {
        if (notFound) return "Not running"
        if (final) return when (status) {
            "done" -> "Done"
            STOPPED -> stoppedLabel(stoppedReason)
            "cancelled" -> "Cancelled"
            else -> error?.let { "Failed: $it" } ?: "Failed"
        }
        val p = phase ?: return "Starting..."
        if (p.isBlank()) return message?.takeIf { it.isNotBlank() } ?: "Starting..."
        val rn = round?.let { r -> if (maxRounds != null && maxRounds > 0) "Round $r/$maxRounds: " else "Round $r: " }.orEmpty()
        return when (p) {
            "probing" -> "Probing model..."
            "planning" -> "Planning research strategy..."
            "searching" -> "${rn}Searching (${queries ?: 0} queries)"
            "reading" -> "${rn}Reading ${totalSources ?: 0} sources"
            "analyzing" -> "${rn}Analyzing ${totalFindings ?: 0} findings"
            "writing" -> "Writing report -- ${totalSources ?: 0} sources"
            else -> message?.takeIf { it.isNotBlank() }?.let { "$p: $it" } ?: p
        }
    }

    companion object {
        /** Parses one SSE `data:` payload; null when it is not a JSON object. */
        fun parse(data: String): ResearchProgress? {
            val o = attempt { OutisJson.parseToJsonElement(data.trim()) as? JsonObject }.getOrNull() ?: return null
            return fromJson(o)
        }

        fun fromJson(o: JsonObject): ResearchProgress = ResearchProgress(
            status = o.s("status") ?: "running",
            phase = o.s("phase"),
            round = o.n("round"),
            queries = o.n("queries"),
            totalSources = o.n("total_sources"),
            totalFindings = o.n("total_findings"),
            message = o.s("message"),
            model = o.s("model"),
            projectId = o.s("project_id"),
            final = (o["final"] as? JsonPrimitive)?.booleanOrNull == true,
            error = o.s("error"),
            stoppedReason = o.s("stopped_reason"),
        )

        private fun JsonObject.s(k: String): String? = (this[k] as? JsonPrimitive)?.contentOrNull
        private fun JsonObject.n(k: String): Int? = (this[k] as? JsonPrimitive)?.let { it.doubleOrNull?.toInt() }
    }
}
