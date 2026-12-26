package com.nova.assistant.ui.history

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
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
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.AutoAwesome
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material.icons.outlined.ContentCopy
import androidx.compose.material.icons.outlined.DeleteOutline
import androidx.compose.material.icons.outlined.GraphicEq
import androidx.compose.material.icons.outlined.RadioButtonUnchecked
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nova.assistant.data.ConversationThread
import com.nova.assistant.data.NovaHistoryStore
import com.nova.assistant.reminders.ReminderScheduler
import com.nova.assistant.routines.NovaRoutineRunner
import com.nova.assistant.ui.shadcn.ShadcnBadge
import kotlinx.coroutines.launch
import com.nova.assistant.ui.shadcn.ShadcnButton
import com.nova.assistant.ui.shadcn.ShadcnButtonVariant
import com.nova.assistant.ui.shadcn.ShadcnCard
import com.nova.assistant.ui.shadcn.ShadcnInput
import com.nova.assistant.ui.shadcn.ShadcnSegmentedTabs
import com.nova.assistant.ui.theme.ShadcnTokens
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Unified shadcn/ui Zinc Dark hub for Conversation History, Notes, and Reminders.
 */
@Composable
fun HistoryScreen(
    onBack: () -> Unit,
    onResumeChat: (ConversationThread) -> Unit,
    onShowToast: (String) -> Unit,
) {
    val store by NovaHistoryStore.snapshot.collectAsState()
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val clipboard = LocalClipboardManager.current
    var mainTab by remember { mutableIntStateOf(0) } // 0=Chats, 1=Notes, 2=Remind, 3=Memory
    var filterIdx by remember { mutableIntStateOf(0) } // 0=All, 1=Voice, 2=Chat
    var query by remember { mutableStateOf("") }
    var selectedThread by remember { mutableStateOf<ConversationThread?>(null) }
    var confirmClear by remember { mutableStateOf(false) }

    // Add Note / Reminder / Fact dialog state
    var showAddNote by remember { mutableStateOf(false) }
    var noteTitle by remember { mutableStateOf("") }
    var noteBody by remember { mutableStateOf("") }
    var showAddReminder by remember { mutableStateOf(false) }
    var remText by remember { mutableStateOf("") }
    var remTime by remember { mutableStateOf("") }
    var showAddFact by remember { mutableStateOf(false) }
    var factText by remember { mutableStateOf("") }

    val filteredThreads = remember(store.threads, filterIdx, query) {
        val q = query.trim().lowercase()
        store.threads.filter { t ->
            val srcOk = when (filterIdx) {
                1 -> t.source == "voice"
                2 -> t.source == "chat"
                else -> true
            }
            val qOk = q.isEmpty() ||
                t.title.lowercase().contains(q) ||
                t.messages.any { it.text.lowercase().contains(q) }
            srcOk && qOk
        }
    }

    val filteredNotes = remember(store.notes, query) {
        val q = query.trim().lowercase()
        store.notes.filter {
            q.isEmpty() || it.title.lowercase().contains(q) || it.body.lowercase().contains(q)
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(ShadcnTokens.Background)
            .statusBarsPadding()
            .navigationBarsPadding(),
    ) {
        // Header
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 8.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.weight(1f)) {
                IconButton(
                    onClick = {
                        if (selectedThread != null) selectedThread = null else onBack()
                    },
                ) {
                    Icon(
                        imageVector = Icons.AutoMirrored.Outlined.ArrowBack,
                        contentDescription = "Back",
                        tint = ShadcnTokens.Foreground,
                    )
                }
                Text(
                    text = when {
                        selectedThread != null -> selectedThread!!.title
                        mainTab == 1 -> "Notes"
                        mainTab == 2 -> "Reminders"
                        mainTab == 3 -> "Memory & Routines"
                        else -> "History"
                    },
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            when {
                selectedThread != null -> {
                    val t = selectedThread!!
                    Row {
                        IconButton(
                            onClick = {
                                val transcript = t.messages.joinToString("\n\n") { m ->
                                    "${if (m.role == "user") "You" else "Nova"}: ${m.text}"
                                }
                                clipboard.setText(AnnotatedString(transcript))
                                onShowToast("Transcript Copied")
                            },
                        ) {
                            Icon(Icons.Outlined.ContentCopy, contentDescription = "Copy", tint = ShadcnTokens.MutedForeground)
                        }
                        IconButton(
                            onClick = {
                                NovaHistoryStore.deleteThread(t.id)
                                selectedThread = null
                                onShowToast("Conversation Deleted")
                            },
                        ) {
                            Icon(Icons.Outlined.DeleteOutline, contentDescription = "Delete", tint = ShadcnTokens.Destructive)
                        }
                    }
                }
                mainTab == 1 -> {
                    IconButton(onClick = { showAddNote = true }) {
                        Icon(Icons.Outlined.Add, contentDescription = "Add Note", tint = ShadcnTokens.Foreground)
                    }
                }
                mainTab == 2 -> {
                    IconButton(onClick = { showAddReminder = true }) {
                        Icon(Icons.Outlined.Add, contentDescription = "Add Reminder", tint = ShadcnTokens.Foreground)
                    }
                }
                mainTab == 3 -> {
                    IconButton(onClick = { showAddFact = true }) {
                        Icon(Icons.Outlined.Add, contentDescription = "Add Memory Fact", tint = ShadcnTokens.Foreground)
                    }
                }
                store.threads.isNotEmpty() -> {
                    TextButton(onClick = { confirmClear = true }) {
                        Text("Clear All", color = ShadcnTokens.Destructive, fontSize = 12.5.sp)
                    }
                }
            }
        }
        HorizontalDivider(color = ShadcnTokens.Border)

        val detail = selectedThread
        if (detail != null) {
            LazyColumn(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth(),
                contentPadding = PaddingValues(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                item {
                    Row(
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        ShadcnBadge(text = if (detail.source == "voice") "Voice • Leda" else "Nova AI Chat")
                        Text(formatTimestamp(detail.updatedAt), style = MaterialTheme.typography.bodySmall)
                    }
                    Spacer(modifier = Modifier.height(6.dp))
                }
                items(detail.messages, key = { it.id }) { m ->
                    val isUser = m.role == "user"
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = if (isUser) Arrangement.End else Arrangement.Start,
                    ) {
                        Surface(
                            color = if (isUser) ShadcnTokens.Muted else ShadcnTokens.Card,
                            shape = RoundedCornerShape(14.dp),
                            border = BorderStroke(1.dp, ShadcnTokens.Border),
                            modifier = Modifier.padding(
                                start = if (isUser) 44.dp else 0.dp,
                                end = if (isUser) 0.dp else 28.dp,
                            ),
                        ) {
                            Column(modifier = Modifier.padding(horizontal = 13.dp, vertical = 9.dp)) {
                                Text(
                                    text = if (isUser) "You" else "Nova",
                                    fontSize = 10.5.sp,
                                    fontWeight = FontWeight.SemiBold,
                                    color = ShadcnTokens.MutedForeground,
                                )
                                Spacer(modifier = Modifier.height(3.dp))
                                Text(text = m.text, style = MaterialTheme.typography.bodyMedium)
                                Spacer(modifier = Modifier.height(3.dp))
                                Text(
                                    text = formatTimeOnly(m.ts) + if (m.meta.isNotBlank()) " • ${m.meta}" else "",
                                    style = MaterialTheme.typography.labelSmall,
                                )
                            }
                        }
                    }
                }
            }
            if (detail.source == "chat") {
                HorizontalDivider(color = ShadcnTokens.Border)
                Box(modifier = Modifier.padding(14.dp)) {
                    ShadcnButton(
                        text = "Resume in Nova AI",
                        onClick = { onResumeChat(detail) },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }
        } else {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 12.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                ShadcnSegmentedTabs(
                    items = listOf(
                        "Chats",
                        "Notes",
                        "Remind",
                        "Memory",
                    ),
                    selectedIndex = mainTab,
                    onSelect = {
                        mainTab = it
                        query = ""
                    },
                )
                if (mainTab == 0 || mainTab == 1) {
                    ShadcnInput(
                        value = query,
                        onValueChange = { query = it },
                        placeholder = if (mainTab == 0) "Search conversations..." else "Search notes...",
                    )
                }
                if (mainTab == 0) {
                    ShadcnSegmentedTabs(
                        items = listOf("All", "Voice", "Chat"),
                        selectedIndex = filterIdx,
                        onSelect = { filterIdx = it },
                    )
                }
            }

            when (mainTab) {
                0 -> {
                    if (filteredThreads.isEmpty()) {
                        EmptyHint(
                            title = if (store.threads.isEmpty()) "No conversations yet" else "No matching chats",
                            subtitle = "Voice talks and Nova AI chats are saved privately on your phone.",
                            modifier = Modifier.weight(1f),
                        )
                    } else {
                        LazyColumn(
                            modifier = Modifier
                                .weight(1f)
                                .fillMaxWidth(),
                            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 4.dp),
                            verticalArrangement = Arrangement.spacedBy(10.dp),
                        ) {
                            items(filteredThreads, key = { it.id }) { thread ->
                                val preview = thread.messages.lastOrNull()?.text.orEmpty()
                                ShadcnCard(
                                    modifier = Modifier.clickable { selectedThread = thread },
                                    contentPadding = PaddingValues(14.dp),
                                ) {
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                    ) {
                                        Row(
                                            verticalAlignment = Alignment.CenterVertically,
                                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                                            modifier = Modifier.weight(1f),
                                        ) {
                                            Icon(
                                                imageVector = if (thread.source == "voice") Icons.Outlined.GraphicEq else Icons.Outlined.AutoAwesome,
                                                contentDescription = null,
                                                tint = ShadcnTokens.MutedForeground,
                                                modifier = Modifier.size(16.dp),
                                            )
                                            Text(
                                                text = thread.title,
                                                style = MaterialTheme.typography.titleMedium,
                                                maxLines = 1,
                                                overflow = TextOverflow.Ellipsis,
                                            )
                                        }
                                        Text(text = formatTimestamp(thread.updatedAt), style = MaterialTheme.typography.labelSmall)
                                    }
                                    if (preview.isNotBlank()) {
                                        Spacer(modifier = Modifier.height(6.dp))
                                        Text(
                                            text = preview,
                                            style = MaterialTheme.typography.bodySmall,
                                            maxLines = 2,
                                            overflow = TextOverflow.Ellipsis,
                                        )
                                    }
                                    Spacer(modifier = Modifier.height(8.dp))
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        ShadcnBadge(text = "${thread.messages.size} msgs • ${thread.source}")
                                        Icon(
                                            imageVector = Icons.Outlined.DeleteOutline,
                                            contentDescription = "Delete",
                                            tint = ShadcnTokens.MutedForeground,
                                            modifier = Modifier
                                                .size(18.dp)
                                                .clickable {
                                                    NovaHistoryStore.deleteThread(thread.id)
                                                    onShowToast("Conversation Deleted")
                                                },
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
                1 -> {
                    if (filteredNotes.isEmpty()) {
                        EmptyHint(
                            title = if (store.notes.isEmpty()) "No notes yet" else "No matching notes",
                            subtitle = "Say \"save a note...\" to Nova or tap + to create one.",
                            modifier = Modifier.weight(1f),
                        )
                    } else {
                        LazyColumn(
                            modifier = Modifier
                                .weight(1f)
                                .fillMaxWidth(),
                            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 4.dp),
                            verticalArrangement = Arrangement.spacedBy(10.dp),
                        ) {
                            items(filteredNotes, key = { it.id }) { note ->
                                ShadcnCard(contentPadding = PaddingValues(14.dp)) {
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                    ) {
                                        Text(
                                            text = note.title,
                                            style = MaterialTheme.typography.titleMedium,
                                            maxLines = 1,
                                            overflow = TextOverflow.Ellipsis,
                                            modifier = Modifier.weight(1f),
                                        )
                                        Text(text = formatTimestamp(note.updatedAt), style = MaterialTheme.typography.labelSmall)
                                    }
                                    Spacer(modifier = Modifier.height(6.dp))
                                    Text(text = note.body, style = MaterialTheme.typography.bodySmall)
                                    Spacer(modifier = Modifier.height(8.dp))
                                    Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                                        Icon(
                                            imageVector = Icons.Outlined.ContentCopy,
                                            contentDescription = "Copy note",
                                            tint = ShadcnTokens.MutedForeground,
                                            modifier = Modifier
                                                .size(18.dp)
                                                .clickable {
                                                    clipboard.setText(AnnotatedString("${note.title}\n${note.body}"))
                                                    onShowToast("Note Copied")
                                                },
                                        )
                                        Icon(
                                            imageVector = Icons.Outlined.DeleteOutline,
                                            contentDescription = "Delete note",
                                            tint = ShadcnTokens.MutedForeground,
                                            modifier = Modifier
                                                .size(18.dp)
                                                .clickable {
                                                    NovaHistoryStore.deleteNote(note.id)
                                                    onShowToast("Note Deleted")
                                                },
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
                2 -> {
                    if (store.reminders.isEmpty()) {
                        EmptyHint(
                            title = "No reminders yet",
                            subtitle = "Say \"remind me to...\" to Nova or tap + to add one.",
                            modifier = Modifier.weight(1f),
                        )
                    } else {
                        LazyColumn(
                            modifier = Modifier
                                .weight(1f)
                                .fillMaxWidth(),
                            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 4.dp),
                            verticalArrangement = Arrangement.spacedBy(10.dp),
                        ) {
                            items(store.reminders, key = { it.id }) { rem ->
                                ShadcnCard(contentPadding = PaddingValues(14.dp)) {
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                                    ) {
                                        Icon(
                                            imageVector = if (rem.done) Icons.Outlined.CheckCircle else Icons.Outlined.RadioButtonUnchecked,
                                            contentDescription = "Toggle done",
                                            tint = if (rem.done) ShadcnTokens.Success else ShadcnTokens.MutedForeground,
                                            modifier = Modifier
                                                .size(22.dp)
                                                .clickable {
                                                    NovaHistoryStore.toggleReminder(rem.id)
                                                    if (!rem.done) ReminderScheduler.cancel(context, rem.id)
                                                },
                                        )
                                        Column(modifier = Modifier.weight(1f)) {
                                            Text(
                                                text = rem.text,
                                                style = MaterialTheme.typography.bodyMedium.copy(
                                                    textDecoration = if (rem.done) TextDecoration.LineThrough else TextDecoration.None,
                                                ),
                                                color = if (rem.done) ShadcnTokens.MutedForeground else ShadcnTokens.Foreground,
                                            )
                                            if (rem.timeLabel.isNotBlank()) {
                                                Text(text = rem.timeLabel, style = MaterialTheme.typography.labelSmall)
                                            }
                                        }
                                        Icon(
                                            imageVector = Icons.Outlined.DeleteOutline,
                                            contentDescription = "Delete reminder",
                                            tint = ShadcnTokens.MutedForeground,
                                            modifier = Modifier
                                                .size(18.dp)
                                                .clickable {
                                                    ReminderScheduler.cancel(context, rem.id)
                                                    NovaHistoryStore.deleteReminder(rem.id)
                                                    onShowToast("Reminder Deleted")
                                                },
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
                else -> {
                    LazyColumn(
                        modifier = Modifier
                            .weight(1f)
                            .fillMaxWidth(),
                        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 4.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        item {
                            Text("Daily Routines", style = MaterialTheme.typography.labelLarge, color = ShadcnTokens.MutedForeground)
                        }
                        items(NovaRoutineRunner.allRoutines, key = { it.id }) { rt ->
                            ShadcnCard(
                                modifier = Modifier.clickable {
                                    scope.launch {
                                        val res = NovaRoutineRunner.run(context, rt.id)
                                        onShowToast(res.optString("message", rt.label).take(48))
                                    }
                                },
                                contentPadding = PaddingValues(14.dp),
                            ) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                ) {
                                    Column(modifier = Modifier.weight(1f)) {
                                        Text(rt.label, style = MaterialTheme.typography.titleMedium)
                                        Text(rt.summary, style = MaterialTheme.typography.bodySmall)
                                    }
                                    ShadcnBadge(text = "Run")
                                }
                            }
                        }
                        item {
                            Spacer(modifier = Modifier.height(6.dp))
                            Text(
                                "Saved Memory Facts (${store.facts.size})",
                                style = MaterialTheme.typography.labelLarge,
                                color = ShadcnTokens.MutedForeground,
                            )
                        }
                        if (store.facts.isEmpty()) {
                            item {
                                Text(
                                    "Tap + or tell Nova \"remember that...\" to save personal preferences.",
                                    style = MaterialTheme.typography.bodySmall,
                                )
                            }
                        } else {
                            items(store.facts, key = { it.id }) { fact ->
                                ShadcnCard(contentPadding = PaddingValues(14.dp)) {
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                    ) {
                                        Text(fact.text, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
                                        Icon(
                                            imageVector = Icons.Outlined.DeleteOutline,
                                            contentDescription = "Forget fact",
                                            tint = ShadcnTokens.MutedForeground,
                                            modifier = Modifier
                                                .size(18.dp)
                                                .clickable {
                                                    NovaHistoryStore.forgetFact(fact.id)
                                                    onShowToast("Memory Removed")
                                                },
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    if (confirmClear) {
        AlertDialog(
            onDismissRequest = { confirmClear = false },
            containerColor = ShadcnTokens.Card,
            title = { Text("Clear all conversation history?", color = ShadcnTokens.Foreground) },
            text = {
                Text(
                    "All saved voice and Nova AI chat transcripts on this device will be permanently deleted.",
                    color = ShadcnTokens.MutedForeground,
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        NovaHistoryStore.clearHistory()
                        confirmClear = false
                        onShowToast("History Cleared")
                    },
                ) { Text("Clear", color = ShadcnTokens.Destructive) }
            },
            dismissButton = {
                TextButton(onClick = { confirmClear = false }) {
                    Text("Cancel", color = ShadcnTokens.Foreground)
                }
            },
        )
    }

    if (showAddNote) {
        AlertDialog(
            onDismissRequest = { showAddNote = false },
            containerColor = ShadcnTokens.Card,
            title = { Text("New Note", color = ShadcnTokens.Foreground) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    ShadcnInput(noteTitle, { noteTitle = it }, label = "Title", placeholder = "Optional title")
                    ShadcnInput(noteBody, { noteBody = it }, label = "Note", placeholder = "Write something...")
                }
            },
            confirmButton = {
                ShadcnButton(
                    text = "Save",
                    heightDp = 36,
                    onClick = {
                        if (noteBody.isNotBlank()) {
                            NovaHistoryStore.addNote(noteTitle, noteBody)
                            noteTitle = ""
                            noteBody = ""
                            showAddNote = false
                            onShowToast("Successfully Saved")
                        }
                    },
                )
            },
            dismissButton = {
                ShadcnButton(
                    text = "Cancel",
                    variant = ShadcnButtonVariant.Ghost,
                    heightDp = 36,
                    onClick = { showAddNote = false },
                )
            },
        )
    }

    if (showAddReminder) {
        AlertDialog(
            onDismissRequest = { showAddReminder = false },
            containerColor = ShadcnTokens.Card,
            title = { Text("New Reminder", color = ShadcnTokens.Foreground) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    ShadcnInput(remText, { remText = it }, label = "Reminder", placeholder = "Call Mom, buy milk...")
                    ShadcnInput(remTime, { remTime = it }, label = "When (optional)", placeholder = "7:30 PM / Tomorrow")
                }
            },
            confirmButton = {
                ShadcnButton(
                    text = "Save",
                    heightDp = 36,
                    onClick = {
                        if (remText.isNotBlank()) {
                            val item = NovaHistoryStore.addReminder(remText, remTime)
                            val triggerAt = ReminderScheduler.parseTriggerAtMs(remTime)
                            ReminderScheduler.schedule(context, item.id, item.text, triggerAt)
                            remText = ""
                            remTime = ""
                            showAddReminder = false
                            onShowToast("Reminder Scheduled")
                        }
                    },
                )
            },
            dismissButton = {
                ShadcnButton(
                    text = "Cancel",
                    variant = ShadcnButtonVariant.Ghost,
                    heightDp = 36,
                    onClick = { showAddReminder = false },
                )
            },
        )
    }

    if (showAddFact) {
        AlertDialog(
            onDismissRequest = { showAddFact = false },
            containerColor = ShadcnTokens.Card,
            title = { Text("Add Memory Fact", color = ShadcnTokens.Foreground) },
            text = {
                ShadcnInput(factText, { factText = it }, label = "Fact about you", placeholder = "I prefer concise replies, live in Bengaluru...")
            },
            confirmButton = {
                ShadcnButton(
                    text = "Save",
                    heightDp = 36,
                    onClick = {
                        if (factText.isNotBlank()) {
                            NovaHistoryStore.rememberFact(factText)
                            factText = ""
                            showAddFact = false
                            onShowToast("Successfully Saved")
                        }
                    },
                )
            },
            dismissButton = {
                ShadcnButton(
                    text = "Cancel",
                    variant = ShadcnButtonVariant.Ghost,
                    heightDp = 36,
                    onClick = { showAddFact = false },
                )
            },
        )
    }
}

@Composable
private fun EmptyHint(title: String, subtitle: String, modifier: Modifier = Modifier) {
    Box(
        modifier = modifier
            .fillMaxWidth()
            .padding(24.dp),
        contentAlignment = Alignment.Center,
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(text = title, style = MaterialTheme.typography.titleMedium)
            Spacer(modifier = Modifier.height(6.dp))
            Text(text = subtitle, style = MaterialTheme.typography.bodySmall)
        }
    }
}

private fun formatTimestamp(ts: Long): String =
    SimpleDateFormat("d MMM, h:mm a", Locale.ENGLISH).format(Date(ts))

private fun formatTimeOnly(ts: Long): String =
    SimpleDateFormat("h:mm a", Locale.ENGLISH).format(Date(ts))
