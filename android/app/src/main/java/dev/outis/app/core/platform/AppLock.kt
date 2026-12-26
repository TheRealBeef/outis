package dev.outis.app.core.platform

import dev.outis.app.core.ui.attempt
import androidx.biometric.BiometricManager
import androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_WEAK
import androidx.biometric.BiometricManager.Authenticators.DEVICE_CREDENTIAL
import androidx.biometric.BiometricPrompt
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * Biometric lock on app open (DataStore `biometric_lock`, default off). Locks on cold start and
 * when the app returns after [RELOCK_AFTER_MS] in the background; unlocks with the fingerprint /
 * face, or the screen lock PIN as fallback. With no screen lock set up there is nothing to check
 * against, so the app stays open (Settings should say so).
 */
object AppLock {
    const val RELOCK_AFTER_MS = 30_000L
    const val AUTHENTICATORS = BIOMETRIC_WEAK or DEVICE_CREDENTIAL

    private val _locked = MutableStateFlow(false)
    val locked: StateFlow<Boolean> = _locked.asStateFlow()
    @Volatile private var backgroundedAt: Long? = null
    @Volatile private var coldStart = true
    @Volatile private var prompting = false

    /** Pure rule: lock now? */
    fun shouldLock(enabled: Boolean, coldStart: Boolean, backgroundedAt: Long?, now: Long): Boolean =
        enabled && (coldStart || (backgroundedAt != null && now - backgroundedAt >= RELOCK_AFTER_MS))

    fun onBackground(now: Long = System.currentTimeMillis()) { backgroundedAt = now }

    /** Called when the app comes to the foreground; decides whether to lock. */
    /** Called when the activity resumes; returns true when it just locked (show the prompt once then). */
    fun onForeground(enabled: Boolean, canAuthenticate: Boolean, now: Long = System.currentTimeMillis()): Boolean {
        val lockNow = shouldLock(enabled && canAuthenticate, coldStart, backgroundedAt, now)
        if (lockNow) _locked.value = true
        if (!enabled) _locked.value = false
        coldStart = false
        backgroundedAt = null
        return lockNow
    }

    fun canAuthenticate(activity: FragmentActivity): Boolean =
        BiometricManager.from(activity).canAuthenticate(AUTHENTICATORS) == BiometricManager.BIOMETRIC_SUCCESS

    fun prompt(activity: FragmentActivity) {
        if (!_locked.value || prompting) return
        if (!canAuthenticate(activity)) { _locked.value = false; return }
        prompting = true
        val prompt = BiometricPrompt(activity, ContextCompat.getMainExecutor(activity), object : BiometricPrompt.AuthenticationCallback() {
            override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                prompting = false
                _locked.value = false
            }
            override fun onAuthenticationError(errorCode: Int, errString: CharSequence) {
                prompting = false
            }
        })
        val info = BiometricPrompt.PromptInfo.Builder()
            .setTitle("Unlock Outis")
            .setAllowedAuthenticators(AUTHENTICATORS)
            .build()
        attempt { prompt.authenticate(info) }.onFailure { prompting = false }
    }
}
