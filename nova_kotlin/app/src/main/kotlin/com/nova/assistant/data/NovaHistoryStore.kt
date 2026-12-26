package com.nova.assistant.data

import android.content.Context
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID

data class StoredMessage(
    val id: String = UUID.randomUUID().toString(),
    val role: String, // "user" | "assistant"
    val text: String,
    val ts: Long = System.currentTimeMillis(),
    val meta: String = "",
)

data class ConversationThread(
    val id: String = UUID.randomUUID().toString(),
    val title: String = "New Conversation",
    val source: String = "chat", // "voice" | "chat"
    val createdAt: Long = System.currentTimeMillis(),
    val updatedAt: Long = System.currentTimeMillis(),
    val messages: List<StoredMessage> = emptyList(),
)

data class MemoryFact(
    val id: String = UUID.randomUUID().toString(),
    val text: String,
    val ts: Long = System.currentTimeMillis(),
)

data class ReminderItem(
    val id: String = UUID.randomUUID().toString(),
    val text: String,
    val timeLabel: String = "",
    val done: Boolean = false,
    val createdAt: Long = System.currentTimeMillis(),
)

data class NoteItem(
    val id: String = UUID.randomUUID().toString(),
    val title: String,
    val body: String,
    val updatedAt: Long = System.currentTimeMillis(),
)

data class RoastProfile(
    val name: String,
    val aliases: List<String> = emptyList(),
    val optOut: Boolean = false,
    val moments: List<String> = emptyList(),
    val recentRoasts: List<String> = emptyList(),
)

data class PresenceSnapshot(
    val lastTalkAtMs: Long = 0L,
    val lastDayRecapDate: String = "",
    val lastMood: String = "neutral",
    val lastMoodAtMs: Long = 0L,
    val moodCountsToday: Map<String, Int> = emptyMap(),
    val moodDate: String = "",
    val vibeNotes: List<String> = emptyList(),
    val milestones: List<String> = emptyList(),
)

data class NovaStoreSnapshot(
    val threads: List<ConversationThread> = emptyList(),
    val facts: List<MemoryFact> = emptyList(),
    val reminders: List<ReminderItem> = emptyList(),
    val notes: List<NoteItem> = emptyList(),
    val roastProfiles: Map<String, RoastProfile> = emptyMap(),
    val presence: PresenceSnapshot = PresenceSnapshot(),
    val nightOverride: String = "auto", // auto | force_on | force_off
    val nightOverrideSeenWindow: Boolean = false,
)

/**
 * Thread-safe, zero-dependency persistent store backed by atomic JSON writes in filesDir.
 * Stores voice & chat conversation history, episodic memory facts, reminders,
 * friend roast profiles (with opt-out + anti-repetition), presence continuity, and night mode.
 */
object NovaHistoryStore {
    private const val FILE_NAME = "nova_history_v1.json"
    private const val MAX_THREADS = 60
    private const val MAX_MESSAGES_PER_THREAD = 120
    private const val MAX_FACTS = 40
    private const val MAX_REMINDERS = 40
    private const val MAX_RECENT_ROASTS = 5
    private const val MAX_MOMENTS = 20

    private val lock = Any()
    private var appFilesDir: File? = null
    private val secretRegex = Regex(
        """(AIza[0-9A-Za-z\-_]{20,}|sk-[0-9A-Za-z\-_]{20,}|gsk_[0-9A-Za-z\-_]{20,}|rnd_[0-9A-Za-z\-_]{16,}|password\s*[:=]\s*\S+|otp\s*[:=]?\s*\d{4,8})""",
        RegexOption.IGNORE_CASE,
    )

    private val _snapshot = MutableStateFlow(NovaStoreSnapshot())
    val snapshot: StateFlow<NovaStoreSnapshot> = _snapshot.asStateFlow()

    fun init(context: Context) {
        synchronized(lock) {
            if (appFilesDir != null) return
            appFilesDir = context.applicationContext.filesDir
            _snapshot.value = readFromDisk()
        }
    }

    fun isInitialized(): Boolean = appFilesDir != null

    // --- Conversations ---

    fun startThread(source: String, initialTitle: String = ""): String = synchronized(lock) {
        val now = System.currentTimeMillis()
        val id = UUID.randomUUID().toString()
        val defaultTitle = initialTitle.ifBlank {
            if (source == "voice") "Voice Chat" else "New Chat"
        }
        val thread = ConversationThread(
            id = id,
            title = defaultTitle,
            source = source,
            createdAt = now,
            updatedAt = now,
        )
        mutate { s ->
            s.copy(threads = (listOf(thread) + s.threads).take(MAX_THREADS))
        }
        id
    }

    fun appendMessage(
        threadId: String,
        role: String,
        text: String,
        meta: String = "",
        sourceFallback: String = "chat",
    ) = synchronized(lock) {
        val clean = text.trim()
        if (clean.isEmpty()) return
        val now = System.currentTimeMillis()
        mutate { s ->
            val existing = s.threads.firstOrNull { it.id == threadId }
            val currentMessages = existing?.messages.orEmpty()
            // Avoid persisting back-to-back duplicate identical lines (e.g. overlapping STT chunk).
            val last = currentMessages.lastOrNull()
            if (last != null && last.role == role && normalizeForDup(last.text) == normalizeForDup(clean)) {
                return@mutate s
            }
            val msg = StoredMessage(role = role, text = clean, ts = now, meta = meta)
            val updatedMessages = (currentMessages + msg).takeLast(MAX_MESSAGES_PER_THREAD)
            val updatedTitle = if (
                existing == null ||
                existing.title == "Voice Chat" ||
                existing.title == "New Chat" ||
                existing.title == "New Conversation"
            ) {
                if (role == "user") clean.replace(Regex("\\s+"), " ").take(42)
                else existing?.title ?: "Conversation"
            } else {
                existing.title
            }
            val updatedThread = ConversationThread(
                id = existing?.id ?: threadId,
                title = updatedTitle,
                source = existing?.source ?: sourceFallback,
                createdAt = existing?.createdAt ?: now,
                updatedAt = now,
                messages = updatedMessages,
            )
            val others = s.threads.filterNot { it.id == updatedThread.id }
            s.copy(threads = (listOf(updatedThread) + others).take(MAX_THREADS))
        }
    }

    fun getThread(threadId: String): ConversationThread? =
        _snapshot.value.threads.firstOrNull { it.id == threadId }

    fun deleteThread(threadId: String) = synchronized(lock) {
        mutate { s -> s.copy(threads = s.threads.filterNot { it.id == threadId }) }
    }

    fun clearHistory(sourceFilter: String? = null) = synchronized(lock) {
        mutate { s ->
            if (sourceFilter == null) s.copy(threads = emptyList())
            else s.copy(threads = s.threads.filterNot { it.source == sourceFilter })
        }
    }

    /** Compact window of recent turns across the latest voice/chat thread for reconnect continuity. */
    fun recentConversationSnippet(
        maxTurns: Int = 8,
        source: String? = "voice",
        maxChars: Int = 1400,
    ): String {
        val threads = _snapshot.value.threads
        val chosen = (if (source != null) threads.firstOrNull { it.source == source } else null)
            ?: threads.firstOrNull()
            ?: return ""
        val lines = chosen.messages.takeLast(maxTurns).mapNotNull { m ->
            val t = m.text.replace(Regex("\\s+"), " ").trim()
            if (t.length < 2) null
            else "${if (m.role == "user") "User" else "Nova"}: ${t.take(220)}"
        }
        if (lines.isEmpty()) return ""
        val joined = lines.joinToString("\n")
        return if (joined.length > maxChars) joined.takeLast(maxChars) else joined
    }

    // --- Episodic Memory Facts ---

    fun rememberFact(raw: String): Pair<Boolean, String> = synchronized(lock) {
        val clean = redactSecrets(raw.trim()).take(220)
        if (clean.length < 3) return false to "Nothing meaningful to remember."
        val exists = _snapshot.value.facts.any { normalizeForDup(it.text) == normalizeForDup(clean) }
        if (exists) return true to "Already noted."
        mutate { s ->
            s.copy(facts = (listOf(MemoryFact(text = clean)) + s.facts).take(MAX_FACTS))
        }
        true to "Remembered."
    }

    fun listFacts(limit: Int = 15): List<MemoryFact> = _snapshot.value.facts.take(limit)

    fun forgetFact(query: String): Boolean = synchronized(lock) {
        val q = query.trim().lowercase()
        if (q.isEmpty()) return false
        var removed = false
        mutate { s ->
            val kept = s.facts.filterNot { f ->
                val hit = f.id == query || f.text.lowercase().contains(q)
                if (hit) removed = true
                hit
            }
            s.copy(facts = kept)
        }
        removed
    }

    // --- Reminders ---

    fun addReminder(text: String, timeLabel: String = ""): ReminderItem = synchronized(lock) {
        val item = ReminderItem(text = text.trim().take(180), timeLabel = timeLabel.trim())
        mutate { s ->
            s.copy(reminders = (listOf(item) + s.reminders).take(MAX_REMINDERS))
        }
        item
    }

    fun listReminders(includeDone: Boolean = false): List<ReminderItem> =
        _snapshot.value.reminders.filter { includeDone || !it.done }

    fun markReminderDone(queryOrId: String): Boolean = synchronized(lock) {
        val q = queryOrId.trim().lowercase()
        var hit = false
        mutate { s ->
            s.copy(
                reminders = s.reminders.map { r ->
                    if (!r.done && (r.id == queryOrId || r.text.lowercase().contains(q))) {
                        hit = true
                        r.copy(done = true)
                    } else {
                        r
                    }
                },
            )
        }
        hit
    }

    fun toggleReminder(id: String) = synchronized(lock) {
        mutate { s ->
            s.copy(reminders = s.reminders.map { r -> if (r.id == id) r.copy(done = !r.done) else r })
        }
    }

    fun deleteReminder(id: String) = synchronized(lock) {
        mutate { s -> s.copy(reminders = s.reminders.filterNot { it.id == id }) }
    }

    // --- Notes ---

    fun addNote(title: String, body: String): NoteItem = synchronized(lock) {
        val cleanBody = redactSecrets(body.trim()).take(2000)
        val cleanTitle = redactSecrets(title.trim()).ifBlank { cleanBody.take(40) }.take(80)
        val note = NoteItem(title = cleanTitle, body = cleanBody)
        mutate { s ->
            s.copy(notes = (listOf(note) + s.notes).take(60))
        }
        note
    }

    fun listNotes(query: String = "", limit: Int = 20): List<NoteItem> {
        val q = query.trim().lowercase()
        return _snapshot.value.notes.filter {
            q.isEmpty() || it.title.lowercase().contains(q) || it.body.lowercase().contains(q)
        }.take(limit)
    }

    fun deleteNote(queryOrId: String): Boolean = synchronized(lock) {
        val q = queryOrId.trim().lowercase()
        if (q.isEmpty()) return false
        var hit = false
        mutate { s ->
            val kept = s.notes.filterNot { n ->
                val match = n.id == queryOrId || n.title.lowercase().contains(q) || n.body.lowercase().contains(q)
                if (match) hit = true
                match
            }
            s.copy(notes = kept)
        }
        hit
    }

    // --- Roast Friend Profiles (anti-repetition + opt-out) ---

    fun getRoastProfile(name: String): RoastProfile? {
        val key = name.trim().lowercase()
        if (key.isEmpty()) return null
        return _snapshot.value.roastProfiles.values.firstOrNull { p ->
            p.name.lowercase() == key || p.aliases.any { it.lowercase() == key }
        }
    }

    fun setRoastOptOut(name: String, optOut: Boolean): RoastProfile = synchronized(lock) {
        val clean = name.trim().ifEmpty { "friend" }
        val key = clean.lowercase()
        var updated = RoastProfile(name = clean, optOut = optOut)
        mutate { s ->
            val current = s.roastProfiles[key] ?: RoastProfile(name = clean)
            updated = current.copy(optOut = optOut)
            s.copy(roastProfiles = s.roastProfiles + (key to updated))
        }
        updated
    }

    fun logRoastAngle(name: String, angle: String) = synchronized(lock) {
        val clean = name.trim().ifEmpty { "friend" }
        val key = clean.lowercase()
        val note = angle.trim().take(140)
        if (note.isEmpty()) return
        mutate { s ->
            val current = s.roastProfiles[key] ?: RoastProfile(name = clean)
            val recent = (listOf(note) + current.recentRoasts.filterNot { it == note }).take(MAX_RECENT_ROASTS)
            s.copy(roastProfiles = s.roastProfiles + (key to current.copy(recentRoasts = recent)))
        }
    }

    fun addRoastMoment(name: String, moment: String) = synchronized(lock) {
        val clean = name.trim().ifEmpty { "friend" }
        val key = clean.lowercase()
        val note = redactSecrets(moment.trim()).take(160)
        if (note.isEmpty()) return
        mutate { s ->
            val current = s.roastProfiles[key] ?: RoastProfile(name = clean)
            val moments = (listOf(note) + current.moments.filterNot { it == note }).take(MAX_MOMENTS)
            s.copy(roastProfiles = s.roastProfiles + (key to current.copy(moments = moments)))
        }
    }

    // --- Presence & Night Mode ---

    fun updatePresence(transform: (PresenceSnapshot) -> PresenceSnapshot) = synchronized(lock) {
        mutate { s -> s.copy(presence = transform(s.presence)) }
    }

    fun setNightOverride(override: String, seenWindow: Boolean) = synchronized(lock) {
        mutate { s -> s.copy(nightOverride = override, nightOverrideSeenWindow = seenWindow) }
    }

    // --- Reset ---

    fun clearAll() = synchronized(lock) {
        _snapshot.value = NovaStoreSnapshot()
        try {
            storeFile()?.delete()
        } catch (_: Exception) {
        }
    }

    fun todayKey(): String = SimpleDateFormat("yyyy-MM-dd", Locale.US).format(Date())

    fun redactSecrets(text: String): String = secretRegex.replace(text, "[REDACTED]")

    private fun normalizeForDup(text: String): String =
        text.lowercase().replace(Regex("[^\\p{L}\\p{N}]+"), " ").trim()

    private fun storeFile(): File? = appFilesDir?.let { File(it, FILE_NAME) }

    private fun mutate(transform: (NovaStoreSnapshot) -> NovaStoreSnapshot) {
        val next = transform(_snapshot.value)
        _snapshot.value = next
        writeToDisk(next)
    }

    private fun writeToDisk(s: NovaStoreSnapshot) {
        val file = storeFile() ?: return
        try {
            val root = JSONObject()

            val threadsArr = JSONArray()
            s.threads.forEach { t ->
                val msgs = JSONArray()
                t.messages.forEach { m ->
                    msgs.put(
                        JSONObject()
                            .put("id", m.id)
                            .put("role", m.role)
                            .put("text", m.text)
                            .put("ts", m.ts)
                            .put("meta", m.meta),
                    )
                }
                threadsArr.put(
                    JSONObject()
                        .put("id", t.id)
                        .put("title", t.title)
                        .put("source", t.source)
                        .put("createdAt", t.createdAt)
                        .put("updatedAt", t.updatedAt)
                        .put("messages", msgs),
                )
            }
            root.put("threads", threadsArr)

            val factsArr = JSONArray()
            s.facts.forEach { f ->
                factsArr.put(JSONObject().put("id", f.id).put("text", f.text).put("ts", f.ts))
            }
            root.put("facts", factsArr)

            val remArr = JSONArray()
            s.reminders.forEach { r ->
                remArr.put(
                    JSONObject()
                        .put("id", r.id)
                        .put("text", r.text)
                        .put("timeLabel", r.timeLabel)
                        .put("done", r.done)
                        .put("createdAt", r.createdAt),
                )
            }
            root.put("reminders", remArr)

            val notesArr = JSONArray()
            s.notes.forEach { n ->
                notesArr.put(
                    JSONObject()
                        .put("id", n.id)
                        .put("title", n.title)
                        .put("body", n.body)
                        .put("updatedAt", n.updatedAt),
                )
            }
            root.put("notes", notesArr)

            val roastsObj = JSONObject()
            s.roastProfiles.forEach { (k, p) ->
                roastsObj.put(
                    k,
                    JSONObject()
                        .put("name", p.name)
                        .put("aliases", JSONArray(p.aliases))
                        .put("optOut", p.optOut)
                        .put("moments", JSONArray(p.moments))
                        .put("recentRoasts", JSONArray(p.recentRoasts)),
                )
            }
            root.put("roastProfiles", roastsObj)

            val p = s.presence
            val counts = JSONObject()
            p.moodCountsToday.forEach { (k, v) -> counts.put(k, v) }
            root.put(
                "presence",
                JSONObject()
                    .put("lastTalkAtMs", p.lastTalkAtMs)
                    .put("lastDayRecapDate", p.lastDayRecapDate)
                    .put("lastMood", p.lastMood)
                    .put("lastMoodAtMs", p.lastMoodAtMs)
                    .put("moodCountsToday", counts)
                    .put("moodDate", p.moodDate)
                    .put("vibeNotes", JSONArray(p.vibeNotes))
                    .put("milestones", JSONArray(p.milestones)),
            )

            root.put("nightOverride", s.nightOverride)
            root.put("nightOverrideSeenWindow", s.nightOverrideSeenWindow)

            val tmp = File(file.parentFile, "$FILE_NAME.tmp")
            tmp.writeText(root.toString(), Charsets.UTF_8)
            tmp.renameTo(file)
        } catch (_: Exception) {
        }
    }

    private fun readFromDisk(): NovaStoreSnapshot {
        val file = storeFile() ?: return NovaStoreSnapshot()
        if (!file.exists()) return NovaStoreSnapshot()
        return try {
            val root = JSONObject(file.readText(Charsets.UTF_8))

            val threads = mutableListOf<ConversationThread>()
            root.optJSONArray("threads")?.let { arr ->
                for (i in 0 until arr.length()) {
                    val o = arr.optJSONObject(i) ?: continue
                    val msgs = mutableListOf<StoredMessage>()
                    o.optJSONArray("messages")?.let { ma ->
                        for (j in 0 until ma.length()) {
                            val mo = ma.optJSONObject(j) ?: continue
                            msgs.add(
                                StoredMessage(
                                    id = mo.optString("id", UUID.randomUUID().toString()),
                                    role = mo.optString("role", "user"),
                                    text = mo.optString("text"),
                                    ts = mo.optLong("ts", 0L),
                                    meta = mo.optString("meta"),
                                ),
                            )
                        }
                    }
                    threads.add(
                        ConversationThread(
                            id = o.optString("id", UUID.randomUUID().toString()),
                            title = o.optString("title", "Conversation"),
                            source = o.optString("source", "chat"),
                            createdAt = o.optLong("createdAt", 0L),
                            updatedAt = o.optLong("updatedAt", 0L),
                            messages = msgs,
                        ),
                    )
                }
            }

            val facts = mutableListOf<MemoryFact>()
            root.optJSONArray("facts")?.let { arr ->
                for (i in 0 until arr.length()) {
                    val o = arr.optJSONObject(i) ?: continue
                    facts.add(MemoryFact(o.optString("id"), o.optString("text"), o.optLong("ts", 0L)))
                }
            }

            val reminders = mutableListOf<ReminderItem>()
            root.optJSONArray("reminders")?.let { arr ->
                for (i in 0 until arr.length()) {
                    val o = arr.optJSONObject(i) ?: continue
                    reminders.add(
                        ReminderItem(
                            id = o.optString("id"),
                            text = o.optString("text"),
                            timeLabel = o.optString("timeLabel"),
                            done = o.optBoolean("done", false),
                            createdAt = o.optLong("createdAt", 0L),
                        ),
                    )
                }
            }

            val notes = mutableListOf<NoteItem>()
            root.optJSONArray("notes")?.let { arr ->
                for (i in 0 until arr.length()) {
                    val o = arr.optJSONObject(i) ?: continue
                    notes.add(
                        NoteItem(
                            id = o.optString("id"),
                            title = o.optString("title"),
                            body = o.optString("body"),
                            updatedAt = o.optLong("updatedAt", 0L),
                        ),
                    )
                }
            }

            val roasts = mutableMapOf<String, RoastProfile>()
            root.optJSONObject("roastProfiles")?.let { obj ->
                val keys = obj.keys()
                while (keys.hasNext()) {
                    val k = keys.next()
                    val o = obj.optJSONObject(k) ?: continue
                    roasts[k] = RoastProfile(
                        name = o.optString("name", k),
                        aliases = jsonStringList(o.optJSONArray("aliases")),
                        optOut = o.optBoolean("optOut", false),
                        moments = jsonStringList(o.optJSONArray("moments")),
                        recentRoasts = jsonStringList(o.optJSONArray("recentRoasts")),
                    )
                }
            }

            val po = root.optJSONObject("presence")
            val moodCounts = mutableMapOf<String, Int>()
            po?.optJSONObject("moodCountsToday")?.let { co ->
                val keys = co.keys()
                while (keys.hasNext()) {
                    val k = keys.next()
                    moodCounts[k] = co.optInt(k, 0)
                }
            }
            val presence = PresenceSnapshot(
                lastTalkAtMs = po?.optLong("lastTalkAtMs", 0L) ?: 0L,
                lastDayRecapDate = po?.optString("lastDayRecapDate").orEmpty(),
                lastMood = po?.optString("lastMood", "neutral").orEmpty().ifBlank { "neutral" },
                lastMoodAtMs = po?.optLong("lastMoodAtMs", 0L) ?: 0L,
                moodCountsToday = moodCounts,
                moodDate = po?.optString("moodDate").orEmpty(),
                vibeNotes = jsonStringList(po?.optJSONArray("vibeNotes")),
                milestones = jsonStringList(po?.optJSONArray("milestones")),
            )

            NovaStoreSnapshot(
                threads = threads,
                facts = facts,
                reminders = reminders,
                notes = notes,
                roastProfiles = roasts,
                presence = presence,
                nightOverride = root.optString("nightOverride", "auto"),
                nightOverrideSeenWindow = root.optBoolean("nightOverrideSeenWindow", false),
            )
        } catch (_: Exception) {
            NovaStoreSnapshot()
        }
    }

    private fun jsonStringList(arr: JSONArray?): List<String> {
        if (arr == null) return emptyList()
        return (0 until arr.length()).mapNotNull { i -> arr.optString(i).takeIf { it.isNotBlank() } }
    }
}
