#!/usr/bin/env python3
"""
MLX Speech Server — Portal 5 (P5-FUT-012)

Host-native speech server for Apple Silicon using mlx-audio.
Replaces Docker-based kokoro-onnx TTS + faster-whisper ASR with:
  - Qwen3-TTS (voice cloning, emotion control, voice design, 10 languages)
  - Qwen3-ASR (MLX-native speech recognition)
  - Kokoro (backward-compatible voices via mlx-audio unified API)

Runs on the host (not Docker) — same pattern as mlx-proxy.py.
Open WebUI connects via host.docker.internal:8918.

Usage:
    python scripts/mlx-speech.py
    # or via launch.sh:
    ./launch.sh start-speech
"""

import asyncio
import contextlib
import gc
import inspect
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.parse
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import JSONResponse, Response

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
_inserted_script_dir = _SCRIPT_DIR not in sys.path
if _inserted_script_dir:
    sys.path.insert(0, _SCRIPT_DIR)
import mlx_cache  # noqa: E402  # type: ignore[import-not-found]

if _inserted_script_dir:
    sys.path.remove(_SCRIPT_DIR)

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
from portal.platform.mcp_host.logging_config import (  # noqa: E402
    configure_service_logging,
    uvicorn_log_level,
)
from portal.platform.mcp_host.workspace import (  # noqa: E402
    get_workspace_root,
    resolve_upload_path,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
configure_service_logging()
logger = logging.getLogger("mlx-speech")

# ── Configuration ──────────────────────────────────────────────────────────────

PORT = int(os.getenv("MLX_SPEECH_PORT", "8918"))
HOST = os.getenv("MLX_SPEECH_HOST", "0.0.0.0")

OUTPUT_DIR = Path(os.getenv("AI_OUTPUT_DIR", str(Path.home() / "AI_Output")))
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# TTS defaults
DEFAULT_TTS_BACKEND = os.getenv(
    "MLX_TTS_BACKEND", "kokoro"
)  # kokoro | qwen3_custom | qwen3_design | qwen3_base
DEFAULT_TTS_VOICE = os.getenv("MLX_TTS_VOICE", "af_heart")
DEFAULT_TTS_SPEED = float(os.getenv("MLX_TTS_SPEED", "1.0"))

# Model paths (auto-downloaded from HuggingFace on first use)
KOKORO_MODEL = os.getenv("MLX_KOKORO_MODEL", "mlx-community/Kokoro-82M-bf16")
QWEN3_TTS_CUSTOM_MODEL = os.getenv(
    "MLX_QWEN3_TTS_CUSTOM", "mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit"
)
QWEN3_TTS_DESIGN_MODEL = os.getenv(
    "MLX_QWEN3_TTS_DESIGN", "mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-8bit"
)
# Voice-cloning engine (TASK_SPEECH_CHATTERBOX_CLONE_REPLACE). Replaces Qwen3-TTS Base
# for cloning (Qwen3 carries a Chinese accent on English; this deployment is American
# English). Default is Higgs Audio v2 (Boson AI) — the operator picked it over Chatterbox
# in the fidelity gate for brighter, closer timbre. Swap with MLX_CLONE_MODEL; any
# mlx-audio TTS model whose generate() takes (text, ref_audio, ref_text) works, incl.
# mlx-community/chatterbox-fp16.
CLONE_MODEL = os.getenv(
    "MLX_CLONE_MODEL",
    os.getenv("MLX_CHATTERBOX_MODEL", "mlx-community/higgs-audio-v2-3B-mlx-q8"),
)
QWEN3_ASR_MODEL = os.getenv("MLX_QWEN3_ASR", "mlx-community/Qwen3-ASR-1.7B-8bit")

# Persisted trainer-voice profiles: VOICE_PROFILES_DIR/<name>/{reference.wav,reference.txt,meta.json}
VOICE_PROFILES_DIR = Path(
    os.getenv("VOICE_PROFILES_DIR", str(Path.home() / ".portal5" / "voice_profiles"))
)
VOICE_PROFILES_DIR.mkdir(parents=True, exist_ok=True)

# Qwen3-TTS preset speakers (CustomVoice model)
QWEN3_SPEAKERS = [
    "Chelsie",
    "Aiden",
    "Serena",
    "Vivian",
    "Ryan",
    "Nicole",
    "Aurora",
    "Luke",
    "Zara",
]

# ── Model Cache ────────────────────────────────────────────────────────────────

_tts_models: dict[str, Any] = {}  # keyed by model path
_asr_model = None

# Idle models are dropped after this many unused seconds; 0 keeps them resident.
MLX_AUDIO_IDLE_UNLOAD_S = float(os.getenv("MLX_AUDIO_IDLE_UNLOAD_S", "300"))
_model_last_used: dict[str, float] = {}


def _touch_model(name: str) -> None:
    _model_last_used[name] = time.monotonic()


def _loaded_models() -> list[str]:
    """Names of the models currently holding memory."""
    loaded = [f"tts:{mid}" for mid in _tts_models]
    if _asr_model is not None:
        loaded.append("asr")
    if _clone_model is not None:
        loaded.append("clone")
    return loaded


# Serialize TTS requests — concurrent Metal GPU command buffer encoding crashes
# AGXG16XFamilyCommandBuffer (macOS Apple Silicon). Semaphore(1) ensures one
# TTS generation at a time across all backends (Kokoro, Qwen3-TTS).
_tts_lock = asyncio.Semaphore(1)


def _get_tts_model(model_id: str) -> Any:
    """Lazy-load and cache a TTS model."""
    if model_id not in _tts_models:
        from mlx_audio.tts.utils import load_model  # type: ignore[import-untyped]

        logger.info("Loading TTS model: %s", model_id)
        _tts_models[model_id] = load_model(model_id)
        logger.info("TTS model loaded: %s", model_id)
    _touch_model(f"tts:{model_id}")
    return _tts_models[model_id]


def _hf_hub_cache() -> Path:
    for var in ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE"):
        if os.getenv(var):
            return Path(os.environ[var]).expanduser()
    home = os.getenv("HF_HOME")
    if not home:
        xdg = os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache"))
        home = str(Path(xdg) / "huggingface")
    return Path(home) / "hub"


def _asr_model_cached(model_id: str) -> bool:
    """Servable offline: a local dir, or a snapshot already in the HF cache."""
    if Path(model_id).exists():
        return True
    snapshots = _hf_hub_cache() / ("models--" + model_id.replace("/", "--")) / "snapshots"
    try:
        return snapshots.is_dir() and any(snapshots.iterdir())
    except OSError:
        return False


def _get_asr_model() -> Any:
    """Lazy-load and cache the Qwen3-ASR model."""
    global _asr_model
    if _asr_model is None:
        from mlx_audio.stt import load  # type: ignore[import-untyped]

        logger.info("Loading ASR model: %s", QWEN3_ASR_MODEL)
        _asr_model = load(QWEN3_ASR_MODEL)
        logger.info("ASR model loaded: %s", QWEN3_ASR_MODEL)
    _touch_model("asr")
    return _asr_model


# ── Voice-clone engine + persisted trainer-voice profiles ────────────────────

_SAFE_PROFILE = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,63}$")
_clone_model = None


def _get_clone_model() -> Any:
    """Lazy-load and cache the voice-clone model (Higgs Audio v2 by default)."""
    global _clone_model
    if _clone_model is None:
        from mlx_audio.tts.utils import load_model

        logger.info("Loading voice-clone model: %s", CLONE_MODEL)
        _clone_model = load_model(CLONE_MODEL)
        logger.info("Voice-clone model loaded")
    _touch_model("clone")
    return _clone_model


# ── Idle unload (TASK F4) ─────────────────────────────────────────────────────


def _drop_models(names: list[str]) -> None:
    """Null the module references for `names`; the next use lazy-loads again."""
    global _asr_model, _clone_model
    for name in names:
        _model_last_used.pop(name, None)
        if name.startswith("tts:"):
            _tts_models.pop(name[len("tts:") :], None)
        elif name == "asr":
            _asr_model = None
        elif name == "clone":
            _clone_model = None
        logger.info("Idle-unloaded model: %s", name)


async def _unload_idle_models() -> list[str]:
    """Drop models idle past MLX_AUDIO_IDLE_UNLOAD_S; returns the unloaded names.

    Runs under the request lock so an unload never races a request — every model
    touch happens under that lock, so the stamps are stable once we hold it.
    """
    if MLX_AUDIO_IDLE_UNLOAD_S <= 0:
        return []
    async with _tts_lock:
        now = time.monotonic()
        idle = [n for n, t in _model_last_used.items() if now - t >= MLX_AUDIO_IDLE_UNLOAD_S]
        if not idle:
            return []
        _drop_models(idle)
        gc.collect()
        await asyncio.to_thread(mlx_cache.release_cache, logger)
        return idle


_IDLE_POLL_S = 15.0  # unload fires within ~15 s of the idle threshold


async def _idle_unload_loop() -> None:
    while True:
        await asyncio.sleep(_IDLE_POLL_S)
        await _unload_idle_models()


def _profile_dir(name: str) -> Path:
    if not _SAFE_PROFILE.match(name):
        raise ValueError(
            f"Invalid profile name '{name}'. Use lowercase letters, digits, _ or -, max 64 chars."
        )
    return VOICE_PROFILES_DIR / name


def list_voice_profiles() -> list[str]:
    if not VOICE_PROFILES_DIR.exists():
        return []
    return sorted(
        p.name
        for p in VOICE_PROFILES_DIR.iterdir()
        if p.is_dir() and (p / "reference.wav").exists()
    )


def _reject_json_audio(path: Path) -> None:
    """OWUI file metadata / STT sidecars are JSON, not audio — fail clearly
    instead of handing them to ffmpeg (live: voiceref_*.json, exit 183)."""
    try:
        with path.open("rb") as fh:
            head = fh.read(1)
        if head not in (b"{", b"["):
            return
        json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return
    raise ValueError(f"{path.name} is JSON metadata, not audio — pass the uploaded clip itself")


def _read_audio_any(path: Path) -> Any:
    """Read an audio file to (mono float32, sr). Falls back to ffmpeg for
    containers libsndfile can't decode (m4a/aac from phone recordings)."""
    _reject_json_audio(path)
    import numpy as np
    import soundfile as sf  # type: ignore[import-untyped]

    try:
        audio, sr = sf.read(str(path))
    except Exception:
        if not shutil.which("ffmpeg"):
            raise
        conv = path.with_suffix(".conv.wav")
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(path), "-ac", "1", "-c:a", "pcm_s16le", str(conv)],
            check=True,
            capture_output=True,
        )
        audio, sr = sf.read(str(conv))
        with contextlib.suppress(OSError):
            conv.unlink()
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    return audio.astype(np.float32), sr


def register_voice_profile(name: str, ref_audio_path: str, ref_text: str) -> dict[str, Any]:
    """Persist a named trainer-voice profile from a reference clip + transcript."""
    src = Path(ref_audio_path)
    if not src.exists():
        return {"error": f"Reference audio not found: {ref_audio_path}"}
    try:
        audio, sr = _read_audio_any(src)
    except Exception as e:
        return {"error": f"Could not decode reference audio: {e}"}
    duration = len(audio) / sr
    if duration < 5.0:
        return {
            "error": f"Reference clip is {duration:.1f}s; the clone engine needs >=5s (10-15s clean clones best)."
        }

    import soundfile as sf

    pdir = _profile_dir(name)
    pdir.mkdir(parents=True, exist_ok=True)
    sf.write(str(pdir / "reference.wav"), audio, sr)
    (pdir / "reference.txt").write_text(ref_text.strip(), encoding="utf-8")
    (pdir / "meta.json").write_text(
        json.dumps(
            {
                "name": name,
                "created_at": time.time(),
                "sample_rate": sr,
                "duration_s": round(float(duration), 2),
                "source": str(src),
                "engine": CLONE_MODEL,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return {
        "status": "success",
        "profile": name,
        "duration_s": round(float(duration), 2),
        "message": f"Trainer voice '{name}' registered. Use voice='trainer:{name}' to speak with it.",
    }


# Higgs codec frames are 40 ms; the default 1200-frame cap is ~48 s.
_CLONE_FRAME_S = 0.04
_CLONE_MAX_FRAMES_CAP = 1200
_CLONE_ATTEMPTS = 3
_CLONE_MIN_RMS = 0.01
_CLONE_ACTIVE_RMS = 0.005
_CLONE_MAX_TRAILING_SILENCE_S = 3.0
_CLONE_CHUNK_MAX_CHARS = 240
_CLONE_CHUNK_PAUSE_S = 0.25
_CLONE_MIN_UNSURE_RATIO = 0.50
_CLONE_CUTOFF_PHONEMES = 10
_en_g2p: Any = None


def _clone_words(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def _clone_max_seconds(text: str) -> float:
    return max(8.0, 0.65 * max(1, len(_clone_words(text))) + 4.0)


def _clone_max_frames(text: str) -> int:
    return min(_CLONE_MAX_FRAMES_CAP, int(_clone_max_seconds(text) / _CLONE_FRAME_S) + 24)


def _clone_split_long(segment: str, limit: int) -> list[str]:
    parts = [p.strip() for p in re.split(r"(?<=[,;:—–])\s+", segment) if p.strip()]
    out: list[str] = []
    cur = ""
    for part in parts:
        if len(part) > limit:
            if cur:
                out.append(cur)
                cur = ""
            words = part.split()
            for word in words:
                nxt = f"{cur} {word}".strip()
                if cur and len(nxt) > limit:
                    out.append(cur)
                    cur = word
                else:
                    cur = nxt
            continue
        nxt = f"{cur} {part}".strip()
        if cur and len(nxt) > limit:
            out.append(cur)
            cur = part
        else:
            cur = nxt
    if cur:
        out.append(cur)
    return out


def _clone_chunks(text: str, limit: int = _CLONE_CHUNK_MAX_CHARS) -> list[str]:
    """Pack sentences into chunks small enough for one Higgs generation pass."""
    cleaned = text.strip()
    if not cleaned:
        return []
    sentences = [
        s.strip()
        for s in re.split(r"(?<!\b[A-Z][a-z]\.)(?<!\b[A-Z][a-z]{2}\.)(?<=[.!?])\s+|\n+", cleaned)
        if s.strip()
    ]
    chunks: list[str] = []
    cur = ""
    for sent in sentences:
        if len(sent) > limit:
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.extend(_clone_split_long(sent, limit))
            continue
        nxt = f"{cur} {sent}".strip()
        if cur and len(nxt) > limit:
            chunks.append(cur)
            cur = sent
        else:
            cur = nxt
    if cur:
        chunks.append(cur)
    return chunks


def _is_latin_text(text: str) -> bool:
    for ch in text:
        if ch.isalpha() and ord(ch) >= 128 and "LATIN" not in unicodedata.name(ch, ""):
            return False
    return True


def _get_en_g2p() -> Any:
    global _en_g2p
    if _en_g2p is None:
        from misaki import en, espeak  # type: ignore[import-untyped]

        _en_g2p = en.G2P(trf=False, british=False, fallback=espeak.EspeakFallback(british=False))
    return _en_g2p


def _clone_phonemes(text: str, language: str | None) -> str:
    """Convert text to comparable phonemes (English G2P) or plain Unicode alnum."""
    lang = (language or "English").strip().casefold()
    is_english = lang in ("", "auto", "english", "en") or lang.startswith("en-")
    if is_english and _is_latin_text(text):
        try:
            ph, _ = _get_en_g2p()(text)
            cleaned = "".join(
                c
                for c in (ph or "")
                if c not in "ˈˌː" and unicodedata.category(c)[0] in ("L", "M", "N")
            )
            if cleaned:
                return cleaned
        except Exception as e:
            logger.warning("Clone G2P unavailable, falling back to plain comparison: %s", e)
    return "".join(c for c in text.casefold() if c.isalnum())


def _header_safe_text(text: str, limit: int = 400) -> str:
    """Encode transcript text into a single-line RFC-safe HTTP header value."""
    compact = " ".join(text.split())
    if len(compact) > limit:
        compact = compact[: limit - 3].rstrip() + "..."
    return urllib.parse.quote(compact, safe=" .,!?;:'\"-()/@")


def _is_plain_alpha_token(token: str) -> bool:
    return token.strip(".,!?;:\"'()—–-").isalpha()


def _clone_transcript_verdict(
    requested: str, heard: str, language: str | None
) -> tuple[str, float]:
    """Classify ASR transcript as verified, unsure, or reject with similarity score."""
    from difflib import SequenceMatcher

    req_plain = "".join(c for c in requested.casefold() if c.isalnum())
    heard_plain = "".join(c for c in heard.casefold() if c.isalnum())
    if not req_plain:
        return "verified", 1.0
    if not heard_plain:
        return "reject", 0.0
    if req_plain == heard_plain:
        return "verified", 1.0
    pa = _clone_phonemes(requested, language)
    pb = _clone_phonemes(heard, language)
    if not pa:
        return "verified", 1.0
    if not pb:
        return "reject", 0.0
    if pa == pb:
        return "verified", 1.0
    sm = SequenceMatcher(None, pa, pb, autojunk=False)
    ratio = sm.ratio()
    if ratio < _CLONE_MIN_UNSURE_RATIO:
        return "reject", ratio
    ops = sm.get_opcodes()
    tokens = requested.split()
    if (
        ops
        and ops[0][0] == "delete"
        and (ops[0][2] - ops[0][1]) >= _CLONE_CUTOFF_PHONEMES
        and tokens
        and _is_plain_alpha_token(tokens[0])
    ):
        return "reject", ratio
    if (
        ops
        and ops[-1][0] == "delete"
        and (ops[-1][2] - ops[-1][1]) >= _CLONE_CUTOFF_PHONEMES
        and tokens
        and _is_plain_alpha_token(tokens[-1])
    ):
        return "reject", ratio
    return "unsure", ratio


def _clone_trailing_silence_s(audio_np: Any, sr: int) -> float:
    """Seconds of silence at the end of audio measured in 50 ms RMS windows."""
    import numpy as np

    if not sr or len(audio_np) == 0:
        return 0.0
    frame_len = max(1, int(sr * 0.05))
    n_frames = len(audio_np) // frame_len
    if n_frames == 0:
        return 0.0
    frames = audio_np[: n_frames * frame_len].reshape(n_frames, frame_len)
    f_rms = np.sqrt(np.mean(np.square(frames), axis=1))
    active_idx = np.where(f_rms >= _CLONE_ACTIVE_RMS)[0]
    if len(active_idx) == 0:
        return float(len(audio_np) / sr)
    return float((n_frames - 1 - int(active_idx[-1])) * 0.05)


def _clone_generate(model: Any, text: str, ref: Any, ref_text: str) -> list[Any]:
    kwargs: dict[str, Any] = {"text": text, "ref_audio": ref, "ref_text": ref_text or ""}
    accepts_max_frames = False
    with contextlib.suppress(TypeError, ValueError):
        accepts_max_frames = "max_new_frames" in inspect.signature(model.generate).parameters
    if accepts_max_frames:
        kwargs["max_new_frames"] = _clone_max_frames(text)
    return list(model.generate(**kwargs))


def _clone_take_check(
    text: str, audio_np: Any, sr: int, path: Path, language: str | None = "English"
) -> tuple[str, str, float]:
    import numpy as np

    duration = len(audio_np) / float(sr) if sr else 0.0
    words = max(1, len(_clone_words(text)))
    if duration < max(0.5, 0.12 * words):
        return "reject", f"too short ({duration:.1f}s)", 0.0
    if duration > _clone_max_seconds(text) + 1.0:
        return "reject", f"too long ({duration:.1f}s)", 0.0
    rms = float(np.sqrt(np.mean(np.square(audio_np)))) if len(audio_np) else 0.0
    if rms < _CLONE_MIN_RMS:
        return "reject", "near-silent", 0.0
    trailing_s = _clone_trailing_silence_s(audio_np, sr)
    if trailing_s > _CLONE_MAX_TRAILING_SILENCE_S:
        return "reject", f"trailing silence ({trailing_s:.1f}s)", 0.0
    if not _asr_model_cached(QWEN3_ASR_MODEL):
        return "reject", "ASR model not cached", 0.0
    asr_lang = language if language and language.casefold() != "auto" else None
    heard = _transcribe(str(path), asr_lang)
    if "error" in heard:
        return "reject", str(heard["error"]), 0.0
    heard_text = str(heard.get("text") or "").strip()
    verdict, score = _clone_transcript_verdict(text, heard_text, language)
    if verdict in ("verified", "unsure"):
        return verdict, heard_text, score
    return "reject", "spoken words did not match the request", score


def _clone_chunk(
    model: Any,
    chunk: str,
    ref: Any,
    ref_text: str,
    path: Path,
    language: str | None,
) -> tuple[Any, int, str | None] | str:
    """Synthesize and verify one chunk, returning (audio_np, sr, unverified_heard) or error."""
    import numpy as np
    import soundfile as sf

    best_unsure: tuple[float, Any, int, str] | None = None
    prev_heard_plain: str | None = None
    last_reject = "clone engine generated no audio"
    for attempt in range(1, _CLONE_ATTEMPTS + 1):
        results = _clone_generate(model, chunk, ref, ref_text)
        if not results:
            last_reject = "clone engine generated no audio"
            continue
        audio_np = np.array(results[0].audio, dtype=np.float32)
        out_sr = int(getattr(results[0], "sample_rate", 24000) or 24000)
        sf.write(str(path), audio_np, out_sr)
        status, detail, score = _clone_take_check(chunk, audio_np, out_sr, path, language)
        if status == "verified":
            return audio_np, out_sr, None
        if status == "unsure":
            heard_plain = "".join(c for c in detail.casefold() if c.isalnum())
            if best_unsure is None or score > best_unsure[0]:
                best_unsure = (score, audio_np, out_sr, detail)
            logger.warning(
                "Clone take %d/%d unverified (ratio=%.2f, heard=%r)",
                attempt,
                _CLONE_ATTEMPTS,
                score,
                detail,
            )
            if prev_heard_plain is not None and heard_plain == prev_heard_plain:
                break
            prev_heard_plain = heard_plain
            continue
        last_reject = detail
        logger.warning("Clone take %d/%d rejected: %s", attempt, _CLONE_ATTEMPTS, detail)
    if best_unsure is not None:
        _, audio_np, out_sr, heard = best_unsure
        sf.write(str(path), audio_np, out_sr)
        return audio_np, out_sr, heard
    return last_reject


def _voice_clone(
    text: str,
    ref_audio_path: str,
    ref_text: str,
    output_path: Path,
    language: str | None = "English",
) -> dict[str, Any]:
    """Clone via the configured engine, chunking long text so nothing is cut off.

    The reference is decoded and resampled to mono 24 kHz here and passed as an array
    (not a path), which both Higgs Audio v2 and Chatterbox's generate() accept — and
    Chatterbox's path/ref_audio alias otherwise assumes an already-24 kHz clip.
    """
    import numpy as np
    import soundfile as sf

    chunks = _clone_chunks(text)
    if not chunks:
        return {"error": "No input text provided"}

    ref, ref_sr = _read_audio_any(Path(ref_audio_path))
    if ref_sr != 24000:
        from scipy.signal import resample_poly

        ref = resample_poly(ref, 24000, ref_sr).astype(np.float32)

    model = _get_clone_model()
    if len(chunks) == 1:
        res = _clone_chunk(model, chunks[0], ref, ref_text, output_path, language)
        if isinstance(res, str):
            with contextlib.suppress(OSError):
                output_path.unlink()
            return {"error": f"Voice clone did not speak the requested sentence ({res})."}
        _, _, heard = res
        out: dict[str, Any] = {
            "status": "success",
            "file_path": str(output_path),
            "backend": CLONE_MODEL,
            "verified": heard is None,
        }
        if heard is not None:
            out["heard"] = heard
        return out

    parts: list[Any] = []
    unverified_heard: list[str] = []
    out_sr = 24000
    tmp_path = output_path.with_suffix(".chunk.wav")
    try:
        for idx, chunk in enumerate(chunks, 1):
            res = _clone_chunk(model, chunk, ref, ref_text, tmp_path, language)
            if isinstance(res, str):
                with contextlib.suppress(OSError):
                    output_path.unlink()
                return {"error": f"Voice clone failed on chunk {idx}/{len(chunks)} ({res})."}
            audio_np, out_sr, heard = res
            if heard is not None:
                unverified_heard.append(heard)
            if parts:
                parts.append(np.zeros(int(out_sr * _CLONE_CHUNK_PAUSE_S), dtype=np.float32))
            parts.append(audio_np)
    finally:
        with contextlib.suppress(OSError):
            tmp_path.unlink()
    sf.write(str(output_path), np.concatenate(parts), out_sr)
    out = {
        "status": "success",
        "file_path": str(output_path),
        "backend": CLONE_MODEL,
        "verified": not unverified_heard,
    }
    if unverified_heard:
        out["heard"] = " / ".join(unverified_heard)
    return out


def _resolve_host_ref(ref: str) -> Path | None:
    """Resolve a clone reference on the host: as given, the container mount
    (/workspace/...) rebased on the host workspace root, then its basename as
    an upload reference — the mlx-transcribe pattern."""
    p = Path(ref).expanduser()
    if p.is_file():
        return p
    if ref.startswith("/workspace/"):
        rebased = get_workspace_root() / ref[len("/workspace/") :]
        if rebased.is_file():
            return rebased
    return resolve_upload_path(os.path.basename(ref))


def _resolve_saved_voice() -> tuple[str | None, dict[str, Any] | None]:
    """Resolve bare 'trainer' to the sole saved voice, or return an error dict."""
    profiles = list_voice_profiles()
    if len(profiles) == 1:
        return f"trainer:{profiles[0]}", None
    if not profiles:
        return None, {
            "error": (
                "No saved voice is registered yet. Register one with register_voice "
                "(10-15s of clean continuous speech), then ask again."
            ),
            "available_voices": [],
            "status_code": 404,
        }
    return None, {
        "error": (
            f"Multiple saved voices are registered: {', '.join(profiles)}. "
            "Ask which one to use by name, then call speak with voice='trainer:<name>'."
        ),
        "available_voices": profiles,
        "status_code": 400,
    }


def _unknown_voice_error(voice: str) -> dict[str, Any]:
    """Return an error listing valid voice choices without substituting another voice."""
    saved = list_voice_profiles()
    saved_hint = (
        f"saved voices: {', '.join(f'trainer:{p}' for p in saved)} (or 'trainer' if only one)"
        if saved
        else "no saved voices registered yet (use register_voice to add one)"
    )
    return {
        "error": (
            f"Unknown voice '{voice}'. No audio was generated. "
            "Choose a Kokoro voice (af_heart, am_adam, bf_emma, bm_george, ...), "
            f"a Qwen3 speaker ({', '.join(QWEN3_SPEAKERS)}), "
            f"{saved_hint}, 'design:<description>', or 'clone:<path>'."
        ),
        "available_voices": {
            "kokoro": ["af_heart", "am_adam", "bf_emma", "bm_george"],
            "qwen3_speakers": QWEN3_SPEAKERS,
            "saved": saved,
        },
        "status_code": 404,
    }


def _clone_route(
    voice: str, text: str, output_path: Path, language: str | None = "English"
) -> dict[str, Any]:
    """Resolve a "clone:<path>" or "trainer:<name>" voice to a voice-clone synthesis."""
    if voice.startswith("clone:"):
        raw_ref = voice[len("clone:") :]
        resolved = _resolve_host_ref(raw_ref)
        if resolved is None:
            return {"error": f"Reference audio not found: {raw_ref}"}
        ref_audio_path = str(resolved)
        ref_text = ""
    else:  # trainer:<name>
        name = voice[len("trainer:") :]
        try:
            pdir = _profile_dir(name)
        except ValueError as e:
            return {"error": str(e), "status_code": 400}
        ref_wav = pdir / "reference.wav"
        if not ref_wav.exists():
            saved = list_voice_profiles()
            detail = (
                f"Available saved voices: {', '.join(saved)}."
                if saved
                else "No saved voices are registered yet; add one with register_voice."
            )
            return {
                "error": f"No saved voice named '{name}'. {detail}",
                "available_voices": saved,
                "status_code": 404,
            }
        ref_audio_path = str(ref_wav)
        ref_txt = pdir / "reference.txt"
        ref_text = ref_txt.read_text(encoding="utf-8") if ref_txt.exists() else ""

    result = _voice_clone(text, ref_audio_path, ref_text, output_path, language)
    result["voice"] = voice
    return result


def _cleanup_stale_audio(max_age_hours: int = 1) -> None:
    """Remove speech audio files older than max_age_hours."""
    if not OUTPUT_DIR.exists():
        return
    cutoff = time.time() - (max_age_hours * 3600)
    removed = 0
    for pattern in ("tts_*.wav", "clone_*.wav", "speech_*.wav"):
        for f in OUTPUT_DIR.glob(pattern):
            if f.stat().st_mtime < cutoff:
                with contextlib.suppress(OSError):
                    f.unlink()
                    removed += 1
    if removed:
        logger.info("Cleaned up %d stale audio files", removed)


# ── Determine backend from voice name ─────────────────────────────────────────

# Kokoro voices use format: {lang_prefix}_{name} (e.g., af_heart, bm_george)
KOKORO_VOICE_PREFIXES = {"af_", "am_", "bf_", "bm_", "jf_", "jm_", "zf_", "zm_"}


def _is_kokoro_voice(voice: str) -> bool:
    """Check if a voice name matches the Kokoro naming convention."""
    return any(voice.startswith(p) for p in KOKORO_VOICE_PREFIXES) or voice == "kokoro"


def _is_qwen3_speaker(voice: str) -> bool:
    """Check if a voice name is a Qwen3-TTS preset speaker."""
    return voice.capitalize() in QWEN3_SPEAKERS


# ── FastAPI App ────────────────────────────────────────────────────────────────


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    unloader = asyncio.create_task(_idle_unload_loop()) if MLX_AUDIO_IDLE_UNLOAD_S > 0 else None
    try:
        yield
    finally:
        if unloader is not None:
            unloader.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await unloader


app = FastAPI(title="MLX Speech Server", version="1.0.0", lifespan=_lifespan)


@app.get("/health")
async def health() -> dict[str, Any]:
    backends = []
    try:
        import mlx_audio  # noqa: F401  # type: ignore[import-untyped]

        backends.append("mlx-audio")
    except ImportError:
        pass
    return {
        "status": "ok",
        "service": "mlx-speech",
        "port": PORT,
        "backends": backends,
        "loaded_models": _loaded_models(),
        "idle_unload_s": MLX_AUDIO_IDLE_UNLOAD_S,
        "tts_default_backend": DEFAULT_TTS_BACKEND,
        "tts_default_voice": DEFAULT_TTS_VOICE,
        "voice_cloning": CLONE_MODEL,
        "trainer_profiles": list_voice_profiles(),
        "asr_model": QWEN3_ASR_MODEL,
        "asr_available": _asr_model_cached(QWEN3_ASR_MODEL),
    }


# ── TTS: OpenAI-compatible /v1/audio/speech ────────────────────────────────────


@app.post("/v1/audio/speech")
async def openai_audio_speech(request: Request) -> Response:
    """OpenAI-compatible TTS endpoint.

    Open WebUI sends: {"model": "...", "input": "text", "voice": "af_heart"}
    Returns audio/wav binary data.

    Voice routing:
    - Kokoro voices (af_heart, bm_george, etc.) → mlx-audio Kokoro backend
    - Qwen3 preset speakers (Chelsie, Ryan, etc.) → Qwen3-TTS CustomVoice
    - "design:<description>" → Qwen3-TTS VoiceDesign (creates voice from text)
    - "clone:<audio_path>" → voice clone (one-off, from a reference clip)
    - "trainer:<name>"     → voice clone from a saved trainer-voice profile
    """
    try:
        body = await request.json()
    except Exception:
        body = {}

    text = body.get("input", body.get("text", ""))
    raw_voice = body.get("voice")
    voice = DEFAULT_TTS_VOICE if raw_voice is None else raw_voice
    if not isinstance(voice, str):
        return JSONResponse({"error": "voice must be a string"}, status_code=400)
    speed = float(body.get("speed", DEFAULT_TTS_SPEED))
    # Qwen3-TTS style instruction (optional, for CustomVoice)
    instruct = body.get("instruct", "")
    # Language for Qwen3-TTS (default English)
    language = body.get("language", "English")

    if not text:
        return JSONResponse({"error": "No input text provided"}, status_code=400)

    try:
        async with _tts_lock:
            result = await asyncio.to_thread(
                _speak_and_release, text, voice, speed, instruct, language
            )
    except Exception as e:
        logger.error("TTS generation failed: %s", e, exc_info=True)
        return JSONResponse({"error": str(e)}, status_code=500)

    if "error" in result:
        status_code = int(result.pop("status_code", 503))
        return JSONResponse(result, status_code=status_code)

    audio_path = result.get("file_path", "")
    if not audio_path or not Path(audio_path).exists():
        return JSONResponse(
            {"error": "Audio file not generated"},
            status_code=503,
        )

    audio_bytes = Path(audio_path).read_bytes()

    # Clean up temp file after serving
    with contextlib.suppress(OSError):
        Path(audio_path).unlink()

    headers = {"Content-Disposition": "attachment; filename=speech.wav"}
    if voice == "trainer" and result.get("voice"):
        headers["X-Resolved-Voice"] = _header_safe_text(str(result["voice"]))
    if "verified" in result:
        headers["X-Clone-Verify"] = "verified" if result["verified"] else "unverified"
        if not result["verified"] and result.get("heard"):
            headers["X-Clone-Heard"] = _header_safe_text(str(result["heard"]))

    return Response(
        content=audio_bytes,
        media_type="audio/wav",
        headers=headers,
    )


def _speak_and_release(
    text: str, voice: str, speed: float, instruct: str, language: str
) -> dict[str, Any]:
    """Generate speech, then release this worker thread's MLX stream cache."""
    try:
        return _generate_speech(text, voice, speed, instruct, language)
    finally:
        # Cyclic leftovers stay wired until a collection publishes them to the cache.
        gc.collect()
        mlx_cache.release_cache(logger)


def _generate_speech(
    text: str, voice: str, speed: float, instruct: str, language: str
) -> dict[str, Any]:
    """Route TTS request to appropriate backend. Runs in thread pool."""
    import soundfile as sf

    output_path = OUTPUT_DIR / f"speech_{uuid.uuid4().hex[:12]}.wav"

    try:
        # ── Route 1: Kokoro (backward-compatible, fast) ────────────────────
        if _is_kokoro_voice(voice):
            model = _get_tts_model(KOKORO_MODEL)
            # Kokoro uses lang_code prefix: a=American, b=British, j=Japanese, z=Chinese
            lang_code = voice[0] if len(voice) >= 2 and voice[1] in ("f", "m") else "a"
            audio_data = None
            for result in model.generate(text=text, voice=voice, speed=speed, lang_code=lang_code):
                audio_data = result.audio
            if audio_data is None:
                return {"error": "Kokoro generated no audio"}
            # mlx array → numpy for soundfile
            import numpy as np

            audio_np = np.array(audio_data, dtype=np.float32)
            sf.write(str(output_path), audio_np, 24000)
            return {
                "status": "success",
                "file_path": str(output_path),
                "backend": "kokoro",
                "voice": voice,
            }

        # ── Route 2: Qwen3-TTS VoiceDesign (voice from text description) ──
        if voice.startswith("design:"):
            description = voice[len("design:") :]
            model = _get_tts_model(QWEN3_TTS_DESIGN_MODEL)
            results = list(
                model.generate_voice_design(
                    text=text,
                    language=language,
                    instruct=description,
                )
            )
            if not results:
                return {"error": "VoiceDesign generated no audio"}
            import numpy as np

            audio_np = np.array(results[0].audio, dtype=np.float32)
            sf.write(str(output_path), audio_np, 24000)
            return {
                "status": "success",
                "file_path": str(output_path),
                "backend": "qwen3_design",
                "voice": voice,
            }

        # ── Route 3: voice clone ("clone:", "trainer:<name>", or bare "trainer") ──
        if voice == "trainer":
            resolved_voice, err = _resolve_saved_voice()
            if err is not None:
                return err
            return _clone_route(resolved_voice or "", text, output_path, language)
        if voice.startswith(("clone:", "trainer:")):
            return _clone_route(voice, text, output_path, language)

        # ── Route 4: Qwen3-TTS CustomVoice (preset speakers + style) ──────
        if not _is_qwen3_speaker(voice):
            return _unknown_voice_error(voice)
        speaker = voice.capitalize()

        model = _get_tts_model(QWEN3_TTS_CUSTOM_MODEL)
        results = list(
            model.generate_custom_voice(
                text=text,
                speaker=speaker,
                language=language,
                instruct=instruct or "Natural and clear.",
            )
        )
        if not results:
            return {"error": "CustomVoice generated no audio"}
        import numpy as np

        audio_np = np.array(results[0].audio, dtype=np.float32)
        sf.write(str(output_path), audio_np, 24000)
        return {
            "status": "success",
            "file_path": str(output_path),
            "backend": "qwen3_custom",
            "voice": speaker,
            "instruct": instruct,
        }

    except Exception as e:
        logger.error("TTS generation error: %s", e, exc_info=True)
        return {"error": str(e)}


# ── STT: OpenAI-compatible /v1/audio/transcriptions ────────────────────────────


@app.post("/v1/audio/transcriptions")
async def openai_audio_transcriptions(
    file: UploadFile = File(...),  # noqa: B008
    language: str = Form(default="auto"),  # noqa: B008
    model: str = Form(default="qwen3-asr"),  # noqa: B008
) -> JSONResponse:
    """OpenAI-compatible STT endpoint.

    Open WebUI sends multipart/form-data with 'file' field containing audio.
    """
    if not _asr_model_cached(QWEN3_ASR_MODEL):
        return JSONResponse(
            {
                "error": (
                    f"ASR model '{QWEN3_ASR_MODEL}' cannot be served: not present in the "
                    "local HuggingFace cache and HF_HUB_OFFLINE blocks downloading. Fetch "
                    "the model once with HF_HUB_OFFLINE unset, or set MLX_QWEN3_ASR to a "
                    "cached model."
                ),
                "model": QWEN3_ASR_MODEL,
                "reason": "asr_model_not_cached",
            },
            status_code=503,
        )
    tmp_path = None
    try:
        contents = await file.read()
        suffix = ".wav"
        fname = file.filename or ""
        for ext in [".webm", ".ogg", ".mp4", ".m4a", ".wav", ".mp3"]:
            if fname.endswith(ext):
                suffix = ext
                break

        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(contents)
            tmp_path = tmp.name
    except Exception as e:
        return JSONResponse({"error": f"Upload failed: {e}"}, status_code=400)

    try:
        lang = language if language != "auto" else None
        async with _tts_lock:
            result = await asyncio.to_thread(_transcribe_and_release, tmp_path, lang)
    except Exception as e:
        logger.error("ASR failed: %s", e, exc_info=True)
        return JSONResponse({"error": str(e)}, status_code=500)
    finally:
        with contextlib.suppress(Exception):
            if tmp_path:
                os.unlink(tmp_path)

    if "error" in result:
        return JSONResponse(result, status_code=500)

    return JSONResponse({"text": result.get("text", "")})


def _transcribe(file_path: str, language: str | None) -> dict[str, Any]:
    """Transcribe audio using Qwen3-ASR via mlx-audio. Runs in thread pool."""
    try:
        asr = _get_asr_model()
        kwargs = {"language": language} if language else {}
        result = asr.generate(file_path, **kwargs)
        return {
            "text": result.text,
            "backend": "qwen3_asr",
        }
    except Exception as e:
        logger.error("Qwen3-ASR error: %s", e)
        return {"error": str(e), "backend": "qwen3_asr"}


def _transcribe_and_release(file_path: str, language: str | None) -> dict[str, Any]:
    """Run ASR on this worker thread, then release its MLX stream cache."""
    try:
        return _transcribe(file_path, language)
    finally:
        gc.collect()
        mlx_cache.release_cache(logger)


# ── Models endpoint ────────────────────────────────────────────────────────────


@app.get("/v1/models")
async def list_models() -> JSONResponse:
    return JSONResponse(
        {
            "object": "list",
            "data": [
                {"id": "kokoro", "object": "model", "owned_by": "portal-5"},
                {"id": "qwen3-tts-custom", "object": "model", "owned_by": "portal-5"},
                {"id": "qwen3-tts-design", "object": "model", "owned_by": "portal-5"},
                {"id": "voice-clone", "object": "model", "owned_by": "portal-5"},
                {"id": "qwen3-asr", "object": "model", "owned_by": "portal-5"},
            ],
        }
    )


# ── Voices endpoint (Portal 5 extension) ──────────────────────────────────────


@app.post("/v1/voices")
async def register_voice_endpoint(request: Request) -> JSONResponse:
    """Register a persisted trainer-voice profile.

    Accepts either a host-visible ``reference_audio`` path (CLI / direct use) or
    ``reference_audio_b64`` — base64 audio bytes, the path the Docker MCP and OWUI
    uploads take, since the container filesystem is not the host's.
    """
    try:
        body = await request.json()
    except Exception:
        body = {}
    name = body.get("name", "")
    ref_audio = body.get("reference_audio", "")
    ref_b64 = body.get("reference_audio_b64", "")
    ref_name = body.get("reference_audio_name", "upload.wav")
    ref_text = body.get("reference_text", "")
    if not name or not (ref_audio or ref_b64):
        return JSONResponse(
            {"error": "name and (reference_audio or reference_audio_b64) are required"},
            status_code=400,
        )

    tmp: Path | None = None
    try:
        if ref_b64 and not ref_audio:
            import base64

            suffix = Path(ref_name).suffix or ".wav"
            fd, tmp_str = tempfile.mkstemp(suffix=suffix, prefix="voiceref_")
            os.close(fd)
            tmp = Path(tmp_str)
            tmp.write_bytes(base64.b64decode(ref_b64))
            ref_audio = str(tmp)
        result = await asyncio.to_thread(register_voice_profile, name, ref_audio, ref_text)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception as e:
        return JSONResponse({"error": f"register failed: {e}"}, status_code=400)
    finally:
        if tmp is not None:
            with contextlib.suppress(OSError):
                tmp.unlink()
    return JSONResponse(result, status_code=200 if result.get("status") == "success" else 400)


@app.delete("/v1/voices/{name}")
async def delete_voice_endpoint(name: str) -> JSONResponse:
    """Delete a persisted trainer-voice profile."""
    try:
        pdir = _profile_dir(name)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    if not pdir.exists():
        return JSONResponse({"error": f"No trainer voice '{name}'"}, status_code=404)
    shutil.rmtree(pdir, ignore_errors=True)
    return JSONResponse({"status": "deleted", "profile": name})


@app.get("/v1/voices")
async def list_voices() -> JSONResponse:
    return JSONResponse(
        {
            "kokoro": {
                "female_american": [
                    "af_heart",
                    "af_sky",
                    "af_bella",
                    "af_nicole",
                    "af_sarah",
                    "af_nova",
                ],
                "male_american": ["am_adam", "am_michael", "am_echo"],
                "female_british": ["bf_emma", "bf_isabella", "bf_alice"],
                "male_british": ["bm_george", "bm_lewis", "bm_daniel"],
                "japanese": ["jf_alpha", "jm_kumo"],
                "chinese": ["zf_xiaobei", "zm_yunxi"],
            },
            "qwen3_custom": {
                "speakers": QWEN3_SPEAKERS,
                "note": "Use speaker name as voice. Add 'instruct' field for style control.",
                "example_instructs": [
                    "Speak slowly and calmly.",
                    "Very excited and energetic.",
                    "Whisper softly.",
                    "Professional news anchor tone.",
                ],
            },
            "qwen3_design": {
                "note": "Use voice='design:<description>' to create a voice from text.",
                "examples": [
                    "design:A warm female voice with a slight British accent",
                    "design:A deep male voice, authoritative and calm",
                    "design:A cheerful young voice with high energy",
                ],
            },
            "voice_clone": {
                "note": "voice='clone:/path/to/reference.wav' for a one-off clone (5-15s clip).",
            },
            "trainer_profiles": {
                "registered": list_voice_profiles(),
                "note": "Register once with POST /v1/voices, then voice='trainer:<name>'.",
            },
        }
    )


# ── Startup ────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    mlx_cache.apply_cache_limit("MLX_SPEECH_CACHE_LIMIT_GB", logger)
    _cleanup_stale_audio()
    logger.info("MLX Speech Server starting on %s:%d", HOST, PORT)
    logger.info(
        "TTS backends: Kokoro (%s), Qwen3-TTS CustomVoice (%s), VoiceDesign (%s), voice clone (%s)",
        KOKORO_MODEL,
        QWEN3_TTS_CUSTOM_MODEL,
        QWEN3_TTS_DESIGN_MODEL,
        CLONE_MODEL,
    )
    logger.info(
        "Trainer voice profiles: %s (%d registered)", VOICE_PROFILES_DIR, len(list_voice_profiles())
    )
    logger.info("ASR backend: Qwen3-ASR (%s)", QWEN3_ASR_MODEL)
    logger.info("Models load lazily on first request.")
    uvicorn.run(app, host=HOST, port=PORT, log_level=uvicorn_log_level())
