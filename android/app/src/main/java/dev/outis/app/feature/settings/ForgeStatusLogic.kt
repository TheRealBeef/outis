package dev.outis.app.feature.settings

import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull

/** The Git forge page's status block (settings/cardDefs.js `_forgeStatus`, `GET /api/settings/forge/status`,
 * src/integrations/forge.py `status`). [ok] null = a plain line (no mark). */
data class ForgeLine(val check: String, val ok: Boolean?, val text: String)

object ForgeStatus {
    /** The page that holds the card (src/settings/sections.py `forge`). */
    const val PAGE = "forge"
    const val PATH = "/api/settings/forge/status"

    /** The card's own fields: a change to one of them checks again with `fresh=1`. */
    val KEYS = listOf("forge_url", "forge_vault_entry", "outis_source_repo")

    /** What the card compares between reloads (cardDefs.js: `ctx.onValues` fires on every reload). */
    fun signature(values: Map<String, JsonElement>): String = KEYS.joinToString("\u0000") { k ->
        when (val v = values[k]) { null, is JsonNull -> ""; is JsonPrimitive -> v.content; else -> v.toString() }
    }

    private fun JsonElement?.o() = this as? JsonObject
    private fun JsonObject?.t(k: String) = (this?.get(k) as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content?.takeIf { it.isNotEmpty() }
    private fun JsonObject?.b(k: String) = (this?.get(k) as? JsonPrimitive)?.booleanOrNull == true

    /** The four lines, worded as the web (the fix text is the server's). */
    fun lines(root: JsonElement): List<ForgeLine> {
        val s = root.o()
        val p = s?.get("proxy").o()
        val v = s?.get("vault_entry").o()
        val target = s.t("target") ?: p.t("target") ?: "the forge"
        val status = p.t("status")
        val proxy = if (p.b("ok")) ForgeLine("proxy", true, "Proxy reaches $target" + (status?.let { " (HTTP $it)" } ?: ""))
        else ForgeLine("proxy", false, "Proxy does not reach $target: ${p.t("error") ?: "no answer"}")
        val mismatch = s.t("mismatch")
        val stack = ForgeLine("stack", mismatch == null, mismatch ?: "Settings match the stack (FORGEJO_URL ${s.t("stack_url") ?: ""})")
        val vault = ForgeLine("vault", v.b("ok"), v.t("message") ?: "Keys entry ${v.t("name") ?: ""}")
        val source = ForgeLine("source", null, s?.get("source_repo").o().t("message") ?: "")
        return listOf(proxy, stack, vault, source)
    }

    /** The line shown when the check fails (cardDefs.js: 403 -> admin wording). */
    fun errorText(status: Int?, message: String?): String =
        if (status == 403) "Admin access is required." else message?.takeIf { it.isNotBlank() } ?: "Could not check the forge."
}
