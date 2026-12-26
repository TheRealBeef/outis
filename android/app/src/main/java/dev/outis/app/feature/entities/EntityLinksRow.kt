package dev.outis.app.feature.entities

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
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
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.muted
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** One linked entity of an app item (`entities_for_target`, src/entities/store.py:1027-1049). */
@Serializable
data class LinkedEntity(
    @SerialName("link_id") val linkId: String = "",
    val id: String = "",
    val name: String = "",
    val kind: String = "person",
    val status: String = "confirmed",
)

@Serializable
private data class LinkedEntities(val entities: List<LinkedEntity> = emptyList())

/** Links of one item (src/entities/routes.py:265-269, 338-354; web entities/api.js forTarget / link / unlink). */
class EntityLinksApi(private val api: OutisApi) {
    /** [targetType] one of ENTITY_LINK_TARGETS (src/constants.py): note, task, event, email, document, memory, chat, file. */
    suspend fun forTarget(targetType: String, targetId: String): List<LinkedEntity> =
        api.get("/api/entities/links", mapOf("target_type" to targetType, "target_id" to targetId)).decode(LinkedEntities.serializer()).entities

    suspend fun link(entityId: String, targetType: String, targetId: String) {
        api.postJson("/api/entities/${java.net.URLEncoder.encode(entityId, "UTF-8")}/links",
            buildJsonObject { put("target_type", targetType); put("target_id", targetId) })
    }

    suspend fun unlink(linkId: String) { api.delete("/api/entities/links/${java.net.URLEncoder.encode(linkId, "UTF-8")}") }

    suspend fun search(q: String): List<Entity> = EntitiesApi(api).list(EntityView.All, q)

    suspend fun create(name: String, kind: String): Entity = EntitiesApi(api).create(name, kind)
}

/**
 * The "Entities" row of the Tasks detail pane and the Notes editor (static/js/entities/chips.js `mountEntityChips`):
 * linked entities as chips (tap opens the entity, x removes the link) and "Add entity" with a search picker
 * (pick, or create a new one). Drop it into a detail screen with the item's [targetType] / [targetId];
 * [onOpen] gets the entity id (e.g. `ctx.openFeature("entities", id)`).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun EntityLinksRow(
    api: OutisApi,
    targetType: String,
    targetId: String,
    onOpen: (String) -> Unit,
    modifier: Modifier = Modifier,
    onError: (String) -> Unit = {},
) {
    val links = remember(api) { EntityLinksApi(api) }
    val scope = rememberCoroutineScope()
    var linked by remember(targetType, targetId) { mutableStateOf<List<LinkedEntity>>(emptyList()) }
    var tick by remember { mutableIntStateOf(0) }
    var picking by remember { mutableStateOf(false) }
    LaunchedEffect(targetType, targetId, tick) {
        attempt { links.forTarget(targetType, targetId) }.onSuccess { linked = it }
    }
    Column(modifier.fillMaxWidth()) {
        SectionHeader("Entities", count = linked.size.takeIf { it > 0 })
        FlowRow(Modifier.padding(horizontal = Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            linked.forEach { e ->
                Pill(e.name, icon = kindIcon(e.kind), variant = PillVariant.Input, onClick = { onOpen(e.id) },
                    onRemove = {
                        scope.launch {
                            attempt { links.unlink(e.linkId) }.onFailure { onError(it.userText()) }
                            tick++
                        }
                    })
            }
            Pill("Add entity", variant = PillVariant.Add, onClick = { picking = true })
        }
    }
    if (picking) {
        LinkPicker(links, exclude = linked.map { it.id }.toSet(), onDismiss = { picking = false }) { entity ->
            picking = false
            scope.launch {
                attempt { links.link(entity.id, targetType, targetId) }.onFailure { onError(it.userText()) }
                tick++
            }
        }
    }
}

/** The picker (`attachEntityPicker`): search, pick, or "Create <q>" as a person (kind as the web's default). */
@Composable
private fun LinkPicker(links: EntityLinksApi, exclude: Set<String>, onDismiss: () -> Unit, onPick: (Entity) -> Unit) {
    val scope = rememberCoroutineScope()
    var q by remember { mutableStateOf("") }
    var results by remember { mutableStateOf<List<Entity>>(emptyList()) }
    var error by remember { mutableStateOf<String?>(null) }
    var kind by remember { mutableStateOf(EntityKind.PERSON.id) }
    LaunchedEffect(q) {
        kotlinx.coroutines.delay(150)
        attempt { links.search(q) }.onSuccess { results = it.filterNot { e -> e.id in exclude }.take(8); error = null }
            .onFailure { error = it.userText() }
    }
    OutisSheet(onDismiss = onDismiss, title = "Add entity") {
        Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            SearchField(q, { q = it }, Modifier.fillMaxWidth(), placeholder = "Search entities")
            error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
        }
        results.forEach { e ->
            ListRow(e.name, subtitle = EntityKind.one(e.kind), icon = kindIcon(e.kind), iconTint = MaterialTheme.colorScheme.muted,
                modifier = Modifier.padding(horizontal = Space.xs), onClick = { onPick(e) })
        }
        val name = q.trim()
        if (name.isNotEmpty() && results.none { it.name.equals(name, ignoreCase = true) }) {
            dev.outis.app.core.ui.components.PillRow {
                EntityKind.entries.forEach { k -> Pill(EntityKind.one(k.id), selected = kind == k.id, onClick = { kind = k.id }) }
            }
            ListRow("Create \"$name\"", subtitle = EntityKind.one(kind), icon = dev.outis.app.core.ui.OutisIcons.Plus, onClick = {
                scope.launch {
                    attempt { links.create(name, kind) }.onSuccess(onPick).onFailure { error = it.userText() }
                }
            })
        } else if (results.isEmpty() && error == null) {
            Text("Nothing matches.", Modifier.padding(horizontal = Space.gutter), color = MaterialTheme.colorScheme.muted)
        }
    }
}
