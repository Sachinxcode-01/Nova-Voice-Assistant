"""Owner Face Verification for Nova — collect, preprocess, embed, store, verify.

Follows a 5-step local pipeline (zero cloud uploads, no raw photos saved):
1. Data collection: capture multiple webcam frames or read provided image paths.
2. Preprocessing: detect & crop face (OpenCV Haar), resize, grayscale, CLAHE.
3. Feature extraction: optional FaceNet/OpenFace/ArcFace ONNX model via
   `onnxruntime` (`NOVA_FACE_ID_MODEL` or `<data_dir>/faceid/model.onnx`), with
   an offline OpenCV HOG descriptor fallback when no ONNX model is installed.
4. Storage: L2-normalized float32 embeddings + SHA-256 integrity hash saved in
   `nova.db` (`face_embeddings` table) tied to the fixed owner name.
5. Recognition: Euclidean distance comparison against stored owner embeddings.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from livekit.agents import function_tool
from PIL import Image, ImageOps

from prompts import format_user_friendly_error
from Tools.nova_store import _LOCK, connect, get_data_dir, log_action

logger = logging.getLogger("nova.face_id")

_FACE_SIZE = 128
_ONNX_DEFAULT_THRESHOLD = 1.0
_HOG_DEFAULT_THRESHOLD = 0.62
_ORT_CACHE: dict[str, Any] = {"path": "", "sess": None}
_ORT_LOCK = threading.Lock()
_HOG = cv2.HOGDescriptor((_FACE_SIZE, _FACE_SIZE), (32, 32), (16, 16), (16, 16), 9)
_SUPPORTED_EXTS = frozenset({".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"})


def _face_dir() -> Path:
    d = get_data_dir() / "faceid"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _model_path() -> Path | None:
    env_path = os.getenv("NOVA_FACE_ID_MODEL", "").strip()
    if env_path:
        p = Path(env_path).expanduser()
        return p if p.is_file() else None
    default = _face_dir() / "model.onnx"
    return default if default.is_file() else None


def _active_backend() -> str:
    mp = _model_path()
    return f"onnx:{mp.name}" if mp is not None else "opencv_hog"


def _default_threshold(backend: str) -> float:
    raw = os.getenv("NOVA_FACE_ID_THRESHOLD", "").strip()
    if raw:
        try:
            val = float(raw)
            if 0.05 <= val <= 3.0:
                return val
        except ValueError:
            pass
    return _ONNX_DEFAULT_THRESHOLD if backend.startswith("onnx:") else _HOG_DEFAULT_THRESHOLD


def _owner_name() -> str:
    try:
        from Tools.group_speaker import get_boss_name

        return get_boss_name()
    except Exception:
        return os.getenv("NOVA_OWNER", "Sachin").strip() or "Sachin"


def _ensure_table() -> None:
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS face_embeddings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_name TEXT NOT NULL,
                backend TEXT NOT NULL,
                dim INTEGER NOT NULL,
                embedding BLOB NOT NULL,
                sha256 TEXT NOT NULL,
                created_ts REAL NOT NULL
            )
            """
        )


def _l2_normalize(vec: np.ndarray) -> np.ndarray:
    arr = np.asarray(vec, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(arr))
    if norm <= 1e-12:
        raise ValueError("Extracted face embedding has zero magnitude.")
    return (arr / norm).astype(np.float32)


def _load_image_bgr(path: str | Path) -> np.ndarray:
    """Load raster image safely on Windows Unicode paths with EXIF orientation."""
    src = Path(path).expanduser()
    if not src.is_file():
        raise FileNotFoundError(f"Image not found: {src}")
    if src.suffix.lower() not in _SUPPORTED_EXTS:
        raise ValueError(f"Unsupported image format: {src.suffix or 'unknown'}")
    with Image.open(src) as img:
        rgb = np.asarray(ImageOps.exif_transpose(img).convert("RGB"), dtype=np.uint8)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def _capture_webcam_frames(num_frames: int = 1, delay_s: float = 0.25) -> list[np.ndarray]:
    """Capture one or more BGR frames from the default webcam."""
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        raise RuntimeError("Could not open the webcam. Check camera permissions or pass image paths.")
    frames: list[np.ndarray] = []
    try:
        # Warm up auto-exposure briefly.
        for _ in range(3):
            cap.read()
        target = max(1, min(int(num_frames), 10))
        for idx in range(target):
            ok, frame = cap.read()
            if ok and frame is not None and frame.size > 0:
                frames.append(frame)
            if idx < target - 1 and delay_s > 0:
                time.sleep(delay_s)
    finally:
        cap.release()
    if not frames:
        raise RuntimeError("Webcam returned empty frames. Try again in better lighting.")
    return frames


def _detect_face_box(gray: np.ndarray) -> tuple[int, int, int, int] | None:
    """Return (x, y, w, h) of the largest detected face, or None."""
    for xml_name in (
        "haarcascade_frontalface_default.xml",
        "haarcascade_frontalface_alt2.xml",
    ):
        xml_path = os.path.join(cv2.data.haarcascades, xml_name)
        cascade = cv2.CascadeClassifier(xml_path)
        if cascade.empty():
            continue
        faces = cascade.detectMultiScale(
            gray,
            scaleFactor=1.1,
            minNeighbors=5,
            minSize=(48, 48),
        )
        if len(faces) > 0:
            x, y, w, h = max(faces, key=lambda b: int(b[2]) * int(b[3]))
            return int(x), int(y), int(w), int(h)
    return None


def preprocess_face(image_bgr: np.ndarray, *, require_detector: bool = True) -> np.ndarray:
    """Step 2: detect, crop, resize (128x128), grayscale, and CLAHE-normalize a face."""
    if image_bgr is None or image_bgr.size == 0:
        raise ValueError("Empty image provided.")
    gray = (
        image_bgr
        if image_bgr.ndim == 2
        else cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    )
    box = _detect_face_box(gray)
    if box is None:
        if require_detector:
            raise ValueError("No face detected in the image. Face the camera directly with good lighting.")
        crop = gray
    else:
        x, y, w, h = box
        pad = int(round(0.08 * max(w, h)))
        x0 = max(0, x - pad)
        y0 = max(0, y - pad)
        x1 = min(gray.shape[1], x + w + pad)
        y1 = min(gray.shape[0], y + h + pad)
        crop = gray[y0:y1, x0:x1]
    resized = cv2.resize(crop, (_FACE_SIZE, _FACE_SIZE), interpolation=cv2.INTER_AREA)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    return clahe.apply(resized)


def _get_onnx_session(model_path: Path) -> Any:
    import onnxruntime as ort

    key = str(model_path.resolve())
    with _ORT_LOCK:
        if _ORT_CACHE["path"] == key and _ORT_CACHE["sess"] is not None:
            return _ORT_CACHE["sess"]
        sess = ort.InferenceSession(key, providers=["CPUExecutionProvider"])
        _ORT_CACHE["path"] = key
        _ORT_CACHE["sess"] = sess
        return sess


def _extract_onnx_embedding(face_gray: np.ndarray, model_path: Path) -> np.ndarray:
    """Run a FaceNet/OpenFace/ArcFace-style ONNX model on a preprocessed face."""
    sess = _get_onnx_session(model_path)
    inp = sess.get_inputs()[0]
    shape = inp.shape
    # Detect NCHW vs NHWC dynamically (supports 1- or 3-channel models).
    dims = [d if isinstance(d, int) and d > 0 else 0 for d in shape]
    if len(dims) == 4 and dims[1] in (1, 3):
        c, h, w = dims[1], (dims[2] or 160), (dims[3] or 160)
        nchw = True
    elif len(dims) == 4 and dims[3] in (1, 3):
        h, w, c = (dims[1] or 160), (dims[2] or 160), dims[3]
        nchw = False
    else:
        c, h, w, nchw = 3, 160, 160, True

    resized = cv2.resize(face_gray, (w, h), interpolation=cv2.INTER_AREA)
    if c == 3:
        arr = cv2.cvtColor(resized, cv2.COLOR_GRAY2RGB).astype(np.float32)
    else:
        arr = resized[..., None].astype(np.float32)
    arr = (arr - 127.5) / 128.0
    if nchw:
        arr = np.transpose(arr, (2, 0, 1))
    tensor = np.expand_dims(arr, axis=0)
    out = sess.run(None, {inp.name: tensor})[0]
    return _l2_normalize(out)


def extract_face_embedding(face_gray: np.ndarray) -> tuple[np.ndarray, str]:
    """Step 3: extract an L2-normalized embedding vector and return (embedding, backend)."""
    mp = _model_path()
    if mp is not None:
        return _extract_onnx_embedding(face_gray, mp), f"onnx:{mp.name}"
    # shortcut: built-in HOG descriptor used offline until a FaceNet/OpenFace ONNX model is placed in faceid/model.onnx
    feats = _HOG.compute(face_gray)
    return _l2_normalize(feats), "opencv_hog"


def save_owner_embeddings(
    embeddings: list[np.ndarray],
    *,
    owner_name: str,
    backend: str,
    replace: bool = True,
) -> int:
    """Step 4: persist L2-normalized float32 embeddings with SHA-256 integrity in nova.db."""
    if not embeddings:
        raise ValueError("No valid face embeddings to store.")
    _ensure_table()
    now = time.time()
    rows = []
    for vec in embeddings:
        normed = _l2_normalize(vec)
        blob = normed.astype(np.float32).tobytes()
        digest = hashlib.sha256(blob).hexdigest()
        rows.append((owner_name, backend, int(normed.size), blob, digest, now))
    with _LOCK, contextlib.closing(connect()) as con, con:
        if replace:
            con.execute("DELETE FROM face_embeddings")
        con.executemany(
            "INSERT INTO face_embeddings (owner_name, backend, dim, embedding, sha256, created_ts) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            rows,
        )
    return len(rows)


def load_owner_embeddings() -> tuple[list[np.ndarray], str, str]:
    """Load integrity-verified stored embeddings; returns (vectors, owner_name, backend)."""
    _ensure_table()
    with _LOCK, contextlib.closing(connect()) as con:
        rows = con.execute(
            "SELECT owner_name, backend, dim, embedding, sha256 FROM face_embeddings ORDER BY id ASC"
        ).fetchall()
    if not rows:
        return [], "", ""
    vectors: list[np.ndarray] = []
    owner_name = str(rows[0][0])
    backend = str(rows[0][1])
    for _, row_backend, dim, blob, expected_sha in rows:
        if str(row_backend) != backend:
            continue
        raw = bytes(blob)
        if hashlib.sha256(raw).hexdigest() != str(expected_sha):
            logger.warning("Skipping face embedding row with failed SHA-256 check.")
            continue
        vec = np.frombuffer(raw, dtype=np.float32)
        if vec.size != int(dim):
            continue
        vectors.append(vec)
    return vectors, owner_name, backend


def euclidean_distance(a: np.ndarray, b: np.ndarray) -> float:
    """Euclidean (L2) distance between two equal-length embeddings."""
    return float(np.linalg.norm(np.asarray(a, dtype=np.float32) - np.asarray(b, dtype=np.float32)))


def compare_against_owner(
    probe: np.ndarray,
    stored: list[np.ndarray],
    threshold: float,
) -> tuple[bool, float]:
    """Step 5: return (is_match, best_euclidean_distance) against stored samples & centroid."""
    if not stored:
        raise ValueError("No enrolled owner face embeddings found.")
    dists = [euclidean_distance(probe, ref) for ref in stored]
    centroid = _l2_normalize(np.mean(np.stack(stored, axis=0), axis=0))
    dists.append(euclidean_distance(probe, centroid))
    best = min(dists)
    return best <= float(threshold), best


def _split_paths(raw: str) -> list[str]:
    text = (raw or "").strip()
    if not text:
        return []
    sep = ";" if ";" in text else ","
    return [p.strip().strip('"') for p in text.split(sep) if p.strip().strip('"')]


def _enroll_sync(image_paths: str, num_captures: int) -> dict[str, Any]:
    paths = _split_paths(image_paths)
    frames = (
        [_load_image_bgr(p) for p in paths]
        if paths
        else _capture_webcam_frames(num_frames=max(3, min(int(num_captures or 5), 10)))
    )
    embeddings: list[np.ndarray] = []
    backend = _active_backend()
    skipped = 0
    for frame in frames:
        try:
            face = preprocess_face(frame, require_detector=True)
            vec, backend = extract_face_embedding(face)
            embeddings.append(vec)
        except ValueError:
            skipped += 1
    if not embeddings:
        raise ValueError("No clear face detected in any of the captured/provided images.")
    owner = _owner_name()
    saved = save_owner_embeddings(embeddings, owner_name=owner, backend=backend, replace=True)
    return {"owner": owner, "saved": saved, "skipped": skipped, "backend": backend}


def _verify_sync(image_path: str, threshold: float) -> dict[str, Any]:
    stored, owner, stored_backend = load_owner_embeddings()
    if not stored:
        return {"enrolled": False}

    active = _active_backend()
    if stored_backend != active:
        raise RuntimeError(
            f"Stored face embeddings use '{stored_backend}', but active model is '{active}'. "
            "Please re-enroll the owner's face."
        )

    frame = _load_image_bgr(image_path) if image_path.strip() else _capture_webcam_frames(1)[0]
    face = preprocess_face(frame, require_detector=True)
    probe, _ = extract_face_embedding(face)
    thresh = float(threshold) if threshold and threshold > 0 else _default_threshold(stored_backend)
    matched, dist = compare_against_owner(probe, stored, thresh)
    return {
        "enrolled": True,
        "matched": matched,
        "distance": dist,
        "threshold": thresh,
        "owner": owner,
        "backend": stored_backend,
        "samples": len(stored),
    }


def _delete_owner_embeddings() -> int:
    _ensure_table()
    with _LOCK, contextlib.closing(connect()) as con, con:
        cur = con.execute("DELETE FROM face_embeddings")
        return int(cur.rowcount or 0)


@function_tool()
async def enroll_owner_face(image_paths: str = "", num_captures: int = 5) -> str:
    """Enroll the owner's face by capturing multiple photos and saving embeddings in nova.db.

    Args:
        image_paths: Optional comma- or semicolon-separated image paths. Leave blank to use the webcam.
        num_captures: Number of webcam frames to capture (3–10, default 5).
    """
    try:
        from Tools.voice_id import guest_guard_message, is_guest_blocked

        if is_guest_blocked():
            return guest_guard_message("enrolling the owner's face")
        res = await asyncio.to_thread(_enroll_sync, image_paths, num_captures)
        log_action("security", "enroll_owner_face", {"backend": res["backend"]}, f"saved={res['saved']}")
        skip_note = f" ({res['skipped']} frame(s) skipped — no clear face)" if res["skipped"] else ""
        model_note = (
            " Using built-in offline HOG fallback (drop a FaceNet/OpenFace ONNX model at faceid/model.onnx to upgrade)."
            if res["backend"] == "opencv_hog"
            else f" Using neural model {res['backend']}."
        )
        return (
            f"Done — enrolled {res['saved']} face embedding(s) for {res['owner']} in nova.db{skip_note}.{model_note}"
        )
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        log_action("security", "enroll_owner_face", {}, f"error:{type(exc).__name__}")
        return str(exc)
    except Exception as exc:
        log_action("security", "enroll_owner_face", {}, f"error:{type(exc).__name__}")
        return format_user_friendly_error(exc, "enrolling your face")


@function_tool()
async def verify_owner_face(image_path: str = "", threshold: float = 0.0) -> str:
    """Verify whether a webcam frame or image matches the enrolled owner's face embeddings.

    Args:
        image_path: Optional path to an image to verify. Leave blank to capture from the webcam.
        threshold: Optional Euclidean distance threshold override (0 uses backend default).
    """
    try:
        res = await asyncio.to_thread(_verify_sync, image_path.strip().strip('"'), threshold)
        if not res["enrolled"]:
            return "No owner face is enrolled yet — run enroll_owner_face first."
        status = "match" if res["matched"] else "no_match"
        log_action(
            "security",
            "verify_owner_face",
            {"backend": res["backend"], "distance": round(res["distance"], 4)},
            status,
        )
        if res["matched"]:
            return (
                f"MATCH — verified as {res['owner']} "
                f"(Euclidean distance {res['distance']:.3f} ≤ {res['threshold']:.3f}, backend={res['backend']})."
            )
        return (
            f"NO_MATCH — does not match {res['owner']} "
            f"(Euclidean distance {res['distance']:.3f} > {res['threshold']:.3f}, backend={res['backend']})."
        )
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        log_action("security", "verify_owner_face", {}, f"error:{type(exc).__name__}")
        return str(exc)
    except Exception as exc:
        log_action("security", "verify_owner_face", {}, f"error:{type(exc).__name__}")
        return format_user_friendly_error(exc, "verifying your face")


@function_tool()
async def face_id_status() -> str:
    """Check whether owner Face Verification is enrolled and which embedding backend is active."""
    stored, owner, backend = load_owner_embeddings()
    active = _active_backend()
    if not stored:
        return f"Face Verification is not enrolled yet (active backend: {active})."
    thresh = _default_threshold(backend)
    return (
        f"Face Verification active for {owner} — {len(stored)} embedding(s) stored in nova.db "
        f"(stored backend={backend}, active backend={active}, default Euclidean threshold={thresh:.2f})."
    )


@function_tool()
async def forget_owner_face() -> str:
    """Delete all stored owner face embeddings from nova.db (requires confirmation)."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("deleting the owner's face embeddings")
    from safety_gate import guard_action

    blocked = await guard_action(
        "forget_owner_face",
        "Delete all saved owner face embeddings from nova.db?",
    )
    if blocked:
        return blocked
    removed = _delete_owner_embeddings()
    log_action("security", "forget_owner_face", {}, f"removed={removed}")
    if removed:
        return f"Done — removed {removed} stored face embedding(s) from nova.db."
    return "No stored face embeddings were found."
