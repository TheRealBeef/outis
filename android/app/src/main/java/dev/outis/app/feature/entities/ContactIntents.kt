package dev.outis.app.feature.entities

import dev.outis.app.core.ui.attempt
import android.content.Context
import android.content.Intent
import android.net.Uri

/** An Android intent as plain data (testable on the JVM). */
data class ContactIntent(val action: String, val uri: String)

/**
 * Tapping a phone number opens the dialer (ACTION_DIAL needs no permission); tapping an email
 * address opens a mail app (ACTION_SENDTO with `mailto:`)..
 */
object ContactIntents {
    const val ACTION_DIAL = "android.intent.action.DIAL"
    const val ACTION_SENDTO = "android.intent.action.SENDTO"

    /** Keeps what a dialer understands (digits, a leading +, * # , ;); `#` is percent-encoded. */
    fun dial(phone: String): ContactIntent? {
        val raw = phone.trim()
        val kept = buildString {
            raw.forEach { c ->
                when {
                    c.isDigit() && c.code < 128 -> append(c)
                    c == '+' && isEmpty() -> append(c)
                    c == '*' || c == ',' || c == ';' -> append(c)
                    c == '#' -> append("%23")
                    else -> Unit
                }
            }
        }
        if (kept.none { it.isDigit() }) return null
        return ContactIntent(ACTION_DIAL, "tel:$kept")
    }

    /** `mailto:` with the address percent-encoded except the characters an address normally has. */
    fun email(address: String): ContactIntent? {
        val a = address.trim().removePrefix("mailto:")
        if (a.isEmpty() || a.any { it.isWhitespace() }) return null
        val at = a.indexOf('@')
        if (at <= 0 || at == a.length - 1) return null
        val safe = "@.-_+!~'"
        val encoded = buildString {
            for (b in a.toByteArray(Charsets.UTF_8)) {
                val c = (b.toInt() and 0xff).toChar()
                if (c.code < 128 && (c.isLetterOrDigit() || c in safe)) append(c)
                else append('%').append("%02X".format(b.toInt() and 0xff))
            }
        }
        return ContactIntent(ACTION_SENDTO, "mailto:$encoded")
    }

    fun launch(context: Context, intent: ContactIntent?): Boolean {
        if (intent == null) return false
        return attempt {
            context.startActivity(Intent(intent.action, Uri.parse(intent.uri)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            true
        }.getOrDefault(false)
    }
}
