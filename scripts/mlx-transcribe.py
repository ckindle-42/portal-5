#!/usr/bin/env python3
"""
MLX Transcribe Server — Portal 5 (TASK-TRANSCRIBE-001)

Host-native transcription server for Apple Silicon.
- Fast ASR: Parakeet-TDT-v3 (Metal-accelerated, word-level timestamps)
- Diarized: Parakeet transcript + Sortformer speaker diarization, merged at the
  word level. Parakeet always produces the full transcript; Sortformer only adds
  "who spoke when". A monologue → one speaker; a conversation → labels per turn.
  If diarization fails or the file is very long, the transcript still comes back
  (single-speaker) rather than truncating. No HuggingFace token required.
- Output: every transcription (plain or diarized) writes three sidecars into the
  workspace generated/transcripts/ directory — JSON (canonical), Markdown, and
  Word (.docx). The .docx is skipped only if python-docx is unavailable.

Runs on the host (not Docker) — same pattern as mlx-proxy.py and mlx-speech.py.
Open WebUI / Pipeline connects via host.docker.internal:8924.

Usage:
    python scripts/mlx-transcribe.py
    # or via launch.sh:
    ./launch.sh start-transcribe

Files reachable:
- OWUI uploads: ${AI_OUTPUT_DIR}/uploads/<file_id> (resolved via workspace helper)
- Outputs:      ${AI_OUTPUT_DIR}/generated/transcripts/transcript_<uuid>.{json,md,docx}
"""

from __future__ import annotations

import asyncio
import contextlib
import gc
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

import uvicorn
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

# Workspace helpers — TASK-WORKSPACE-001
# Add the repo root to sys.path so this host-native script can import portal.platform.mcp_host
_SCRIPT_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _SCRIPT_DIR.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
_script_dir = str(_SCRIPT_DIR)
_inserted_script_dir = _script_dir not in sys.path
if _inserted_script_dir:
    sys.path.insert(0, _script_dir)
import mlx_cache  # type: ignore[import-not-found]  # noqa: E402

if _inserted_script_dir:
    sys.path.remove(_script_dir)
from portal.platform.mcp_host import eval_scope  # noqa: E402
from portal.platform.mcp_host.logging_config import (  # noqa: E402
    configure_service_logging,
    log_user_content,
    uvicorn_log_level,
)
from portal.platform.mcp_host.owui_files import publish_file_sync  # noqa: E402
from portal.platform.mcp_host.workspace import (  # noqa: E402
    audio_beside,
    get_generated_dir,
    get_uploads_dir,
    get_workspace_root,
    resolve_upload_path,
)

logging.basicConfig(
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
configure_service_logging()
logger = logging.getLogger("mlx-transcribe")

# ── Configuration ──────────────────────────────────────────────────────────────

PORT = int(os.getenv("MLX_TRANSCRIBE_PORT", "8924"))
HOST = os.getenv("MLX_TRANSCRIBE_HOST", "0.0.0.0")
TRANSCRIBE_TOOL_TIMEOUT_S = 1800

# ASR (transcript + word-level timestamps) — Parakeet-TDT-v3. Used by both tools.
PARAKEET_MODEL = os.getenv("MLX_PARAKEET_MODEL", "mlx-community/parakeet-tdt-0.6b-v3")
# Parakeet's conformer encoder is O(n^2) in sequence length — a single forward
# pass OOMs somewhere past ~20 min of audio. Chunk long files (mlx-audio merges
# the per-chunk tokens across the overlap). ~40x realtime, so chunking is cheap.
PARAKEET_CHUNK_S = float(os.getenv("MLX_PARAKEET_CHUNK_S", "120"))
PARAKEET_OVERLAP_S = float(os.getenv("MLX_PARAKEET_OVERLAP_S", "15"))
# Speaker diarization ("who spoke when") — NVIDIA Sortformer, MLX port. 4-speaker
# ceiling; runs in one forward pass (no HF token, no pyannote).
DIARIZE_MODEL = os.getenv("MLX_DIARIZE_MODEL", "mlx-community/diar_sortformer_4spk-v1-fp32")
# Safety valve: above this duration (s) diarization is skipped and the transcript
# is returned single-speaker with a warning. Streaming diarization has bounded
# memory, so this is really an OWUI-wall-clock guard, not a memory one.
DIARIZE_MAX_S = float(os.getenv("MLX_DIARIZE_MAX_S", "10800"))
# Idle models are dropped after this many unused seconds; 0 keeps them resident.
MLX_AUDIO_IDLE_UNLOAD_S = float(os.getenv("MLX_AUDIO_IDLE_UNLOAD_S", "300"))

# ── Model cache ────────────────────────────────────────────────────────────────

_parakeet_model: Any = None
_diarizer_model: Any = None
_pipeline_lock = asyncio.Semaphore(1)  # GPU-heavy; serialize.
_model_last_used: dict[str, float] = {}


def _hf_cache_dir() -> Path:
    """The HF hub cache this service reads — same order launch.sh and the fetch step use."""
    for var in ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE"):
        if os.getenv(var):
            return Path(os.environ[var]).expanduser()
    home = os.getenv("HF_HOME")
    if not home:
        xdg = os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache"))
        home = str(Path(xdg) / "huggingface")
    return Path(home).expanduser() / "hub"


_WEIGHT_SUFFIXES = (".safetensors", ".bin", ".npz", ".gguf", ".pt")


def _has_weights(path: Path) -> bool:
    try:
        return any(
            p.is_file() and p.suffix in _WEIGHT_SUFFIXES and p.stat().st_size > 0
            for p in path.rglob("*")
        )
    except OSError:
        return False


def _model_cached(model_id: str) -> bool:
    """Servable with HF_HUB_OFFLINE=1: a local dir, or a cached snapshot, holding weights."""
    local = Path(model_id)
    if local.is_dir():
        return _has_weights(local)
    snapshots = _hf_cache_dir() / f"models--{model_id.replace('/', '--')}" / "snapshots"
    if not snapshots.is_dir():
        return False
    try:
        return any(_has_weights(s) for s in snapshots.iterdir() if s.is_dir())
    except OSError:
        return False


def _touch_model(name: str) -> None:
    _model_last_used[name] = time.monotonic()


def _loaded_models() -> list[str]:
    """Names of the models currently holding memory."""
    loaded = []
    if _parakeet_model is not None:
        loaded.append("parakeet")
    if _diarizer_model is not None:
        loaded.append("diarizer")
    return loaded


def _get_parakeet() -> Any:
    """Lazy-load and cache Parakeet-TDT-v3 (transcript + word timestamps)."""
    global _parakeet_model
    if _parakeet_model is None:
        from mlx_audio.stt.utils import load  # type: ignore[import-untyped]

        logger.info("Loading Parakeet ASR: %s", PARAKEET_MODEL)
        _parakeet_model = load(PARAKEET_MODEL)
        logger.info("Parakeet ready")
    _touch_model("parakeet")
    return _parakeet_model


def _get_diarizer() -> Any:
    """Lazy-load and cache the Sortformer speaker-diarization model."""
    global _diarizer_model
    if _diarizer_model is None:
        from mlx_audio.vad import load  # type: ignore[import-untyped]

        logger.info("Loading Sortformer diarizer: %s", DIARIZE_MODEL)
        _diarizer_model = load(DIARIZE_MODEL)
        logger.info("Sortformer ready")
    _touch_model("diarizer")
    return _diarizer_model


# ── Idle unload (TASK F4) ─────────────────────────────────────────────────────


def _drop_models(names: list[str]) -> None:
    """Null the module references for `names`; the next use lazy-loads again."""
    global _parakeet_model, _diarizer_model
    for name in names:
        _model_last_used.pop(name, None)
        if name == "parakeet":
            _parakeet_model = None
        elif name == "diarizer":
            _diarizer_model = None
        logger.info("Idle-unloaded model: %s", name)


async def _unload_idle_models() -> list[str]:
    """Drop models idle past MLX_AUDIO_IDLE_UNLOAD_S; returns the unloaded names.

    Runs under the request lock so an unload never races a request — every model
    touch happens under that lock, so the stamps are stable once we hold it.
    """
    if MLX_AUDIO_IDLE_UNLOAD_S <= 0:
        return []
    async with _pipeline_lock:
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


# ── Core pipeline ──────────────────────────────────────────────────────────────


def _audio_seconds(audio_path: str) -> float:
    """Best-effort audio duration in seconds (0.0 if it can't be read cheaply)."""
    try:
        import soundfile as sf  # type: ignore[import-untyped]

        return float(sf.info(audio_path).duration)
    except Exception:  # noqa: BLE001
        pass
    try:
        import wave

        with wave.open(audio_path, "rb") as w:
            return w.getnframes() / float(w.getframerate())
    except Exception:  # noqa: BLE001
        pass
    try:
        return float(_probe_audio_file(Path(audio_path)).duration)
    except Exception:  # noqa: BLE001
        return 0.0


def _probe_audio_file(audio_path: Path) -> Any:
    import miniaudio  # type: ignore[import-untyped]

    return miniaudio.get_file_info(str(audio_path))


@contextlib.contextmanager
def _decoded_audio_path(audio_path: str) -> Iterator[str]:
    source = Path(audio_path)
    if not source.is_file():
        raise ValueError(f"audio input file does not exist: {source}")
    try:
        _probe_audio_file(source)
    except Exception as decode_error:  # noqa: BLE001 — ffmpeg handles codecs miniaudio lacks
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            raise ValueError(
                f"cannot decode audio input {source.name!r}: {decode_error}; ffmpeg is unavailable"
            ) from decode_error
        logger.info(
            "Audio decoder rejected upload (format %s): %s; converting with ffmpeg",
            source.suffix.lower() or "unknown",
            type(decode_error).__name__,
        )
        log_user_content(
            logger, "mlx-transcribe ffmpeg fallback", source=str(source), error=str(decode_error)
        )
        with tempfile.TemporaryDirectory(prefix="portal-transcribe-") as temp_dir:
            converted = Path(temp_dir) / "audio.wav"
            command = [
                ffmpeg,
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(source),
                "-map",
                "0:a:0",
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "pcm_s16le",
                "-f",
                "wav",
                str(converted),
            ]
            try:
                result = subprocess.run(
                    command, capture_output=True, text=True, timeout=1800, check=False
                )
            except (OSError, subprocess.TimeoutExpired) as error:
                raise ValueError(
                    f"could not convert audio input {source.name!r} with ffmpeg: {error}"
                ) from decode_error
            if result.returncode:
                detail = result.stderr.strip() or f"ffmpeg exited with status {result.returncode}"
                raise ValueError(
                    f"could not decode audio input {source.name!r}: {detail}"
                ) from decode_error
            yield str(converted)
    else:
        yield str(source)


def _parakeet_generate(audio_path: str) -> Any:
    """Parakeet transcription, chunked when the file is long enough to OOM a
    single forward pass. mlx-audio merges the per-chunk tokens across the overlap.
    A single pass that OOMs anyway is retried chunked.
    """
    model = _get_parakeet()
    if _audio_seconds(audio_path) > PARAKEET_CHUNK_S:
        return model.generate(
            audio_path,
            chunk_duration=PARAKEET_CHUNK_S,
            overlap_duration=PARAKEET_OVERLAP_S,
        )
    try:
        return model.generate(audio_path)
    except RuntimeError as e:
        if "malloc" not in str(e) and "buffer size" not in str(e):
            raise
        logger.warning("Parakeet single pass OOMed (%s) — retrying chunked", e)
        return model.generate(
            audio_path,
            chunk_duration=PARAKEET_CHUNK_S,
            overlap_duration=PARAKEET_OVERLAP_S,
        )


def _parakeet_words(audio_path: str) -> tuple[str, list[dict[str, Any]], float]:
    """Run Parakeet and return (full_text, words, duration).

    ``words`` is a flat list of {start, end, text} at token granularity — Parakeet
    tokens are SentencePiece word-pieces whose ``text`` carries a leading space at
    word starts, so ``"".join(w["text"] ...)`` reconstructs spacing exactly.
    """
    result = _parakeet_generate(audio_path)
    words: list[dict[str, Any]] = []
    for sent in getattr(result, "sentences", []):
        for tok in getattr(sent, "tokens", []):
            words.append({"start": float(tok.start), "end": float(tok.end), "text": tok.text})
    duration = words[-1]["end"] if words else 0.0
    return result.text.strip(), words, round(duration, 2)


def _parakeet_words_by_turn(
    audio_path: str, diar: list[dict[str, Any]]
) -> tuple[str, list[dict[str, Any]], float]:
    """Decode Sortformer turns separately and restore their file-relative timestamps."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise RuntimeError("ffmpeg is unavailable for speech-turn segmentation")

    duration = _audio_seconds(audio_path)
    turns = [
        (max(0.0, float(turn["start"])), min(duration, float(turn["end"])))
        for turn in diar
        if float(turn["end"]) > float(turn["start"])
    ]
    turns = [(start, end) for start, end in turns if end > start]
    if not turns:
        return _parakeet_words(audio_path)

    words: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="portal-speech-turns-") as temp_dir:
        for index, (start, end) in enumerate(turns):
            segment_path = Path(temp_dir) / f"turn-{index:05d}.wav"
            command = [
                ffmpeg,
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-ss",
                f"{start:.3f}",
                "-i",
                audio_path,
                "-t",
                f"{end - start:.3f}",
                "-map",
                "0:a:0",
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "pcm_s16le",
                "-f",
                "wav",
                str(segment_path),
            ]
            result = subprocess.run(
                command, capture_output=True, text=True, timeout=1800, check=False
            )
            if result.returncode:
                detail = result.stderr.strip() or f"ffmpeg exited with status {result.returncode}"
                raise RuntimeError(f"could not extract speech turn {index + 1}: {detail}")

            transcript = _parakeet_generate(str(segment_path))
            for sentence in getattr(transcript, "sentences", []):
                for token in getattr(sentence, "tokens", []):
                    words.append(
                        {
                            "start": start + float(token.start),
                            "end": start + float(token.end),
                            "text": token.text,
                        }
                    )

    words.sort(key=lambda word: word["start"])
    text = "".join(word["text"] for word in words).strip()
    transcript_duration = words[-1]["end"] if words else 0.0
    return text, words, round(transcript_duration, 2)


def _transcribe(audio_path: str, language: str | None) -> dict[str, Any]:
    """Fast ASR via Parakeet-TDT-v3 (no speaker labels).

    Returns {text, language, duration, segments} where segments are sentences.
    """
    with _decoded_audio_path(audio_path) as decoded_path:
        result = _parakeet_generate(decoded_path)
        segments = [
            {
                "start": round(float(s.start), 2),
                "end": round(float(s.end), 2),
                "text": s.text.strip(),
            }
            for s in getattr(result, "sentences", [])
        ]
        duration = segments[-1]["end"] if segments else 0.0
        return {
            "text": result.text.strip(),
            "language": language or "en",
            "duration": round(duration, 2),
            "segments": segments,
        }


# Sortformer's full-context forward pass gives the best speaker consistency but
# its conformer attention is O(n^2): measured clean to 20 min on 64 GB, thrashing
# swap by 25 min, hard OOM by 40 min. Below this cutoff use it; above it fall back
# to the streaming path (fixed chunks + a speaker cache — bounded memory, slightly
# noisier speaker identity, still fine for a long recording).
DIARIZE_FULL_CONTEXT_MAX_S = float(os.getenv("MLX_DIARIZE_FULL_CONTEXT_MAX_S", "900"))


def _diarize(audio_path: str) -> list[dict[str, Any]]:
    """Sortformer speaker turns → [{start, end, speaker:int}] (raw speaker ids 0-3)."""
    model = _get_diarizer()
    threshold = float(os.getenv("MLX_DIARIZE_THRESHOLD", "0.5"))
    min_duration = float(os.getenv("MLX_DIARIZE_MIN_DURATION", "0.3"))
    merge_gap = float(os.getenv("MLX_DIARIZE_MERGE_GAP", "0.5"))

    raw: list[dict[str, Any]] = []
    if _audio_seconds(audio_path) <= DIARIZE_FULL_CONTEXT_MAX_S:
        out = model.generate(
            audio_path, threshold=threshold, min_duration=min_duration, merge_gap=merge_gap
        )
        raw = [
            {"start": float(s.start), "end": float(s.end), "speaker": int(s.speaker)}
            for s in out.segments
        ]
    else:
        chunk_s = float(os.getenv("MLX_DIARIZE_CHUNK_S", "20"))
        for chunk in model.generate_stream(
            audio_path,
            chunk_duration=chunk_s,
            threshold=threshold,
            min_duration=min_duration,
            merge_gap=merge_gap,
        ):
            raw.extend(
                {"start": float(s.start), "end": float(s.end), "speaker": int(s.speaker)}
                for s in chunk.segments
            )

    # Stitch chunk-boundary splits: adjacent same-speaker segments within merge_gap.
    raw.sort(key=lambda s: s["start"])
    merged: list[dict[str, Any]] = []
    for s in raw:
        if (
            merged
            and merged[-1]["speaker"] == s["speaker"]
            and s["start"] - merged[-1]["end"] <= merge_gap
        ):
            merged[-1]["end"] = max(merged[-1]["end"], s["end"])
        else:
            merged.append(dict(s))
    return merged


def _speaker_for_span(diar: list[dict[str, Any]], w0: float, w1: float) -> int | None:
    """Speaker whose turns overlap [w0, w1] most; fall back to the nearest turn."""
    if not diar:
        return None
    per: dict[int, float] = {}
    for seg in diar:
        ov = max(0.0, min(w1, seg["end"]) - max(w0, seg["start"]))
        if ov > 0:
            per[seg["speaker"]] = per.get(seg["speaker"], 0.0) + ov
    if per:
        return max(per, key=lambda k: per[k])
    mid = (w0 + w1) / 2
    nearest = min(diar, key=lambda s: min(abs(s["start"] - mid), abs(s["end"] - mid)))
    return int(nearest["speaker"])


def _smooth_speaker_runs(raw: list[int], words: list[dict[str, Any]]) -> list[int]:
    """Flip a short speaker run wedged between two runs of the same other speaker.

    Such a run is almost always a diarization boundary wobble (e.g. "we'"/"re"
    split across a turn edge), not a real one-word interjection.
    """
    min_turn_s = float(os.getenv("MLX_DIARIZE_MIN_TURN", "1.0"))
    out = list(raw)
    i = 0
    while i < len(out):
        j = i
        while j < len(out) and out[j] == out[i]:
            j += 1
        span = words[j - 1]["end"] - words[i]["start"]
        prev_spk = out[i - 1] if i > 0 else None
        next_spk = out[j] if j < len(out) else None
        if span < min_turn_s and prev_spk is not None and prev_spk == next_spk:
            for k in range(i, j):
                out[k] = prev_spk
        i = j
    return out


def _merge_words_and_speakers(
    words: list[dict[str, Any]], diar: list[dict[str, Any]], num_speakers: int | None
) -> tuple[list[dict[str, Any]], int]:
    """Assign every Parakeet word to a Sortformer speaker, then group into turns.

    - Each word goes to the speaker with the most temporal overlap (nearest turn
      if none overlaps) — so a speaker change lands on a word boundary, never
      mid-word.
    - If ``num_speakers`` is given and diarization found more, the least-talkative
      raw speakers are folded into the nearest kept speaker.
    - Kept speakers are renumbered by order of first appearance, so ``SPEAKER_00``
      is whoever speaks first.
    """
    if not words:
        return [], 0

    spans = [_speaker_for_span(diar, w["start"], w["end"]) for w in words]
    raw: list[int] = [r if r is not None else 0 for r in spans]

    # Sentence-final punctuation is emitted as its own token timestamped right on
    # the turn boundary — pin it to the previous word's speaker so it never opens
    # or closes a turn on its own (" ? Good." → "? " stays with the question).
    for i in range(1, len(words)):
        if words[i]["text"].strip() in {".", ",", "?", "!", ";", ":", "…", "-", "—"}:
            raw[i] = raw[i - 1]

    # Optional cap: keep the N speakers with the most words, remap the rest.
    if num_speakers and num_speakers > 0:
        totals: dict[int, float] = {}
        for spk, w in zip(raw, words, strict=True):
            totals[spk] = totals.get(spk, 0.0) + (w["end"] - w["start"])
        if len(totals) > num_speakers:
            keep = {s for s, _ in sorted(totals.items(), key=lambda kv: -kv[1])[:num_speakers]}
            kept_turns = [s for s in diar if s["speaker"] in keep] or diar
            raw = [
                r if r in keep else (_speaker_for_span(kept_turns, w["start"], w["end"]) or 0)
                for r, w in zip(raw, words, strict=True)
            ]

    raw = _smooth_speaker_runs(raw, words)

    # Renumber by first appearance.
    order: dict[int, int] = {}
    for r in raw:
        if r not in order:
            order[r] = len(order)
    final = [order[r] for r in raw]

    # Group consecutive same-speaker words into turns.
    turns: list[dict[str, Any]] = []
    for spk, w in zip(final, words, strict=True):
        label = f"SPEAKER_{spk:02d}"
        if turns and turns[-1]["speaker"] == label:
            turns[-1]["end"] = round(w["end"], 2)
            turns[-1]["_text"] += w["text"]
        else:
            turns.append(
                {
                    "start": round(w["start"], 2),
                    "end": round(w["end"], 2),
                    "speaker": label,
                    "_text": w["text"],
                }
            )
    segments = [
        {"start": t["start"], "end": t["end"], "speaker": t["speaker"], "text": t["_text"].strip()}
        for t in turns
    ]
    return segments, len(order)


def _diarized_transcribe(
    audio_path: str, num_speakers: int | None, language: str | None
) -> dict[str, Any]:
    """Parakeet transcript + Sortformer diarization, merged at word level.

    The transcript is always complete. If diarization is skipped (file too long) or
    fails, everything is returned as a single speaker with a ``warning``.
    Returns {text, language, duration, speaker_count, segments, diarize_s, warning?}.
    """
    audio_duration = _audio_seconds(audio_path)
    segment_asr = PARAKEET_CHUNK_S < audio_duration <= DIARIZE_MAX_S
    text = ""
    words: list[dict[str, Any]] = []
    duration = 0.0
    diar: list[dict[str, Any]] = []
    diarize_s = 0.0
    warning: str | None = None
    if audio_duration > DIARIZE_MAX_S:
        text, words, duration = _parakeet_words(audio_path)
        warning = (
            f"audio is {audio_duration / 60:.0f} min — past the {DIARIZE_MAX_S / 60:.0f} min "
            f"single-pass diarization ceiling; transcript returned without speaker labels"
        )
        logger.warning("diarization skipped: %s", warning)
    else:
        if not segment_asr:
            text, words, duration = _parakeet_words(audio_path)
        t0 = time.time()
        try:
            diar = _diarize(audio_path)
            diarize_s = round(time.time() - t0, 2)
        except Exception as e:  # noqa: BLE001 — any diarizer failure degrades gracefully
            warning = (
                f"speaker diarization failed ({e}); transcript returned without speaker labels"
            )
            logger.warning("diarization failed: %s", e, exc_info=True)

        if segment_asr:
            if diar:
                try:
                    text, words, duration = _parakeet_words_by_turn(audio_path, diar)
                except Exception as e:  # noqa: BLE001 — keep the complete transcript fallback
                    warning = f"speech-turn segmentation failed ({e}); full-file transcript used"
                    logger.warning("speech-turn segmentation failed: %s", e, exc_info=True)
                    text, words, duration = _parakeet_words(audio_path)
            else:
                text, words, duration = _parakeet_words(audio_path)

    segments, speaker_count = _merge_words_and_speakers(words, diar, num_speakers)
    if not diar and segments:
        speaker_count = 1

    out: dict[str, Any] = {
        "text": text,
        "language": language or "en",
        "duration": duration,
        "speaker_count": speaker_count,
        "segments": segments,
        "diarize_s": diarize_s,
    }
    if warning:
        out["warning"] = warning
    return out


def _format_markdown(
    segments: list[dict[str, Any]], meta: dict[str, Any], source_name: str = "audio"
) -> str:
    """Render transcript segments as markdown. Speaker labels are emitted when a
    segment carries a ``speaker`` key (diarized path); otherwise it is a plain
    timestamped transcript."""
    lines = [
        f"# Transcript: {source_name}",
        "",
        f"- **Duration**: {meta['duration']:.1f}s",
        f"- **Language**: {meta['language']}",
    ]
    if meta.get("speaker_count") is not None:
        lines.append(f"- **Speakers**: {meta['speaker_count']}")
    lines += [
        f"- **Generated**: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "---",
        "",
    ]
    for seg in segments:
        ts = f"[{int(seg['start']) // 60:02d}:{int(seg['start']) % 60:02d}]"
        lines.append(f"**{seg['speaker']}** {ts}" if seg.get("speaker") else ts)
        lines.append(seg["text"])
        lines.append("")
    return "\n".join(lines)


def _write_docx(
    segments: list[dict[str, Any]], meta: dict[str, Any], source_name: str, path: Path
) -> bool:
    """Write the transcript as a Word document. Returns False and writes nothing
    if python-docx is unavailable — the JSON and Markdown sidecars still stand."""
    try:
        from docx import Document
        from docx.shared import Pt
    except ImportError:
        logger.warning("python-docx not installed — skipping .docx sidecar")
        return False

    doc = Document()
    doc.add_heading(f"Transcript: {source_name}", level=1)
    meta_bits = [f"Duration: {meta['duration']:.1f}s", f"Language: {meta['language']}"]
    if meta.get("speaker_count") is not None:
        meta_bits.append(f"Speakers: {meta['speaker_count']}")
    meta_bits.append(f"Generated: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    doc.add_paragraph().add_run("  ·  ".join(meta_bits)).italic = True

    for seg in segments:
        ts = f"[{int(seg['start']) // 60:02d}:{int(seg['start']) % 60:02d}]"
        para = doc.add_paragraph()
        label = para.add_run((f"{seg['speaker']} {ts}" if seg.get("speaker") else ts) + "  ")
        label.bold = True
        label.font.size = Pt(9)
        para.add_run(seg["text"])

    doc.save(str(path))
    return True


def _publish_sidecars(
    result: dict[str, Any], json_path: Path, md_path: Path, docx_path: Path | None
) -> None:
    """Replace host-local sidecar URLs with OWUI download links — the host's
    own :8924/files URL is not reachable from the user's browser."""
    for url_key, path in (("json_url", json_path), ("md_url", md_path), ("docx_url", docx_path)):
        if path is None:
            continue
        pub = publish_file_sync(path)
        if pub.get("url"):
            result[url_key] = pub["url"]
        else:
            result["warning"] = (
                f"{result.get('warning', '')} ({path.name} not published: {pub.get('error')})".strip()
            )


def _persist_transcript(
    segments: list[dict[str, Any]], meta: dict[str, Any], source_name: str
) -> dict[str, Any]:
    """Write JSON + Markdown + Word sidecars into the shared workspace and return
    the paths, download URLs and rendered markdown. Both the plain and the
    diarized paths route through here so every transcript yields the same three
    artifacts."""
    scope = eval_scope.EVAL_SCOPE.get()
    if scope:  # a WFE row writes only inside its own namespace
        out_dir = eval_scope.run_root(get_workspace_root(), scope) / "out"
        out_dir.mkdir(exist_ok=True)
    else:
        out_dir = get_generated_dir("transcripts")
    uid = uuid.uuid4().hex[:12]
    json_path = out_dir / f"transcript_{uid}.json"
    md_path = out_dir / f"transcript_{uid}.md"
    docx_path = out_dir / f"transcript_{uid}.docx"

    json_path.write_text(
        json.dumps({**meta, "segments": segments, "source": source_name}, indent=2)
    )
    markdown = _format_markdown(segments, meta, source_name)
    md_path.write_text(markdown)
    docx_written = _write_docx(segments, meta, source_name, docx_path)

    result = {
        **meta,
        "segments": segments,
        "markdown": markdown,
        "json_path": str(json_path),
        "md_path": str(md_path),
        "json_url": f"http://host.docker.internal:{PORT}/files/{json_path.name}",
        "md_url": f"http://host.docker.internal:{PORT}/files/{md_path.name}",
    }
    if docx_written:
        result["docx_path"] = str(docx_path)
        result["docx_url"] = f"http://host.docker.internal:{PORT}/files/{docx_path.name}"
    else:
        result["warning"] = (
            f"{meta.get('warning', '')} (.docx sidecar skipped: python-docx unavailable)".strip()
        )
    if not scope:  # a WFE row never publishes into the live OWUI file store
        _publish_sidecars(result, json_path, md_path, docx_path if docx_written else None)
    if scope:
        for written in (json_path, md_path, *([docx_path] if docx_written else [])):
            eval_scope.receipt(get_workspace_root(), scope, "transcribe", written)
    return result


def _run_pipeline(
    audio_path: str,
    language: str | None,
    num_speakers: int | None,
    source_name: str = "audio",
) -> dict[str, Any]:
    """Synchronous diarized pipeline (Parakeet + Sortformer). Caller wraps in asyncio.to_thread."""
    t0 = time.time()
    with _decoded_audio_path(audio_path) as decoded_path:
        diarized = _diarized_transcribe(decoded_path, num_speakers, language)
    total_s = round(time.time() - t0, 2)
    diarize_s = diarized.get("diarize_s", 0.0)

    meta = {
        "text": diarized["text"],
        "language": diarized["language"],
        "duration": diarized["duration"],
        "speaker_count": diarized["speaker_count"],
        "timing": {
            "transcribe_s": round(total_s - diarize_s, 2),
            "diarize_s": diarize_s,
            "total_s": total_s,
        },
    }
    if diarized.get("warning"):
        meta["warning"] = diarized["warning"]
    return _persist_transcript(diarized["segments"], meta, source_name)


def _run_plain_pipeline(
    audio_path: str,
    language: str | None,
    source_name: str = "audio",
) -> dict[str, Any]:
    """Synchronous plain pipeline (Parakeet, no diarization). Persists the same
    three sidecars as the diarized path. Caller wraps in asyncio.to_thread."""
    t0 = time.time()
    tr = _transcribe(audio_path, language)
    meta = {
        "text": tr["text"],
        "language": tr["language"],
        "duration": tr["duration"],
        "timing": {"transcribe_s": round(time.time() - t0, 2)},
    }
    return _persist_transcript(tr["segments"], meta, source_name)


def _run_pipeline_and_release(
    audio_path: str,
    language: str | None,
    num_speakers: int | None,
    source_name: str = "audio",
) -> dict[str, Any]:
    """Diarized pipeline on this worker, then release its MLX stream cache."""
    try:
        return _run_pipeline(audio_path, language, num_speakers, source_name)
    finally:
        gc.collect()
        mlx_cache.release_cache(logger)


def _run_plain_pipeline_and_release(
    audio_path: str,
    language: str | None,
    source_name: str = "audio",
) -> dict[str, Any]:
    """Plain pipeline on this worker, then release its MLX stream cache."""
    try:
        return _run_plain_pipeline(audio_path, language, source_name)
    finally:
        gc.collect()
        mlx_cache.release_cache(logger)


def _transcribe_and_release(audio_path: str, language: str | None) -> dict[str, Any]:
    """Plain ASR on this worker with no sidecars (the OpenAI STT endpoint's path)."""
    try:
        return _transcribe(audio_path, language)
    finally:
        gc.collect()
        mlx_cache.release_cache(logger)


_AUDIO_EXTENSIONS = {
    ".mp3",
    ".wav",
    ".m4a",
    ".ogg",
    ".opus",
    ".flac",
    ".webm",
    ".aac",
    ".mp4",
}
_PLACEHOLDER_RE = re.compile(r"^[<\[{].*[>\]}]$")  # matches <file_id>, [filename], {arg}, etc.
_MARKDOWN_LINK_RE = re.compile(r"\[[^\]]+\]\((https?://[^)\s]+)\)")


def _unwrap_audio_link(file: str) -> str:
    """Extract a URL from a chat markdown link or angle-bracket wrapper."""
    reference = file.strip()
    match = _MARKDOWN_LINK_RE.search(reference)
    if match:
        return match.group(1)
    if reference.startswith("<") and reference.endswith(">"):
        return reference[1:-1]
    return reference


def _generated_audio_path(reference: str) -> Path | None:
    parsed = urlsplit(reference)
    path_text = unquote(parsed.path if parsed.scheme else reference)
    parts = Path(path_text).parts
    categories: tuple[str, ...] = ("speech", "music")
    for index, part in enumerate(parts[:-1]):
        if part == "generated" and parts[index + 1] in categories:
            categories = (parts[index + 1],)
            break
    name = Path(path_text).name
    if not name or Path(name).suffix.lower() not in _AUDIO_EXTENSIONS:
        return None
    generated = get_workspace_root() / "generated"
    matches = []
    for category in categories:
        folder = generated / category
        candidate = folder / name
        if candidate.is_file() and candidate.resolve().parent == folder.resolve():
            matches.append(candidate.resolve())
    return matches[0] if len(matches) == 1 else None


def _transcription_error(path: Path, error: Exception) -> str:
    audio_format = path.suffix.lower() or "unknown format"
    return f"transcription failed for {path.name!r} ({audio_format}): {error}"


def _resolved_audio(path: Path) -> tuple[Path | None, str]:
    """Drop OWUI's newer JSON sidecar in favor of the audio file beside it."""
    audio = audio_beside(path)
    if audio is None:
        return None, f"audio reference {path.name!r} is not audio"
    return audio, audio.name


def _resolve_audio_link(file: str) -> tuple[Path | None, str] | None:
    parsed = urlsplit(file)
    if parsed.scheme not in {"http", "https"} and not file.startswith("/api/v1/files/"):
        return None
    path = resolve_upload_path(file) or _generated_audio_path(file)
    if path is not None:
        return _resolved_audio(path)
    name = Path(unquote(parsed.path if parsed.scheme else file)).name
    return None, f"audio link does not resolve to a workspace file: {name or 'unknown filename'}"


def _latest_audio_upload() -> Path | None:
    """Return the most recently modified audio file in the uploads directory."""
    uploads = get_uploads_dir()
    candidates = [
        f for f in uploads.iterdir() if f.is_file() and f.suffix.lower() in _AUDIO_EXTENSIONS
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda f: f.stat().st_mtime)


def _resolve_scoped_audio(scope: dict[str, Any], file: str | None) -> tuple[Path | None, str]:
    """A WFE row's input: only its own `in/` fixtures, by bare name or (as with a live
    upload, where the model passes no reference) the newest audio file there. No fallback
    to the shared uploads directory."""
    in_dir = eval_scope.run_root(get_workspace_root(), scope) / "in"
    if file is None or _PLACEHOLDER_RE.match(file.strip()):
        found = [f for f in in_dir.glob("*") if f.suffix.lower() in _AUDIO_EXTENSIONS]
        if not found:
            return (
                None,
                "no audio file found in uploads directory — please upload an audio file first",
            )
        p = max(found, key=lambda f: f.stat().st_mtime)
        return p, p.name
    if not file.strip():
        return None, f"file not found: {file!r}"
    p = eval_scope.confine(get_workspace_root(), scope, os.path.basename(file), sub="in")
    if not p.is_file():
        return None, f"file not found: {file!r}"
    return p, p.name


_CONTAINER_WORKSPACE_PREFIX = "/workspace/"


def _absolute_path_candidates(file: str) -> list[Path]:
    """Paths an absolute reference could mean on the host: as given, plus the
    container workspace mount (/workspace/...) rebased on the host workspace
    root — the model quotes the container path it was shown, this server runs
    on the host."""
    candidates = [Path(file).expanduser().resolve()]
    if file.startswith(_CONTAINER_WORKSPACE_PREFIX):
        candidates.append(
            (get_workspace_root() / file[len(_CONTAINER_WORKSPACE_PREFIX) :]).resolve()
        )
    return candidates


def _resolve_audio_input(file: str | None) -> tuple[Path | None, str]:
    """Resolve a tool input to an absolute path.

    Accepts:
      - OWUI file ID (e.g., 'abc-123' or 'abc-123_meeting.mp3')
      - Filename in the uploads directory
      - Portal speech/music download URL or its Markdown download link
      - Absolute path on the host filesystem, or the same file's container
        path (/workspace/uploads/<uuid>_<name>)
      - None (argument omitted) or a template placeholder → auto-detects most recent upload
      - An empty or unknown reference is an error, never the most recent upload

    Returns (path, source_name) or (None, error_message).
    """
    if file is not None:
        file = _unwrap_audio_link(file)
    scope = eval_scope.EVAL_SCOPE.get()
    if scope:
        return _resolve_scoped_audio(scope, file)
    # None/placeholder is the documented "no reference" case; an empty string is an
    # explicit reference that resolved to nothing and must not pick another recording.
    if file is None or _PLACEHOLDER_RE.match(file.strip()):
        p = _latest_audio_upload()
        if p is not None:
            logger.info("Auto-detected most recent audio upload (ext=%s)", p.suffix or "none")
            log_user_content(logger, "mlx-transcribe auto-detected upload", file=p.name)
            return p, p.name
        return None, "no audio file found in uploads directory — please upload an audio file first"
    if not file.strip():
        return None, f"file not found: {file!r}"

    link_resolution = _resolve_audio_link(file)
    if link_resolution is not None:
        return link_resolution

    # Looks like an absolute path. Try it as given, then (for the container
    # mount form) rebased on the host workspace root, then its basename as an
    # upload reference — the same OWUI-container-path pattern the documents
    # MCP's _resolve_input_path uses. Only then is it an error.
    if file.startswith("/") or file.startswith("~"):
        for p in _absolute_path_candidates(file):
            if p.is_file():
                return _resolved_audio(p)
        by_name = resolve_upload_path(os.path.basename(file))
        if by_name is not None:
            return _resolved_audio(by_name)
        return None, f"file not found at path: {file}"

    # Try resolving as an upload reference (id or filename)
    p = resolve_upload_path(file)
    if p is not None:
        return _resolved_audio(p)

    # A named file that does not resolve is an error: transcribing whatever was uploaded last
    # would answer about the wrong audio. Only an omitted/placeholder argument auto-detects.
    return None, f"file not found: {file!r}"


# ── FastAPI app ────────────────────────────────────────────────────────────────

# MCP is defined later (needs the tool functions), then the session manager
# lifespan is wired in here so mounted sub-apps get their task group initialized.
from contextlib import asynccontextmanager  # noqa: E402


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    unloader = asyncio.create_task(_idle_unload_loop()) if MLX_AUDIO_IDLE_UNLOAD_S > 0 else None
    try:
        async with _mcp_session_manager.run():
            yield
    finally:
        if unloader is not None:
            unloader.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await unloader


app = FastAPI(title="Portal 5 MLX Transcribe", version="1.0.0", lifespan=_lifespan)


@app.get("/health")
async def health() -> JSONResponse:
    return JSONResponse(
        {
            "status": "ok",
            "service": "mlx-transcribe",
            "asr_model": PARAKEET_MODEL,
            "asr_available": _model_cached(PARAKEET_MODEL),
            "diarization_model": DIARIZE_MODEL,
            "diarization_available": _model_cached(DIARIZE_MODEL),
            "parakeet_loaded": _parakeet_model is not None,
            "diarizer_loaded": _diarizer_model is not None,
            "loaded_models": _loaded_models(),
            "idle_unload_s": MLX_AUDIO_IDLE_UNLOAD_S,
        }
    )


@app.post("/tools/{tool_name}")
async def invoke_tool(tool_name: str, request: Request) -> JSONResponse:
    """REST dispatch endpoint used by portal-pipeline tool_registry."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    arguments = body.get("arguments", {})
    try:
        scope = eval_scope.parse(body.get("eval")) if isinstance(body, dict) else None
    except eval_scope.ScopeError as e:
        return JSONResponse({"error": f"eval scope: {e}"}, status_code=400)
    token = eval_scope.EVAL_SCOPE.set(scope)
    try:
        return await _dispatch_tool(tool_name, arguments)
    except eval_scope.ScopeError as e:
        return JSONResponse({"error": str(e)}, status_code=403)
    finally:
        eval_scope.EVAL_SCOPE.reset(token)


async def _dispatch_tool(tool_name: str, arguments: dict[str, Any]) -> JSONResponse:
    if tool_name == "transcribe_with_speakers":
        file_arg = arguments.get("file")
        num_speakers = arguments.get("num_speakers")
        language = arguments.get("language")
        path, source_name = _resolve_audio_input(file_arg)
        if path is None:
            return JSONResponse({"error": source_name})
        async with _pipeline_lock:
            try:
                result = await asyncio.to_thread(
                    _run_pipeline_and_release, str(path), language, num_speakers, source_name
                )
                result["engine"] = "parakeet+sortformer"
                return JSONResponse(result)
            except Exception as e:
                logger.error(
                    "invoke_tool transcribe_with_speakers failed (%s)",
                    type(e).__name__,
                    exc_info=True,
                )
                log_user_content(
                    logger,
                    "invoke_tool transcribe_with_speakers failed",
                    path=str(path),
                    error=str(e),
                )
                return JSONResponse({"error": _transcription_error(path, e)}, status_code=500)
    elif tool_name == "transcribe_audio":
        file_arg = arguments.get("file", arguments.get("audio_path"))
        language = arguments.get("language")
        path, source_name = _resolve_audio_input(file_arg)
        if path is None:
            return JSONResponse({"error": source_name})
        async with _pipeline_lock:
            try:
                result = await asyncio.to_thread(
                    _run_plain_pipeline_and_release, str(path), language, source_name
                )
                result["engine"] = "parakeet-tdt-v3"
                return JSONResponse(result)
            except Exception as e:
                logger.error(
                    "invoke_tool transcribe_audio failed (%s)", type(e).__name__, exc_info=True
                )
                log_user_content(
                    logger, "invoke_tool transcribe_audio failed", path=str(path), error=str(e)
                )
                return JSONResponse({"error": _transcription_error(path, e)}, status_code=500)
    else:
        return JSONResponse({"error": f"Unknown tool: {tool_name}"}, status_code=404)


TOOLS_MANIFEST = [
    {
        "name": "transcribe_audio",
        "description": "Fast, accurate transcription (Parakeet-TDT-v3, word-level timestamps, no speaker "
        "labels). Writes JSON + Markdown + Word (.docx) sidecars and returns their "
        "download URLs. Call with no arguments to auto-detect the most recently uploaded "
        "audio file.",
        "parameters": {
            "type": "object",
            "properties": {
                "file": {
                    "type": "string",
                    "description": "Audio file reference: OWUI file ID, "
                    "filename in uploads/, absolute path, or Portal speech/music "
                    "download URL (including a Markdown download link). "
                    "Omit to auto-detect most recent upload; an empty or "
                    "unknown reference is an error.",
                },
                "language": {
                    "type": "string",
                    "description": "ISO language code (e.g. 'en'). Auto-detected if omitted.",
                },
            },
            "required": [],
        },
    },
    {
        "name": "transcribe_with_speakers",
        "description": "Transcribe an audio file and label who is speaking: full transcript (Parakeet) "
        "plus speaker turns (Sortformer diarization), merged at the word level. A "
        "monologue comes back as one speaker; a conversation gets "
        "SPEAKER_00/SPEAKER_01/... per turn. Up to 4 speakers, no HuggingFace token. "
        "Writes JSON + Markdown + Word (.docx) sidecars and returns their download URLs. "
        "Call with no arguments to auto-detect the most recently uploaded audio file.",
        "parameters": {
            "type": "object",
            "properties": {
                "file": {
                    "type": "string",
                    "description": "Audio file reference: OWUI file ID, "
                    "filename in uploads/, absolute path, or Portal speech/music "
                    "download URL (including a Markdown download link). "
                    "Omit to auto-detect most recent upload; an empty or "
                    "unknown reference is an error.",
                },
                "num_speakers": {
                    "type": "integer",
                    "description": "Optional cap on speaker count — "
                    "folds over-segmented speakers "
                    "into the nearest kept one. "
                    "Diarization infers the count when "
                    "omitted.",
                },
                "language": {
                    "type": "string",
                    "description": "ISO language code (e.g. 'en'). Auto-detected if omitted.",
                },
            },
            "required": [],
        },
    },
]


@app.get("/tools")
async def list_tools() -> JSONResponse:
    return JSONResponse({"tools": TOOLS_MANIFEST})


@app.get("/files/{filename}", response_model=None)
async def serve_file(filename: str) -> FileResponse | JSONResponse:
    """Serve generated transcript artifacts for browser download."""
    if "/" in filename or ".." in filename:
        return JSONResponse({"error": "invalid filename"}, status_code=400)
    out_dir = get_generated_dir("transcripts")
    path = out_dir / filename
    if not path.exists():
        return JSONResponse({"error": "not found"}, status_code=404)
    return FileResponse(path)


@app.post("/v1/audio/transcriptions")
async def openai_audio_transcriptions(
    file: UploadFile = File(...),  # noqa: B008
    language: str = Form(default="auto"),  # noqa: B008
) -> JSONResponse:
    """OpenAI-compatible STT — the endpoint behind OWUI's AUDIO_STT_ENGINE=openai.

    Parakeet only (no diarization) and no sidecar writes: OWUI calls this once per
    microphone recording or upload, not once per transcript the user asked for.
    """
    if not _model_cached(PARAKEET_MODEL):
        return JSONResponse(
            {
                "error": (
                    f"ASR model '{PARAKEET_MODEL}' is not in the HuggingFace cache and "
                    "HF_HUB_OFFLINE blocks downloading. Run: ./launch.sh pull-asr-models"
                ),
                "model": PARAKEET_MODEL,
                "reason": "asr_model_not_cached",
            },
            status_code=503,
        )
    tmp_path: str | None = None
    try:
        contents = await file.read()
        suffix = ".wav"
        fname = file.filename or ""
        for ext in [".webm", ".ogg", ".mp4", ".m4a", ".wav", ".mp3", ".flac"]:
            if fname.lower().endswith(ext):
                suffix = ext
                break
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(contents)
            tmp_path = tmp.name
    except Exception as e:
        return JSONResponse({"error": f"upload failed: {e}"}, status_code=400)

    try:
        lang = None if language in ("", "auto") else language
        async with _pipeline_lock:
            result = await asyncio.to_thread(_transcribe_and_release, tmp_path, lang)
    except Exception as e:
        logger.error("OpenAI STT failed: %s", e, exc_info=True)
        return JSONResponse({"error": str(e)}, status_code=500)
    finally:
        if tmp_path:
            with contextlib.suppress(Exception):
                os.unlink(tmp_path)
    return JSONResponse({"text": result.get("text", "")})


@app.post("/v1/audio/transcribe-with-speakers")
async def http_transcribe(
    file: UploadFile = File(...),  # noqa: B008
    language: str = Form(default="auto"),  # noqa: B008
    num_speakers: int | None = Form(default=None),  # noqa: B008
) -> JSONResponse:
    """Direct HTTP entry point (curl, scripts, batch jobs).

    Accepts a multipart upload, processes synchronously, returns JSON.
    For OWUI integration, use the MCP tool instead.
    """
    tmp_path: str | None = None
    try:
        contents = await file.read()
        suffix = ".wav"
        fname = file.filename or ""
        for ext in [".webm", ".ogg", ".mp4", ".m4a", ".wav", ".mp3", ".flac"]:
            if fname.lower().endswith(ext):
                suffix = ext
                break
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(contents)
            tmp_path = tmp.name
    except Exception as e:
        return JSONResponse({"error": f"upload failed: {e}"}, status_code=400)

    try:
        async with _pipeline_lock:
            lang = None if language == "auto" else language
            source_name = file.filename or "upload.wav"
            result = await asyncio.to_thread(
                _run_pipeline_and_release, tmp_path, lang, num_speakers, source_name
            )
        return JSONResponse(result)
    except Exception as e:
        logger.error("Transcription failed: %s", e, exc_info=True)
        return JSONResponse({"error": str(e)}, status_code=500)
    finally:
        if tmp_path:
            with contextlib.suppress(Exception):
                os.unlink(tmp_path)


# ── MCP wrapper ────────────────────────────────────────────────────────────────

from mcp.server import MCPServer

from portal.platform.mcp_host.eval_scope import bind_native_context
from portal.platform.mcp_host.tool_support import align_native_tools  # noqa: E402

mcp = MCPServer("mlx-transcribe")


@mcp.tool(meta={"portal5/timeout_s": TRANSCRIBE_TOOL_TIMEOUT_S})
async def transcribe_audio(file: str | None = None, language: str | None = None) -> dict[str, Any]:
    """
    Fast transcription (Parakeet-TDT-v3, word-level timestamps, no speaker labels).

    Saves JSON + Markdown + Word (.docx) sidecars to the workspace
    generated/transcripts/ directory; the full markdown and the download URLs
    (json_url, md_url, docx_url) are in the response.

    Args:
        file: Audio reference. Omit to auto-detect the most recent upload; otherwise an
              OWUI file ID, a filename in uploads/, an absolute host path, or a Portal
              speech/music download URL or Markdown download link. Unknown references error.
        language: ISO language code (e.g. 'en'). Auto-detected if omitted.
    """
    path, source_name = _resolve_audio_input(file)
    if path is None:
        return {"error": source_name}
    async with _pipeline_lock:
        try:
            result = await asyncio.to_thread(
                _run_plain_pipeline_and_release, str(path), language, source_name
            )
            result["engine"] = "parakeet-tdt-v3"
            result["source"] = source_name
            return result
        except Exception as e:
            logger.error("MCP transcribe_audio failed (%s)", type(e).__name__, exc_info=True)
            log_user_content(logger, "MCP transcribe_audio failed", path=str(path), error=str(e))
            return {"error": _transcription_error(path, e)}


@mcp.tool(meta={"portal5/timeout_s": TRANSCRIBE_TOOL_TIMEOUT_S})
async def transcribe_with_speakers(
    file: str | None = None,
    num_speakers: int | None = None,
    language: str | None = None,
) -> dict[str, Any]:
    """
    Transcribe an audio file and label who is speaking.

    Full transcript via Parakeet-TDT-v3 + speaker turns via Sortformer diarization,
    merged at the word level. A monologue returns one speaker; a conversation
    returns SPEAKER_00/SPEAKER_01/... per turn (up to 4). No HuggingFace token. If
    diarization is skipped (very long file) or fails, the transcript still comes
    back as a single speaker with a ``warning`` — it never truncates.

    Saves JSON + Markdown + Word (.docx) to the workspace generated/transcripts/
    directory; the full markdown and all three download URLs are in the response.

    Args:
        file: Audio file reference. Omit to auto-detect the most recently uploaded
              audio file; an empty or unknown reference returns an error. Otherwise
              accepts:
              - OWUI file ID from a chat attachment (e.g., 'abc-123-def')
              - Filename in the uploads directory (e.g., 'meeting.mp3')
              - Portal speech/music download URL or Markdown download link
              - Absolute path on the host (e.g., '/Users/me/audio.wav')
        num_speakers: Optional cap on the speaker count (folds over-segmented
              speakers into the nearest kept one). Inferred when omitted.
        language: ISO language code (e.g., 'en'). Auto-detected if omitted.

    Returns:
        dict with:
          - text: full transcript (no speaker labels)
          - language, duration, speaker_count
          - segments: list of {start, end, speaker, text}
          - markdown: full speaker-labeled markdown content (ready to display)
          - json_path, md_path, docx_path: workspace file paths
          - json_url, md_url, docx_url: Open WebUI download links (host :8924
            URLs only if publishing fails; see warning)
          - timing: {transcribe_s, diarize_s, total_s}
          - engine: "parakeet+sortformer"
          - warning: present only if diarization was skipped or failed

        On error: {"error": "..."}
    """
    logger.info(
        "transcribe_with_speakers called: has_file=%s num_speakers=%r language=%r",
        bool(file),
        num_speakers,
        language,
    )
    log_user_content(
        logger,
        "transcribe_with_speakers",
        file=file,
        num_speakers=num_speakers,
        language=language,
    )
    path, source_name = _resolve_audio_input(file)
    if path is None:
        logger.warning("file not resolved (has_file=%s)", bool(file))
        log_user_content(logger, "mlx-transcribe unresolved file", file=file, reason=source_name)
        return {"error": source_name}

    async with _pipeline_lock:
        try:
            result = await asyncio.to_thread(
                _run_pipeline_and_release, str(path), language, num_speakers, source_name
            )
            result["engine"] = "parakeet+sortformer"
            return result
        except Exception as e:
            logger.error(
                "MCP transcribe_with_speakers failed (%s)", type(e).__name__, exc_info=True
            )
            log_user_content(
                logger, "MCP transcribe_with_speakers failed", path=str(path), error=str(e)
            )
            return {"error": _transcription_error(path, e)}


# Initialize session manager (must happen after tool definitions, before app start).
# streamable_http_app() lazily creates _session_manager; we surface it so the
# parent lifespan (_lifespan above) can run the task group.
_mcp_sub_app = mcp.streamable_http_app(host=HOST, streamable_http_path="/")
_mcp_session_manager = mcp.session_manager  # noqa: F821 — defined above
app.mount("/mcp", _mcp_sub_app)


# ── Entrypoint ─────────────────────────────────────────────────────────────────


bind_native_context(mcp)
align_native_tools(mcp, TOOLS_MANIFEST)

if __name__ == "__main__":
    mlx_cache.apply_cache_limit("MLX_TRANSCRIBE_CACHE_LIMIT_GB", logger)
    logger.info("Starting mlx-transcribe on %s:%d", HOST, PORT)
    logger.info("ASR: %s", PARAKEET_MODEL)
    logger.info("Diarizer: %s (skipped above %.0f min)", DIARIZE_MODEL, DIARIZE_MAX_S / 60)
    logger.info("Output dir: %s", get_generated_dir("transcripts"))
    logger.info("Models load lazily on first request. No HF token required.")
    uvicorn.run(app, host=HOST, port=PORT, log_level=uvicorn_log_level())
