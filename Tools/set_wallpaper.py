import asyncio
import ctypes
import os
import winreg
from pathlib import Path
from typing import Optional

from livekit.agents import function_tool

from Tools.nova_store import get_data_dir

_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
_NATIVE_EXTS = {".jpg", ".jpeg", ".png", ".bmp"}
_STYLE_MAP = {
    "fill": ("10", "0"),
    "fit": ("6", "0"),
    "stretch": ("2", "0"),
    "center": ("0", "0"),
    "tile": ("0", "1"),
}
_SPI_SETDESKWALLPAPER = 20
_SPIF_UPDATE_AND_NOTIFY = 3


def _search_dirs() -> list[Path]:
    home = Path.home()
    repo_root = Path(__file__).resolve().parent.parent
    candidates = [
        Path.cwd(),
        home / "Desktop",
        home / "Downloads",
        home / "Pictures",
        repo_root / "assets",
        repo_root / "output",
    ]
    seen: set[Path] = set()
    dirs: list[Path] = []
    for d in candidates:
        try:
            resolved = d.resolve()
        except OSError:
            continue
        if resolved not in seen and resolved.is_dir():
            seen.add(resolved)
            dirs.append(resolved)
    return dirs


def _resolve_wallpaper_path(query: str) -> Optional[Path]:
    """Resolve an explicit image path or find the newest matching image by name."""
    cleaned = query.strip().strip('"').strip("'")
    if not cleaned:
        return None

    direct = Path(cleaned).expanduser()
    if direct.is_file():
        return direct.resolve()

    needle = cleaned.lower()
    matches: list[Path] = []
    for folder in _search_dirs():
        try:
            for entry in folder.iterdir():
                if (
                    entry.is_file()
                    and entry.suffix.lower() in _IMAGE_EXTS
                    and needle in entry.name.lower()
                ):
                    matches.append(entry)
        except OSError:
            continue

    if not matches:
        return None
    matches.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return matches[0].resolve()


def _pick_image_dialog() -> str:
    """Open a topmost file picker in a worker thread and always destroy Tk."""
    from tkinter import Tk, filedialog

    root = Tk()
    try:
        root.withdraw()
        root.attributes("-topmost", True)
        return filedialog.askopenfilename(
            title="Select Wallpaper",
            filetypes=[("Image Files", "*.jpg *.jpeg *.png *.bmp *.webp")],
        )
    finally:
        root.destroy()


def _prepare_wallpaper_image(path: Path) -> Path:
    """Convert non-native image formats (e.g. .webp) to PNG for Windows."""
    resolved = path.resolve()
    ext = resolved.suffix.lower()
    if ext in _NATIVE_EXTS:
        return resolved
    if ext not in _IMAGE_EXTS:
        raise ValueError(f"Unsupported image format: {ext or 'unknown'}")

    from PIL import Image

    out_path = get_data_dir() / "wallpaper.png"
    with Image.open(resolved) as img:
        img.convert("RGB").save(out_path, "PNG")
    return out_path.resolve()


def _apply_windows_wallpaper(abs_path: str, style: str) -> bool:
    """Update Windows wallpaper fit style and apply wallpaper; return API success."""
    wallpaper_style, tile_wallpaper = _STYLE_MAP[style]
    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER,
        r"Control Panel\Desktop",
        0,
        winreg.KEY_SET_VALUE,
    ) as key:
        winreg.SetValueEx(key, "WallpaperStyle", 0, winreg.REG_SZ, wallpaper_style)
        winreg.SetValueEx(key, "TileWallpaper", 0, winreg.REG_SZ, tile_wallpaper)

    result = ctypes.windll.user32.SystemParametersInfoW(
        _SPI_SETDESKWALLPAPER,
        0,
        os.path.abspath(abs_path),
        _SPIF_UPDATE_AND_NOTIFY,
    )
    return bool(result)


@function_tool()
async def set_wallpaper(
    image_path: str = "",
    style: str = "fill",
    confirm: str = "yes",
) -> str:
    """Change the Windows desktop wallpaper by file path, image name, or file picker.

    Args:
        image_path: Optional path or partial filename (searches Desktop, Downloads,
            Pictures, current folder, assets, output). If omitted, opens a file picker.
        style: Fit mode — 'fill', 'fit', 'stretch', 'center', or 'tile'.
        confirm: 'yes' or 'no'.
    """
    try:
        confirm_norm = (confirm or "").lower().strip()
        if confirm_norm in {"no", "n"}:
            return "Cancelled — desktop wallpaper was not changed."
        if confirm_norm not in {"yes", "y"}:
            return "Please confirm with 'yes' or 'no'."

        from Tools.voice_id import guest_guard_message, is_guest_blocked

        if is_guest_blocked():
            return guest_guard_message("desktop wallpaper")

        style_norm = (style or "fill").lower().strip()
        if style_norm not in _STYLE_MAP:
            valid = ", ".join(_STYLE_MAP)
            return f"Invalid wallpaper style '{style}'. Use one of: {valid}."

        query = (image_path or "").strip()
        if query:
            selected = await asyncio.to_thread(_resolve_wallpaper_path, query)
            if selected is None:
                return f"Could not find an image matching '{query}'."
        else:
            picked = await asyncio.to_thread(_pick_image_dialog)
            if not picked:
                return "No image was selected."
            selected = Path(picked)

        prepared = await asyncio.to_thread(_prepare_wallpaper_image, selected)

        from safety_gate import get_mode

        mode = get_mode()
        if mode in {"dry-run", "guide"}:
            return (
                f"[{mode}] Would set desktop wallpaper to '{prepared.name}' "
                f"(style: {style_norm})."
            )

        ok = await asyncio.to_thread(
            _apply_windows_wallpaper, str(prepared), style_norm
        )
        if not ok:
            return f"Windows failed to apply wallpaper '{selected.name}'."

        return f"Wallpaper updated to '{selected.name}' (style: {style_norm})."

    except Exception as e:
        return f"Failed to set wallpaper: {e}"
