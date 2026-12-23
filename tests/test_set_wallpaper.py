import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from Tools import set_wallpaper as sw


class TestSetWallpaper(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self._old_data_dir = os.environ.get("NOVA_DATA_DIR")
        os.environ["NOVA_DATA_DIR"] = str(self.tmp_dir / "data")

    def tearDown(self) -> None:
        if self._old_data_dir is None:
            os.environ.pop("NOVA_DATA_DIR", None)
        else:
            os.environ["NOVA_DATA_DIR"] = self._old_data_dir
        self._tmp.cleanup()

    def _run(self, coro):
        return asyncio.run(coro)

    def test_resolve_direct_path_and_newest_match(self) -> None:
        older = self.tmp_dir / "sunset_old.png"
        newer = self.tmp_dir / "sunset_new.jpg"
        older.write_bytes(b"old")
        newer.write_bytes(b"new")
        os.utime(older, (1000, 1000))
        os.utime(newer, (2000, 2000))

        self.assertEqual(sw._resolve_wallpaper_path(str(older)), older.resolve())
        with mock.patch.object(sw, "_search_dirs", return_value=[self.tmp_dir]):
            self.assertEqual(sw._resolve_wallpaper_path("sunset"), newer.resolve())
            self.assertIsNone(sw._resolve_wallpaper_path("does_not_exist_xyz"))

    def test_prepare_webp_converts_to_png(self) -> None:
        webp_path = self.tmp_dir / "sample.webp"
        Image.new("RGB", (8, 8), (10, 20, 30)).save(webp_path, "WEBP")

        prepared = sw._prepare_wallpaper_image(webp_path)
        self.assertEqual(prepared.suffix.lower(), ".png")
        self.assertTrue(prepared.is_file())

    def test_apply_windows_wallpaper_sets_registry_and_checks_return(self) -> None:
        fake_key = mock.MagicMock()
        fake_open = mock.MagicMock()
        fake_open.__enter__.return_value = fake_key
        fake_user32 = mock.MagicMock()
        fake_user32.SystemParametersInfoW.return_value = 1

        with (
            mock.patch.object(sw.winreg, "OpenKey", return_value=fake_open),
            mock.patch.object(sw.winreg, "SetValueEx") as set_val,
            mock.patch.object(sw.ctypes.windll, "user32", fake_user32),
        ):
            self.assertTrue(sw._apply_windows_wallpaper(r"C:\img\wall.png", "tile"))
            set_val.assert_any_call(fake_key, "WallpaperStyle", 0, sw.winreg.REG_SZ, "0")
            set_val.assert_any_call(fake_key, "TileWallpaper", 0, sw.winreg.REG_SZ, "1")
            fake_user32.SystemParametersInfoW.assert_called_once()

            fake_user32.SystemParametersInfoW.return_value = 0
            self.assertFalse(sw._apply_windows_wallpaper(r"C:\img\wall.png", "fill"))

    def test_confirm_cancel_and_invalid_style(self) -> None:
        res_no = self._run(sw.set_wallpaper(confirm="no"))
        self.assertIn("not changed", res_no.lower())

        res_bad = self._run(sw.set_wallpaper(confirm="maybe"))
        self.assertIn("yes", res_bad.lower())

        with mock.patch("Tools.voice_id.is_guest_blocked", return_value=True):
            res_guest = self._run(sw.set_wallpaper(image_path="foo.png"))
            self.assertIn("privacy shield", res_guest.lower())

        with mock.patch("Tools.voice_id.is_guest_blocked", return_value=False):
            res_style = self._run(sw.set_wallpaper(image_path="foo.png", style="diagonal"))
            self.assertIn("invalid wallpaper style", res_style.lower())

    def test_set_wallpaper_dry_run_success_and_failure(self) -> None:
        img = self.tmp_dir / "cyber.png"
        Image.new("RGB", (4, 4), (0, 0, 0)).save(img, "PNG")

        with (
            mock.patch("Tools.voice_id.is_guest_blocked", return_value=False),
            mock.patch("safety_gate.get_mode", return_value="dry-run"),
            mock.patch.object(sw, "_apply_windows_wallpaper") as apply_mock,
        ):
            res = self._run(sw.set_wallpaper(image_path=str(img), style="fit"))
            self.assertIn("dry-run", res.lower())
            apply_mock.assert_not_called()

        with (
            mock.patch("Tools.voice_id.is_guest_blocked", return_value=False),
            mock.patch("safety_gate.get_mode", return_value="background"),
            mock.patch.object(sw, "_apply_windows_wallpaper", return_value=True) as apply_ok,
        ):
            res_ok = self._run(sw.set_wallpaper(image_path=str(img), style="center"))
            self.assertIn("wallpaper updated", res_ok.lower())
            apply_ok.assert_called_once_with(str(img.resolve()), "center")

        with (
            mock.patch("Tools.voice_id.is_guest_blocked", return_value=False),
            mock.patch("safety_gate.get_mode", return_value="background"),
            mock.patch.object(sw, "_apply_windows_wallpaper", return_value=False),
        ):
            res_fail = self._run(sw.set_wallpaper(image_path=str(img), style="fill"))
            self.assertIn("failed", res_fail.lower())

    def test_missing_file_and_prompts_agent_wiring(self) -> None:
        with (
            mock.patch("Tools.voice_id.is_guest_blocked", return_value=False),
            mock.patch.object(sw, "_search_dirs", return_value=[self.tmp_dir]),
        ):
            res = self._run(sw.set_wallpaper(image_path="missing_image_999.png"))
            self.assertIn("could not find", res.lower())

        repo_root = Path(__file__).resolve().parent.parent
        prompts_text = (repo_root / "prompts.py").read_text(encoding="utf-8")
        agent_text = (repo_root / "agent.py").read_text(encoding="utf-8")
        self.assertIn("set_wallpaper", prompts_text)
        self.assertIn("from Tools.set_wallpaper import set_wallpaper", agent_text)


if __name__ == "__main__":
    unittest.main()
