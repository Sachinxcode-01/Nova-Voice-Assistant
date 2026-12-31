"""Unit tests for Tools/face_id.py 5-step face verification pipeline."""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np
from PIL import Image

from Tools import face_id
from Tools.nova_store import _LOCK, connect


def _synthetic_face(variant: int = 0) -> np.ndarray:
    """Create deterministic synthetic grayscale face-like patterns (two distinct identities)."""
    img = np.full((128, 128), 210, dtype=np.uint8)
    if variant == 0:
        # Identity A: oval face, horizontal eyes, thin smile
        cv2.ellipse(img, (64, 66), (38, 48), 0, 0, 360, 175, -1)
        cv2.ellipse(img, (48, 52), (8, 5), 0, 0, 360, 35, -1)
        cv2.ellipse(img, (80, 52), (8, 5), 0, 0, 360, 35, -1)
        cv2.line(img, (64, 58), (64, 78), 70, 3)
        cv2.ellipse(img, (64, 92), (16, 6), 0, 0, 180, 40, 3)
    elif variant == 1:
        # Identity A with slight lighting shift (same person)
        img = cv2.cvtColor(_synthetic_face(0), cv2.COLOR_BGR2GRAY)
        img = np.clip(img.astype(np.int16) - 18, 0, 255).astype(np.uint8)
        cv2.circle(img, (48, 52), 4, 20, -1)
    else:
        # Identity B: square jaw, wide glasses frames, beard block
        cv2.rectangle(img, (22, 16), (106, 114), 160, -1)
        cv2.rectangle(img, (32, 42), (58, 62), 20, 4)
        cv2.rectangle(img, (70, 42), (96, 62), 20, 4)
        cv2.line(img, (58, 52), (70, 52), 20, 4)
        cv2.rectangle(img, (34, 86), (94, 112), 45, -1)
        cv2.line(img, (48, 76), (80, 76), 15, 4)
    return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)


class TestFaceIdPipeline(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        self.prev_dir = os.environ.get("NOVA_DATA_DIR")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "nova.db")
        os.environ["NOVA_DATA_DIR"] = str(self.tmp / "data")

    def tearDown(self) -> None:
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        if self.prev_dir is None:
            os.environ.pop("NOVA_DATA_DIR", None)
        else:
            os.environ["NOVA_DATA_DIR"] = self.prev_dir
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_enroll_verify_euclidean_match_and_mismatch(self) -> None:
        a1 = self.tmp / "owner_1.png"
        a2 = self.tmp / "owner_2.png"
        b1 = self.tmp / "other.png"
        Image.fromarray(cv2.cvtColor(_synthetic_face(0), cv2.COLOR_BGR2RGB)).save(a1)
        Image.fromarray(cv2.cvtColor(_synthetic_face(1), cv2.COLOR_BGR2RGB)).save(a2)
        Image.fromarray(cv2.cvtColor(_synthetic_face(2), cv2.COLOR_BGR2RGB)).save(b1)

        with mock.patch.object(face_id, "_detect_face_box", return_value=(8, 8, 112, 112)):
            status_before = asyncio.run(face_id.face_id_status())
            self.assertIn("not enrolled", status_before.lower())

            enrolled = asyncio.run(face_id.enroll_owner_face(image_paths=f"{a1};{a2}"))
            self.assertIn("enrolled 2 face embedding(s)", enrolled)

            status_after = asyncio.run(face_id.face_id_status())
            self.assertIn("2 embedding(s) stored", status_after)

            match_res = asyncio.run(face_id.verify_owner_face(image_path=str(a2)))
            self.assertTrue(match_res.startswith("MATCH"), match_res)

            no_match_res = asyncio.run(face_id.verify_owner_face(image_path=str(b1)))
            self.assertTrue(no_match_res.startswith("NO_MATCH"), no_match_res)

    def test_sha256_integrity_and_backend_mismatch_guard(self) -> None:
        emb, backend = face_id.extract_face_embedding(
            cv2.cvtColor(_synthetic_face(0), cv2.COLOR_BGR2GRAY)
        )
        face_id.save_owner_embeddings([emb], owner_name="Sachin", backend=backend)

        # Tampered row is skipped safely.
        with _LOCK, connect() as con, con:
            con.execute("UPDATE face_embeddings SET sha256 = 'deadbeef'")
        stored, _, _ = face_id.load_owner_embeddings()
        self.assertEqual(stored, [])

        # Stored backend mismatch forces clear re-enrollment message.
        face_id.save_owner_embeddings([emb], owner_name="Sachin", backend="onnx:facenet.onnx")
        res = asyncio.run(face_id.verify_owner_face(image_path=str(self.tmp / "unused.png")))
        self.assertIn("re-enroll", res.lower())

    def test_forget_requires_guard_and_clears_db(self) -> None:
        emb, backend = face_id.extract_face_embedding(
            cv2.cvtColor(_synthetic_face(0), cv2.COLOR_BGR2GRAY)
        )
        face_id.save_owner_embeddings([emb], owner_name="Sachin", backend=backend)

        with mock.patch("safety_gate.guard_action", new=mock.AsyncMock(return_value="Cancelled.")):
            cancelled = asyncio.run(face_id.forget_owner_face())
        self.assertEqual(cancelled, "Cancelled.")
        self.assertEqual(len(face_id.load_owner_embeddings()[0]), 1)

        with mock.patch("safety_gate.guard_action", new=mock.AsyncMock(return_value=None)):
            cleared = asyncio.run(face_id.forget_owner_face())
        self.assertIn("removed 1", cleared)
        self.assertEqual(face_id.load_owner_embeddings()[0], [])

    def test_tools_registered_in_agent(self) -> None:
        src = Path("agent.py").read_text(encoding="utf-8")
        m = re.search(r"tool_list\s*=\s*\[(.*?)\n\s*\]", src, re.S)
        self.assertIsNotNone(m)
        items = [
            line.strip().rstrip(",")
            for line in m.group(1).splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        for tool_name in (
            "enroll_owner_face",
            "verify_owner_face",
            "face_id_status",
            "forget_owner_face",
        ):
            self.assertIn(tool_name, items)
        self.assertEqual(len(items), len(set(items)))
        self.assertEqual(len(items), len(set(items)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
