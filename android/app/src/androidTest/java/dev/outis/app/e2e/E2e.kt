package dev.outis.app.e2e

import android.Manifest
import android.app.Instrumentation
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.os.Build
import android.os.Bundle
import android.util.Log
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.semantics.SemanticsNode
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.AndroidComposeTestRule
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.onLast
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextReplacement
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.test.ext.junit.rules.ActivityScenarioRule
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.rule.GrantPermissionRule
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.Until
import dev.outis.app.MainActivity
import org.junit.Before
import org.junit.Rule
import org.junit.rules.TestWatcher
import org.junit.runner.Description
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL

const val TAG = "OutisE2E"

/** Instrumentation args from `run.sh`: `-e serverUrl ... -e username ... -e password ... -e controlUrl ...`. */
object E2eArgs {
    private val args: Bundle get() = InstrumentationRegistry.getArguments()
    val serverUrl: String get() = args.getString("serverUrl") ?: "http://127.0.0.1:7077"
    val username: String get() = args.getString("username") ?: "e2e"
    val password: String get() = args.getString("password") ?: "e2e-test-pass-123"
    /** Host control server (e2e/control.py), reached through adb reverse. */
    val controlUrl: String? get() = args.getString("controlUrl")
}

val instrumentation: Instrumentation get() = InstrumentationRegistry.getInstrumentation()
val targetContext: Context get() = instrumentation.targetContext
val device: UiDevice get() = UiDevice.getInstance(instrumentation)

/**
 * Full-screen screenshots into the app's external files dir (`files/e2e-shots`), pulled by run.sh.
 * Names: `<TestClass>.<method>__<nn>_<step>.png`, so the report can match them to tests.
 */
object Shots {
    @Volatile private var prefix = "unknown"
    @Volatile private var n = 0

    fun begin(d: Description) {
        prefix = "${d.testClass?.simpleName ?: d.className.substringAfterLast('.')}.${d.methodName}"
        n = 0
    }

    fun capture(name: String) {
        val clean = name.replace(Regex("[^A-Za-z0-9_-]+"), "-").take(60)
        captureAs("${prefix}__%02d_%s.png".format(++n, clean))
    }

    /** A screenshot under an exact file name (the screenshot tour: `tour__<area>_<state>.png`). */
    fun captureAs(file: String) {
        try {
            instrumentation.waitForIdleSync()
        } catch (_: Throwable) {
        }
        val bmp: Bitmap? = try {
            instrumentation.uiAutomation.takeScreenshot()
        } catch (t: Throwable) {
            Log.w(TAG, "screenshot failed: $t"); null
        }
        if (bmp == null) {
            try {
                device.takeScreenshot(File(dir(), file))
            } catch (t: Throwable) {
                Log.w(TAG, "UiDevice screenshot failed: $t")
            }
            return
        }
        try {
            FileOutputStream(File(dir(), file)).use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
            Log.i(TAG, "shot $file")
        } catch (t: Throwable) {
            Log.w(TAG, "saving screenshot failed: $t")
        } finally {
            bmp.recycle()
        }
    }

    /** Appends a line to a text file next to the screenshots (pulled with them by run.sh). */
    fun note(file: String, line: String) {
        try {
            File(dir(), file).appendText(line + "\n")
        } catch (t: Throwable) {
            Log.w(TAG, "note failed: $t")
        }
    }

    private fun dir(): File {
        val base = targetContext.getExternalFilesDir(null) ?: targetContext.filesDir
        return File(base, "e2e-shots").apply { mkdirs() }
    }
}

/** Names screenshots after the running test and takes one when it fails. Innermost rule. */
class ShotsRule : TestWatcher() {
    override fun starting(description: Description) {
        Shots.begin(description)
        Log.i(TAG, "START ${description.displayName}")
    }

    override fun failed(e: Throwable, description: Description) {
        Log.e(TAG, "FAILED ${description.displayName}: $e")
        Shots.capture("FAILED")
    }

    override fun succeeded(description: Description) {
        Log.i(TAG, "PASSED ${description.displayName}")
    }
}

typealias OutisRule = AndroidComposeTestRule<ActivityScenarioRule<MainActivity>, MainActivity>

const val LONG = 30_000L
const val SHORT = 8_000L

/**
 * Base for every e2e class: notification permission granted, MainActivity launched per test,
 * screenshots on failure. Subclasses that need the shell call [signedIn] in their own @Before
 * (done here by default; the onboarding test turns it off).
 */
abstract class E2eTest {
    @get:Rule(order = 0)
    val permissions: GrantPermissionRule =
        if (Build.VERSION.SDK_INT >= 33) GrantPermissionRule.grant(Manifest.permission.POST_NOTIFICATIONS)
        else GrantPermissionRule.grant()

    @get:Rule(order = 1)
    val rule: OutisRule = createAndroidComposeRule<MainActivity>()

    @get:Rule(order = 2)
    val shots = ShotsRule()

    open val needsSignIn: Boolean = true

    @Before
    fun baseSetUp() {
        scenarioIntent = try { Intent(rule.activity.intent) } catch (_: Throwable) { null }
        dismissSystemDialogs()
        if (needsSignIn) rule.signIn()
    }

    fun shot(name: String) = Shots.capture(name)
}

// ── finding ─────────────────────────────────────────────────────

/** Nodes of [matcher] that are on screen (a closed drawer's or a pager's off-screen nodes are dropped). */
fun OutisRule.visible(matcher: SemanticsMatcher, unmerged: Boolean = false): List<SemanticsNode> {
    val nodes = try {
        onAllNodes(matcher, useUnmergedTree = unmerged).fetchSemanticsNodes(atLeastOneRootRequired = false)
    } catch (_: Throwable) {
        return emptyList()
    }
    val w = device.displayWidth.toFloat()
    val h = device.displayHeight.toFloat()
    return nodes.filter { n ->
        val b: Rect = n.boundsInWindow
        b.width > 0f && b.height > 0f && b.right > 0f && b.left < w && b.bottom > 0f && b.top < h
    }
}

fun OutisRule.exists(matcher: SemanticsMatcher, unmerged: Boolean = false) = visible(matcher, unmerged).isNotEmpty()

/** Waits until [matcher] is on screen; fails with the matcher's description. */
fun OutisRule.waitFor(matcher: SemanticsMatcher, timeoutMs: Long = LONG, unmerged: Boolean = false) {
    try {
        waitUntil(timeoutMs) { exists(matcher, unmerged) || (!unmerged && exists(matcher, true)) }
    } catch (t: Throwable) {
        throw AssertionError("Timed out after ${timeoutMs / 1000} s waiting for: ${matcher.description}", t)
    }
}

fun OutisRule.waitGone(matcher: SemanticsMatcher, timeoutMs: Long = LONG, unmergedToo: Boolean = true) {
    try {
        waitUntil(timeoutMs) { !exists(matcher) && !(unmergedToo && exists(matcher, true)) }
    } catch (t: Throwable) {
        throw AssertionError("Timed out after ${timeoutMs / 1000} s waiting for this to go: ${matcher.description}", t)
    }
}

/** Waits for any of [matchers]; returns the index of the first one found. */
fun OutisRule.waitForAny(vararg matchers: SemanticsMatcher, timeoutMs: Long = LONG): Int {
    var found = -1
    try {
        waitUntil(timeoutMs) {
            found = matchers.indexOfFirst { exists(it) || exists(it, true) }
            found >= 0
        }
    } catch (t: Throwable) {
        throw AssertionError("Timed out after ${timeoutMs / 1000} s waiting for any of: " +
            matchers.joinToString(" | ") { it.description }, t)
    }
    return found
}

fun OutisRule.waitText(text: String, substring: Boolean = false, timeoutMs: Long = LONG, ignoreCase: Boolean = false) =
    waitFor(hasText(text, substring = substring, ignoreCase = ignoreCase), timeoutMs)

fun OutisRule.waitDesc(desc: String, timeoutMs: Long = LONG) = waitFor(hasContentDescription(desc), timeoutMs)

/**
 * The on-screen interaction for [matcher]: merged tree first (clicks land on the clickable
 * parent), the unmerged tree as a fallback. Picks the [index]-th visible node, top to bottom.
 */
fun OutisRule.node(matcher: SemanticsMatcher, index: Int = 0): SemanticsNodeInteraction {
    for (unmerged in listOf(false, true)) {
        val all = try {
            onAllNodes(matcher, useUnmergedTree = unmerged).fetchSemanticsNodes(atLeastOneRootRequired = false)
        } catch (_: Throwable) {
            continue
        }
        val vis = visible(matcher, unmerged).sortedBy { it.boundsInWindow.top }
        if (vis.size > index) {
            val wanted = vis[index].id
            val i = all.indexOfFirst { it.id == wanted }
            if (i >= 0) return onAllNodes(matcher, useUnmergedTree = unmerged)[i]
        }
    }
    throw AssertionError("Not on screen: ${matcher.description} (index $index)")
}

fun OutisRule.click(matcher: SemanticsMatcher, timeoutMs: Long = LONG, index: Int = 0) {
    waitFor(matcher, timeoutMs)
    node(matcher, index).performClick()
    waitForIdleSafe()
}

fun OutisRule.clickText(text: String, substring: Boolean = false, timeoutMs: Long = LONG) =
    click(hasText(text, substring = substring), timeoutMs)

fun OutisRule.clickDesc(desc: String, timeoutMs: Long = LONG) = click(hasContentDescription(desc), timeoutMs)

fun OutisRule.waitForIdleSafe() {
    try {
        waitForIdle()
    } catch (_: Throwable) {
    }
}

/** A bottom-bar tab (navigation items are selectable; this keeps other "Chats"/"Today" texts out). */
fun tab(label: String): SemanticsMatcher =
    hasText(label) and SemanticsMatcher.keyIsDefined(SemanticsProperties.Selected)

/** Excludes the bottom-bar tabs (their icons carry the same content descriptions, e.g. "More"). */
val notTab: SemanticsMatcher = !SemanticsMatcher.keyIsDefined(SemanticsProperties.Selected)

fun OutisRule.openTab(label: String) = click(tab(label))

/** Tries to scroll a scrollable container until [matcher] is shown; quiet when there is none. */
fun OutisRule.scrollTo(matcher: SemanticsMatcher) {
    if (exists(matcher)) return
    val scrollables = try {
        onAllNodes(hasScrollAction()).fetchSemanticsNodes(atLeastOneRootRequired = false).size
    } catch (_: Throwable) {
        0
    }
    for (i in 0 until scrollables) {
        try {
            onAllNodes(hasScrollAction())[i].performScrollToNode(matcher)
            if (exists(matcher)) return
        } catch (_: Throwable) {
        }
    }
}

/** Closes the soft keyboard (the app's window insets controller), then waits for the relayout. */
fun OutisRule.hideKeyboard() {
    try {
        runOnUiThread {
            val w = activity.window
            WindowCompat.getInsetsController(w, w.decorView).hide(WindowInsetsCompat.Type.ime())
        }
    } catch (_: Throwable) {
    }
    waitForIdleSafe()
}

/**
 * Clicks [matcher] even when it sits below the fold (a tall card with the keyboard up): closes
 * the keyboard, scrolls the node into its list's viewport, then clicks it. The node only has to
 * be composed, not on screen.
 */
fun OutisRule.clickScrolled(matcher: SemanticsMatcher, timeoutMs: Long = LONG) {
    val composed = { onAllNodes(matcher).fetchSemanticsNodes(atLeastOneRootRequired = false).isNotEmpty() }
    try {
        waitUntil(timeoutMs) { runCatching(composed).getOrDefault(false) }
    } catch (t: Throwable) {
        throw AssertionError("Timed out after ${timeoutMs / 1000} s waiting for: ${matcher.description}", t)
    }
    hideKeyboard()
    val n = onAllNodes(matcher).onLast()
    try {
        n.performScrollTo()
    } catch (_: Throwable) {
    }
    waitForIdleSafe()
    n.performClick()
    waitForIdleSafe()
}

/** The text fields on screen, top to bottom. */
fun OutisRule.textFields(): List<SemanticsNode> = visible(hasSetTextAction()).sortedBy { it.boundsInWindow.top }

/** Types into the [index]-th text field on screen (top to bottom), or the one labelled [label]. */
fun OutisRule.typeInto(text: String, label: String? = null, index: Int = 0) {
    if (label != null && exists(hasSetTextAction() and hasText(label))) {
        node(hasSetTextAction() and hasText(label)).performTextReplacement(text)
        return
    }
    waitFor(hasSetTextAction(), SHORT)
    node(hasSetTextAction(), index).performTextReplacement(text)
}

/** Back by the top bar's "Back" button when there is one, else the system Back key. */
fun OutisRule.back() {
    val m = hasContentDescription("Back") and hasClickAction()
    if (exists(m)) node(m).performClick() else device.pressBack()
    waitForIdleSafe()
}

// ── app actions ─────────────────────────────────────────────────

/** The shell is up when the bottom bar's More tab is there. */
fun OutisRule.inShell() = exists(tab("More"))

/**
 * Signs in through the UI when the app is on the server or login screen; returns when the shell
 * shows. Used by every class, so each runs alone too (`run.sh --only ChatTest`).
 */
fun OutisRule.signIn() {
    val server = hasText("Check server")
    val login = hasText("Sign in") and hasClickAction()
    val shell = tab("More")
    when (waitForAny(shell, server, login, timeoutMs = LONG)) {
        0 -> return
        1 -> {
            enterServer(E2eArgs.serverUrl)
            click(hasText("Continue") and hasClickAction(), LONG)
            waitFor(login)
        }
    }
    login(E2eArgs.username, E2eArgs.password)
    waitFor(shell, LONG)
    dismissSystemDialogs()
}

fun OutisRule.enterServer(url: String) {
    waitFor(hasText("Check server"))
    typeInto(url, label = "Server address")
    click(hasText("Check server") and hasClickAction())
}

fun OutisRule.login(user: String, password: String) {
    waitFor(hasText("Sign in") and hasClickAction())
    typeInto(user, label = "Username", index = 0)
    typeInto(password, label = "Password", index = 1)
    click(hasText("Sign in") and hasClickAction())
}

/** Taps through system dialogs that may cover the app (permission prompts, "isn't responding"). */
fun dismissSystemDialogs() {
    val system = java.util.regex.Pattern.compile("com\\.android\\..*|com\\.google\\.android\\..*|android")
    for (label in listOf("Allow", "ALLOW", "Wait", "WAIT")) {
        val o = device.findObject(By.text(label).pkg(system)) ?: continue
        o.click()
        device.waitForIdle()
    }
}

/** The intent the test rule's ActivityScenario started MainActivity with (set per test). */
@Volatile var scenarioIntent: Intent? = null

/**
 * Brings the running MainActivity back to the front, as a launcher tap does (singleTask:
 * onNewIntent on the same instance, its state and running chat kept).
 *
 * MainActivity calls setIntent() in onNewIntent, and ActivityScenario only tracks an activity
 * whose intent matches (filterEquals) the one it launched. So this re-sends that same launch
 * intent: with any other intent the scenario stops seeing lifecycle changes and its close()
 * at the end of the test fails ("Current state was null unexpectedly", "never becomes
 * DESTROYED"). Also call it after sending the app a deep link or a share, for the same reason.
 *
 * The launch intent's flags are dropped: ActivityScenario launched with NEW_TASK | CLEAR_TASK,
 * and re-sending CLEAR_TASK destroys MainActivity and creates a new one (a fresh "New chat",
 * not the user's way back; and a creation the scenario ignores unless it last saw DESTROYED).
 * filterEquals ignores flags, so the scenario still matches.
 */
fun relaunchApp() {
    val base = scenarioIntent?.let { Intent(it) } ?: Intent(Intent.ACTION_MAIN)
        .addCategory(Intent.CATEGORY_LAUNCHER).setClass(targetContext, MainActivity::class.java)
    val i = base.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    targetContext.startActivity(i)
    device.wait(Until.hasObject(By.pkg(targetContext.packageName).depth(0)), SHORT)
    device.waitForIdle()
}

/** Calls the host control server (e2e/control.py). Returns false when it is not configured. */
fun control(path: String): Boolean {
    val base = E2eArgs.controlUrl ?: return false
    val c = URL(base.trimEnd('/') + path).openConnection() as HttpURLConnection
    return try {
        c.requestMethod = "POST"
        c.connectTimeout = 10_000
        c.readTimeout = 30_000
        c.doOutput = true
        c.outputStream.use { it.write(ByteArray(0)) }
        c.responseCode in 200..299
    } finally {
        c.disconnect()
    }
}

/** GET on the test server (the instrumentation process reaches it through adb reverse too). */
fun serverGet(path: String): String {
    val c = URL(E2eArgs.serverUrl.trimEnd('/') + path).openConnection() as HttpURLConnection
    return try {
        c.connectTimeout = 10_000
        c.readTimeout = 10_000
        c.inputStream.bufferedReader().readText()
    } finally {
        c.disconnect()
    }
}
