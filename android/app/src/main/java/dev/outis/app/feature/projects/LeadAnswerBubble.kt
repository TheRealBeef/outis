package dev.outis.app.feature.projects

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontStyle
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.muted
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull


data class QuestionAnswerItem(val id: String, val question: String, val answer: String)

data class QuestionAnswers(val skip: Boolean, val items: List<QuestionAnswerItem>) {
    val head: String get() = when {
        skip -> if (items.isNotEmpty()) "Skipped the questions: the asker goes on its assumptions" else "Dismissed the question"
        items.size > 1 -> "Answered the questions"
        else -> "Answered"
    }

    companion object {
        const val LEFT = "Left to the asker"

        /** A user row's / steer item's metadata; null when it carries no `question_answers` list. */
        fun parse(meta: JsonObject?): QuestionAnswers? {
            val list = meta?.get("question_answers") as? JsonArray ?: return null
            fun JsonObject.str(k: String) = (this[k] as? JsonPrimitive)?.contentOrNull.orEmpty()
            val items = list.mapNotNull { it as? JsonObject }.map { QuestionAnswerItem(it.str("id"), it.str("question"), it.str("answer")) }
                .filter { it.question.isNotBlank() || it.answer.isNotBlank() }
            val skip = (meta["question_skip"] as? JsonPrimitive)?.booleanOrNull == true
            return QuestionAnswers(skip, items)
        }
    }
}

/** Body of the answer bubble: head, each question quoted small, the answer as the user's text. */
@Composable
fun QuestionAnswersBody(a: QuestionAnswers, modifier: Modifier = Modifier) {
    val c = MaterialTheme.colorScheme
    Column(modifier, verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Text(a.head, style = MaterialTheme.typography.labelMedium, color = c.muted)
        a.items.forEach { i ->
            Column {
                Text("“${i.question}”", style = MaterialTheme.typography.bodySmall, fontStyle = FontStyle.Italic, color = c.muted)
                if (!a.skip) {
                    if (i.answer.isNotBlank()) Text(i.answer, style = MaterialTheme.typography.bodyLarge)
                    else Text(QuestionAnswers.LEFT, style = MaterialTheme.typography.bodyMedium, color = c.muted)
                }
            }
        }
    }
}
