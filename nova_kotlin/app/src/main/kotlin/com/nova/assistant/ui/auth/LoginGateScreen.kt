package com.nova.assistant.ui.auth

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nova.assistant.data.NovaAppSettings
import com.nova.assistant.data.NovaConfigStore
import com.nova.assistant.ui.theme.NovaBackground
import com.nova.assistant.ui.theme.ShadcnTokens

/**
 * Production sign-in gate: users must verify their Google account before Nova opens.
 */
@Composable
fun LoginGateScreen(
    configStore: NovaConfigStore,
    settings: NovaAppSettings,
    accent: Color,
    onSignedIn: () -> Unit,
) {
    LaunchedEffect(settings.isGoogleSignedIn) {
        if (settings.isGoogleSignedIn) onSignedIn()
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .padding(horizontal = 20.dp)
            .statusBarsPadding(),
        contentAlignment = Alignment.Center,
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .verticalScroll(rememberScrollState())
                .padding(vertical = 24.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text(
                text = settings.assistantName.ifBlank { "Nova" },
                style = MaterialTheme.typography.headlineMedium,
                fontWeight = FontWeight.SemiBold,
                color = accent,
                textAlign = TextAlign.Center,
            )
            Text(
                text = "Sign in with Google to continue",
                style = MaterialTheme.typography.titleMedium,
                color = ShadcnTokens.Foreground,
                textAlign = TextAlign.Center,
            )
            Text(
                text = "Nova is private. Only verified Google accounts can open the assistant.",
                style = MaterialTheme.typography.bodySmall,
                color = ShadcnTokens.MutedForeground,
                textAlign = TextAlign.Center,
            )

            Spacer(modifier = Modifier.height(2.dp))

            GoogleAccountCard(
                configStore = configStore,
                settings = settings,
                onShowToast = {},
                compact = false,
            )

            Text(
                text = "By continuing, you agree to the Privacy Policy and Terms & Conditions inside Nova.",
                style = MaterialTheme.typography.bodySmall,
                fontSize = 11.sp,
                color = ShadcnTokens.MutedForeground,
                textAlign = TextAlign.Center,
            )
        }
    }
}

@Suppress("unused")
private val LoginBackground = NovaBackground
