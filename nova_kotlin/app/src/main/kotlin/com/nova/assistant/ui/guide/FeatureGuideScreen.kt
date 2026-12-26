package com.nova.assistant.ui.guide

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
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
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.ExpandLess
import androidx.compose.material.icons.outlined.ExpandMore
import androidx.compose.material.icons.outlined.VolumeUp
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nova.assistant.guide.NovaFeatureCatalog
import com.nova.assistant.guide.NovaFeatureGuide
import com.nova.assistant.notifications.NovaSmartReader
import com.nova.assistant.ui.shadcn.ShadcnBadge
import com.nova.assistant.ui.shadcn.ShadcnButton
import com.nova.assistant.ui.shadcn.ShadcnButtonVariant
import com.nova.assistant.ui.shadcn.ShadcnCard
import com.nova.assistant.ui.shadcn.ShadcnInput
import com.nova.assistant.ui.theme.ShadcnTokens

/**
 * Interactive "How Nova Works" guide explaining every feature's mechanism,
 * step-by-step process, required permissions, and example commands — with Read Aloud.
 */
@Composable
fun FeatureGuideScreen(
    onBack: () -> Unit,
    onOpenPermissions: () -> Unit,
    onShowToast: (String) -> Unit,
) {
    val context = LocalContext.current
    var query by remember { mutableStateOf("") }
    var selectedCategory by remember { mutableStateOf("All") }
    var expandedId by remember { mutableStateOf<String?>(NovaFeatureCatalog.features.first().id) }

    val filtered = remember(query, selectedCategory) {
        NovaFeatureCatalog.search(query, selectedCategory)
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(ShadcnTokens.Background)
            .statusBarsPadding()
            .padding(horizontal = 16.dp, vertical = 10.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                IconButton(onClick = onBack) {
                    Icon(Icons.AutoMirrored.Outlined.ArrowBack, contentDescription = "Back", tint = ShadcnTokens.Foreground)
                }
                Column {
                    Text("How Nova Works", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                    Text("${filtered.size} of ${NovaFeatureCatalog.features.size} features", fontSize = 11.sp, color = ShadcnTokens.MutedForeground)
                }
            }
            ShadcnButton(
                text = "Setup",
                variant = ShadcnButtonVariant.Outline,
                heightDp = 32,
                onClick = onOpenPermissions,
            )
        }

        Spacer(modifier = Modifier.height(10.dp))
        ShadcnInput(
            value = query,
            onValueChange = { query = it },
            placeholder = "Search feature (e.g. Hey Nova, Missed Call, Help Nova)...",
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(modifier = Modifier.height(10.dp))

        Row(
            modifier = Modifier
                .fillMaxWidth()
                .horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            NovaFeatureCatalog.categories.forEach { cat ->
                ShadcnButton(
                    text = cat,
                    variant = if (selectedCategory == cat) ShadcnButtonVariant.Primary else ShadcnButtonVariant.Outline,
                    heightDp = 32,
                    onClick = { selectedCategory = cat },
                )
            }
        }

        Spacer(modifier = Modifier.height(12.dp))
        Column(
            modifier = Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            if (filtered.isEmpty()) {
                ShadcnCard {
                    Text(
                        "No feature matched \"$query\". Try another keyword or switch category to All.",
                        fontSize = 12.5.sp,
                        color = ShadcnTokens.MutedForeground,
                    )
                }
            } else {
                filtered.forEach { feature ->
                    FeatureGuideCard(
                        feature = feature,
                        expanded = expandedId == feature.id,
                        onToggle = {
                            expandedId = if (expandedId == feature.id) null else feature.id
                        },
                        onReadAloud = {
                            NovaSmartReader.speakAnnouncement(
                                context,
                                NovaFeatureCatalog.formatSpeechExplanation(feature),
                            )
                            onShowToast("Reading ${feature.title}")
                        },
                    )
                }
            }
            Spacer(modifier = Modifier.height(16.dp))
        }
    }
}

@Composable
private fun FeatureGuideCard(
    feature: NovaFeatureGuide,
    expanded: Boolean,
    onToggle: () -> Unit,
    onReadAloud: () -> Unit,
) {
    ShadcnCard(
        modifier = Modifier
            .fillMaxWidth()
            .animateContentSize(),
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clickable(onClick = onToggle),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Column(modifier = Modifier.weight(1f).padding(end = 8.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(feature.title, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = ShadcnTokens.Foreground)
                    }
                    Spacer(modifier = Modifier.height(2.dp))
                    Text(feature.tagline, fontSize = 11.5.sp, color = ShadcnTokens.MutedForeground)
                }
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    ShadcnBadge(text = feature.category)
                    Icon(
                        imageVector = if (expanded) Icons.Outlined.ExpandLess else Icons.Outlined.ExpandMore,
                        contentDescription = if (expanded) "Collapse" else "Expand",
                        tint = ShadcnTokens.MutedForeground,
                        modifier = Modifier.size(20.dp),
                    )
                }
            }

            AnimatedVisibility(visible = expanded) {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    HorizontalDivider(color = ShadcnTokens.Border)

                    Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                        Text("How it works", fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = ShadcnTokens.Foreground)
                        Text(feature.howItWorks, fontSize = 12.sp, lineHeight = 18.sp, color = ShadcnTokens.MutedForeground)
                    }

                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("Step-by-step process", fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = ShadcnTokens.Foreground)
                        feature.steps.forEachIndexed { idx, step ->
                            Row(
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                                verticalAlignment = Alignment.Top,
                            ) {
                                Box(
                                    contentAlignment = Alignment.Center,
                                    modifier = Modifier
                                        .padding(top = 1.dp)
                                        .size(18.dp)
                                        .clip(CircleShape)
                                        .background(ShadcnTokens.Muted),
                                ) {
                                    Text("${idx + 1}", fontSize = 10.sp, fontWeight = FontWeight.SemiBold, color = ShadcnTokens.Foreground)
                                }
                                Text(step, fontSize = 12.sp, lineHeight = 17.sp, color = ShadcnTokens.Foreground, modifier = Modifier.weight(1f))
                            }
                        }
                    }

                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text("Permissions needed", fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = ShadcnTokens.Foreground)
                        Text(
                            feature.permissions.joinToString(" • "),
                            fontSize = 11.5.sp,
                            lineHeight = 16.sp,
                            color = ShadcnTokens.MutedForeground,
                        )
                    }

                    if (feature.examples.isNotEmpty()) {
                        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Text("Try saying / example", fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = ShadcnTokens.Foreground)
                            feature.examples.forEach { ex ->
                                Surface(
                                    color = ShadcnTokens.Muted,
                                    shape = RoundedCornerShape(8.dp),
                                    border = BorderStroke(1.dp, ShadcnTokens.Border),
                                ) {
                                    Text(
                                        text = "\"$ex\"",
                                        fontSize = 11.5.sp,
                                        color = ShadcnTokens.Foreground,
                                        modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp),
                                    )
                                }
                            }
                        }
                    }

                    ShadcnButton(
                        text = "Explain Aloud",
                        icon = Icons.Outlined.VolumeUp,
                        variant = ShadcnButtonVariant.Secondary,
                        heightDp = 34,
                        onClick = onReadAloud,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }
        }
    }
}
