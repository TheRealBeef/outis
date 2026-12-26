package dev.outis.app.core.ui

import java.io.File
import org.junit.Assert.assertTrue
import org.junit.Test

/** Lint-style guards over the app source: cancellation passes through, users never see raw exception text. */
class ErrorTextGuardTest {
    private val sources: List<File> = File("src/main/java").walkTopDown().filter { it.isFile && it.extension == "kt" }.toList()

    private fun offenders(pattern: Regex, allow: Set<String> = emptySet()): List<String> = sources
        .filter { it.name !in allow }
        .flatMap { f -> f.readLines().withIndex().filter { pattern.containsMatchIn(it.value) }.map { "${f.path}:${it.index + 1}" } }

    @Test fun sourcesAreFound() {
        assertTrue(sources.size > 100)
    }

    @Test fun noRunCatchingThatSwallowsCancellation() {
        val hits = offenders(Regex("""(?<![\w.])runCatching\s*\{"""), allow = setOf("RunAction.kt"))
        assertTrue("use attempt {} (core/ui/RunAction.kt): $hits", hits.isEmpty())
    }

    @Test fun blockingCallsInPlatformCallbacksUseAttemptBlocking() {
        val hits = offenders(Regex("""(?<![\w.])attempt\s*\{\s*runBlocking"""))
        assertTrue("attempt {} rethrows CancellationException out of runBlocking: use attemptBlocking {}: $hits", hits.isEmpty())
    }
}
