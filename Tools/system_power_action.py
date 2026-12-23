import asyncio
import ctypes
import logging
import platform
import subprocess
from typing import Literal

from livekit.agents import function_tool

logger = logging.getLogger(__name__)


def _run_power_cmd(args: list[str], timeout: float = 10.0) -> tuple[int, str]:
    """Run a system power command without a shell and return `(returncode, detail)`."""
    proc = subprocess.run(
        args,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    detail = (proc.stderr or proc.stdout or "").strip()
    return int(proc.returncode), detail


def _windows_has_s3_sleep() -> bool:
    """Return True if classic S3 standby is available on this Windows PC."""
    try:
        rc, out = _run_power_cmd(["powercfg", "/a"], timeout=5.0)
        if rc != 0:
            return True
        low = out.lower()
        return "standby (s3)" in low and "standby (s3) is not available" not in low and "s3\n\tthe system firmware does not support" not in low
    except Exception:
        return True


def _is_guest_speaker() -> tuple[bool, str]:
    try:
        from Tools.voice_id import guest_guard_message, is_guest_blocked

        if is_guest_blocked():
            return True, guest_guard_message("system power controls")
    except Exception:
        pass
    return False, ""


@function_tool()
async def system_power_action(
    action: Literal["shutdown", "restart", "lock", "sleep", "hibernate", "cancel"],
) -> str:
    """
    Advanced system power management across Windows/Linux/macOS.

    Args:
        action: Power action to perform:
            - "shutdown": Powers off system completely (10s delay so you can cancel)
            - "restart": Reboots system (10s delay so you can cancel)
            - "lock": Locks workstation/screen
            - "sleep": Puts system to sleep (notes S0 Modern Standby behavior)
            - "hibernate": Hibernates system (Windows only)
            - "cancel": Cancels a pending scheduled shutdown or restart

    Returns:
        str: Honest status message in Hindi/English reflecting actual exit codes.
    """
    try:
        system = platform.system()

        # Always allow immediate cancel of a pending shutdown/restart without delay.
        if action == "cancel":
            if system == "Windows":
                rc, detail = await asyncio.to_thread(_run_power_cmd, ["shutdown", "/a"])
                if rc == 0:
                    return "✅ शेड्यूल किया गया शटडाउन/रीस्टार्ट रद्द कर दिया गया है।"
                return f"ℹ️ कोई पेंडिंग शटडाउन/रीस्टार्ट नहीं मिला ({detail or f'code {rc}'})."
            if system == "Linux":
                rc, detail = await asyncio.to_thread(_run_power_cmd, ["shutdown", "-c"])
                if rc == 0:
                    return "✅ Scheduled shutdown/restart cancelled."
                return f"ℹ️ Could not cancel shutdown ({detail or f'code {rc}'})."
            return "ℹ️ Cancel action is only supported on Windows and Linux."

        guest_blocked, guest_msg = _is_guest_speaker()
        if guest_blocked:
            return guest_msg

        from safety_gate import guard_action

        blocked = await guard_action("system_power_action", f"System power action: {action}")
        if blocked:
            return blocked
        logger.info("Power action requested: %s", action)

        action_messages = {
            "shutdown": "सिस्टम शटडाउन किया जा रहा है... ⚠️ सभी अनसेव्ड डेटा खो जाएगा!",
            "restart": "सिस्टम रीस्टार्ट किया जा रहा है... 🔄",
            "lock": "स्क्रीन लॉक की गई है। 🔒",
            "sleep": "सिस्टम स्लीप मोड में जा रहा है... 😴",
            "hibernate": "सिस्टम हाइबरनेट मोड में जा रहा है... 🐻",
        }

        if action == "shutdown":
            if system == "Windows":
                rc, detail = await asyncio.to_thread(
                    _run_power_cmd,
                    [
                        "shutdown",
                        "/s",
                        "/t",
                        "10",
                        "/c",
                        "Nova Assistant: System shutting down in 10 seconds",
                    ],
                )
                if rc != 0:
                    return f"❌ शटडाउन विफल हुआ (code {rc}): {detail or 'permission denied or command failed'}"
                return f"✅ {action_messages['shutdown']} (10 सेकंड में — रद्द करने के लिए 'cancel shutdown' कहें)"
            if system == "Linux":
                rc, detail = await asyncio.to_thread(_run_power_cmd, ["shutdown", "-h", "now"])
                if rc != 0:
                    return f"❌ Shutdown failed (code {rc}): {detail}"
                return f"✅ {action_messages['shutdown']}"
            if system == "Darwin":
                rc, detail = await asyncio.to_thread(_run_power_cmd, ["sudo", "shutdown", "-h", "now"])
                if rc != 0:
                    return f"❌ Shutdown failed (code {rc}): {detail}"
                return f"✅ {action_messages['shutdown']}"

        elif action == "restart":
            if system == "Windows":
                rc, detail = await asyncio.to_thread(
                    _run_power_cmd,
                    [
                        "shutdown",
                        "/r",
                        "/t",
                        "10",
                        "/c",
                        "Nova Assistant: System restarting in 10 seconds",
                    ],
                )
                if rc != 0:
                    return f"❌ रीस्टार्ट विफल हुआ (code {rc}): {detail or 'permission denied or command failed'}"
                return f"✅ {action_messages['restart']} (10 सेकंड में — रद्द करने के लिए 'cancel restart' कहें)"
            if system == "Linux":
                rc, detail = await asyncio.to_thread(_run_power_cmd, ["reboot"])
                if rc != 0:
                    return f"❌ Restart failed (code {rc}): {detail}"
                return f"✅ {action_messages['restart']}"
            if system == "Darwin":
                rc, detail = await asyncio.to_thread(_run_power_cmd, ["sudo", "shutdown", "-r", "now"])
                if rc != 0:
                    return f"❌ Restart failed (code {rc}): {detail}"
                return f"✅ {action_messages['restart']}"

        elif action == "lock":
            if system == "Windows":
                ok = 0
                try:
                    ok = int(await asyncio.to_thread(ctypes.windll.user32.LockWorkStation) or 0)
                except Exception:
                    ok = 0
                if ok:
                    return f"✅ {action_messages['lock']}"
                rc, detail = await asyncio.to_thread(
                    _run_power_cmd, ["rundll32.exe", "user32.dll,LockWorkStation"]
                )
                if rc != 0:
                    return f"❌ स्क्रीन लॉक विफल हुआ (code {rc}): {detail}"
                return f"✅ {action_messages['lock']}"
            if system == "Linux":
                for cmd in (
                    ["gnome-screensaver-command", "-l"],
                    ["dm-tool", "lock"],
                    ["loginctl", "lock-session"],
                    ["xscreensaver-command", "-lock"],
                    ["xdg-screensaver", "lock"],
                ):
                    try:
                        rc, _ = await asyncio.to_thread(_run_power_cmd, cmd, 5.0)
                        if rc == 0:
                            return f"✅ {action_messages['lock']}"
                    except Exception:
                        continue
                return "❌ No supported Linux screen locker succeeded."
            if system == "Darwin":
                rc, detail = await asyncio.to_thread(_run_power_cmd, ["pmset", "displaysleepnow"])
                if rc != 0:
                    return f"❌ Lock failed (code {rc}): {detail}"
                return f"✅ {action_messages['lock']}"

        elif action == "sleep":
            if system == "Windows":
                s3_ok = await asyncio.to_thread(_windows_has_s3_sleep)
                ok = int(
                    await asyncio.to_thread(
                        ctypes.windll.powrprof.SetSuspendState, False, False, False
                    )
                    or 0
                )
                if not ok:
                    return "❌ स्लीप मोड विफल हुआ — Windows ने SetSuspendState अनुरोध अस्वीकार कर दिया।"
                if not s3_ok:
                    return (
                        f"✅ {action_messages['sleep']} "
                        "(ध्यान दें: यह लैपटॉप S0 Modern Standby पर है — Windows इसे Hibernate में भी भेज सकता है।)"
                    )
                return f"✅ {action_messages['sleep']}"
            if system == "Linux":
                rc, detail = await asyncio.to_thread(_run_power_cmd, ["systemctl", "suspend"])
                if rc != 0:
                    return f"❌ Sleep failed (code {rc}): {detail}"
                return f"✅ {action_messages['sleep']}"
            if system == "Darwin":
                rc, detail = await asyncio.to_thread(_run_power_cmd, ["pmset", "sleepnow"])
                if rc != 0:
                    return f"❌ Sleep failed (code {rc}): {detail}"
                return f"✅ {action_messages['sleep']}"

        elif action == "hibernate":
            if system == "Windows":
                rc, detail = await asyncio.to_thread(_run_power_cmd, ["shutdown", "/h"])
                if rc != 0:
                    return f"❌ हाइबरनेट विफल हुआ (code {rc}): {detail or 'hibernation may be disabled'}"
                return f"✅ {action_messages['hibernate']}"
            return "❌ हाइबरनेशन सिर्फ Windows सिस्टम पर उपलब्ध है।"

        return f"❌ अज्ञात एक्शन: {action}"

    except PermissionError:
        logger.error("Permission denied for power action")
        return "❌ इस एक्शन के लिए एडमिन अधिकार चाहिए। कृपया एडमिनिस्ट्रेटर के रूप में रन करें।"
    except Exception as exc:
        logger.error("Power action failed: %s", exc)
        return f"❌ {action} करने में समस्या आई: {exc}"


@function_tool()
async def get_system_info() -> str:
    """Provides comprehensive system diagnostics (battery, storage, network, CPU/RAM)."""
    import shutil
    import socket

    import psutil

    try:
        battery = psutil.sensors_battery()
        if battery:
            battery_percent = battery.percent
            charging = "⚡ Charging" if battery.power_plugged else "🔋 On Battery"
        else:
            battery_percent = "N/A"
            charging = "N/A"

        total, _used, free = shutil.disk_usage("/")
        total_gb = total // (2**30)
        free_gb = free // (2**30)

        try:
            hostname = socket.gethostname()
            ip_address = socket.gethostbyname(hostname)
            network_status = f"Connected (IP: {ip_address})"
        except Exception:
            network_status = "❌ Not Connected"

        cpu_percent = await asyncio.to_thread(psutil.cpu_percent, 0.5)
        ram = psutil.virtual_memory()
        ram_percent = ram.percent
        ram_total_gb = round(ram.total / (1024**3), 1)
        ram_used_gb = round(ram.used / (1024**3), 1)
        system_name = platform.node()

        return (
            f"🧠 System Info for: {system_name}\n"
            f"🔋 Battery: {battery_percent}% ({charging})\n"
            f"💾 Storage: {free_gb} GB free of {total_gb} GB\n"
            f"📶 Network: {network_status}\n"
            f"🧠 CPU Usage: {cpu_percent}%\n"
            f"📈 RAM Usage: {ram_percent}% ({ram_used_gb} GB of {ram_total_gb} GB)"
        )
    except Exception as exc:
        return f"❌ सिस्टम जानकारी प्राप्त करने में त्रुटि: {exc}"
