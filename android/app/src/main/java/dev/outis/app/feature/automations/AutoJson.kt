package dev.outis.app.feature.automations

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.intOrNull

/* Small readers for the raw JSON of the automations endpoints (fields the DTOs do not keep). */

internal fun JsonObject?.js(key: String): String? =
    (this?.get(key) as? JsonPrimitive)?.takeIf { it !is JsonNull }?.contentOrNull

internal fun JsonObject?.jb(key: String): Boolean =
    (this?.get(key) as? JsonPrimitive)?.let { it.booleanOrNull ?: (it.contentOrNull == "true") } ?: false

internal fun JsonObject?.ji(key: String): Int? =
    (this?.get(key) as? JsonPrimitive)?.let { it.intOrNull ?: it.doubleOrNull?.toInt() }

internal fun JsonObject?.jo(key: String): JsonObject? = this?.get(key) as? JsonObject

internal fun JsonObject?.ja(key: String): List<JsonElement> = (this?.get(key) as? JsonArray).orEmpty()

internal fun JsonObject?.jos(key: String): List<JsonObject> = ja(key).mapNotNull { it as? JsonObject }

internal fun JsonObject?.jstrs(key: String): List<String> =
    ja(key).mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p !is JsonNull }?.contentOrNull }

internal fun JsonObject?.has(key: String): Boolean = this?.get(key).let { it != null && it !is JsonNull }
