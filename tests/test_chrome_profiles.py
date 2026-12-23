"""Unit tests for multi-profile Google Chrome detection and launching in Tools/open_app.py."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools import open_app as oa


def _write_local_state(tmp: Path, cache: dict) -> Path:
    p = tmp / "Local State"
    p.write_text(json.dumps({"profile": {"info_cache": cache}}), encoding="utf-8")
    return p


class TestChromeProfiles(unittest.TestCase):
    def setUp(self) -> None:
        self._cache = {
            "Default": {"name": "ShadowXPulse", "gaia_name": "ShadowXPulse Kross", "user_name": "shadow@example.com"},
            "Profile 1": {"name": "Its.Sachin08", "gaia_name": "Sachin K", "user_name": "its@example.com"},
            "Profile 11": {"name": "@ohh_sachin", "gaia_name": "Sachin", "user_name": "ohh@example.com"},
        }

    def test_list_chrome_profiles_sorted(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            state = _write_local_state(Path(d), self._cache)
            profiles = oa.list_chrome_profiles(state)
        self.assertEqual([p["name"] for p in profiles], ["@ohh_sachin", "Its.Sachin08", "ShadowXPulse"])

    def test_match_chrome_profile_fuzzy_number_and_email(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            profiles = oa.list_chrome_profiles(_write_local_state(Path(d), self._cache))
        self.assertEqual(oa.match_chrome_profile("shadow x pulse", profiles)["dir"], "Default")
        self.assertEqual(oa.match_chrome_profile("2", profiles)["name"], "Its.Sachin08")
        self.assertEqual(oa.match_chrome_profile("ohh", profiles)["dir"], "Profile 11")
        self.assertEqual(oa.match_chrome_profile("Profile 1", profiles)["dir"], "Profile 1")
        self.assertIsNone(oa.match_chrome_profile("nonexistent", profiles))

    def test_open_chrome_asks_when_multiple_profiles(self) -> None:
        profiles = [
            {"dir": "Profile 11", "name": "@ohh_sachin", "gaia_name": "Sachin", "email": ""},
            {"dir": "Default", "name": "ShadowXPulse", "gaia_name": "ShadowXPulse Kross", "email": ""},
        ]
        prev = os.environ.pop("NOVA_CHROME_DEFAULT_PROFILE", None)
        try:
            with (
                patch.object(oa, "list_chrome_profiles", return_value=profiles),
                patch.object(oa, "launch_chrome_profile") as mock_launch,
            ):
                reply = asyncio.run(oa.open_app("chrome"))
        finally:
            if prev is not None:
                os.environ["NOVA_CHROME_DEFAULT_PROFILE"] = prev

        mock_launch.assert_not_called()
        self.assertIn("Multiple Chrome profiles found:", reply)
        self.assertIn("@ohh_sachin", reply)
        self.assertIn("ShadowXPulse", reply)
        self.assertIn("Guest mode", reply)

    def test_open_chrome_launches_selected_inline_or_param_profile(self) -> None:
        profiles = [
            {"dir": "Profile 11", "name": "@ohh_sachin", "gaia_name": "Sachin", "email": ""},
            {"dir": "Default", "name": "ShadowXPulse", "gaia_name": "ShadowXPulse Kross", "email": ""},
        ]
        with (
            patch.object(oa, "list_chrome_profiles", return_value=profiles),
            patch.object(oa, "launch_chrome_profile", return_value=(True, "launched")) as mock_launch,
        ):
            r1 = asyncio.run(oa.open_app("chrome", profile="ShadowXPulse"))
            r2 = asyncio.run(oa.open_app("chrome ShadowXPulse"))
            r3 = asyncio.run(oa.open_app("chrome", profile="guest"))

        self.assertIn("ShadowXPulse", r1)
        self.assertIn("ShadowXPulse", r2)
        self.assertIn("Guest mode", r3)
        self.assertEqual(mock_launch.call_args_list[0].kwargs, {"profile_dir": "Default"})
        self.assertEqual(mock_launch.call_args_list[1].kwargs, {"profile_dir": "Default"})
        self.assertEqual(mock_launch.call_args_list[2].kwargs, {"guest": True})

    def test_open_chrome_honors_default_env(self) -> None:
        profiles = [
            {"dir": "Profile 11", "name": "@ohh_sachin", "gaia_name": "Sachin", "email": ""},
            {"dir": "Default", "name": "ShadowXPulse", "gaia_name": "ShadowXPulse Kross", "email": ""},
        ]
        prev = os.environ.get("NOVA_CHROME_DEFAULT_PROFILE")
        os.environ["NOVA_CHROME_DEFAULT_PROFILE"] = "ShadowXPulse"
        try:
            with (
                patch.object(oa, "list_chrome_profiles", return_value=profiles),
                patch.object(oa, "launch_chrome_profile", return_value=(True, "launched")) as mock_launch,
            ):
                reply = asyncio.run(oa.open_app("google chrome"))
        finally:
            if prev is None:
                os.environ.pop("NOVA_CHROME_DEFAULT_PROFILE", None)
            else:
                os.environ["NOVA_CHROME_DEFAULT_PROFILE"] = prev

        mock_launch.assert_called_once_with(profile_dir="Default")
        self.assertIn("default profile 'ShadowXPulse'", reply)

    def test_open_chrome_unknown_profile_lists_options(self) -> None:
        profiles = [
            {"dir": "Profile 11", "name": "@ohh_sachin", "gaia_name": "Sachin", "email": ""},
            {"dir": "Default", "name": "ShadowXPulse", "gaia_name": "ShadowXPulse Kross", "email": ""},
        ]
        with (
            patch.object(oa, "list_chrome_profiles", return_value=profiles),
            patch.object(oa, "launch_chrome_profile") as mock_launch,
        ):
            reply = asyncio.run(oa.open_app("chrome", profile="Work"))

        mock_launch.assert_not_called()
        self.assertIn("not found", reply)
        self.assertIn("Multiple Chrome profiles found:", reply)


if __name__ == "__main__":
    unittest.main(verbosity=2)
