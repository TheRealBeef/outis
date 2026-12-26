package dev.outis.app.feature.wizards

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull


typealias Answers = Map<String, JsonElement>

data class WizardOption(val label: String, val value: JsonElement? = null, val description: String? = null)

data class WizardQuestion(
    val id: String,
    val question: String,
    val kind: String,
    val options: List<WizardOption> = emptyList(),
    val default: JsonElement? = null,
    val required: Boolean = true,
    val secret: Boolean = false,
    val multi: Boolean = false,
    val placeholder: String? = null,
)

data class WizardWhen(val question: String, val values: List<String>)

data class WizardStep(
    val id: String,
    val label: String,
    val mode: String,
    val questions: List<WizardQuestion> = emptyList(),
    val whenShown: WizardWhen? = null,
    val renderer: String? = null,
    val prepare: String? = null,
    val hint: String? = null,
)

data class PreviewField(val label: String, val from: String, val secret: Boolean = false)

data class WizardDef(
    val id: String,
    val title: String,
    val description: String = "",
    val kind: String = "create",
    val area: String = "",
    val runsIn: String = "modal",
    val available: Boolean = true,
    val unavailableNote: String? = null,
    val hidden: Boolean = false,
    val hasModel: Boolean = false,
    val finishHandler: String = "none",
    val finishLabel: String? = null,
    val kickoff: String? = null,
    val previewKind: String? = null,
    val previewTitle: String? = null,
    val previewFields: List<PreviewField> = emptyList(),
    val steps: List<WizardStep> = emptyList(),
)

/** The done screen (finishers.js `{title, message, afterLabel, after}`); an empty message closes the runner. */
data class WizardOutcome(
    val title: String = "Done",
    val message: String = "",
    val afterLabel: String? = null,
    val after: WizardAfter? = null,
)

/** Where a done screen's Open goes. */
sealed interface WizardAfter {
    data class Feature(val key: String, val arg: String? = null) : WizardAfter
    data class Chat(val sessionId: String) : WizardAfter
    /** The persona editor on that persona (finishers.js:320 `personaEditor.open(id)`). */
    data class Persona(val id: String?) : WizardAfter
}

/** A button on a finish error (finishers.js `_actionError`): "Save it turned off", "Remove what was saved". */
class WizardAction(val label: String, val run: suspend () -> WizardOutcome)

/**
 * A finish that failed. [partial]: part of it was saved, so finishing again would make it twice and the
 * finish button stays off (finishers.js:53-60 `_partialError`).
 */
class WizardError(message: String, val actions: List<WizardAction> = emptyList(), val partial: Boolean = false) : Exception(message)

internal object WizardJson {
    fun o(e: JsonElement?): JsonObject? = e as? JsonObject
    fun a(e: JsonElement?): List<JsonElement> = (e as? JsonArray).orEmpty()
    fun s(o: JsonObject?, k: String): String? = (o?.get(k) as? JsonPrimitive)?.takeIf { it !is JsonNull }?.contentOrNull
    fun b(o: JsonObject?, k: String, def: Boolean = false): Boolean = (o?.get(k) as? JsonPrimitive)?.booleanOrNull ?: def
}

/** Parses `GET /api/wizards/{id}` and the `GET /api/wizards` list entries (src/settings/wizards.py:117-148). */
object WizardParse {
    private fun option(e: JsonElement): WizardOption? = when (e) {
        is JsonPrimitive -> e.contentOrNull?.let { WizardOption(it) }
        is JsonObject -> WizardJson.s(e, "label")?.let { WizardOption(it, e["value"], WizardJson.s(e, "description")) }
        else -> null
    }

    private fun question(e: JsonElement): WizardQuestion? {
        val o = WizardJson.o(e) ?: return null
        val id = WizardJson.s(o, "id") ?: return null
        return WizardQuestion(
            id = id,
            question = WizardJson.s(o, "question").orEmpty(),
            kind = WizardJson.s(o, "kind") ?: "text",
            options = WizardJson.a(o["options"]).mapNotNull(::option),
            default = o["default"]?.takeIf { it !is JsonNull },
            required = WizardJson.b(o, "required", true),
            secret = WizardJson.b(o, "secret"),
            multi = WizardJson.b(o, "multi"),
            placeholder = WizardJson.s(o, "placeholder"),
        )
    }

    private fun step(e: JsonElement): WizardStep? {
        val o = WizardJson.o(e) ?: return null
        val id = WizardJson.s(o, "id") ?: return null
        val w = WizardJson.o(o["when"])?.let { w ->
            val q = WizardJson.s(w, "question") ?: return@let null
            val isV = w["is"]
            WizardWhen(q, if (isV is JsonArray) isV.mapNotNull { (it as? JsonPrimitive)?.contentOrNull } else listOfNotNull((isV as? JsonPrimitive)?.contentOrNull))
        }
        return WizardStep(
            id = id,
            label = WizardJson.s(o, "label") ?: id,
            mode = WizardJson.s(o, "mode") ?: "static",
            questions = WizardJson.a(o["questions"]).mapNotNull(::question),
            whenShown = w,
            renderer = WizardJson.s(o, "renderer"),
            prepare = WizardJson.s(o, "prepare"),
            hint = WizardJson.s(o, "hint"),
        )
    }

    fun definition(e: JsonElement): WizardDef? {
        val o = WizardJson.o(e) ?: return null
        val id = WizardJson.s(o, "id") ?: return null
        val finish = WizardJson.o(o["finish"])
        val preview = WizardJson.o(o["preview"])
        return WizardDef(
            id = id,
            title = WizardJson.s(o, "title") ?: id,
            description = WizardJson.s(o, "description").orEmpty(),
            kind = WizardJson.s(o, "kind") ?: "create",
            area = WizardJson.s(o, "area").orEmpty(),
            runsIn = WizardJson.s(o, "runs_in") ?: "modal",
            available = WizardJson.b(o, "available", true),
            unavailableNote = WizardJson.s(o, "unavailable_note"),
            hidden = WizardJson.b(o, "hidden"),
            hasModel = WizardJson.b(o, "has_model"),
            finishHandler = WizardJson.s(finish, "handler") ?: "none",
            finishLabel = WizardJson.s(finish, "label"),
            kickoff = WizardJson.s(finish, "kickoff"),
            previewKind = WizardJson.s(preview, "kind"),
            previewTitle = WizardJson.s(preview, "title"),
            previewFields = WizardJson.a(preview?.get("fields")).mapNotNull { f ->
                val fo = WizardJson.o(f) ?: return@mapNotNull null
                PreviewField(WizardJson.s(fo, "label").orEmpty(), WizardJson.s(fo, "from") ?: return@mapNotNull null, WizardJson.b(fo, "secret"))
            },
            steps = WizardJson.a(o["steps"]).mapNotNull(::step),
        )
    }

    fun list(e: JsonElement): List<WizardDef> = WizardJson.a(WizardJson.o(e)?.get("wizards")).mapNotNull(::definition)
}

/** The runner's rules, one function per web helper (wizardRunner.js), kept pure for the JVM tests. */
object WizardEngine {
    fun empty(v: JsonElement?): Boolean = when (v) {
        null, JsonNull -> true
        is JsonPrimitive -> v.isString && v.content.isEmpty()
        is JsonArray -> v.isEmpty()
        else -> false
    }

    /** `_s` (finishers.js:31): an answer as one trimmed string, lists joined with ", ". */
    fun text(v: JsonElement?): String = when (v) {
        null, JsonNull -> ""
        is JsonArray -> v.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.joinToString(", ")
        is JsonPrimitive -> v.content
        else -> v.toString()
    }.trim()

    fun list(v: JsonElement?): List<String> = when (v) {
        is JsonArray -> v.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }
        is JsonPrimitive -> listOfNotNull(v.contentOrNull?.takeIf { it.isNotEmpty() })
        else -> emptyList()
    }

    /**
     * A question's starting value as the form shows it: yes_no defaults ("no", true) become "Yes" / "No"
     * (agent/askUserForm.js:467 offers exactly those two labels; Settings > Wizards stores true / false).
     */
    fun normalizedDefault(q: WizardQuestion): JsonElement? {
        val d = q.default ?: return null
        if (q.kind != "yes_no") return d
        val p = d as? JsonPrimitive ?: return null
        val yes = p.booleanOrNull ?: when (p.contentOrNull?.trim()?.lowercase()) { "yes", "true", "1" -> true; "no", "false", "0" -> false; else -> null }
        return yes?.let { JsonPrimitive(if (it) "Yes" else "No") }
    }

    /** `stepShown` (wizardRunner.js:78, src/settings/wizards.step_shown). */
    fun stepShown(step: WizardStep, answers: Answers): Boolean {
        val w = step.whenShown ?: return true
        return list(answers[w.question]).ifEmpty { listOf(text(answers[w.question])) }.any { it in w.values }
    }

    /** `_withDefaults` (wizardRunner.js:88): untouched questions take their default, so a branch follows it. */
    fun withDefaults(def: WizardDef, answers: Answers): Answers {
        val out = LinkedHashMap<String, JsonElement>()
        def.steps.forEach { s -> s.questions.forEach { q -> normalizedDefault(q)?.takeIf { !empty(it) }?.let { out[q.id] = it } } }
        answers.forEach { (k, v) -> if (!empty(v)) out[k] = v }
        return out
    }

    /** `dialogSteps` (wizardRunner.js:98): the steps the runner walks (a chat wizard stops before its model steps). */
    fun dialogSteps(def: WizardDef, answers: Answers): List<WizardStep> {
        val given = withDefaults(def, answers)
        val steps = def.steps.filter { stepShown(it, given) }
        if (def.runsIn != "chat") return steps.filter { it.mode != "review" }
        return steps.takeWhile { it.mode != "model" && it.mode != "review" }
    }

    /** The progress strip's steps: every step that applies, review included (wizardRunner.js:335-339). */
    fun stripSteps(def: WizardDef, answers: Answers): List<WizardStep> {
        val given = withDefaults(def, answers)
        return def.steps.filter { stepShown(it, given) }
    }

    /** "Step 2 of 5: Sign in" (stepStrip.js:370). */
    fun where(steps: List<Pair<String, String>>, index: Int): String {
        if (steps.isEmpty()) return ""
        val at = index.coerceIn(0, steps.lastIndex)
        return "Step ${at + 1} of ${steps.size}: ${steps[at].second}"
    }

    /** `liveAnswers` (wizardRunner.js:520): the other branch's answers are dropped; unknown keys are kept. */
    fun liveAnswers(def: WizardDef, answers: Answers): Answers {
        val all = def.steps.flatMap { s -> s.questions.map { it.id } }.toSet()
        val live = dialogSteps(def, answers).flatMap { s -> s.questions.map { it.id } }.toSet()
        return answers.filter { (k, _) -> k in live || k !in all }
    }

    /** The first step with a required question unanswered (the review's Finish goes back there). */
    fun missingStep(def: WizardDef, answers: Answers): String? =
        dialogSteps(def, answers).firstOrNull { s -> s.questions.any { q -> q.required && empty(answers[q.id]) } }?.id

    /**
     * The step's answers as its form holds them: a question not touched yet has its default (the form's preset
     * value, merged when the step goes on: wizardRunner.js:502 `card._askFormValues()`).
     */
    fun stepValues(step: WizardStep, answers: Answers): Map<String, JsonElement> = step.questions.mapNotNull { q ->
        val v = answers[q.id]?.takeIf { !empty(it) } ?: normalizedDefault(q)?.takeIf { !empty(it) }
        v?.let { q.id to it }
    }.toMap()

    /** Whether the step's form can go on (agent/askUserForm.js:539 "Answer this one to go on."). */
    fun stepComplete(step: WizardStep, answers: Answers): Boolean =
        step.questions.all { q -> !q.required || !empty(answers[q.id]) }

    /** A question's answer on the review (`answerText`, agent/askUserForm.js:24); secrets read "(hidden)". */
    fun answerText(q: WizardQuestion, v: JsonElement?): String = when {
        empty(v) -> "(skipped)"
        q.secret -> "(hidden)"
        else -> text(v).replace(Regex("\\s+"), " ")
    }

    /**
     * The preview card's rows (wizardRunner.js:220-253 `_renderPreview`, kind "fields"): only fields of
     * steps that apply; a preselected default shows before it is touched; secrets "(hidden)", empty "Not set".
     */
    fun previewRows(def: WizardDef, answers: Answers): List<Pair<String, String?>> {
        if (def.previewKind != "fields") return emptyList()
        val live = HashSet<String>()
        val preset = LinkedHashMap<String, JsonElement>()
        dialogSteps(def, answers).forEach { s ->
            s.questions.forEach { q ->
                live += q.id
                normalizedDefault(q)?.takeIf { !empty(it) && !q.secret }?.let { preset[q.id] = it }
            }
        }
        val merged = preset + answers.filterValues { !empty(it) }
        return def.previewFields.filter { it.from in live }.map { f ->
            val v = merged[f.from]
            f.label to when {
                empty(v) -> null
                f.secret -> "(hidden)"
                else -> text(v)
            }
        }
    }

    /** `fillKickoff` (finishers.js:34): `{id}` -> the readable answer, "-" when empty. */
    fun fillKickoff(template: String?, answers: Answers): String =
        Regex("\\{([a-z][a-z0-9_]*)\\}").replace(template.orEmpty()) { m -> text(answers[m.groupValues[1]]).ifEmpty { "-" } }

    /** `_optionValue` (finishers.js:71): the setting value behind an option label (src/settings/wizards._with_setting_options). */
    fun optionValue(def: WizardDef, questionId: String, label: String): JsonElement? {
        for (s in def.steps) {
            val q = s.questions.firstOrNull { it.id == questionId } ?: continue
            val opt = q.options.firstOrNull { it.label == label } ?: continue
            return opt.value?.takeIf { it !is JsonNull } ?: JsonPrimitive(opt.label)
        }
        return null
    }

    fun secretIds(def: WizardDef): Set<String> = def.steps.flatMap { s -> s.questions.filter { it.secret }.map { it.id } }.toSet()

    /**
     * The button that starts [def] (wizardRunner.js:72 `launcherLabel`): set-up wizards "Set up…", create
     * wizards "New with assistant" when the model helps, else "New (guided)".
     */
    fun launcherLabel(def: WizardDef?): String = when {
        def?.kind == "setup" -> "Set up…"
        def?.hasModel == true -> "New with assistant"
        else -> "New (guided)"
    }

    /** The label of a step's forward button (wizardRunner.js:465, 484-487). */
    fun nextLabel(def: WizardDef, last: Boolean): String = when {
        !last -> "Next"
        def.runsIn == "chat" -> def.finishLabel ?: "Continue in chat"
        else -> "Review"
    }

    /**
     * Where a restored draft opens (wizardRunner.js:644-655): back at its step, but not past a step whose
     * required secret was dropped; "review" opens the review. Null = the first step.
     */
    fun restoreStep(def: WizardDef, answers: Answers, saved: String?): String? {
        if (saved.isNullOrBlank()) return null
        val list = dialogSteps(def, answers)
        val secret = secretIds(def)
        val needs = list.firstOrNull { s -> s.questions.any { q -> q.id in secret && q.required } }
        val at = if (saved == REVIEW) list.size else list.indexOfFirst { it.id == saved }
        val stop = needs?.let { list.indexOf(it) } ?: -1
        return when {
            stop >= 0 && (at < 0 || at > stop) -> needs!!.id
            saved == REVIEW -> REVIEW
            at >= 0 -> saved
            else -> null
        }
    }

    const val REVIEW = "review"
}

/**
 * Kept answers (wizardRunner.js:110-141): a draft per wizard that survives closing the runner, the
 * web's per-tab sessionStorage copy. Secret answers are never kept; drafts older than 12 hours are dropped.
 * Process memory only: like the web tab, it ends with the app.
 */
object WizardDrafts {
    private const val MAX_AGE_MS = 12 * 3600 * 1000L

    data class Draft(val answers: Answers, val step: String, val at: Long)

    private val drafts = java.util.concurrent.ConcurrentHashMap<String, Draft>()

    fun save(def: WizardDef, answers: Answers, step: String?, now: Long = System.currentTimeMillis()) {
        val secret = WizardEngine.secretIds(def)
        val kept = answers.filter { (k, v) -> k !in secret && !WizardEngine.empty(v) }
        if (kept.isEmpty()) drafts.remove(def.id) else drafts[def.id] = Draft(kept, step.orEmpty(), now)
    }

    fun load(def: WizardDef, now: Long = System.currentTimeMillis()): Draft? {
        val d = drafts[def.id] ?: return null
        if (now - d.at > MAX_AGE_MS) { drafts.remove(def.id); return null }
        val secret = WizardEngine.secretIds(def)
        val answers = d.answers.filterKeys { it !in secret }
        return if (answers.isEmpty()) null else d.copy(answers = answers)
    }

    fun clear(id: String) { drafts.remove(id) }
}
