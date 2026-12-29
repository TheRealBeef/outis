package dev.outis.app.feature.projects

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalUriHandler
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.shell.FeatureContext
import kotlinx.coroutines.launch
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerialName
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put


@Serializable
data class EntityRef(val id: String = "", val name: String = "", val kind: String = "", val missing: Boolean = false)

@Serializable
data class PartRow(
    val id: String = "", val part: String = "", val qty: Double = 1.0, val state: String = "need",
    val supplier: EntityRef? = null, val price: Double? = null, val link: String = "", val note: String = "",
)

@Serializable
data class PurchaseLink(val kind: String = "url", val label: String = "", val url: String = "", val path: String = "",
                        val uid: String = "", val folder: String = "", val account: String = "")

@Serializable
data class PurchaseRow(
    val id: String = "", val order: String = "", val cost: Double? = null, val supplier: EntityRef? = null,
    val date: String = "", val delivery: String = "", val delivered: Boolean = false,
    val links: List<PurchaseLink> = emptyList(), val note: String = "",
)

@Serializable
data class BuildData(val budget: Double? = null, val currency: String = "", val parts: List<PartRow> = emptyList(),
                     val purchases: List<PurchaseRow> = emptyList())

@Serializable
data class PersonRow(val id: String = "", val entity: EntityRef = EntityRef(), val role: String = "")

@Serializable
data class SectionDates(val start: String = "", val target: String = "", val done: String = "")

@Serializable
data class PlaceData(val place: EntityRef? = null, val dates: SectionDates = SectionDates(), val people: List<PersonRow> = emptyList())

@Serializable
data class MeasurementRow(val id: String = "", val name: String = "", val value: String = "", val unit: String = "",
                          val date: String = "", val note: String = "")

@Serializable
data class DatasheetRow(val id: String = "", val path: String = "", val title: String = "")

@Serializable
data class MediaData(@SerialName("album_id") val albumId: String = "", val measurements: List<MeasurementRow> = emptyList(),
                     val specs: String = "", val datasheets: List<DatasheetRow> = emptyList())

@Serializable
data class BuildTotals(val budget: Double? = null, val planned: Double = 0.0, val spent: Double = 0.0, val left: Double? = null,
                       val currency: String = "", val parts: Map<String, Int> = emptyMap())

@Serializable
data class SectionsView(
    val on: List<String> = listOf("steps"),
    val chosen: Boolean = false,
    val build: BuildData = BuildData(),
    val place: PlaceData = PlaceData(),
    val media: MediaData = MediaData(),
    val totals: BuildTotals = BuildTotals(),
    val pages: Map<String, String> = emptyMap(),
    val keys: List<String> = SECTION_KEYS,
    val words: Map<String, String> = SECTION_WORDS,
    @SerialName("part_states") val partStates: List<String> = listOf("need", "ordered", "have"),
)

internal const val SECTIONS_BAR = "sections"
internal val SECTION_KEYS = listOf("code", "build", "place", "media", "steps")
internal val SECTION_WORDS = mapOf("code" to "Code", "build" to "Build", "place" to "Place and time",
    "media" to "Media and specs", "steps" to "Steps")
internal val SECTION_TEMPLATES = listOf("general" to "General", "code" to "Code", "build" to "Build", "hybrid" to "Hybrid")

/** `/api/projects/{pid}/sections` (GET view, PUT on, PATCH one section, POST media album). */
class ProjectSectionsApi(private val api: OutisApi) {
    suspend fun get(pid: String): SectionsView = api.get("/api/projects/$pid/sections").decode(SectionsView.serializer())

    suspend fun setOn(pid: String, on: List<String>): SectionsView =
        api.putJson("/api/projects/$pid/sections", buildJsonObject { put("on", strings(on)) }).decode(SectionsView.serializer())

    suspend fun patch(pid: String, section: String, body: JsonObject): SectionsView =
        api.patchJson("/api/projects/$pid/sections/$section", body).decode(SectionsView.serializer())

    suspend fun fields(pid: String, section: String, fields: JsonObject) = patch(pid, section, buildJsonObject { put("fields", fields) })

    suspend fun addRow(pid: String, section: String, table: String, row: JsonObject) =
        patch(pid, section, buildJsonObject { put("table", table); put("rows", JsonArray(listOf(row))) })

    suspend fun removeRow(pid: String, section: String, table: String, id: String) =
        patch(pid, section, buildJsonObject { put("table", table); put("remove", strings(listOf(id))) })

    suspend fun album(pid: String): SectionsView = api.postJson("/api/projects/$pid/sections/media/album").decode(SectionsView.serializer())

    companion object {
        fun strings(items: List<String>): JsonArray = buildJsonArray { items.forEach { add(JsonPrimitive(it)) } }

        /** Typed entity name -> `{"name"}` (server resolves one exact match); blank -> null. */
        fun entity(name: String): JsonElement? = name.trim().takeIf { it.isNotEmpty() }?.let { buildJsonObject { put("name", it) } }

        fun nextState(states: List<String>, cur: String): String = states.getOrElse((states.indexOf(cur) + 1) % states.size) { "need" }

        fun money(x: Double?, cur: String): String =
            if (x == null) "" else (if (x == Math.floor(x)) x.toLong().toString() else "%.2f".format(x)) + if (cur.isNotBlank()) " $cur" else ""
    }
}

/** New project dialog: template only switches sections on. */
@Composable
internal fun SectionTemplatePicker(value: String, onPick: (String) -> Unit) {
    Text("Template", style = MaterialTheme.typography.labelMedium)
    Row(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
        SECTION_TEMPLATES.forEach { (k, label) ->
            if (k == value) PrimaryButton(label, { }, small = true) else GhostButton(label, { onPick(k) }, small = true)
        }
    }
}

/** Overview: section switches, then the Code card (when on) and one card per data section that is on. */
@Composable
internal fun ProjectSectionsCards(ctx: FeatureContext, pid: String, readOnly: Boolean, refreshKey: Int, notify: (String) -> Unit, only: String, onChanged: () -> Unit = {}) {
    val api = remember { ProjectSectionsApi(ctx.container.api) }
    val scope = rememberCoroutineScope()
    var view by remember(pid) { mutableStateOf<SectionsView?>(null) }
    var error by remember(pid) { mutableStateOf<String?>(null) }
    var bump by remember { mutableIntStateOf(0) }
    LaunchedEffect(pid, refreshKey, bump) {
        try { view = api.get(pid); error = null } catch (e: Exception) { error = e.userText() }
    }
    val run: (suspend () -> SectionsView) -> Unit = { call ->
        scope.launch { try { view = call(); onChanged() } catch (e: Exception) { notify(e.userText()) } }
    }
    Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
        if (only == SECTIONS_BAR) SectionSwitches(view, error, readOnly) { on -> run { api.setOn(pid, on) } }
        else if (only == "code") ProjectCodeCard(ctx, pid, readOnly, refreshKey, notify)
        else view?.let { v ->
            when (only) {
                "build" -> BuildCard(api, pid, v, readOnly, run)
                "place" -> PlaceCard(api, pid, v, readOnly, run)
                "media" -> MediaCard(ctx, api, pid, v, readOnly, run)
            }
        } ?: Text(error ?: "Loading…", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SectionSwitches(v: SectionsView?, error: String?, readOnly: Boolean, onChange: (List<String>) -> Unit) {
    OutisCard(title = "Sections", icon = OutisIcons.LayoutGrid) {
        if (v == null) {
            Text(error ?: "Loading…", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            return@OutisCard
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            v.keys.forEach { k ->
                val on = k in v.on
                val label = v.words[k] ?: k
                when {
                    readOnly -> if (on) Badge(label, tone = BadgeTone.Neutral)
                    on -> PrimaryButton(label, { onChange(v.on - k) }, small = true)
                    else -> GhostButton(label, { onChange(v.on + k) }, small = true)
                }
            }
            Badge("Log", tone = BadgeTone.Neutral)
        }
        Text("Log is always on. Switching a section off keeps its data.", style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(top = Space.xs))
    }
}

@Composable
private fun RowLine(title: String, sub: String, readOnly: Boolean, onTap: (() -> Unit)? = null, tapLabel: String = "", onRemove: () -> Unit) {
    Row(Modifier.fillMaxWidth().padding(top = Space.xs), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyMedium)
            if (sub.isNotBlank()) Text(sub, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        }
        if (!readOnly && onTap != null) GhostButton(tapLabel, onTap, small = true)
        if (!readOnly) GhostButton("", onRemove, icon = OutisIcons.X, small = true)
    }
}

private fun dbl(s: String): JsonElement? = s.trim().replace(',', '.').toDoubleOrNull()?.let { JsonPrimitive(it) }

@Composable
private fun BuildCard(api: ProjectSectionsApi, pid: String, v: SectionsView, readOnly: Boolean, run: (suspend () -> SectionsView) -> Unit) {
    var sheet by remember { mutableStateOf<String?>(null) }
    val b = v.build
    val t = v.totals
    val cur = b.currency
    OutisCard(title = "Build", icon = OutisIcons.Wrench,
        headerAction = if (!readOnly) ({ GhostButton("Budget", { sheet = "budget" }, icon = OutisIcons.SquarePen, small = true) }) else null) {
        Text(listOfNotNull(
            "Budget " + (ProjectSectionsApi.money(t.budget, cur).ifEmpty { "not set" }),
            "planned ${ProjectSectionsApi.money(t.planned, cur)}",
            "spent ${ProjectSectionsApi.money(t.spent, cur)}",
            t.left?.let { "left ${ProjectSectionsApi.money(it, cur)}" },
        ).joinToString(" · "), style = MaterialTheme.typography.bodySmall)
        Text("Parts", style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(top = Space.sm))
        if (b.parts.isEmpty()) Text("No parts yet.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        b.parts.forEach { p ->
            RowLine(
                "${p.part} × ${ProjectSectionsApi.money(p.qty, "")}",
                listOfNotNull(p.supplier?.name, ProjectSectionsApi.money(p.price, cur).ifEmpty { null }, p.note.ifBlank { null }).joinToString(" · "),
                readOnly, onTap = {
                    val next = ProjectSectionsApi.nextState(v.partStates, p.state)
                    run { api.addRow(pid, "build", "parts", buildJsonObject { put("id", p.id); put("state", next) }) }
                }, tapLabel = p.state,
            ) { run { api.removeRow(pid, "build", "parts", p.id) } }
        }
        if (!readOnly) GhostButton("Add a part", { sheet = "part" }, icon = OutisIcons.Plus, small = true)
        Text("Purchases", style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(top = Space.sm))
        if (b.purchases.isEmpty()) Text("No purchases yet.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        b.purchases.forEach { p ->
            RowLine(
                p.order + (ProjectSectionsApi.money(p.cost, cur).takeIf { it.isNotEmpty() }?.let { " · $it" } ?: ""),
                listOfNotNull(p.supplier?.name, p.date.ifBlank { null },
                    p.delivery.ifBlank { null }?.let { "delivery $it" + if (p.delivered) " (delivered)" else "" },
                    p.links.size.takeIf { it > 0 }?.let { "$it links" }).joinToString(" · "),
                readOnly,
            ) { run { api.removeRow(pid, "build", "purchases", p.id) } }
        }
        if (!readOnly) GhostButton("Add a purchase", { sheet = "purchase" }, icon = OutisIcons.Plus, small = true)
    }
    when (sheet) {
        "budget" -> FormSheet("Budget", listOf("Budget" to (b.budget?.let { ProjectSectionsApi.money(it, "") } ?: ""), "Currency" to cur),
            { sheet = null }) { f ->
            run { api.fields(pid, "build", buildJsonObject { put("budget", dbl(f[0]) ?: kotlinx.serialization.json.JsonNull); put("currency", f[1].trim()) }) }
        }
        "part" -> FormSheet("Add a part", listOf("Part" to "", "Quantity" to "1", "Price (each)" to "", "Supplier (entity name)" to "", "Link" to "", "Note" to ""),
            { sheet = null }) { f ->
            run {
                api.addRow(pid, "build", "parts", buildJsonObject {
                    put("part", f[0].trim()); dbl(f[1])?.let { put("qty", it) }; dbl(f[2])?.let { put("price", it) }
                    ProjectSectionsApi.entity(f[3])?.let { put("supplier", it) }; put("link", f[4].trim()); put("note", f[5].trim())
                })
            }
        }
        "purchase" -> FormSheet("Add a purchase", listOf("Order" to "", "Cost" to "", "Supplier (entity name)" to "", "Date (YYYY-MM-DD)" to "",
            "Delivery (YYYY-MM-DD)" to "", "Link (https://…)" to "", "Note" to ""), { sheet = null }) { f ->
            run {
                api.addRow(pid, "build", "purchases", buildJsonObject {
                    put("order", f[0].trim()); dbl(f[1])?.let { put("cost", it) }; ProjectSectionsApi.entity(f[2])?.let { put("supplier", it) }
                    put("date", f[3].trim()); put("delivery", f[4].trim()); put("note", f[6].trim())
                    f[5].trim().takeIf { it.isNotEmpty() }?.let { u -> put("links", JsonArray(listOf(buildJsonObject { put("kind", "url"); put("url", u) }))) }
                })
            }
        }
    }
}

@Composable
private fun PlaceCard(api: ProjectSectionsApi, pid: String, v: SectionsView, readOnly: Boolean, run: (suspend () -> SectionsView) -> Unit) {
    var sheet by remember { mutableStateOf<String?>(null) }
    val p = v.place
    OutisCard(title = "Place and time", icon = OutisIcons.MapPin,
        headerAction = if (!readOnly) ({ GhostButton("Edit", { sheet = "edit" }, icon = OutisIcons.SquarePen, small = true) }) else null) {
        Text("Place: " + (p.place?.name ?: "not set"), style = MaterialTheme.typography.bodySmall)
        Text(listOf("Start" to p.dates.start, "Target" to p.dates.target, "Done" to p.dates.done)
            .joinToString(" · ") { (k, d) -> "$k ${d.ifBlank { "-" }}" }, style = MaterialTheme.typography.bodySmall)
        Text("People", style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(top = Space.sm))
        if (p.people.isEmpty()) Text("No people yet.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        p.people.forEach { r -> RowLine(r.entity.name, r.role, readOnly) { run { api.removeRow(pid, "place", "people", r.id) } } }
        if (!readOnly) GhostButton("Add a person", { sheet = "person" }, icon = OutisIcons.Plus, small = true)
    }
    when (sheet) {
        "edit" -> FormSheet("Place and time", listOf("Place (entity name)" to (p.place?.name ?: ""), "Start (YYYY-MM-DD)" to p.dates.start,
            "Target" to p.dates.target, "Done" to p.dates.done), { sheet = null },
            hint = { f -> "The start is after the target.".takeIf { SectionText.startAfterTarget(f[1], f[2]) } }) { f ->
            run {
                api.fields(pid, "place", buildJsonObject {
                    put("place", ProjectSectionsApi.entity(f[0]) ?: kotlinx.serialization.json.JsonNull)
                    put("dates", buildJsonObject { put("start", f[1].trim()); put("target", f[2].trim()); put("done", f[3].trim()) })
                })
            }
        }
        "person" -> FormSheet("Add a person", listOf("Name (entity)" to "", "Role" to ""), { sheet = null }) { f ->
            run { api.addRow(pid, "place", "people", buildJsonObject { ProjectSectionsApi.entity(f[0])?.let { put("entity", it) }; put("role", f[1].trim()) }) }
        }
    }
}

@Composable
private fun MediaCard(ctx: FeatureContext, api: ProjectSectionsApi, pid: String, v: SectionsView, readOnly: Boolean,
                      run: (suspend () -> SectionsView) -> Unit) {
    var sheet by remember { mutableStateOf<String?>(null) }
    val m = v.media
    OutisCard(title = "Media and specs", icon = OutisIcons.Images) {
        if (m.albumId.isNotBlank()) GhostButton("Open Gallery", { ctx.openFeature("gallery", null) }, icon = OutisIcons.Images, small = true)
        else if (!readOnly) GhostButton("Make the project album", { run { api.album(pid) } }, icon = OutisIcons.Plus, small = true)
        else Text("No album.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        Text("Measurements", style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(top = Space.sm))
        if (m.measurements.isEmpty()) Text("No measurements yet.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        m.measurements.forEach { r ->
            RowLine("${r.name}: ${r.value} ${r.unit}".trim(), listOf(r.date, r.note).filter { it.isNotBlank() }.joinToString(" · "), readOnly) {
                run { api.removeRow(pid, "media", "measurements", r.id) }
            }
        }
        if (!readOnly) GhostButton("Add a measurement", { sheet = "measure" }, icon = OutisIcons.Plus, small = true)
        Row(Modifier.fillMaxWidth().padding(top = Space.sm), verticalAlignment = Alignment.CenterVertically) {
            Text("Specs", style = MaterialTheme.typography.labelMedium, modifier = Modifier.weight(1f))
            if (!readOnly) GhostButton("Edit", { sheet = "specs" }, icon = OutisIcons.SquarePen, small = true)
        }
        Text(m.specs.ifBlank { "No specs yet." }, style = MaterialTheme.typography.bodySmall,
            color = if (m.specs.isBlank()) MaterialTheme.colorScheme.muted else MaterialTheme.colorScheme.onSurface)
        if (m.datasheets.isNotEmpty()) {
            Text("Datasheets", style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(top = Space.sm))
            m.datasheets.forEach { d ->
                RowLine(d.title, d.path, readOnly, onTap = { ctx.openFeature("notes", d.path) }, tapLabel = "Open") {
                    run { api.removeRow(pid, "media", "datasheets", d.id) }
                }
            }
        }
    }
    when (sheet) {
        "measure" -> FormSheet("Add a measurement", listOf("Name" to "", "Value" to "", "Unit" to "", "Date (YYYY-MM-DD)" to "", "Note" to ""),
            { sheet = null }) { f ->
            run {
                api.addRow(pid, "media", "measurements", buildJsonObject {
                    put("name", f[0].trim()); put("value", f[1].trim()); put("unit", f[2].trim()); put("date", f[3].trim()); put("note", f[4].trim())
                })
            }
        }
        "specs" -> FormSheet("Specs", listOf("Specs" to m.specs), { sheet = null }, multiline = true) { f ->
            run { api.fields(pid, "media", buildJsonObject { put("specs", f[0]) }) }
        }
    }
}

/** Small edit sheet: labelled fields, Save sends them (the caller's `run` shows errors). */
@Composable
private fun FormSheet(title: String, fields: List<Pair<String, String>>, onDismiss: () -> Unit, multiline: Boolean = false,
                      hint: (List<String>) -> String? = { null }, onSave: (List<String>) -> Unit) {
    var values by remember { mutableStateOf(fields.map { it.second }) }
    OutisSheet(onDismiss = onDismiss, title = title) {
        Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            fields.forEachIndexed { i, (label, _) ->
                OutisTextField(values[i], { s -> values = values.toMutableList().also { it[i] = s } }, Modifier.fillMaxWidth(),
                    label = label, singleLine = !multiline)
            }
            hint(values)?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(Space.sm, Alignment.End)) {
                GhostButton("Cancel", onDismiss)
                PrimaryButton("Save", { onSave(values); onDismiss() })
            }
        }
    }
}
