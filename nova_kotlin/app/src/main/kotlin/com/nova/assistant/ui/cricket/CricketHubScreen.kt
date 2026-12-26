package com.nova.assistant.ui.cricket

import android.content.Intent
import android.net.Uri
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
import androidx.compose.material.icons.automirrored.outlined.OpenInNew
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material.icons.outlined.VolumeUp
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nova.assistant.cricket.CricketAlertReceiver
import com.nova.assistant.cricket.CricketMatch
import com.nova.assistant.cricket.CricketUpdatesEngine
import com.nova.assistant.cricket.MatchStatus
import com.nova.assistant.notifications.NovaSmartReader
import com.nova.assistant.ui.shadcn.ShadcnBadge
import com.nova.assistant.ui.shadcn.ShadcnButton
import com.nova.assistant.ui.shadcn.ShadcnButtonVariant
import com.nova.assistant.ui.shadcn.ShadcnCard
import com.nova.assistant.ui.shadcn.ShadcnSegmentedTabs
import com.nova.assistant.ui.shadcn.ShadcnToggleRow
import com.nova.assistant.ui.theme.ShadcnTokens
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * Full Cricket Updates Hub: Live Scores, Upcoming Fixtures, Results, News,
 * favorite-team filter, 30s auto-refresh, Read Aloud, and background score alerts.
 */
@Composable
fun CricketHubScreen(
    onBack: () -> Unit,
    onShowToast: (String) -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val feed by CricketUpdatesEngine.state.collectAsState()

    var selectedTab by remember { mutableIntStateOf(0) }
    var favTeam by remember { mutableStateOf(CricketAlertReceiver.getFavoriteTeam(context)) }
    var alertsEnabled by remember { mutableStateOf(CricketAlertReceiver.isEnabled(context)) }
    var speakAlerts by remember { mutableStateOf(CricketAlertReceiver.isSpeakAlertsEnabled(context)) }

    // Fetch immediately on open and auto-refresh every 30s while visible.
    LaunchedEffect(favTeam) {
        CricketUpdatesEngine.refresh(favTeam)
        while (true) {
            delay(30_000L)
            CricketUpdatesEngine.refresh(favTeam)
        }
    }

    fun openUrl(url: String) {
        if (url.isBlank()) return
        try {
            context.startActivity(
                Intent(Intent.ACTION_VIEW, Uri.parse(url))
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            )
        } catch (_: Exception) {
            onShowToast("No browser found")
        }
    }

    val filteredMatches = remember(feed.matches, favTeam) {
        CricketUpdatesEngine.filterMatches(feed.matches, favTeam)
    }
    val liveList = filteredMatches.filter { it.status == MatchStatus.LIVE }
    val upcomingList = filteredMatches.filter { it.status == MatchStatus.UPCOMING }
    val resultList = filteredMatches.filter { it.status == MatchStatus.RESULT }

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
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("Cricket Updates", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                        Box(
                            modifier = Modifier
                                .size(7.dp)
                                .clip(CircleShape)
                                .background(if (liveList.isNotEmpty()) Color(0xFFEF4444) else ShadcnTokens.BorderStrong),
                        )
                    }
                    Text(
                        text = "${liveList.size} live • ${upcomingList.size} upcoming • ${resultList.size} results",
                        fontSize = 11.sp,
                        color = ShadcnTokens.MutedForeground,
                    )
                }
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                IconButton(onClick = {
                    val spoken = when (selectedTab) {
                        3 -> feed.news.take(3).joinToString(". ") { it.title }
                        1 -> upcomingList.take(3).joinToString(". ") { it.title }
                        2 -> resultList.take(3).joinToString(". ") { it.title }
                        else -> liveList.ifEmpty { filteredMatches }.take(3).joinToString(". ") { it.title }
                    }.ifBlank { "No cricket updates available right now." }
                    NovaSmartReader.speakAnnouncement(context, spoken)
                    onShowToast("Reading updates aloud")
                }) {
                    Icon(Icons.Outlined.VolumeUp, contentDescription = "Read aloud", tint = ShadcnTokens.MutedForeground)
                }
                IconButton(onClick = { scope.launch { CricketUpdatesEngine.refresh(favTeam) } }) {
                    Icon(Icons.Outlined.Refresh, contentDescription = "Refresh", tint = ShadcnTokens.Foreground)
                }
            }
        }

        if (feed.loading) {
            LinearProgressIndicator(
                color = ShadcnTokens.Foreground,
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(bottom = 8.dp),
            )
        } else {
            Spacer(modifier = Modifier.height(6.dp))
        }

        ShadcnSegmentedTabs(
            items = listOf("Live (${liveList.size})", "Upcoming", "Results", "News"),
            selectedIndex = selectedTab,
            onSelect = { selectedTab = it },
        )

        Spacer(modifier = Modifier.height(10.dp))
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            CricketUpdatesEngine.quickTeamFilters.forEach { team ->
                ShadcnButton(
                    text = team,
                    variant = if (favTeam.equals(team, ignoreCase = true)) ShadcnButtonVariant.Primary else ShadcnButtonVariant.Outline,
                    heightDp = 32,
                    onClick = {
                        favTeam = team
                        CricketAlertReceiver.setFavoriteTeam(context, team)
                    },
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
            ShadcnCard {
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    ShadcnToggleRow(
                        title = "Live Score Alerts",
                        description = "Notify in background when ${if (favTeam == "All") "any match" else favTeam} score changes.",
                        checked = alertsEnabled,
                        onCheckedChange = { v ->
                            alertsEnabled = v
                            CricketAlertReceiver.setAlertsEnabled(context, v)
                            onShowToast(if (v) "Live cricket alerts enabled" else "Cricket alerts paused")
                        },
                    )
                    if (alertsEnabled) {
                        ShadcnToggleRow(
                            title = "Speak Alerts Aloud",
                            description = "Announce score changes using TTS.",
                            checked = speakAlerts,
                            onCheckedChange = { v ->
                                speakAlerts = v
                                CricketAlertReceiver.setSpeakAlerts(context, v)
                            },
                        )
                    }
                }
            }

            if (feed.error != null) {
                Surface(
                    color = ShadcnTokens.Muted,
                    shape = RoundedCornerShape(10.dp),
                    border = BorderStroke(1.dp, ShadcnTokens.Warning.copy(alpha = 0.5f)),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text(feed.error.orEmpty(), fontSize = 12.sp, color = ShadcnTokens.Warning, modifier = Modifier.padding(12.dp))
                }
            }

            when (selectedTab) {
                0 -> MatchListSection(liveList, "No live matches right now for $favTeam.", ::openUrl)
                1 -> MatchListSection(upcomingList, "No upcoming fixtures found for $favTeam.", ::openUrl)
                2 -> MatchListSection(resultList, "No recent results found for $favTeam.", ::openUrl)
                else -> {
                    if (feed.news.isEmpty()) {
                        ShadcnCard {
                            Text("No cricket headlines available right now.", fontSize = 12.5.sp, color = ShadcnTokens.MutedForeground)
                        }
                    } else {
                        feed.news.forEach { item ->
                            ShadcnCard(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clickable { openUrl(item.link) },
                            ) {
                                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                    Text(item.title, fontSize = 13.5.sp, fontWeight = FontWeight.Medium, color = ShadcnTokens.Foreground, lineHeight = 19.sp)
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                    ) {
                                        Text(item.pubDate.take(16), fontSize = 11.sp, color = ShadcnTokens.MutedForeground)
                                        Icon(Icons.AutoMirrored.Outlined.OpenInNew, contentDescription = "Open", tint = ShadcnTokens.MutedForeground, modifier = Modifier.size(14.dp))
                                    }
                                }
                            }
                        }
                    }
                }
            }
            Spacer(modifier = Modifier.height(14.dp))
        }
    }
}

@Composable
private fun MatchListSection(
    matches: List<CricketMatch>,
    emptyText: String,
    onOpenUrl: (String) -> Unit,
) {
    if (matches.isEmpty()) {
        ShadcnCard {
            Text(emptyText, fontSize = 12.5.sp, color = ShadcnTokens.MutedForeground)
        }
        return
    }
    matches.forEach { m ->
        val badgeTone = when (m.status) {
            MatchStatus.LIVE -> Color(0xFFEF4444)
            MatchStatus.RESULT -> ShadcnTokens.Success
            MatchStatus.UPCOMING -> Color(0xFF38BDF8)
        }
        ShadcnCard(
            modifier = Modifier
                .fillMaxWidth()
                .clickable { onOpenUrl(m.link) },
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    ShadcnBadge(text = m.status.label, tone = badgeTone, filled = m.status == MatchStatus.LIVE)
                    if (m.link.isNotBlank()) {
                        Icon(Icons.AutoMirrored.Outlined.OpenInNew, contentDescription = "Open scorecard", tint = ShadcnTokens.MutedForeground, modifier = Modifier.size(14.dp))
                    }
                }
                Text(m.title, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = ShadcnTokens.Foreground, lineHeight = 20.sp)
                if (m.description.isNotBlank()) {
                    Text(m.description, fontSize = 12.sp, color = ShadcnTokens.MutedForeground, lineHeight = 17.sp)
                }
            }
        }
    }
}
