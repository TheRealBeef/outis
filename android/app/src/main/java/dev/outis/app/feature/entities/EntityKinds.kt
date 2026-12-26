package dev.outis.app.feature.entities

import dev.outis.app.core.network.a
import dev.outis.app.core.network.b
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.s

/** One per-kind field. [core] = top-level entity key; else a key of the entity's `fields` map. */
data class EntityField(
    val key: String,
    val label: String,
    val type: String = "text",
    val multi: Boolean = false,
    val core: Boolean = false,
)

/**
 * An entity kind and its fields: the server's `GET /api/entities/kinds` once read ([load]), else the built-in
 * copy of src/constants.py `ENTITY_KIND_SPEC` / `LEGACY_ENTITY_KIND_SPEC` (change both together).
 * [icon] = Lucide name, drawn by `kindIcon`.
 */
data class EntityKind(
    val id: String,
    val label: String,
    val one: String,
    val icon: String,
    val fields: List<EntityField> = emptyList(),
    val legacy: Boolean = false,
) {
    companion object {
        private fun f(key: String, label: String, type: String = "text", multi: Boolean = false, core: Boolean = false) =
            EntityField(key, label, type, multi, core)
        private val EMAILS = f("emails", "Emails", "email", multi = true, core = true)
        private val PHONES = f("phones", "Phones", "phone", multi = true, core = true)
        private val ADDRESS = f("address", "Address", core = true)
        private val BIRTHDAY = f("birthday", "Birthday", "date", core = true)

        val PERSON = EntityKind("person", "People", "Person", "user-round", listOf(
            EMAILS, PHONES, f("title", "Title", core = true), f("org", "Organisation", core = true), ADDRESS, BIRTHDAY))
        val ORG = EntityKind("org", "Organisations", "Organisation", "building-2", listOf(
            EMAILS, PHONES, f("url", "Website", "url"), ADDRESS))
        val GROUP = EntityKind("group", "Groups", "Group", "users", listOf(
            f("group_type", "Type of group"), f("chat", "Group chat")))
        val PLACE = EntityKind("place", "Places", "Place", "map-pin", listOf(
            ADDRESS, f("coordinates", "Coordinates"), f("hours", "Opening hours"), PHONES, f("url", "Website", "url")))
        val SERVICE = EntityKind("service", "Services", "Service", "credit-card", listOf(
            f("url", "Website", "url"), f("account", "Account name or email"), f("plan", "Plan"),
            f("renewal", "Renewal date", "date"), f("vault_entry", "Keys entry")))
        val IDENTITY = EntityKind("identity", "Online identities", "Online identity", "at-sign", listOf(
            f("platform", "Platform"), f("handle", "Handle"), f("url", "Profile link", "url")))
        val VEHICLE = EntityKind("vehicle", "Vehicles", "Vehicle", "car", listOf(
            f("make_model", "Make and model"), f("plate", "Plate"), f("vin", "VIN"), f("year", "Year")))
        val DEVICE = EntityKind("device", "Devices", "Device", "plug", listOf(
            f("make_model", "Make and model"), f("serial", "Serial number"), f("bought", "Bought", "date"),
            f("warranty", "Warranty until", "date"), f("url", "Manual or support page", "url")))
        val DOMAIN = EntityKind("domain", "Domains", "Domain", "earth", listOf(
            f("url", "Website", "url"), f("expires", "Expires", "date")))
        val PET = EntityKind("pet", "Pets", "Pet", "paw-print", listOf(
            f("species", "Species"), f("breed", "Breed"), BIRTHDAY, f("food", "Food"), f("dates", "Important dates", multi = true)))

        /** Built-in kinds, in server order. */
        val FALLBACK: List<EntityKind> = listOf(PERSON, ORG, GROUP, PLACE, SERVICE, IDENTITY, VEHICLE, DEVICE, DOMAIN, PET)

        /** Built-in old kinds. */
        val FALLBACK_LEGACY: List<EntityKind> = listOf(
            EntityKind("project", "Projects (old)", "Project (old kind)", "briefcase", legacy = true),
            EntityKind("thing", "Things (old)", "Thing (old kind)", "box", legacy = true),
            EntityKind("topic", "Topics (old)", "Topic (old kind)", "hash", legacy = true),
        )

        @Volatile private var served: Pair<List<EntityKind>, List<EntityKind>>? = null
        private val read = dev.outis.app.core.network.SharedRead<Pair<List<EntityKind>, List<EntityKind>>>(KINDS_FRESH_MS)
        private const val KINDS_FRESH_MS = 60 * 60_000L

        /** Kinds offered for new entities, in server order. */
        val entries: List<EntityKind> get() = served?.first ?: FALLBACK

        /** Old rows only: shown and editable, never offered. */
        val LEGACY: List<EntityKind> get() = served?.second ?: FALLBACK_LEGACY

        /** `GET /api/entities/kinds` body -> (kinds, legacy); null when it has no usable kinds. */
        fun parse(root: kotlinx.serialization.json.JsonElement?): Pair<List<EntityKind>, List<EntityKind>>? {
            val o = root as? kotlinx.serialization.json.JsonObject ?: return null
            fun kind(e: kotlinx.serialization.json.JsonElement, legacy: Boolean): EntityKind? {
                val k = e as? kotlinx.serialization.json.JsonObject ?: return null
                val id = k.s("id")?.takeIf { it.isNotBlank() } ?: return null
                val fields = k.a("fields").mapNotNull { fe ->
                    val fo = fe as? kotlinx.serialization.json.JsonObject ?: return@mapNotNull null
                    EntityField(fo.s("key") ?: return@mapNotNull null, fo.s("label").orEmpty(), fo.s("type") ?: "text", fo.b("multi"), fo.b("core"))
                }
                return EntityKind(id, k.s("label") ?: id, k.s("one") ?: id, k.s("icon").orEmpty(), fields, legacy)
            }
            val kinds = o.a("kinds").mapNotNull { kind(it, false) }.takeIf { it.isNotEmpty() } ?: return null
            return kinds to o.a("legacy").mapNotNull { kind(it, true) }
        }

        /** Reads the server's kinds once an hour (shared read); a failed read keeps the current ones. */
        suspend fun load(api: dev.outis.app.core.network.OutisApi) {
            dev.outis.app.core.ui.attempt {
                read.get { parse(api.get("/api/entities/kinds").jsonElement()) ?: error("no kinds") }
            }.onSuccess { served = it }
        }

        fun of(id: String?): EntityKind? = entries.firstOrNull { it.id == id } ?: LEGACY.firstOrNull { it.id == id }
        fun one(id: String?): String = of(id)?.one ?: id.orEmpty()
        fun fields(id: String?): List<EntityField> = of(id)?.fields.orEmpty()

        /** Kind picker for an entity: the current kinds, plus [current] when it is a legacy one. */
        fun choices(current: String?): List<EntityKind> =
            entries + listOfNotNull(LEGACY.firstOrNull { it.id == current })
    }
}

/** Relation wording (from side, other side): app spec `entities.relation_labels` (src/constants.py ENTITY_RELATION_LABELS). */
object EntityRelations {
    val LABELS: Map<String, Pair<String, String>> get() = dev.outis.app.core.network.AppSpecs.current.relationLabels

    /** Wording from this entity ([incoming] = read from the other side); unknown types: underscores to spaces. */
    fun label(type: String, incoming: Boolean = false): String =
        dev.outis.app.core.network.AppSpecs.current.relationText(type, incoming)
}
