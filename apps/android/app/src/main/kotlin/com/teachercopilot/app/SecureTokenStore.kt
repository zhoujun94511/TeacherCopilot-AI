package com.teachercopilot.app

import android.content.SharedPreferences
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.GeneralSecurityException
import java.security.KeyStore
import java.security.ProviderException
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Android Keystore AES-256-GCM token encryption helper.
 * Encrypts access_token & refresh_token before persisting to SharedPreferences and
 * transparently migrates any legacy plaintext keys on read.
 * Self-heals invalidated Keystore keys and caches the SecretKey in memory to minimize Binder IPC.
 */
internal object SecureTokenStore {
    private const val ANDROID_KEYSTORE = "AndroidKeyStore"
    private const val KEY_ALIAS = "tc_auth_token_aes_v1"
    private const val TRANSFORMATION = "AES/GCM/NoPadding"
    private const val GCM_IV_LEN = 12
    private const val GCM_TAG_BITS = 128

    private const val LEGACY_ACCESS_KEY = "access_token"
    private const val LEGACY_REFRESH_KEY = "refresh_token"
    private const val ENC_ACCESS_KEY = "enc_access_token"
    private const val ENC_REFRESH_KEY = "enc_refresh_token"

    @Volatile
    private var cachedSecretKey: SecretKey? = null

    @Synchronized
    private fun generateFreshKey(): SecretKey {
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, ANDROID_KEYSTORE)
        val spec = KeyGenParameterSpec.Builder(
            KEY_ALIAS,
            KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
        )
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .build()
        gen.init(spec)
        return gen.generateKey().also { cachedSecretKey = it }
    }

    @Synchronized
    private fun deleteAndResetKey() {
        cachedSecretKey = null
        runCatching {
            val ks = KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }
            if (ks.containsAlias(KEY_ALIAS)) {
                ks.deleteEntry(KEY_ALIAS)
            }
        }
    }

    @Synchronized
    private fun getOrCreateKey(forceRegenerate: Boolean = false): SecretKey {
        if (!forceRegenerate) {
            cachedSecretKey?.let { return it }
            try {
                val ks = KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }
                val existing = ks.getKey(KEY_ALIAS, null) as? SecretKey
                if (existing != null) {
                    cachedSecretKey = existing
                    return existing
                }
            } catch (_: GeneralSecurityException) {
                deleteAndResetKey()
            } catch (_: ProviderException) {
                deleteAndResetKey()
            }
        } else {
            deleteAndResetKey()
        }
        return generateFreshKey()
    }

    private fun encryptOnce(plain: String, key: SecretKey): String {
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.ENCRYPT_MODE, key)
        val iv = cipher.iv
        val ciphertext = cipher.doFinal(plain.toByteArray(Charsets.UTF_8))
        val combined = ByteArray(iv.size + ciphertext.size)
        System.arraycopy(iv, 0, combined, 0, iv.size)
        System.arraycopy(ciphertext, 0, combined, iv.size, ciphertext.size)
        return Base64.encodeToString(combined, Base64.NO_WRAP)
    }

    private fun encrypt(plain: String): String {
        if (plain.isEmpty()) return ""
        return try {
            encryptOnce(plain, getOrCreateKey(forceRegenerate = false))
        } catch (_: GeneralSecurityException) {
            // Keystore entry invalidated (e.g., lockscreen/biometric reset) — regenerate once and retry
            encryptOnce(plain, getOrCreateKey(forceRegenerate = true))
        } catch (_: ProviderException) {
            encryptOnce(plain, getOrCreateKey(forceRegenerate = true))
        }
    }

    private fun decrypt(encoded: String): String? {
        if (encoded.isEmpty()) return ""
        return try {
            val combined = Base64.decode(encoded, Base64.NO_WRAP)
            if (combined.size <= GCM_IV_LEN) return null
            val iv = combined.copyOfRange(0, GCM_IV_LEN)
            val ciphertext = combined.copyOfRange(GCM_IV_LEN, combined.size)
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.DECRYPT_MODE, getOrCreateKey(forceRegenerate = false), GCMParameterSpec(GCM_TAG_BITS, iv))
            String(cipher.doFinal(ciphertext), Charsets.UTF_8)
        } catch (_: GeneralSecurityException) {
            cachedSecretKey = null
            null
        } catch (_: ProviderException) {
            cachedSecretKey = null
            null
        } catch (_: Exception) {
            cachedSecretKey = null
            null
        }
    }

    fun writeTokens(prefs: SharedPreferences, accessToken: String, refreshToken: String) {
        val encAccess = runCatching { encrypt(accessToken) }.getOrNull()
        val encRefresh = runCatching { encrypt(refreshToken) }.getOrNull()
        prefs.edit().apply {
            remove(LEGACY_ACCESS_KEY)
            remove(LEGACY_REFRESH_KEY)
            if (encAccess != null) putString(ENC_ACCESS_KEY, encAccess) else remove(ENC_ACCESS_KEY)
            if (encRefresh != null) putString(ENC_REFRESH_KEY, encRefresh) else remove(ENC_REFRESH_KEY)
        }.apply()
    }

    fun readAccessToken(prefs: SharedPreferences): String? {
        val enc = prefs.getString(ENC_ACCESS_KEY, null)
        if (!enc.isNullOrEmpty()) {
            val decrypted = decrypt(enc)
            if (decrypted == null) {
                prefs.edit().remove(ENC_ACCESS_KEY).apply()
                return null
            }
            return decrypted.takeIf { it.isNotBlank() }
        }
        val legacy = prefs.getString(LEGACY_ACCESS_KEY, null)?.takeIf { it.isNotBlank() } ?: return null
        val legacyRefresh = prefs.getString(LEGACY_REFRESH_KEY, "").orEmpty()
        writeTokens(prefs, legacy, legacyRefresh)
        return legacy
    }

    fun readRefreshToken(prefs: SharedPreferences): String {
        val enc = prefs.getString(ENC_REFRESH_KEY, null)
        if (!enc.isNullOrEmpty()) {
            val decrypted = decrypt(enc)
            if (decrypted == null) {
                prefs.edit().remove(ENC_REFRESH_KEY).apply()
                return ""
            }
            return decrypted
        }
        val legacy = prefs.getString(LEGACY_REFRESH_KEY, null) ?: return ""
        val legacyAccess = prefs.getString(LEGACY_ACCESS_KEY, "").orEmpty()
        if (legacyAccess.isNotBlank() || legacy.isNotBlank()) {
            writeTokens(prefs, legacyAccess, legacy)
        }
        return legacy
    }

    fun clearTokens(prefs: SharedPreferences) {
        prefs.edit()
            .remove(LEGACY_ACCESS_KEY)
            .remove(LEGACY_REFRESH_KEY)
            .remove(ENC_ACCESS_KEY)
            .remove(ENC_REFRESH_KEY)
            .apply()
    }
}
