package dev.outis.app.feature.vault

/** Reveal flow for one Vault value. Pure state, no Android types (unit-tested). Hidden -> [request] -> Confirming
 * -> [confirm] -> Authenticating (BiometricPrompt / device credential) -> [authenticated] -> Fetching (POST
 * .../reveal) -> [fetched] -> Shown(value) -> [hide] / [leave] / [expire] -> Hidden. The value lives only in
 * [Shown]; every exit, failure or new request replaces it, and nothing persists it (the owner never puts it in
 * saved state). A stale callback is ignored. */
sealed interface RevealState {
    data object Hidden : RevealState
    data class Confirming(val name: String) : RevealState
    data class Authenticating(val name: String) : RevealState
    data class Fetching(val name: String) : RevealState
    class Shown(val name: String, value: String, val shownAtMs: Long) : RevealState {
        /** Kept out of toString / equals so it never ends up in logs. */
        var value: String? = value
            private set
        fun wipe() { value = null }
        override fun toString(): String = "Shown(name=$name)"
    }
    data class Failed(val name: String, val message: String) : RevealState
}

class VaultRevealMachine(private val now: () -> Long = System::currentTimeMillis) {
    var state: RevealState = RevealState.Hidden
        private set

    /** Listener for the UI (Compose mirrors [state]). */
    var onChange: ((RevealState) -> Unit)? = null

    private fun set(s: RevealState) {
        (state as? RevealState.Shown)?.takeIf { it !== s }?.wipe()
        state = s
        onChange?.invoke(s)
    }

    private fun nameOf(s: RevealState): String? = when (s) {
        RevealState.Hidden -> null
        is RevealState.Confirming -> s.name
        is RevealState.Authenticating -> s.name
        is RevealState.Fetching -> s.name
        is RevealState.Shown -> s.name
        is RevealState.Failed -> s.name
    }

    /** The value shown for [name], or null. */
    fun valueFor(name: String): String? = (state as? RevealState.Shown)?.takeIf { it.name == name }?.value

    fun request(name: String) = set(RevealState.Confirming(name))

    fun confirm() {
        val s = state as? RevealState.Confirming ?: return
        set(RevealState.Authenticating(s.name))
    }

    fun authenticated(name: String) {
        val s = state as? RevealState.Authenticating ?: return
        if (s.name != name) return
        set(RevealState.Fetching(name))
    }

    fun authFailed(name: String, message: String) {
        if (nameOf(state) != name || state !is RevealState.Authenticating) return
        set(RevealState.Failed(name, message))
    }

    fun fetched(name: String, value: String) {
        val s = state as? RevealState.Fetching ?: return
        if (s.name != name) return
        set(RevealState.Shown(name, value, now()))
    }

    fun fetchFailed(name: String, message: String) {
        val s = state as? RevealState.Fetching ?: return
        if (s.name != name) return
        set(RevealState.Failed(name, message))
    }

    /** Auto-hide: true (and hidden) once [ttlMs] has passed since the value was shown. */
    fun expire(ttlMs: Long): Boolean {
        val s = state as? RevealState.Shown ?: return false
        if (now() - s.shownAtMs < ttlMs) return false
        set(RevealState.Hidden)
        return true
    }

    fun cancel() = set(RevealState.Hidden)
    fun hide() = set(RevealState.Hidden)

    /** Leaving the screen (or backgrounding): wipe whatever was shown. */
    fun leave() = set(RevealState.Hidden)
}
