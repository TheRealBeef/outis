package dev.outis.app.core.network

import dev.outis.app.core.ui.attempt
import io.ktor.client.statement.HttpResponse
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.DeserializationStrategy
import kotlinx.serialization.descriptors.StructureKind
import kotlinx.serialization.serializer
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.longOrNull

// ── Loose field readers: the server adds fields freely and Python may send 1/0, "3" or 3.0 ───

fun JsonElement?.obj(): JsonObject? = this as? JsonObject
fun JsonElement?.arr(): List<JsonElement> = (this as? JsonArray).orEmpty()

private fun JsonObject?.prim(key: String): JsonPrimitive? = (this?.get(key) as? JsonPrimitive)?.takeUnless { it is JsonNull }

/** Text of a string or number field; null when missing, null or not a primitive. */
fun JsonObject?.s(key: String): String? = prim(key)?.contentOrNull

/** Whole number: `3`, `3.0` and `"3"` all read 3. */
fun JsonObject?.i(key: String): Int? = l(key)?.toInt()

fun JsonObject?.l(key: String): Long? = prim(key)?.let { it.longOrNull ?: it.contentOrNull?.toDoubleOrNull()?.toLong() }

fun JsonObject?.d(key: String): Double? = prim(key)?.let { it.doubleOrNull ?: it.contentOrNull?.toDoubleOrNull() }

/** `true`, `"true"` and `1` read true; anything else false. */
fun JsonObject?.b(key: String): Boolean = prim(key)?.let { it.booleanOrNull ?: (it.contentOrNull == "true" || it.contentOrNull == "1") } ?: false

fun JsonObject?.o(key: String): JsonObject? = this?.get(key) as? JsonObject
fun JsonObject?.a(key: String): List<JsonElement> = (this?.get(key) as? JsonArray).orEmpty()

// ── Response decoders ───────────────────────────────────────────

/** Body size from which the decoders parse on Dispatchers.Default. */
const val OFF_MAIN_PARSE_CHARS = 16_384

/** [parse] of [text], on Dispatchers.Default when the body is big. */
suspend fun <T> parseOffMainIfBig(text: String, parse: (String) -> T): T =
    if (text.length < OFF_MAIN_PARSE_CHARS) parse(text) else withContext(Dispatchers.Default) { parse(text) }

/** JSON of [text]; a blank text (204, empty 200) reads as `{}`. Malformed text throws. */
fun parseJson(text: String): JsonElement = OutisJson.parseToJsonElement(text.ifBlank { "{}" })

/**
 * The body as an object. Blank (204, empty 200) or a non-object JSON reads as `{}`; a non-blank body that is not
 * JSON (a captive portal's or proxy's HTML 200) throws, so it never passes for an empty list or a success.
 */
suspend fun HttpResponse.json(): JsonObject = parseOffMainIfBig(bodyAsText()) { parseJson(it) as? JsonObject } ?: JsonObject(emptyMap())

/**
 * [json] for action answers that are optional: an unreadable or malformed body also reads as `{}` (the call's
 * status already said whether it worked).
 */
suspend fun HttpResponse.jsonOrEmpty(): JsonObject {
    val text = attempt { bodyAsText() }.getOrNull() ?: return JsonObject(emptyMap())
    return parseOffMainIfBig(text) { attempt { parseJson(it) as? JsonObject }.getOrNull() } ?: JsonObject(emptyMap())
}

/** The body as any JSON (lists, objects). Blank reads as `{}`; malformed throws (a read whose data matters). */
suspend fun HttpResponse.jsonElement(): JsonElement = parseOffMainIfBig(bodyAsText(), ::parseJson)

/** Text a blank body stands for: `[]` for a list type, `{}` otherwise (204 / empty 200 decode as defaults). */
fun blankBodyAs(s: DeserializationStrategy<*>): String =
    if (s.descriptor.kind == StructureKind.LIST) "[]" else "{}"

/** [text] decoded as [s]; blank as [blankBodyAs]; malformed or missing required fields throw. */
fun <T> decodeText(s: DeserializationStrategy<T>, text: String): T =
    OutisJson.decodeFromString(s, text.ifBlank { blankBodyAs(s) })

/** The body as [s], the one typed decoder of every Api class ([decodeText]; big bodies off main). */
suspend fun <T> HttpResponse.decode(s: DeserializationStrategy<T>): T = parseOffMainIfBig(bodyAsText()) { decodeText(s, it) }

/** The body as [T] (type inferred at the call). */
suspend inline fun <reified T> HttpResponse.decode(): T = decode(serializer<T>())

/** The body through a text parser; blank reads as `{}`, big bodies off main. */
suspend fun <T> HttpResponse.parsed(parse: (String) -> T): T = parseOffMainIfBig(bodyAsText().ifBlank { "{}" }, parse)
