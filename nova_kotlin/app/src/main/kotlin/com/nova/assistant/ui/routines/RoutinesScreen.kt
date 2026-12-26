package com.nova.assistant.ui.routines

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.DeleteOutline
import androidx.compose.material.icons.outlined.PlayArrow
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nova.assistant.ai.NovaAiClient
import com.nova.assistant.data.NovaAppSettings
import com.nova.assistant.offline.OfflineCommandExecutor
import com.nova.assistant.routines.CustomRoutine
import com.nova.assistant.routines.CustomRoutineStore
import com.nova.assistant.routines.NovaRoutineRunner
import com.nova.assistant.ui.shadcn.ShadcnButton
import com.nova.assistant.ui.shadcn.ShadcnButtonVariant
import com.nova.assistant.ui.shadcn.ShadcnCard
import com.nova.assistant.ui.shadcn.ShadcnInput
import com.nova.assistant.ui.shadcn.ShadcnSectionHeader
import com.nova.assistant.ui.theme.ShadcnTokens
import kotlinx.coroutines.launch

/**
 * One-tap Routines Hub exposing built-in Nova routines and user-defined multi-step routines.
 */
@Composable
fun RoutinesScreen(
    settings: NovaAppSettings,
    aiClient: NovaAiClient,
    onBack: () -> Unit,
    onShowToast: (String) -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val customRoutines by CustomRoutineStore.routines.collectAsState()
    var runningId by remember { mutableStateOf<String?>(null) }
    var lastStatus by remember { mutableStateOf<Pair<String, String>?>(null) }
    var showCreate by remember { mutableStateOf(false) }

    LaunchedEffect(Unit) {
        CustomRoutineStore.init(context)
    }

    fun runBuiltIn(id: String, label: String) {
        if (runningId != null) return
        runningId = id
        scope.launch {
            val res = try {
                NovaRoutineRunner.run(context, id)
            } catch (e: Exception) {
                null
            }
            val msg = res?.optString("message")?.ifBlank { res.optString("error") }
                ?: "Routine failed"
            lastStatus = label to msg
            onShowToast("$label finished")
            runningId = null
        }
    }

    fun runCustom(routine: CustomRoutine) {
        if (runningId != null) return
        runningId = routine.id
        scope.launch {
            val logs = mutableListOf<String>()
            for (step in routine.steps) {
                val offline = OfflineCommandExecutor.tryExecute(context, step)
                if (offline != null) {
                    logs.add(offline)
                    continue
                }
                val builtIn = NovaRoutineRunner.run(context, step)
                if (builtIn.optBoolean("ok", false)) {
                    logs.add(builtIn.optString("message"))
                    continue
                }
                val aiRes = aiClient.send(step, settings)
                logs.add(aiRes.fold(onSuccess = { it.text.take(120) }, onFailure = { "Skipped: $step" }))
            }
            lastStatus = routine.name to logs.joinToString("\n• ", prefix = "• ")
            onShowToast("${routine.name} finished")
            runningId = null
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(ShadcnTokens.Background)
            .statusBarsPadding()
            .padding(horizontal = 16.dp, vertical = 12.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                IconButton(onClick = onBack) {
                    Icon(Icons.AutoMirrored.Outlined.ArrowBack, contentDescription = "Back", tint = ShadcnTokens.Foreground)
                }
                Text("Routines", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            }
            ShadcnButton(
                text = "New",
                icon = Icons.Outlined.Add,
                heightDp = 34,
                onClick = { showCreate = true },
            )
        }

        if (runningId != null) {
            LinearProgressIndicator(
                color = ShadcnTokens.Foreground,
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 8.dp),
            )
        }

        Column(
            modifier = Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            if (lastStatus != null) {
                Surface(
                    color = ShadcnTokens.Muted,
                    shape = RoundedCornerShape(12.dp),
                    border = BorderStroke(1.dp, ShadcnTokens.Success.copy(alpha = 0.45f)),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Column(modifier = Modifier.padding(12.dp)) {
                        Text(lastStatus!!.first, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = ShadcnTokens.Success)
                        Spacer(modifier = Modifier.height(4.dp))
                        Text(lastStatus!!.second, fontSize = 12.5.sp, color = ShadcnTokens.Foreground, lineHeight = 18.sp)
                    }
                }
            }

            ShadcnSectionHeader(
                title = "Built-In Routines",
                description = "One-tap daily workflows — also triggerable by voice.",
                showDivider = true,
            )

            NovaRoutineRunner.allRoutines.forEach { r ->
                ShadcnCard {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Column(modifier = Modifier.weight(1f).padding(end = 10.dp)) {
                            Text(r.label, fontSize = 14.5.sp, fontWeight = FontWeight.SemiBold, color = ShadcnTokens.Foreground)
                            Spacer(modifier = Modifier.height(2.dp))
                            Text(r.summary, fontSize = 12.sp, color = ShadcnTokens.MutedForeground, lineHeight = 16.sp)
                        }
                        ShadcnButton(
                            text = if (runningId == r.id) "..." else "Run",
                            icon = Icons.Outlined.PlayArrow,
                            heightDp = 36,
                            enabled = runningId == null,
                            onClick = { runBuiltIn(r.id, r.label) },
                        )
                    }
                }
            }

            Spacer(modifier = Modifier.height(4.dp))
            ShadcnSectionHeader(
                title = "Custom Routines",
                description = "Chain commands like 'wifi on', 'brightness 30', or 'battery'.",
                showDivider = true,
            )

            if (customRoutines.isEmpty()) {
                ShadcnCard {
                    Text(
                        "No custom routines yet. Tap New to create one.",
                        fontSize = 12.5.sp,
                        color = ShadcnTokens.MutedForeground,
                    )
                }
            } else {
                customRoutines.forEach { routine ->
                    ShadcnCard {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Column(modifier = Modifier.weight(1f).padding(end = 8.dp)) {
                                Text(routine.name, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = ShadcnTokens.Foreground)
                                Spacer(modifier = Modifier.height(2.dp))
                                Text(
                                    routine.steps.joinToString(" → "),
                                    fontSize = 11.5.sp,
                                    color = ShadcnTokens.MutedForeground,
                                    maxLines = 2,
                                )
                            }
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(2.dp)) {
                                IconButton(
                                    onClick = { CustomRoutineStore.remove(context, routine.id) },
                                    modifier = Modifier.size(34.dp),
                                ) {
                                    Icon(Icons.Outlined.DeleteOutline, contentDescription = "Delete", tint = ShadcnTokens.MutedForeground, modifier = Modifier.size(18.dp))
                                }
                                ShadcnButton(
                                    text = if (runningId == routine.id) "..." else "Run",
                                    variant = ShadcnButtonVariant.Outline,
                                    heightDp = 34,
                                    enabled = runningId == null,
                                    onClick = { runCustom(routine) },
                                )
                            }
                        }
                    }
                }
            }
            Spacer(modifier = Modifier.height(12.dp))
        }
    }

    if (showCreate) {
        var name by remember { mutableStateOf("") }
        var steps by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { showCreate = false },
            containerColor = ShadcnTokens.Card,
            title = { Text("New Routine", color = ShadcnTokens.Foreground) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    ShadcnInput(
                        value = name,
                        onValueChange = { name = it },
                        label = "Routine Name",
                        placeholder = "e.g. Evening Chill",
                    )
                    ShadcnInput(
                        value = steps,
                        onValueChange = { steps = it },
                        label = "Steps (one per line)",
                        placeholder = "brightness 25\nvolume 40\nfocus",
                    )
                }
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        val added = CustomRoutineStore.add(context, name, steps)
                        if (added != null) {
                            showCreate = false
                            onShowToast("Saved ${added.name}")
                        }
                    },
                ) {
                    Text("Save", color = ShadcnTokens.Foreground, fontWeight = FontWeight.SemiBold)
                }
            },
            dismissButton = {
                TextButton(onClick = { showCreate = false }) {
                    Text("Cancel", color = ShadcnTokens.MutedForeground)
                }
            },
        )
    }
}
