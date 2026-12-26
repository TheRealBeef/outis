package dev.outis.app.feature.entities

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.put

/** Meters on an entity (src/entities/meters.py; web entities/meters.js). A number with a unit that changes over
 * time, a service rule ("every N units since the last service"), due state, Mark serviced and the recent
 * history. No chart (the app has no chart widget). */
data class Meter(
    val id: String, val name: String, val unit: String, val value: Double?, val valueAt: String?,
    val every: Double?, val margin: Double?, val servicedValue: Double?, val servicedAt: String?,
    val due: String, val dueAt: Double?, val left: Double?, val webhook: Boolean,
)

data class MeterReading(val kind: String, val value: Double?, val at: String?, val source: String, val note: String)

object MetersLogic {
    private fun JsonObject.s(k: String): String? = (this[k] as? JsonPrimitive)?.takeIf { it.isString }?.contentOrNull
    private fun JsonObject.d(k: String): Double? = (this[k] as? JsonPrimitive)?.takeIf { !it.isString }?.doubleOrNull

    fun meter(o: JsonObject) = Meter(
        id = o.s("id").orEmpty(), name = o.s("name").orEmpty(), unit = o.s("unit").orEmpty(), value = o.d("value"),
        valueAt = o.s("value_at"), every = o.d("every"), margin = o.d("margin"), servicedValue = o.d("serviced_value"),
        servicedAt = o.s("serviced_at"), due = o.s("due") ?: "none", dueAt = o.d("due_at"), left = o.d("left"),
        webhook = (o["webhook"] as? JsonPrimitive)?.booleanOrNull ?: false,
    )

    /** `{meters: [...]}` of `GET /api/entities/{id}/meters`. */
    fun meters(e: JsonElement): List<Meter> =
        ((e as? JsonObject)?.get("meters") as? JsonArray).orEmpty().mapNotNull { (it as? JsonObject)?.let(::meter) }
            .filter { it.id.isNotEmpty() }

    /** `{history: [...]}` of `GET /api/meters/{id}/history`, newest first. */
    fun history(e: JsonElement): List<MeterReading> =
        ((e as? JsonObject)?.get("history") as? JsonArray).orEmpty().mapNotNull { it as? JsonObject }.map {
            MeterReading(it.s("kind") ?: "reading", it.d("value"), it.s("at"), it.s("source").orEmpty(), it.s("note").orEmpty())
        }

    /** 12,345 / 12.5 (web meters.js `fmtNum`). */
    fun num(v: Double?): String {
        if (v == null) return ""
        if (v == Math.floor(v) && !v.isInfinite() && kotlin.math.abs(v) < 1e15) return "%,d".format(java.util.Locale.UK, v.toLong())
        return "%,.2f".format(java.util.Locale.UK, v).trimEnd('0').trimEnd('.')
    }

    private fun unit(m: Meter) = if (m.unit.isNotBlank()) " ${m.unit}" else ""

    fun valueText(m: Meter): String = m.value?.let { num(it) + unit(m) } ?: "No reading yet"

    /** Web meters.js `dueText`: "Service due", "Service due soon: 400 km left", "Next service at ...", "". */
    fun dueText(m: Meter): String = when {
        m.due == "due" -> "Service due"
        m.due == "soon" -> "Service due soon: ${num(m.left)}${unit(m)} left"
        m.due == "ok" && m.dueAt != null -> "Next service at ${num(m.dueAt)}${unit(m)}"
        else -> ""
    }

    fun ruleText(m: Meter): String {
        val every = m.every ?: return ""
        var t = "Service every ${num(every)}${unit(m)}"
        if (m.margin != null && m.margin > 0) t += ", ${num(m.margin)}${unit(m)} early"
        m.servicedValue?.let { t += "; last at ${num(it)}${unit(m)}" }
        return t
    }

    /** A typed number ("12,500" ok); null when blank or not a number. */
    fun parse(text: String): Double? = text.trim().replace(",", "").takeIf { it.isNotEmpty() }?.toDoubleOrNull()

    fun historyLine(r: MeterReading, m: Meter): String =
        (if (r.kind == "service") "Serviced at " else "") + num(r.value) + unit(m)
}

private class MetersApi(private val api: OutisApi) {
    private fun enc(s: String) = java.net.URLEncoder.encode(s, "UTF-8")
    private fun num(v: Double?): JsonElement = v?.let { JsonPrimitive(it) } ?: JsonNull

    suspend fun list(entityId: String) = MetersLogic.meters(api.get("/api/entities/${enc(entityId)}/meters").jsonElement())
    suspend fun create(entityId: String, name: String, unit: String, value: Double?) {
        api.postJson("/api/entities/${enc(entityId)}/meters", buildJsonObject {
            put("name", name); put("unit", unit); put("value", num(value))
        })
    }
    suspend fun reading(id: String, value: Double) { api.postJson("/api/meters/${enc(id)}/reading", buildJsonObject { put("value", value) }) }
    suspend fun serviced(id: String, value: Double?) {
        api.postJson("/api/meters/${enc(id)}/serviced", buildJsonObject { if (value != null) put("value", value) })
    }
    suspend fun rule(id: String, every: Double?, margin: Double?) {
        api.patchJson("/api/meters/${enc(id)}", buildJsonObject { put("every", num(every)); put("margin", num(margin)) })
    }
    suspend fun remove(id: String) { api.delete("/api/meters/${enc(id)}") }
    suspend fun history(id: String) = MetersLogic.history(api.get("/api/meters/${enc(id)}/history", mapOf("limit" to 10)).jsonElement())
}

/** The Meters card of an entity's detail. */
@Composable
internal fun EntityMetersCard(api: OutisApi, entityId: String) {
    val mapi = remember(api) { MetersApi(api) }
    val scope = rememberCoroutineScope()
    var meters by remember(entityId) { mutableStateOf<List<Meter>?>(null) }
    var reload by remember { mutableStateOf(0) }
    var newName by remember(entityId) { mutableStateOf("") }
    var newUnit by remember(entityId) { mutableStateOf("") }
    var newValue by remember(entityId) { mutableStateOf("") }
    LaunchedEffect(entityId, reload) { attempt { mapi.list(entityId) }.onSuccess { meters = it } }
    fun write(block: suspend () -> Unit) { scope.launch { attempt { block() }.onSuccess { reload++ } } }

    CardGroup("Meters", count = meters?.size?.takeIf { it > 0 }) {
        val list = meters.orEmpty()
        if (meters != null && list.isEmpty()) {
            Text("Numbers that change over time, e.g. mileage or filter hours, with a service rule.",
                Modifier.padding(Space.md), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        }
        list.forEach { m -> MeterRow(m, mapi, ::write) }
        Row(Modifier.padding(Space.md), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            OutisTextField(newName, { newName = it }, Modifier.weight(1.4f), placeholder = "Meter, e.g. Mileage")
            OutisTextField(newUnit, { newUnit = it }, Modifier.weight(0.8f), placeholder = "Unit")
            OutisTextField(newValue, { newValue = it }, Modifier.weight(1f), placeholder = "Reading",
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
        }
        GhostButton("Add meter", modifier = Modifier.padding(start = Space.md, bottom = Space.md), enabled = newName.isNotBlank(), small = true, onClick = {
            val (n, u, v) = Triple(newName.trim(), newUnit.trim(), MetersLogic.parse(newValue))
            newName = ""; newUnit = ""; newValue = ""
            write { mapi.create(entityId, n, u, v) }
        })
    }
}

@Composable
private fun MeterRow(m: Meter, mapi: MetersApi, write: (suspend () -> Unit) -> Unit) {
    var reading by remember(m.id) { mutableStateOf("") }
    var ruleOpen by remember(m.id) { mutableStateOf(false) }
    var every by remember(m.id, m.every) { mutableStateOf(m.every?.let(MetersLogic::num).orEmpty()) }
    var margin by remember(m.id, m.margin) { mutableStateOf(m.margin?.let(MetersLogic::num).orEmpty()) }
    var history by remember(m.id) { mutableStateOf<List<MeterReading>?>(null) }
    var historyOpen by remember(m.id) { mutableStateOf(false) }
    LaunchedEffect(historyOpen, m.valueAt) { if (historyOpen) attempt { mapi.history(m.id) }.onSuccess { history = it } }
    Column(Modifier.padding(horizontal = Space.md, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            Text(m.name, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold)
            Text(MetersLogic.valueText(m), style = MaterialTheme.typography.bodyMedium)
            m.valueAt?.let { Text(DateText.isoDateTime(it), style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted) }
        }
        val due = MetersLogic.dueText(m)
        if (due.isNotEmpty()) Text(due, style = MaterialTheme.typography.labelMedium,
            color = if (m.due == "due") MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.muted,
            fontWeight = if (m.due == "due") FontWeight.SemiBold else null)
        val rule = MetersLogic.ruleText(m)
        if (rule.isNotEmpty()) Text(rule, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted)
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            OutisTextField(reading, { reading = it }, Modifier.weight(1f), placeholder = "New reading",
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
            GhostButton("Save", enabled = MetersLogic.parse(reading) != null, small = true, onClick = {
                val v = MetersLogic.parse(reading) ?: return@GhostButton
                reading = ""
                write { mapi.reading(m.id, v) }
            })
            if (m.every != null) GhostButton("Mark serviced", small = true, onClick = {
                val v = MetersLogic.parse(reading); reading = ""
                write { mapi.serviced(m.id, v) }
            })
        }
        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            GhostButton(if (historyOpen) "Hide history" else "History", small = true, onClick = { historyOpen = !historyOpen })
            GhostButton(if (m.every != null) "Rule" else "Add service rule", small = true, onClick = { ruleOpen = !ruleOpen })
            GhostButton("Remove", small = true, onClick = { write { mapi.remove(m.id) } })
        }
        if (ruleOpen) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            OutisTextField(every, { every = it }, Modifier.weight(1f), placeholder = "Every (${m.unit.ifBlank { "units" }})",
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
            OutisTextField(margin, { margin = it }, Modifier.weight(1f), placeholder = "Remind early",
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
            GhostButton("Save", small = true, onClick = {
                ruleOpen = false
                write { mapi.rule(m.id, MetersLogic.parse(every), MetersLogic.parse(margin)) }
            })
        }
        if (historyOpen) {
            val rows = history
            if (rows == null) Text("Loading…", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted)
            else if (rows.isEmpty()) Text("No readings yet.", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted)
            else rows.forEach { r ->
                Text(MetersLogic.historyLine(r, m) + " · " + DateText.isoDateTime(r.at) + " · " + r.source + (if (r.note.isNotBlank()) " · ${r.note}" else ""),
                    style = MaterialTheme.typography.labelSmall)
            }
        }
    }
}
