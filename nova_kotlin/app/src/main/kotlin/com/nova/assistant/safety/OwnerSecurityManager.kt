package com.nova.assistant.safety

import android.util.Base64
import java.security.MessageDigest
import java.security.SecureRandom

/**
 * Salted SHA-256 Owner Security PIN hashing & verification helper.
 * Never stores plaintext PINs on disk.
 */
object OwnerSecurityManager {
    private val rng = SecureRandom()

    fun hashPin(pin: String): String {
        val clean = pin.trim()
        if (clean.length !in 4..6 || clean.any { !it.isDigit() }) return ""
        val salt = ByteArray(16).also { rng.nextBytes(it) }
        val digest = sha256(salt, clean)
        return "${Base64.encodeToString(salt, Base64.NO_WRAP)}:${Base64.encodeToString(digest, Base64.NO_WRAP)}"
    }

    fun verifyPin(pin: String, storedHash: String): Boolean {
        val clean = pin.trim()
        if (clean.isEmpty() || storedHash.isBlank() || !storedHash.contains(':')) return false
        return try {
            val parts = storedHash.split(':', limit = 2)
            val salt = Base64.decode(parts[0], Base64.NO_WRAP)
            val expected = Base64.decode(parts[1], Base64.NO_WRAP)
            val actual = sha256(salt, clean)
            MessageDigest.isEqual(expected, actual)
        } catch (_: Exception) {
            false
        }
    }

    private fun sha256(salt: ByteArray, value: String): ByteArray {
        val md = MessageDigest.getInstance("SHA-256")
        md.update(salt)
        md.update(value.toByteArray(Charsets.UTF_8))
        return md.digest()
    }
}
