package com.nova.assistant

import com.nova.assistant.auth.GoogleAuthManager
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Base64

class GoogleAuthTest {

    private fun buildJwt(payloadJson: String): String {
        val enc = Base64.getUrlEncoder().withoutPadding()
        val header = enc.encodeToString("""{"alg":"RS256","typ":"JWT"}""".toByteArray(Charsets.UTF_8))
        val payload = enc.encodeToString(payloadJson.toByteArray(Charsets.UTF_8))
        return "$header.$payload.fake-signature"
    }

    @Test
    fun validateClientId_acceptsOnlyValidGoogleClientIds() {
        assertEquals(
            "123456-abc.apps.googleusercontent.com",
            GoogleAuthManager.validateClientId("  123456-abc.apps.googleusercontent.com  "),
        )
        assertNull(GoogleAuthManager.validateClientId(""))
        assertNull(GoogleAuthManager.validateClientId(".apps.googleusercontent.com"))
        assertNull(GoogleAuthManager.validateClientId("123456.example.com"))
        assertNull(GoogleAuthManager.validateClientId("bad client.apps.googleusercontent.com"))
    }

    @Test
    fun isSafeAvatarUrl_allowsOnlyHttps() {
        assertTrue(GoogleAuthManager.isSafeAvatarUrl("https://lh3.googleusercontent.com/a/avatar"))
        assertFalse(GoogleAuthManager.isSafeAvatarUrl("http://lh3.googleusercontent.com/a/avatar"))
        assertFalse(GoogleAuthManager.isSafeAvatarUrl("javascript:alert(1)"))
        assertFalse(GoogleAuthManager.isSafeAvatarUrl(""))
    }

    @Test
    fun generateNonce_producesUniqueNonEmptyValues() {
        val a = GoogleAuthManager.generateNonce()
        val b = GoogleAuthManager.generateNonce()
        assertTrue(a.length >= 24)
        assertNotEquals(a, b)
    }

    @Test
    fun parseIdTokenClaims_extractsValidClaims() {
        val token = buildJwt(
            """
            {
              "sub": "10987654321",
              "email": "user@example.com",
              "name": "Nova User",
              "picture": "https://lh3.googleusercontent.com/a/photo.png",
              "email_verified": true,
              "nonce": "nonce-123",
              "exp": 2000000000
            }
            """.trimIndent(),
        )
        val claims = GoogleAuthManager.parseIdTokenClaims(
            idToken = token,
            expectedNonce = "nonce-123",
            nowEpochSec = 1700000000L,
        ).getOrThrow()

        assertEquals("10987654321", claims.subject)
        assertEquals("user@example.com", claims.email)
        assertEquals("Nova User", claims.displayName)
        assertEquals("https://lh3.googleusercontent.com/a/photo.png", claims.photoUrl)
        assertTrue(claims.emailVerified)
    }

    @Test
    fun parseIdTokenClaims_rejectsExpiredMismatchMalformedAndUnsafePicture() {
        val expired = buildJwt("""{"sub":"1","exp":1000}""")
        assertTrue(GoogleAuthManager.parseIdTokenClaims(expired, nowEpochSec = 2000L).isFailure)

        val mismatch = buildJwt("""{"sub":"1","nonce":"abc","exp":2000000000}""")
        assertTrue(
            GoogleAuthManager.parseIdTokenClaims(
                mismatch,
                expectedNonce = "xyz",
                nowEpochSec = 1000L,
            ).isFailure,
        )

        assertTrue(GoogleAuthManager.parseIdTokenClaims("not-a-jwt").isFailure)

        val httpPic = buildJwt("""{"sub":"1","picture":"http://example.com/p.png","exp":2000000000}""")
        val claims = GoogleAuthManager.parseIdTokenClaims(httpPic, nowEpochSec = 1000L).getOrThrow()
        assertEquals("", claims.photoUrl)
    }

    @Test
    fun formatCancellationMessage_preservesConfigErrors() {
        val devErr = GoogleAuthManager.formatCancellationMessage("[28444] Developer console is not set up correctly.")
        assertTrue(devErr.contains("28444"))
        assertTrue(devErr.contains("Developer console"))

        val userCancel = GoogleAuthManager.formatCancellationMessage("activity is cancelled by the user.")
        assertTrue(userCancel.contains("SHA-1"))

        val blank = GoogleAuthManager.formatCancellationMessage(null)
        assertTrue(blank.contains("Google sign-in cancelled"))
    }
}
