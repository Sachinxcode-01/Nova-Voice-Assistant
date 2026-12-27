import json
import os
import threading
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from livekit.agents import function_tool

from Tools.nova_store import kv_get, kv_set

# Legacy JSON path kept only for one-time migration into nova.db
PROGRESS_FILE = os.path.join(os.path.expanduser("~"), "all_students_progress.json")
_PROGRESS_KV_KEY = "student_progress_v1"
_MAX_SESSION_HOURS = 4.0  # Cap wall-clock topic durations so idle days aren't counted
_LOCK = threading.Lock()


def _reports_folder(subfolder: str = "reports") -> str:
    """Resolve a writable reports folder without assuming OneDrive exists."""
    home = Path.home()
    onedrive_pic = home / "OneDrive" / "Pictures" / "nova_screenshots"
    if onedrive_pic.exists():
        target = onedrive_pic / subfolder
    else:
        target = home / "Documents" / "NovaReports" / subfolder
    target.mkdir(parents=True, exist_ok=True)
    return str(target)


def _empty_store() -> Dict:
    return {"students": {}, "last_updated": datetime.now().isoformat()}


def load_all_progress() -> Dict:
    """Load all students' progress from nova.db (with one-time legacy JSON import)."""
    with _LOCK:
        raw = kv_get(_PROGRESS_KV_KEY)
        if raw:
            try:
                data = json.loads(raw)
                if isinstance(data, dict) and isinstance(data.get("students"), dict):
                    return data
            except (json.JSONDecodeError, TypeError):
                pass
        # One-time migration from ~/all_students_progress.json when DB isn't overridden
        if not os.getenv("NOVA_DB_PATH", "").strip() and os.path.exists(PROGRESS_FILE):
            try:
                with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
                    legacy = json.load(f)
                if isinstance(legacy, dict) and isinstance(legacy.get("students"), dict):
                    kv_set(_PROGRESS_KV_KEY, json.dumps(legacy, ensure_ascii=False))
                    return legacy
            except (OSError, json.JSONDecodeError):
                pass
        return _empty_store()


def save_all_progress(progress_data: Dict) -> None:
    """Persist all students' progress atomically in nova.db (WAL mode)."""
    progress_data["last_updated"] = datetime.now().isoformat()
    payload = json.dumps(progress_data, ensure_ascii=False)
    with _LOCK:
        kv_set(_PROGRESS_KV_KEY, payload)


def get_student_progress(student_name: str) -> Tuple[Dict, Dict]:
    """Get or create progress record for a specific student."""
    all_progress = load_all_progress()
    student_key = student_name.lower().strip()

    if student_key not in all_progress["students"]:
        all_progress["students"][student_key] = {
            "name": student_name.strip(),
            "joined_date": datetime.now().isoformat(),
            "topics": [],
            "flashcards": [],
            "total_sessions": 0,
            "total_study_time": 0.0,  # in hours
            "subjects": {},
            "last_active": None,
        }
        save_all_progress(all_progress)

    student = all_progress["students"][student_key]
    student.setdefault("flashcards", [])
    return student, all_progress


def update_student_progress(
    student_key: str, updated_student_data: Dict, all_progress: Dict
) -> None:
    """Update a specific student's progress and persist it."""
    all_progress["students"][student_key] = updated_student_data
    save_all_progress(all_progress)


def _find_topic(
    topics: List[Dict], topic_name: str, status: Optional[str] = None
) -> Optional[Dict]:
    """Match a topic by exact name first, then suffix after ': ' (e.g. 'Python' -> 'Interview: Python')."""
    needle = (topic_name or "").strip().lower()
    if not needle:
        return None
    candidates = [
        t for t in reversed(topics) if status is None or t.get("status") == status
    ]
    for topic in candidates:
        if topic.get("topic", "").strip().lower() == needle:
            return topic
    for topic in candidates:
        title = topic.get("topic", "").strip().lower()
        if ": " in title and title.split(": ", 1)[1].strip() == needle:
            return topic
    return None


@function_tool()
async def track_topic(
    student_name: str, topic_name: str, subject: str = "General"
) -> str:
    """
    🔴 AUTO-EXECUTE FUNCTION - Jab bhi student koi naya topic start kare!

    Tracks a new topic (or resumes an in-progress one) for a student.

    Args:
        student_name: Student ka naam (pehle se puchh kar confirm karein)
        topic_name: Jo topic padhaya ja raha hai
        subject: Kis subject ka topic hai (default: "General")
    """
    try:
        student_data, all_progress = get_student_progress(student_name)
        now_iso = datetime.now().isoformat()

        existing = _find_topic(student_data["topics"], topic_name, status="in_progress")
        if existing is not None:
            existing.setdefault("sessions", []).append({"started_at": now_iso})
            student_data["total_sessions"] += 1
            student_data["last_active"] = now_iso
            update_student_progress(student_name.lower().strip(), student_data, all_progress)
            return (
                f"🔄 {student_data['name']} ke liye '{existing['topic']}' topic resume kar diya hai! "
                f"(Session #{len(existing['sessions'])})"
            )

        new_topic = {
            "topic": topic_name.strip(),
            "subject": subject.strip() or "General",
            "start_time": now_iso,
            "status": "in_progress",
            "sessions": [{"started_at": now_iso}],
            "notes": [],
        }

        student_data["topics"].append(new_topic)
        student_data["total_sessions"] += 1
        student_data["last_active"] = now_iso

        subj_key = new_topic["subject"]
        if subj_key not in student_data["subjects"]:
            student_data["subjects"][subj_key] = {"count": 0, "completed": 0}
        student_data["subjects"][subj_key]["count"] += 1

        update_student_progress(student_name.lower().strip(), student_data, all_progress)

        return f"✅ {student_data['name']} ke liye '{new_topic['topic']}' topic track karna start kar diya hai! (Subject: {subj_key})"

    except Exception as e:
        return f"❌ Topic track karne mein error: {str(e)}"


@function_tool()
async def mark_topic_complete(
    student_name: str, topic_name: str, study_minutes: Optional[float] = None
) -> str:
    """
    🔴 AUTO-EXECUTE FUNCTION - Jab student ne topic complete kar liya ho!

    Marks a topic as completed when a student finishes it.
    Pass `study_minutes` if known; otherwise active time is measured from the
    latest session start and capped so idle days aren't counted as study hours.

    Args:
        student_name: Student ka naam
        topic_name: Jo topic complete hua hai
        study_minutes: Optional actual study duration in minutes
    """
    try:
        student_data, all_progress = get_student_progress(student_name)
        topic = _find_topic(student_data["topics"], topic_name, status="in_progress")
        if topic is None:
            return f"❌ {student_data['name']} ke liye '{topic_name}' topic nahi mila ya already complete ho chuka hai."

        now = datetime.now()
        topic["status"] = "completed"
        topic["completion_time"] = now.isoformat()

        if study_minutes is not None and study_minutes >= 0:
            duration = float(study_minutes) / 60.0
            capped = False
        else:
            sessions = topic.get("sessions") or []
            ref_iso = sessions[-1].get("started_at") if sessions else topic["start_time"]
            raw_hours = max(0.0, (now - datetime.fromisoformat(ref_iso)).total_seconds() / 3600.0)
            capped = raw_hours > _MAX_SESSION_HOURS
            duration = min(raw_hours, _MAX_SESSION_HOURS)

        topic["duration"] = duration
        if capped:
            topic["duration_capped"] = True

        student_data["total_study_time"] += duration

        subj_key = topic.get("subject", "General")
        if subj_key in student_data["subjects"]:
            student_data["subjects"][subj_key]["completed"] += 1

        student_data["last_active"] = now.isoformat()
        update_student_progress(student_name.lower().strip(), student_data, all_progress)

        cap_note = " (capped at 4.0h max session)" if capped else ""
        return f"✅ {student_data['name']} ne '{topic['topic']}' complete kar liya! Time: {duration:.1f} hours{cap_note}"

    except Exception as e:
        return f"❌ Topic complete karne mein error: {str(e)}"


@function_tool()
async def add_topic_note(student_name: str, topic_name: str, note: str) -> str:
    """
    📝 MANUAL FUNCTION - Jab student koi important point/share kare

    Add a note to a specific topic (like doubts, important points, etc.)
    Matches exact topic names and coach suffixes (e.g. 'Python' -> 'Interview: Python').

    Args:
        student_name: Student ka naam
        topic_name: Kis topic ke liye note hai
        note: Note ka content
    """
    try:
        student_data, all_progress = get_student_progress(student_name)
        topic = _find_topic(student_data["topics"], topic_name)
        if topic is None:
            return f"❌ {student_data['name']} ke liye '{topic_name}' topic nahi mila."

        topic.setdefault("notes", []).append(
            {"timestamp": datetime.now().isoformat(), "note": note}
        )
        student_data["last_active"] = datetime.now().isoformat()
        update_student_progress(student_name.lower().strip(), student_data, all_progress)
        return f"📝 Note add kar diya hai '{topic['topic']}' ke liye!"

    except Exception as e:
        return f"❌ Note add karne mein error: {str(e)}"


# ==================== SPACED-REPETITION FLASHCARDS (SM-2) ====================


@function_tool()
async def add_flashcard(
    student_name: str, topic_name: str, question: str, answer: str
) -> str:
    """
    Create a spaced-repetition (SM-2) active-recall flashcard for a student.

    Args:
        student_name: Student ka naam
        topic_name: Related topic name
        question: Front of card (question / prompt)
        answer: Back of card (ideal short answer)
    """
    try:
        q = (question or "").strip()
        a = (answer or "").strip()
        if not q or not a:
            return "❌ Question aur answer dono required hain."

        student_data, all_progress = get_student_progress(student_name)
        now = datetime.now()
        card = {
            "id": f"fc_{uuid.uuid4().hex[:8]}",
            "topic": (topic_name or "General").strip(),
            "question": q,
            "answer": a,
            "reps": 0,
            "interval_days": 0,
            "ease": 2.5,
            "next_review": now.isoformat(),
            "created_at": now.isoformat(),
            "last_quality": None,
        }
        student_data.setdefault("flashcards", []).append(card)
        student_data["last_active"] = now.isoformat()
        update_student_progress(student_name.lower().strip(), student_data, all_progress)
        return f"🧠 Flashcard saved ({card['id']}) for '{card['topic']}': {q}"

    except Exception as e:
        return f"❌ Flashcard add karne mein error: {str(e)}"


@function_tool()
async def get_due_flashcards(student_name: str, limit: int = 5) -> str:
    """
    Return active-recall flashcards due for review right now (most overdue first).

    Args:
        student_name: Student ka naam
        limit: Max number of due cards to return (1-20)
    """
    try:
        student_data, _ = get_student_progress(student_name)
        cards = student_data.get("flashcards", [])
        if not cards:
            return f"📝 {student_data['name']} ke paas abhi koi flashcard nahi hai."

        now = datetime.now()
        due = [
            c for c in cards if datetime.fromisoformat(c["next_review"]) <= now
        ]
        due.sort(key=lambda c: c["next_review"])
        if not due:
            nxt = min(cards, key=lambda c: c["next_review"])
            nxt_str = datetime.fromisoformat(nxt["next_review"]).strftime("%b %d, %I:%M %p")
            return f"🎉 {student_data['name']} ke sab flashcards up to date hain! Next due: {nxt_str}"

        capped = max(1, min(int(limit or 5), 20))
        lines = [f"🧠 **Due Flashcards for {student_data['name']} ({len(due)} due):**"]
        for c in due[:capped]:
            lines.append(f"• [{c['id']}] ({c['topic']}) Q: {c['question']}")
        return "\n".join(lines)

    except Exception as e:
        return f"❌ Due flashcards lene mein error: {str(e)}"


@function_tool()
async def review_flashcard(student_name: str, card_id: str, quality: int) -> str:
    """
    Record an SM-2 flashcard review result and schedule the next review interval.

    Args:
        student_name: Student ka naam
        card_id: Flashcard ID (e.g. 'fc_ab12cd34')
        quality: Recall quality 1 (forgot) to 5 (instant recall)
    """
    try:
        student_data, all_progress = get_student_progress(student_name)
        card = next(
            (c for c in student_data.get("flashcards", []) if c.get("id") == card_id.strip()),
            None,
        )
        if card is None:
            return f"❌ Flashcard '{card_id}' nahi mila."

        q = max(1, min(5, int(quality)))
        reps = int(card.get("reps", 0))
        interval = int(card.get("interval_days", 0))
        ease = float(card.get("ease", 2.5))

        if q < 3:
            reps = 0
            interval = 1
        else:
            reps += 1
            if reps == 1:
                interval = 1
            elif reps == 2:
                interval = 6
            else:
                interval = max(1, round(interval * ease))

        ease = max(1.3, round(ease + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02)), 2))
        now = datetime.now()
        next_review = now + timedelta(days=interval)

        card["reps"] = reps
        card["interval_days"] = interval
        card["ease"] = ease
        card["last_quality"] = q
        card["next_review"] = next_review.isoformat()
        student_data["last_active"] = now.isoformat()
        update_student_progress(student_name.lower().strip(), student_data, all_progress)

        return (
            f"✅ Reviewed '{card_id}' (quality {q}/5). "
            f"Next review in {interval} day{'s' if interval != 1 else ''} "
            f"({next_review.strftime('%b %d')})."
        )

    except Exception as e:
        return f"❌ Flashcard review karne mein error: {str(e)}"


@function_tool()
async def get_all_students() -> str:
    """
    Get list of all students with their progress summary.
    """
    try:
        all_progress = load_all_progress()
        students = all_progress.get("students", {})

        if not students:
            return "📝 Abhi tak koi student register nahi hua hai."

        response = "👥 **All Students**\n\n"
        for student_data in students.values():
            name = student_data["name"]
            total_topics = len(student_data["topics"])
            completed = sum(1 for t in student_data["topics"] if t["status"] == "completed")
            in_progress = total_topics - completed
            cards = len(student_data.get("flashcards", []))

            response += f"**{name}**\n"
            response += f"• Topics: {total_topics} total ({completed} completed, {in_progress} in progress)\n"
            response += f"• Study Time: {student_data['total_study_time']:.1f} hours\n"
            if cards:
                response += f"• Flashcards: {cards}\n"
            if student_data["last_active"]:
                last_active = datetime.fromisoformat(student_data["last_active"]).strftime("%b %d, %Y")
                response += f"• Last Active: {last_active}\n"
            response += "\n"

        return response

    except Exception as e:
        return f"❌ Students list lene mein error: {str(e)}"


@function_tool()
async def generate_progress_report(student_name: Optional[str] = None) -> str:
    """
    Generates a detailed Word document report of student's learning progress.
    Agar student name nahi diya to sab students ka report banega.

    Args:
        student_name: Optional - specific student ka naam
    """
    try:
        all_progress = load_all_progress()
        students_data = all_progress.get("students", {})

        if not students_data:
            return "❌ Abhi tak koi progress track nahi kiya gaya hai."

        reports_folder = _reports_folder("reports")
        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

        if student_name:
            student_key = student_name.lower().strip()
            if student_key not in students_data:
                return f"❌ {student_name} naam ka koi student nahi mila."

            student_data = students_data[student_key]
            report_path = os.path.join(
                reports_folder, f"{student_data['name']}_Progress_Report_{timestamp}.docx"
            )
            await _generate_single_student_report(student_data, report_path)
            return f"✅ {student_data['name']} ka progress report generate ho gaya!\n📍 {report_path}"

        report_path = os.path.join(
            reports_folder, f"All_Students_Progress_Report_{timestamp}.docx"
        )
        await _generate_all_students_report(students_data, report_path)
        return f"✅ Sab students ka combined progress report generate ho gaya!\n📍 {report_path}"

    except Exception as e:
        return f"❌ Report generate karne mein error: {str(e)}"


async def _generate_single_student_report(student_data: Dict, report_path: str) -> None:
    """Generate Word report for a single student."""
    doc = Document()

    title = doc.add_heading(f'📚 {student_data["name"]} - Learning Progress Report', 0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    date_para = doc.add_paragraph(
        f"Report Generated: {datetime.now().strftime('%B %d, %Y at %I:%M %p')}"
    )
    date_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph()

    doc.add_heading("👤 Student Information", level=1)
    joined = datetime.fromisoformat(student_data["joined_date"]).strftime("%B %d, %Y")
    info_table = doc.add_table(rows=4, cols=2)
    info_table.style = "Light Grid Accent 1"
    info_table.cell(0, 0).text = "Joined Date"
    info_table.cell(0, 1).text = joined
    info_table.cell(1, 0).text = "Total Study Time"
    info_table.cell(1, 1).text = f"{student_data['total_study_time']:.1f} hours"
    info_table.cell(2, 0).text = "Total Sessions"
    info_table.cell(2, 1).text = str(student_data["total_sessions"])
    info_table.cell(3, 0).text = "Flashcards"
    info_table.cell(3, 1).text = str(len(student_data.get("flashcards", [])))

    doc.add_paragraph()

    doc.add_heading("📊 Learning Summary", level=1)
    topics = student_data["topics"]
    total_topics = len(topics)
    completed = sum(1 for t in topics if t["status"] == "completed")
    in_progress = total_topics - completed

    stats_table = doc.add_table(rows=4, cols=2)
    stats_table.style = "Light Grid Accent 1"
    stats_table.cell(0, 0).text = "Total Topics"
    stats_table.cell(0, 1).text = str(total_topics)
    stats_table.cell(1, 0).text = "Completed Topics"
    stats_table.cell(1, 1).text = str(completed)
    stats_table.cell(2, 0).text = "In Progress"
    stats_table.cell(2, 1).text = str(in_progress)
    stats_table.cell(3, 0).text = "Completion Rate"
    stats_table.cell(3, 1).text = (
        f"{(completed / total_topics * 100):.1f}%" if total_topics > 0 else "0%"
    )

    doc.add_paragraph()
    doc.add_heading("📝 Detailed Topic History", level=1)

    if topics:
        table = doc.add_table(rows=len(topics) + 1, cols=5)
        table.style = "Light List Accent 1"
        header_cells = table.rows[0].cells
        header_cells[0].text = "Topic"
        header_cells[1].text = "Subject"
        header_cells[2].text = "Status"
        header_cells[3].text = "Started"
        header_cells[4].text = "Duration"

        for i, topic in enumerate(reversed(topics), 1):
            cells = table.rows[i].cells
            cells[0].text = topic["topic"]
            cells[1].text = topic.get("subject", "General")
            cells[2].text = "✅ Completed" if topic["status"] == "completed" else "🔄 In Progress"
            cells[3].text = datetime.fromisoformat(topic["start_time"]).strftime("%b %d, %Y")
            if topic["status"] == "completed" and "duration" in topic:
                cells[4].text = f"{topic['duration']:.1f} hours"
            else:
                cells[4].text = "In progress"

    has_notes = any(topic.get("notes") for topic in topics)
    if has_notes:
        doc.add_heading("📌 Important Notes", level=1)
        for topic in topics:
            if topic.get("notes"):
                doc.add_heading(f"{topic['topic']}:", level=2)
                for note in topic["notes"]:
                    note_date = datetime.fromisoformat(note["timestamp"]).strftime("%b %d, %Y")
                    doc.add_paragraph(f"• [{note_date}] {note['note']}", style="List Bullet")

    doc.save(report_path)


async def _generate_all_students_report(students_data: Dict, report_path: str) -> None:
    """Generate combined Word report for all students."""
    doc = Document()

    title = doc.add_heading("📚 All Students - Learning Progress Report", 0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    date_para = doc.add_paragraph(
        f"Report Generated: {datetime.now().strftime('%B %d, %Y at %I:%M %p')}"
    )
    date_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph()

    doc.add_heading("📊 Overall Statistics", level=1)

    total_students = len(students_data)
    total_topics_all = 0
    total_completed_all = 0
    total_study_time_all = 0.0

    for student_data in students_data.values():
        topics = student_data["topics"]
        total_topics_all += len(topics)
        total_completed_all += sum(1 for t in topics if t["status"] == "completed")
        total_study_time_all += student_data["total_study_time"]

    stats_table = doc.add_table(rows=4, cols=2)
    stats_table.style = "Light Grid Accent 1"
    stats_table.cell(0, 0).text = "Total Students"
    stats_table.cell(0, 1).text = str(total_students)
    stats_table.cell(1, 0).text = "Total Topics"
    stats_table.cell(1, 1).text = str(total_topics_all)
    stats_table.cell(2, 0).text = "Total Completed Topics"
    stats_table.cell(2, 1).text = str(total_completed_all)
    stats_table.cell(3, 0).text = "Total Study Time"
    stats_table.cell(3, 1).text = f"{total_study_time_all:.1f} hours"

    doc.add_paragraph()
    doc.add_heading("👥 Individual Student Summaries", level=1)

    for student_data in students_data.values():
        doc.add_heading(f"📌 {student_data['name']}", level=2)
        topics = student_data["topics"]
        completed = sum(1 for t in topics if t["status"] == "completed")

        summary_table = doc.add_table(rows=3, cols=2)
        summary_table.style = "Light List Accent 1"
        summary_table.cell(0, 0).text = "Total Topics"
        summary_table.cell(0, 1).text = str(len(topics))
        summary_table.cell(1, 0).text = "Completed"
        summary_table.cell(1, 1).text = str(completed)
        summary_table.cell(2, 0).text = "Study Time"
        summary_table.cell(2, 1).text = f"{student_data['total_study_time']:.1f} hours"
        doc.add_paragraph()

    doc.save(report_path)


@function_tool()
async def get_student_progress_summary(student_name: str) -> str:
    """
    Get a quick summary of a specific student's learning progress.

    Args:
        student_name: Student ka naam
    """
    try:
        student_data, _ = get_student_progress(student_name)
        topics = student_data["topics"]
        cards = student_data.get("flashcards", [])

        if not topics and not cards:
            return f"📝 {student_data['name']} ne abhi tak koi topic start nahi kiya hai."

        total_topics = len(topics)
        completed = sum(1 for t in topics if t["status"] == "completed")
        in_progress = total_topics - completed
        current_topics = [t for t in topics if t["status"] == "in_progress"]
        subjects = student_data["subjects"]

        response = f"📊 **{student_data['name']} - Progress Summary**\n"
        response += f"• Total Topics: {total_topics}\n"
        response += f"• Completed: {completed}\n"
        response += f"• In Progress: {in_progress}\n"
        response += f"• Total Study Time: {student_data['total_study_time']:.1f} hours\n"

        if cards:
            now = datetime.now()
            due_count = sum(
                1 for c in cards if datetime.fromisoformat(c["next_review"]) <= now
            )
            response += f"• Flashcards: {len(cards)} total ({due_count} due for review)\n"

        if subjects:
            response += "\n**Subjects Breakdown:**\n"
            for subject, stats in subjects.items():
                response += f"• {subject}: {stats['completed']}/{stats['count']} completed\n"

        if current_topics:
            response += "\n**Currently Learning:**\n"
            for topic in current_topics:
                response += f"• {topic['topic']} ({topic.get('subject', 'General')})\n"

        return response

    except Exception as e:
        return f"❌ Progress check karne mein error: {str(e)}"


def _compute_weak_topics(student_data: Dict) -> List[Dict]:
    """Score topics by overdue cards, low SM-2 ease/quality, and incomplete status."""
    now = datetime.now()
    stats: Dict[str, Dict] = {}

    def _bucket(name: str, subject: str = "General") -> Dict:
        key = name.strip().lower() or "general"
        if key not in stats:
            stats[key] = {
                "topic": name.strip() or "General",
                "subject": subject.strip() or "General",
                "score": 0.0,
                "due_cards": 0,
                "low_ease_cards": 0,
                "total_cards": 0,
                "in_progress": False,
            }
        return stats[key]

    for topic in student_data.get("topics", []):
        b = _bucket(str(topic.get("topic") or "General"), str(topic.get("subject") or "General"))
        if topic.get("status") != "completed":
            b["in_progress"] = True
            b["score"] += 1.5

    for card in student_data.get("flashcards", []):
        b = _bucket(str(card.get("topic") or "General"))
        b["total_cards"] += 1
        ease = float(card.get("ease", 2.5) or 2.5)
        last_q = card.get("last_quality")
        try:
            due = datetime.fromisoformat(str(card.get("next_review"))) <= now
        except Exception:
            due = False
        if due:
            b["due_cards"] += 1
            b["score"] += 2.0
        if ease < 2.2 or (last_q is not None and int(last_q) <= 2):
            b["low_ease_cards"] += 1
            b["score"] += 2.5

    ranked = [v for v in stats.values() if v["score"] > 0]
    for item in ranked:
        if item["score"] >= 5.0:
            item["difficulty"] = "foundational"
        elif item["score"] >= 2.5:
            item["difficulty"] = "standard"
        else:
            item["difficulty"] = "challenge"
    ranked.sort(key=lambda item: item["score"], reverse=True)
    return ranked


@function_tool()
async def get_weak_topics_and_study_plan(
    student_name: str,
    exam_date: str = "",
    daily_hours: float = 2.0,
) -> str:
    """Identify weak topics, recommend adaptive difficulty, and build a study plan to an exam date."""
    student_data, _ = get_student_progress(student_name)
    weak = _compute_weak_topics(student_data)
    if not weak:
        return (
            f"No weak or overdue topics found for {student_data['name']} yet. "
            "Keep reviewing flashcards or track a new topic!"
        )

    hrs = max(0.5, min(float(daily_hours or 2.0), 12.0))
    lines = [f"Weak Topics & Adaptive Difficulty ({student_data['name']}):"]
    for item in weak[:8]:
        lines.append(
            f"- {item['topic']} ({item['subject']}): score={item['score']:.1f}, "
            f"difficulty={item['difficulty']}, due={item['due_cards']}, low_ease={item['low_ease_cards']}"
        )

    days_left = 7
    if (exam_date or "").strip():
        try:
            target = datetime.strptime(exam_date.strip(), "%Y-%m-%d").date()
            days_left = max(1, (target - datetime.now().date()).days)
            lines.append(f"\nStudy Plan ({days_left} day(s) until {exam_date.strip()}, {hrs:.1f}h/day):")
        except ValueError:
            lines.append(f"\nInvalid exam_date '{exam_date}' (use YYYY-MM-DD). Showing a 7-day plan ({hrs:.1f}h/day):")
    else:
        lines.append(f"\n7-Day Study Plan ({hrs:.1f}h/day):")

    total_score = sum(w["score"] for w in weak[:6]) or 1.0
    total_hours = hrs * min(days_left, 14)
    for item in weak[:6]:
        alloc = max(0.25, round((item["score"] / total_score) * total_hours, 2))
        mode = (
            "rebuild basics + easy active recall"
            if item["difficulty"] == "foundational"
            else ("mixed practice + spaced review" if item["difficulty"] == "standard" else "timed mock questions")
        )
        lines.append(f"- {item['topic']}: ~{alloc:.1f}h ({mode})")
    return "\n".join(lines)


@function_tool()
async def generate_mock_quiz(
    student_name: str,
    topic_filter: str = "",
    num_questions: int = 5,
) -> str:
    """Build an interactive mock exam or viva quiz from a student's own saved flashcards and notes."""
    student_data, _ = get_student_progress(student_name)
    needle = (topic_filter or "").strip().lower()
    capped = max(1, min(int(num_questions or 5), 15))
    cards = list(student_data.get("flashcards", []))
    if needle:
        cards = [c for c in cards if needle in str(c.get("topic") or "").lower()]

    # Prioritize weakest / lowest-ease cards first.
    cards.sort(key=lambda c: (float(c.get("ease", 2.5) or 2.5), str(c.get("next_review") or "")))
    selected = cards[:capped]

    prompts_out: List[str] = []
    for idx, card in enumerate(selected, 1):
        prompts_out.append(
            f"Q{idx} [{card.get('topic', 'General')}]: {card.get('question', '')}\n"
            f"   (Ideal answer: {card.get('answer', '')})"
        )

    if len(prompts_out) < capped:
        for topic in reversed(student_data.get("topics", [])):
            tname = str(topic.get("topic") or "General")
            if needle and needle not in tname.lower():
                continue
            for note in topic.get("notes", []):
                if len(prompts_out) >= capped:
                    break
                note_txt = str(note.get("note") or "").strip()
                if note_txt:
                    prompts_out.append(
                        f"Q{len(prompts_out) + 1} [{tname} — Viva]: Explain in your own words: {note_txt[:160]}"
                    )
            if len(prompts_out) >= capped:
                break

    if not prompts_out:
        return (
            f"No saved flashcards or notes matched '{topic_filter or student_data['name']}'. "
            "Add flashcards with add_flashcard or topic notes first!"
        )
    return f"Mock Quiz / Viva ({student_data['name']}, {len(prompts_out)} question(s)):\n" + "\n".join(prompts_out)
