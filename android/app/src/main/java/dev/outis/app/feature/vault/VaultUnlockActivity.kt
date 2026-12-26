package dev.outis.app.feature.vault

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.result.contract.ActivityResultContract
import androidx.biometric.BiometricManager
import androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_STRONG
import androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_WEAK
import androidx.biometric.BiometricManager.Authenticators.DEVICE_CREDENTIAL
import androidx.biometric.BiometricPrompt
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity

/**
 * Transparent host for androidx.biometric's [BiometricPrompt], which needs a FragmentActivity
 * (MainActivity is a ComponentActivity). Fresh confirmation each time: confirmation required,
 * no crypto object cached, nothing remembered between calls.
 */
class VaultUnlockActivity : FragmentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        if (savedInstanceState != null) return
        val name = intent.getStringExtra(EXTRA_NAME).orEmpty()
        val authenticators = allowedAuthenticators()
        val can = BiometricManager.from(this).canAuthenticate(authenticators)
        if (can != BiometricManager.BIOMETRIC_SUCCESS) {
            finishWith(false, "Set a screen lock (fingerprint, face or PIN) to reveal Keys values")
            return
        }
        val prompt = BiometricPrompt(
            this,
            ContextCompat.getMainExecutor(this),
            object : BiometricPrompt.AuthenticationCallback() {
                override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                    finishWith(true, null)
                }

                override fun onAuthenticationError(errorCode: Int, errString: CharSequence) {
                    finishWith(false, errString.toString())
                }
            },
        )
        val info = BiometricPrompt.PromptInfo.Builder()
            .setTitle("Reveal $name")
            .setSubtitle("Confirm it is you. The reveal is logged in the Keys audit log.")
            .setAllowedAuthenticators(authenticators)
            .setConfirmationRequired(true)
            .build()
        prompt.authenticate(info)
    }

    private fun finishWith(ok: Boolean, message: String?) {
        setResult(if (ok) Activity.RESULT_OK else Activity.RESULT_CANCELED, Intent().putExtra(EXTRA_MESSAGE, message))
        finish()
    }

    companion object {
        const val EXTRA_NAME = "name"
        const val EXTRA_MESSAGE = "message"

        /** STRONG + device credential needs API 30; on 28-29 the pair is WEAK + credential. */
        fun allowedAuthenticators(): Int =
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) BIOMETRIC_STRONG or DEVICE_CREDENTIAL
            else BIOMETRIC_WEAK or DEVICE_CREDENTIAL
    }
}

/** Result of [VaultUnlockContract]: ok, or the reason it was not. */
data class UnlockResult(val ok: Boolean, val message: String?)

/** Input: the entry name shown in the prompt title. */
class VaultUnlockContract : ActivityResultContract<String, UnlockResult>() {
    override fun createIntent(context: Context, input: String): Intent =
        Intent(context, VaultUnlockActivity::class.java).putExtra(VaultUnlockActivity.EXTRA_NAME, input)

    override fun parseResult(resultCode: Int, intent: Intent?): UnlockResult =
        UnlockResult(resultCode == Activity.RESULT_OK, intent?.getStringExtra(VaultUnlockActivity.EXTRA_MESSAGE))
}
