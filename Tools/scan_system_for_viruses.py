import asyncio
import subprocess
from livekit.agents import function_tool

@function_tool()
async def scan_system_for_viruses() -> str:
    """
    Performs quick virus scan using Windows Defender.
    
    Returns:
        str: Scan summary with:
            - Threats found
            - Scan duration
            - Last update
            
    Notes:
        - Requires admin privileges
    """

    try:
        from pathlib import Path

        candidates: list[str] = []
        platform_dir = Path(r"C:\ProgramData\Microsoft\Windows Defender\Platform")
        if platform_dir.is_dir():
            for exe in sorted(platform_dir.glob("*/MpCmdRun.exe"), reverse=True):
                candidates.append(str(exe))
        candidates.append(r"C:\Program Files\Windows Defender\MpCmdRun.exe")
        exe_path = next((c for c in candidates if Path(c).is_file()), "")
        if not exe_path:
            return "❌ Windows Defender (MpCmdRun.exe) इस सिस्टम पर नहीं मिला।"

        proc = await asyncio.create_subprocess_exec(
            exe_path,
            "-Scan",
            "-ScanType",
            "1",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=180)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return "⚠️ सिस्टम स्कैन समय सीमा (3 मिनट) पार कर गया।"

        output = stdout.decode(errors="replace").strip()
        err_text = stderr.decode(errors="replace").strip()
        if proc.returncode not in (0, 2):
            detail = (err_text or output)[-500:]
            return f"❌ स्कैन विफल (exit {proc.returncode}):\n\n{detail}"
        if "Scan starting" in output or "Scan completed" in output:
            return f"🛡️ सिस्टम स्कैन पूरा हुआ:\n\n{output[-500:]}"
        else:
            return f"⚠️ स्कैन पूरा हुआ, लेकिन कोई जानकारी नहीं मिली:\n\n{output[-500:]}"
        
    except Exception as e:
        return f"❌ स्कैन में त्रुटि: {str(e)}"