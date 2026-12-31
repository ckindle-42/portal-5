"""
TTS MCP Server — Portal 5

Persona-facing TTS tools (speak, clone_voice, register_voice, list_voices). Runs in Docker
and cannot run MLX, so it proxies to the host mlx-speech.py server (:8918 — Chatterbox clone,
trainer profiles, Kokoro narration), the same host hop OWUI's built-in TTS uses. As of
TASK_SPEECH_CHATTERBOX_CLONE_REPLACE the prior kokoro-onnx local backend and the
never-functional fish-speech clone path are removed.

Start with: python -m portal.modules.media.tools.tts_mcp
"""

from __future__ import annotations

import base64
import contextlib
import json
import logging
import os
import re
import secrets
import urllib.parse
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, cast

import httpx
from mcp.server import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from portal.platform.mcp_host.eval_scope import bind_native_context
from portal.platform.mcp_host.owui_files import publish_file
from portal.platform.mcp_host.workspace import (
    get_generated_dir,
    get_uploads_dir,
    resolve_upload_path,
)

logger = logging.getLogger(__name__)
port = int(os.getenv("TTS_MCP_PORT", "8916"))
mcp = MCPServer("tts-generation")

# MCPServer.custom_route() has no return annotation upstream (mcp SDK), so mypy
# sees its decorator result as Any and flags every routed handler with
# untyped-decorator. Bind the concrete decorator type once so handlers keep
# their annotations.
_route: Callable[
    ...,
    Callable[[Callable[..., Awaitable[Response]]], Callable[..., Awaitable[Response]]],
] = mcp.custom_route

SPEECH_URL = os.getenv("MLX_SPEECH_URL", "http://host.docker.internal:8918").rstrip("/")
# TTS is a non-streaming proxy: the host returns one WAV after synthesis. Keep
# an explicit external safety ceiling, with enough room for long narration.
HTTP_TIMEOUT = float(os.getenv("TTS_PROXY_TIMEOUT", "900"))
_AUDIO_EXTS = (".wav", ".flac", ".ogg", ".mp3", ".m4a", ".aac", ".webm", ".aiff", ".aif")


async def _save_speech(content: bytes, voice: str) -> dict[str, Any]:
    """Write the WAV locally and publish it through Open WebUI.

    Returns the publish result — ``{"id", "filename", "url"}`` or ``{"error"}``.
    """
    slug = re.sub(r"[^a-z0-9]+", "-", voice.lower()).strip("-") or "voice"
    path = get_generated_dir("speech") / f"speak_{slug}_{secrets.token_hex(16)}.wav"
    path.write_bytes(content)
    return await publish_file(path)


def _audio_sibling(hit: Path) -> Path | None:
    """OWUI's STT pre-processing writes a <uuid>_<name>.json sidecar next to the
    upload, newer than the audio — a uuid-prefix reference can resolve to it.
    Prefer the audio file of the same stem."""
    cands = [
        p
        for p in hit.parent.glob(f"{hit.stem}.*")
        if p.is_file() and p.suffix.lower() in _AUDIO_EXTS
    ]
    return max(cands, key=lambda p: p.stat().st_mtime) if cands else None


def _reference_transcript(ref: Path) -> str:
    """Transcript OWUI's STT pre-processing cached beside an uploaded audio file, or ''."""
    stem = ref.stem
    bases = {stem, stem.removesuffix("_converted")}
    cands = sorted(
        {ref.parent / f"{base}{suffix}.json" for base in bases for suffix in ("", "_converted")},
        key=lambda p: p.stat().st_mtime if p.exists() else 0.0,
        reverse=True,
    )
    for path in cands:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        text = data.get("text") if isinstance(data, dict) else None
        if isinstance(text, str) and text.strip():
            return text.strip()
    return ""


def _resolve_reference(reference_audio: str) -> Path | None:
    """Resolve a reference-audio argument to a container-visible file.

    Accepts an OWUI file id / stored name / original filename (looked up in the
    shared workspace uploads dir), a container path, or "" to pick the most
    recent upload. Returns None if nothing resolves — the caller then passes the
    raw string through for the host to resolve (a host-visible path from the CLI).
    """
    if reference_audio:
        hit = resolve_upload_path(reference_audio)
        if hit and hit.is_file():
            if hit.suffix.lower() in _AUDIO_EXTS:
                return hit
            return _audio_sibling(hit)
        p = Path(reference_audio)
        if p.is_file():
            return p
        return None
    try:
        uploads = get_uploads_dir()
    except Exception:
        return None
    cands = [p for p in uploads.iterdir() if p.is_file() and p.suffix.lower() in _AUDIO_EXTS]
    return max(cands, key=lambda p: p.stat().st_mtime) if cands else None


async def _post_register(
    name: str, ref: Path | None, raw: str, reference_text: str
) -> dict[str, Any]:
    """POST a profile registration to the host — audio bytes if we resolved a
    readable file, else the raw path string for the host to resolve."""
    payload: dict[str, Any] = {"name": name, "reference_text": reference_text}
    if ref is not None:
        payload["reference_audio_b64"] = base64.b64encode(ref.read_bytes()).decode()
        payload["reference_audio_name"] = ref.name
    else:
        payload["reference_audio"] = raw
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
            r = await client.post(f"{SPEECH_URL}/v1/voices", json=payload)
            return cast(dict[str, Any], r.json())
    except httpx.TimeoutException as e:
        logger.warning(
            "TTS voice registration timed out (configured external safety ceiling %.0fs): %s",
            HTTP_TIMEOUT,
            e,
        )
        return {"error": f"host voice registration timed out after {HTTP_TIMEOUT:.0f}s"}
    except Exception as e:
        return {"error": f"host speech server unreachable at {SPEECH_URL}: {e}"}


async def _speech_speak(text: str, voice: str) -> dict[str, Any]:
    """POST /v1/audio/speech; the endpoint returns raw WAV on success, JSON on error."""
    url = f"{SPEECH_URL}/v1/audio/speech"
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
            r = await client.post(url, json={"input": text, "voice": voice})
    except httpx.TimeoutException as e:
        logger.warning(
            "TTS synthesis timed out (configured external safety ceiling %.0fs): %s",
            HTTP_TIMEOUT,
            e,
        )
        return {"error": f"host speech synthesis timed out after {HTTP_TIMEOUT:.0f}s"}
    except Exception as e:
        return {"error": f"host speech server unreachable at {SPEECH_URL}: {e}"}
    if r.status_code == 200 and not r.headers.get("content-type", "").startswith(
        "application/json"
    ):
        resolved_voice = urllib.parse.unquote(r.headers.get("x-resolved-voice", "")) or voice
        published = await _save_speech(r.content, resolved_voice)
        if "error" in published:
            return published
        url = published["url"]
        verify = r.headers.get("x-clone-verify", "")
        heard = urllib.parse.unquote(r.headers.get("x-clone-heard", ""))
        if verify == "unverified":
            detail = f' (heard: "{heard}")' if heard else ""
            return {
                "status": "unverified",
                "verified": False,
                "voice": resolved_voice,
                "filename": published["filename"],
                "download_url": url,
                "audio_bytes": len(r.content),
                "heard": heard,
                "message": (
                    f"Spoke {len(text)} chars with '{resolved_voice}', but verification was unsure"
                    f"{detail}. Listen before using. [Download audio]({url})"
                ),
            }
        return {
            "status": "success",
            "voice": resolved_voice,
            "filename": published["filename"],
            "download_url": url,
            "audio_bytes": len(r.content),
            "message": f"Spoke {len(text)} chars with '{resolved_voice}'. [Download audio]({url})",
        }
    if r.headers.get("content-type", "").startswith("application/json"):
        return cast(dict[str, Any], r.json())
    return {"error": f"speech server {r.status_code}: {r.text[:200]}"}


@_route("/health", methods=["GET"])
async def health_check(request: Request) -> JSONResponse:
    reachable, detail = False, ""
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(f"{SPEECH_URL}/health")
            reachable = r.status_code == 200
            detail = r.text[:200]
    except Exception as e:
        detail = str(e)
    return JSONResponse(
        {
            "status": "ok",
            "service": "tts-mcp",
            "backend": "proxy:mlx-speech",
            "speech_backend_reachable": reachable,
            "detail": detail,
        }
    )


@_route("/v1/audio/speech", methods=["POST"])
async def openai_audio_speech(request: Request) -> Response:
    """OpenAI-compatible TTS — proxies to the host mlx-speech.py server (:8918)."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    text = body.get("input", body.get("text", ""))
    voice = body.get("voice", "af_heart")
    if not text:
        return JSONResponse({"error": "No input text provided"}, status_code=400)
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
            r = await client.post(
                f"{SPEECH_URL}/v1/audio/speech", json={"input": text, "voice": voice}
            )
    except Exception as e:
        return JSONResponse(
            {"error": f"host speech server unreachable at {SPEECH_URL}: {e}"}, status_code=503
        )
    if r.status_code == 200 and not r.headers.get("content-type", "").startswith(
        "application/json"
    ):
        headers = {"Content-Disposition": "attachment; filename=speech.wav"}
        for key in ("x-clone-verify", "x-clone-heard", "x-resolved-voice"):
            if key in r.headers:
                headers[key] = r.headers[key]
        return Response(
            content=r.content,
            media_type="audio/wav",
            headers=headers,
        )
    payload = (
        r.json()
        if r.headers.get("content-type", "").startswith("application/json")
        else {"error": f"speech server {r.status_code}: {r.text[:200]}"}
    )
    return JSONResponse(payload, status_code=r.status_code if r.status_code >= 400 else 503)


@_route("/v1/models", methods=["GET"])
async def openai_models(request: Request) -> JSONResponse:
    """OpenAI-compatible models list — proxies to the host mlx-speech.py server (:8918)."""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(f"{SPEECH_URL}/v1/models")
            if r.status_code == 200:
                return JSONResponse(r.json())
    except Exception:
        pass
    return JSONResponse({"object": "list", "data": []})


@mcp.tool(meta={"portal5/timeout_s": int(HTTP_TIMEOUT)})
async def speak(text: str, voice: str = "af_heart") -> dict[str, Any]:
    """
    Convert text to speech via the host MLX speech server. Returns a download_url
    for the generated .wav — surface it to the user as the Markdown link in `message`.

    Args:
        text: The text to speak.
        voice: A Kokoro voice (af_heart, am_adam, ...), a Qwen3 speaker (Chelsie, Ryan, ...),
               "trainer" (no name) for the user's saved voice when they did not name one,
               "trainer:<name>" for a named saved voice, "design:<description>", or
               "clone:/path/to/ref.wav". Never invent a profile name the user did not give.
    """
    if not text.strip():
        return {"error": "text is required"}
    return await _speech_speak(text, voice)


@mcp.tool(meta={"portal5/timeout_s": int(HTTP_TIMEOUT)})
async def clone_voice(
    reference_audio: str = "", text: str = "", reference_text: str = ""
) -> dict[str, Any]:
    """Clone and speak a reference voice; a blank reference_text uses the upload's stored transcript."""
    if not text.strip():
        return {"error": "text is required"}
    ref = _resolve_reference(reference_audio)
    if ref is None and not reference_audio:
        return {"error": "No reference audio — upload a clip or pass reference_audio."}
    if ref is None:
        # Host-visible path (CLI/direct): let the host clone from it directly.
        return await _speech_speak(text, f"clone:{reference_audio}")

    if not reference_text.strip():
        reference_text = _reference_transcript(ref)
    ephemeral = f"oneoff-{secrets.token_hex(4)}"
    reg = await _post_register(ephemeral, ref, "", reference_text)
    if reg.get("status") != "success":
        return reg
    try:
        return await _speech_speak(text, f"trainer:{ephemeral}")
    finally:
        with contextlib.suppress(Exception):
            async with httpx.AsyncClient(timeout=10) as client:
                await client.delete(f"{SPEECH_URL}/v1/voices/{ephemeral}")


@mcp.tool()
async def register_voice(
    name: str, reference_audio: str = "", reference_text: str = ""
) -> dict[str, Any]:
    """
    Register a persisted trainer-voice profile so training sessions can be narrated in that
    voice. Register once; then speak(voice="trainer:<name>") in any later session.

    Args:
        name: Short profile name (lowercase letters, digits, _ or -).
        reference_audio: The trainer's uploaded reference clip — an OWUI file id, its
            filename, or a path. Leave empty to use the most recently uploaded audio.
            10-15s of clean continuous speech works best.
        reference_text: Exact transcript of the reference clip (improves fidelity).
    """
    if not name:
        return {"error": "name is required"}
    ref = _resolve_reference(reference_audio)
    if ref is None and not reference_audio:
        return {"error": "No reference audio — upload a clip or pass reference_audio."}
    return await _post_register(name, ref, reference_audio, reference_text)


@mcp.tool()
async def list_voices() -> dict[str, Any]:
    """List built-in voices and registered trainer-voice profiles."""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(f"{SPEECH_URL}/v1/voices")
            return r.json() if r.status_code == 200 else {"error": f"speech server {r.status_code}"}
    except Exception as e:
        return {"error": f"host speech server unreachable at {SPEECH_URL}: {e}"}


bind_native_context(mcp)

if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=port)
