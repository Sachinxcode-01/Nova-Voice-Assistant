package com.nova.assistant.ui.auth

import android.graphics.Bitmap
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.Logout
import androidx.compose.material.icons.outlined.ExpandLess
import androidx.compose.material.icons.outlined.ExpandMore
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nova.assistant.auth.GoogleAuthManager
import com.nova.assistant.data.NovaAppSettings
import com.nova.assistant.data.NovaConfigStore
import com.nova.assistant.ui.shadcn.ShadcnBadge
import com.nova.assistant.ui.shadcn.ShadcnButton
import com.nova.assistant.ui.shadcn.ShadcnButtonVariant
import com.nova.assistant.ui.shadcn.ShadcnCard
import com.nova.assistant.ui.shadcn.ShadcnInput
import com.nova.assistant.ui.shadcn.ShadcnSectionHeader
import com.nova.assistant.ui.theme.ShadcnTokens
import kotlinx.coroutines.launch

/** Crisp 4-color Google "G" mark drawn with Canvas (no extra asset dependency). */
@Composable
fun GoogleLogoIcon(modifier: Modifier = Modifier.size(18.dp)) {
    Canvas(modifier = modifier) {
        val strokeWidth = size.minDimension * 0.22f
        val inset = strokeWidth / 2f
        val arcSize = Size(size.width - strokeWidth, size.height - strokeWidth)
        val topLeft = Offset(inset, inset)
        val stroke = Stroke(width = strokeWidth, cap = StrokeCap.Butt)

        // Red (top)
        drawArc(
            color = Color(0xFFEA4335),
            startAngle = -140f,
            sweepAngle = 100f,
            useCenter = false,
            topLeft = topLeft,
            size = arcSize,
            style = stroke,
        )
        // Yellow (left)
        drawArc(
            color = Color(0xFFFBBC05),
            startAngle = 140f,
            sweepAngle = 80f,
            useCenter = false,
            topLeft = topLeft,
            size = arcSize,
            style = stroke,
        )
        // Green (bottom)
        drawArc(
            color = Color(0xFF34A853),
            startAngle = 40f,
            sweepAngle = 100f,
            useCenter = false,
            topLeft = topLeft,
            size = arcSize,
            style = stroke,
        )
        // Blue (right arc + crossbar)
        drawArc(
            color = Color(0xFF4285F4),
            startAngle = -20f,
            sweepAngle = 60f,
            useCenter = false,
            topLeft = topLeft,
            size = arcSize,
            style = stroke,
        )
        drawLine(
            color = Color(0xFF4285F4),
            start = Offset(size.width * 0.50f, size.height * 0.50f),
            end = Offset(size.width - inset, size.height * 0.50f),
            strokeWidth = strokeWidth,
            cap = StrokeCap.Butt,
        )
    }
}

@Composable
fun GoogleSignInButton(
    text: String = "Continue with Google",
    loading: Boolean = false,
    enabled: Boolean = true,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val active = enabled && !loading
    Surface(
        onClick = onClick,
        enabled = active,
        color = Color.White.copy(alpha = if (active) 1f else 0.6f),
        contentColor = Color(0xFF1F1F1F),
        shape = RoundedCornerShape(10.dp),
        border = BorderStroke(1.dp, Color(0xFFDADCE0)),
        modifier = modifier
            .fillMaxWidth()
            .height(44.dp),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 16.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.Center,
        ) {
            if (loading) {
                CircularProgressIndicator(
                    color = Color(0xFF1F1F1F),
                    strokeWidth = 2.dp,
                    modifier = Modifier.size(16.dp),
                )
            } else {
                GoogleLogoIcon(modifier = Modifier.size(18.dp))
            }
            Spacer(modifier = Modifier.width(10.dp))
            Text(
                text = if (loading) "Signing in..." else text,
                fontSize = 13.5.sp,
                fontWeight = FontWeight.Medium,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

@Composable
fun GoogleAccountCard(
    configStore: NovaConfigStore,
    settings: NovaAppSettings,
    onShowToast: (String) -> Unit,
    compact: Boolean = false,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var loading by remember { mutableStateOf(false) }
    var errorMessage by remember { mutableStateOf<String?>(null) }
    val effectiveClientId = GoogleAuthManager.resolveEffectiveClientId(settings)
    var showSetup by remember(effectiveClientId) { mutableStateOf(false) }
    var clientIdInput by remember(settings.googleWebClientId) { mutableStateOf(settings.googleWebClientId) }
    var avatarBitmap by remember(settings.googleAccountPhotoUrl) { mutableStateOf<Bitmap?>(null) }

    LaunchedEffect(settings.googleAccountPhotoUrl) {
        avatarBitmap = if (settings.googleAccountPhotoUrl.isNotBlank()) {
            GoogleAuthManager.loadProfileAvatar(settings.googleAccountPhotoUrl)
        } else {
            null
        }
    }

    // Silently slide the backend session forward before it expires so signed-in users
    // never get locked out by a stale token.
    LaunchedEffect(settings.isGoogleSignedIn, settings.isBackendSessionStale, settings.backendUrl) {
        val base = settings.backendUrl.trim().trimEnd('/')
        if (base.isNotEmpty() && settings.isGoogleSignedIn && settings.isBackendSessionStale) {
            GoogleAuthManager.revalidateBackendSession(
                backendUrl = base,
                sessionToken = settings.backendSessionToken,
                googleIdToken = settings.googleIdToken,
            ).onSuccess { GoogleAuthManager.persistBackendSession(configStore, it) }
        }
    }

    fun startSignIn(useAlternateSheet: Boolean = false) {
        val cid = GoogleAuthManager.validateClientId(clientIdInput.ifBlank { effectiveClientId })
        if (cid == null) {
            showSetup = true
            errorMessage = "Add your Google Web OAuth Client ID first (*.apps.googleusercontent.com)."
            return
        }
        errorMessage = null
        loading = true
        scope.launch {
            if (clientIdInput.trim() != settings.googleWebClientId.trim() && GoogleAuthManager.validateClientId(clientIdInput) != null) {
                configStore.update { it.copy(googleWebClientId = cid) }
            }
            val signInResult = GoogleAuthManager.signIn(context, cid, useAlternateSheet = useAlternateSheet)
            val session = signInResult.getOrNull()
            if (session == null) {
                errorMessage = signInResult.exceptionOrNull()?.message ?: "Google sign-in failed."
                loading = false
                return@launch
            }
            // Always persist the local Google identity so sign-in never blocks on backend uptime.
            val backendBase = settings.backendUrl.trim().trimEnd('/')
            if (backendBase.isEmpty()) {
                GoogleAuthManager.persistSession(configStore, session)
                showSetup = false
                onShowToast("Signed in as ${session.displayName}")
                loading = false
                return@launch
            }
            val verified = GoogleAuthManager.verifyWithBackend(backendBase, session.idToken)
            val backendSession = verified.getOrNull()
            GoogleAuthManager.persistSession(configStore, session, backendSession)
            if (backendSession == null) {
                val reason = verified.exceptionOrNull()?.message ?: "backend unavailable"
                errorMessage = "Signed in, but server verification failed: $reason"
                onShowToast("Signed in — server verification pending")
            } else {
                showSetup = false
                onShowToast("Signed in as ${session.displayName}")
            }
            loading = false
        }
    }

    fun retryServerVerification() {
        val backendBase = settings.backendUrl.trim().trimEnd('/')
        if (backendBase.isEmpty()) {
            errorMessage = "No backend URL configured. Add one in Settings → System."
            return
        }
        val cid = GoogleAuthManager.validateClientId(effectiveClientId)
        loading = true
        errorMessage = null
        scope.launch {
            try {
                // 1) Try a sliding refresh or re-use the stored Google ID token.
                var result = GoogleAuthManager.revalidateBackendSession(
                    backendUrl = backendBase,
                    sessionToken = settings.backendSessionToken,
                    googleIdToken = settings.googleIdToken,
                )
                // 2) If that failed (e.g. the stored ID token expired), fetch a fresh one.
                if (result.isFailure && cid != null) {
                    val fresh = GoogleAuthManager.signIn(context, cid)
                    val session = fresh.getOrNull()
                    if (session == null) {
                        errorMessage = fresh.exceptionOrNull()?.message ?: "Google sign-in failed."
                        return@launch
                    }
                    GoogleAuthManager.persistSession(configStore, session)
                    result = GoogleAuthManager.verifyWithBackend(backendBase, session.idToken)
                }
                val backendSession = result.getOrNull()
                if (backendSession == null) {
                    errorMessage = "Server verification failed: ${result.exceptionOrNull()?.message ?: "try again"}"
                    return@launch
                }
                GoogleAuthManager.persistBackendSession(configStore, backendSession)
                onShowToast("Server verification complete")
            } finally {
                loading = false
            }
        }
    }

    ShadcnCard(contentPadding = PaddingValues(if (compact) 14.dp else 16.dp)) {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (!compact) {
                ShadcnSectionHeader(
                    title = "Google Account",
                    description = "Optional — sign in to connect your account or use Nova without signing in.",
                    showDivider = true,
                    trailing = if (settings.isGoogleSignedIn) {
                        {
                            ShadcnBadge(
                                text = "Connected",
                                tone = ShadcnTokens.Success,
                                filled = true,
                            )
                        }
                    } else {
                        null
                    },
                )
            } else {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = "Google Account (Optional)",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                        color = ShadcnTokens.Foreground,
                    )
                    if (settings.isGoogleSignedIn) {
                        ShadcnBadge(text = "Connected", tone = ShadcnTokens.Success, filled = true)
                    }
                }
            }

            if (settings.isGoogleSignedIn) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Box(
                        contentAlignment = Alignment.Center,
                        modifier = Modifier
                            .size(44.dp)
                            .clip(CircleShape)
                            .background(ShadcnTokens.Muted)
                            .border(1.5.dp, ShadcnTokens.Success.copy(alpha = 0.65f), CircleShape),
                    ) {
                        val bmp = avatarBitmap
                        if (bmp != null) {
                            Image(
                                bitmap = bmp.asImageBitmap(),
                                contentDescription = settings.googleAccountName,
                                contentScale = ContentScale.Crop,
                                modifier = Modifier.fillMaxSize(),
                            )
                        } else {
                            val initial = settings.googleAccountName
                                .ifBlank { settings.googleAccountEmail }
                                .firstOrNull()
                                ?.uppercaseChar()
                                ?.toString()
                                ?: "G"
                            Text(
                                text = initial,
                                fontSize = 17.sp,
                                fontWeight = FontWeight.SemiBold,
                                color = ShadcnTokens.Foreground,
                            )
                        }
                    }
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = settings.googleAccountName.ifBlank { "Google User" },
                            fontSize = 14.sp,
                            fontWeight = FontWeight.SemiBold,
                            color = ShadcnTokens.Foreground,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                        Text(
                            text = settings.googleAccountEmail,
                            fontSize = 12.sp,
                            color = ShadcnTokens.MutedForeground,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                }

                ShadcnButton(
                    text = if (loading) "Signing out..." else "Sign out",
                    icon = Icons.AutoMirrored.Outlined.Logout,
                    variant = ShadcnButtonVariant.Outline,
                    enabled = !loading,
                    heightDp = 38,
                    onClick = {
                        loading = true
                        errorMessage = null
                        scope.launch {
                            GoogleAuthManager.signOut(context, configStore)
                            loading = false
                            onShowToast("Signed out of Google")
                        }
                    },
                    modifier = Modifier.fillMaxWidth(),
                )
            } else {
                GoogleSignInButton(
                    text = "Continue with Google",
                    loading = loading,
                    onClick = { startSignIn() },
                )

                if (effectiveClientId.isBlank() || showSetup) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { showSetup = !showSetup },
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = "Configure Google OAuth Client ID",
                            fontSize = 11.5.sp,
                            color = ShadcnTokens.Warning,
                        )
                        Icon(
                            imageVector = if (showSetup) Icons.Outlined.ExpandLess else Icons.Outlined.ExpandMore,
                            contentDescription = null,
                            tint = ShadcnTokens.MutedForeground,
                            modifier = Modifier.size(16.dp),
                        )
                    }

                    AnimatedVisibility(visible = showSetup) {
                        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            HorizontalDivider(color = ShadcnTokens.Border)
                            Text(
                                text = "1. In Google Cloud Console, create an Android OAuth client for package com.nova.assistant with your app SHA-1.\n" +
                                    "2. Create a Web application OAuth client in the same project.\n" +
                                    "3. Paste the Web Client ID below (or set GOOGLE_WEB_CLIENT_ID in .env).",
                                fontSize = 11.sp,
                                lineHeight = 16.sp,
                                color = ShadcnTokens.MutedForeground,
                            )
                            ShadcnInput(
                                value = clientIdInput,
                                onValueChange = {
                                    clientIdInput = it
                                    errorMessage = null
                                },
                                label = "Web OAuth Client ID",
                                placeholder = "123456789-xxxx.apps.googleusercontent.com",
                            )
                            ShadcnButton(
                                text = "Save Client ID",
                                variant = ShadcnButtonVariant.Secondary,
                                heightDp = 36,
                                onClick = {
                                    val valid = GoogleAuthManager.validateClientId(clientIdInput)
                                    if (valid == null) {
                                        errorMessage = "Client ID must end with .apps.googleusercontent.com"
                                    } else {
                                        configStore.update { it.copy(googleWebClientId = valid) }
                                        errorMessage = null
                                        onShowToast("Google Client ID saved")
                                    }
                                },
                                modifier = Modifier.fillMaxWidth(),
                            )
                        }
                    }
                }
            }

            if (!errorMessage.isNullOrBlank()) {
                Text(
                    text = errorMessage.orEmpty(),
                    fontSize = 11.5.sp,
                    color = ShadcnTokens.Destructive,
                )
                if (settings.isGoogleSignedIn && !settings.isBackendSessionValid) {
                    ShadcnButton(
                        text = if (loading) "Verifying..." else "Retry server verification",
                        variant = ShadcnButtonVariant.Outline,
                        enabled = !loading,
                        heightDp = 36,
                        onClick = { retryServerVerification() },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
                if (!settings.isGoogleSignedIn) {
                    ShadcnButton(
                        text = "Try alternate Google sign-in",
                        variant = ShadcnButtonVariant.Outline,
                        enabled = !loading,
                        heightDp = 36,
                        onClick = { startSignIn(useAlternateSheet = true) },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }
        }
    }
}
