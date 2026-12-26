package dev.outis.app.core.data

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.flow.map

private val Context.outisStore: DataStore<Preferences> by preferencesDataStore(name = "outis")

/** What the app knows about the server it is paired with. The token is decrypted in memory only. */
data class Account(
    val serverUrl: String?,
    val token: String?,
    val username: String?,
    val isAdmin: Boolean,
    val deviceId: String?,
    /** Set when the server rejected the token, so the login screen can say why. */
    val signedOutByServer: Boolean,
) {
    val isSignedIn: Boolean get() = !serverUrl.isNullOrBlank() && !token.isNullOrBlank()
}

class SessionStore(private val context: Context, private val cipher: TokenCipher = TokenCipher()) {

    val account: Flow<Account> = context.outisStore.data.map { p ->
        Account(
            serverUrl = p[SERVER_URL],
            token = p[TOKEN_ENC]?.let(::decryptCached),
            username = p[USERNAME],
            isAdmin = p[IS_ADMIN] ?: false,
            deviceId = p[DEVICE_ID],
            signedOutByServer = p[SIGNED_OUT] ?: false,
        )
    }.flowOn(kotlinx.coroutines.Dispatchers.Default)  // Keystore decrypt never on Main

    /**
     * The decrypted token, keyed by its ciphertext: every API call reads [current], and a Keystore
     * decrypt per call is slow. A new login or a sign-out changes the ciphertext, which replaces it.
     */
    @Volatile private var tokenCache: Pair<String, String?>? = null

    private fun decryptCached(enc: String): String? {
        tokenCache?.let { (e, plain) -> if (e == enc) return plain }
        val plain = cipher.decrypt(enc)
        tokenCache = enc to plain
        return plain
    }

    suspend fun current(): Account = account.first()

    suspend fun setServer(url: String) {
        context.outisStore.edit { it[SERVER_URL] = url }
    }

    suspend fun saveLogin(token: String, username: String, isAdmin: Boolean, deviceId: String?) {
        val enc = cipher.encrypt(token)
        context.outisStore.edit {
            it[TOKEN_ENC] = enc
            it[USERNAME] = username
            it[IS_ADMIN] = isAdmin
            if (deviceId != null) it[DEVICE_ID] = deviceId else it.remove(DEVICE_ID)
            it.remove(SIGNED_OUT)
        }
    }

    /** Drop the token. [byServer] marks a 401 so the login screen says "This device was signed out". */
    suspend fun clearToken(byServer: Boolean) {
        context.outisStore.edit {
            it.remove(TOKEN_ENC)
            it.remove(DEVICE_ID)
            if (byServer) it[SIGNED_OUT] = true else it.remove(SIGNED_OUT)
        }
    }

    /** Forget the server entirely (change server). */
    suspend fun clearAll() {
        context.outisStore.edit { it.clear() }
    }

    private companion object {
        val SERVER_URL = stringPreferencesKey("server_url")
        val TOKEN_ENC = stringPreferencesKey("device_token_enc")
        val USERNAME = stringPreferencesKey("username")
        val IS_ADMIN = booleanPreferencesKey("is_admin")
        val DEVICE_ID = stringPreferencesKey("device_id")
        val SIGNED_OUT = booleanPreferencesKey("signed_out_by_server")
    }
}
