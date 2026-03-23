from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import requests

RESPONSES_URL = "https://api.openai.com/v1/responses"
TRANSCRIPTIONS_URL = "https://api.openai.com/v1/audio/transcriptions"


class OpenAIPhase6Error(RuntimeError):
    pass


class OpenAIClient:
    def __init__(self, api_key: str | None = None, timeout: int = 180) -> None:
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY", "").strip()
        if not self.api_key:
            raise OpenAIPhase6Error("OPENAI_API_KEY ist nicht gesetzt.")
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"}

    # ------------------------------------------------------------------
    # Structured output judging
    # ------------------------------------------------------------------
    def create_json(
        self,
        *,
        model: str,
        system_prompt: str,
        user_prompt: str,
        schema_name: str,
        schema: dict[str, Any],
        effort: str = "low",
        verbosity: str = "low",
        max_output_tokens: int = 6000,
        poll_seconds: int = 2,
        max_wait_seconds: int = 240,
    ) -> dict[str, Any]:
        payload = {
            "model": model,
            "input": [
                {"role": "system", "content": [{"type": "input_text", "text": system_prompt}]},
                {"role": "user", "content": [{"type": "input_text", "text": user_prompt}]},
            ],
            "reasoning": {"effort": effort},
            "text": {
                "verbosity": verbosity,
                "format": {
                    "type": "json_schema",
                    "name": schema_name,
                    "schema": schema,
                    "strict": True,
                },
            },
            "max_output_tokens": max_output_tokens,
        }
        resp = requests.post(
            RESPONSES_URL,
            headers={**self._headers(), "Content-Type": "application/json"},
            json=payload,
            timeout=self.timeout,
        )
        if not resp.ok:
            raise OpenAIPhase6Error(
                f"OpenAI Responses fehlgeschlagen: HTTP {resp.status_code}\n{resp.text}"
            )

        data = resp.json()
        started = time.time()
        while data.get("status") in {"queued", "in_progress"}:
            if time.time() - started > max_wait_seconds:
                raise OpenAIPhase6Error(f"Responses-Job lief länger als {max_wait_seconds}s.")
            time.sleep(poll_seconds)
            rid = data.get("id")
            follow = requests.get(
                f"{RESPONSES_URL}/{rid}",
                headers=self._headers(),
                timeout=self.timeout,
            )
            if not follow.ok:
                raise OpenAIPhase6Error(
                    f"OpenAI Responses Polling fehlgeschlagen: HTTP {follow.status_code}\n{follow.text}"
                )
            data = follow.json()

        if data.get("status") != "completed":
            raise OpenAIPhase6Error(
                f"Unerwarteter Responses-Status: {data.get('status')}\n{json.dumps(data)[:1200]}"
            )

        for item in data.get("output", []):
            if item.get("type") != "message":
                continue
            for part in item.get("content", []):
                if part.get("type") in {"output_text", "text"} and part.get("text"):
                    return json.loads(part["text"])
        raise OpenAIPhase6Error(
            "Konnte keinen JSON-Text aus der Responses-Antwort extrahieren."
        )

    # ------------------------------------------------------------------
    # Audio helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _detect_audio_format(path: Path) -> str:
        head = path.read_bytes()[:32]
        if len(head) >= 12 and head[4:8] == b"ftyp":
            return "m4a"
        if head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0):
            return "mp3"
        if head.startswith(b"RIFF") and len(head) >= 12 and head[8:12] == b"WAVE":
            return "wav"
        if head.startswith(bytes([0x1A, 0x45, 0xDF, 0xA3])):
            return "webm"
        suf = path.suffix.lower().lstrip(".")
        return suf or "bin"

    @staticmethod
    def _mime_for_format(fmt: str) -> str:
        return {
            "mp3": "audio/mpeg",
            "mp4": "audio/mp4",
            "mpeg": "audio/mpeg",
            "mpga": "audio/mpeg",
            "m4a": "audio/mp4",
            "wav": "audio/wav",
            "webm": "audio/webm",
        }.get(fmt, "application/octet-stream")

    @staticmethod
    def _should_try_transcode(error: Exception) -> bool:
        msg = str(error).lower()
        return "unsupported" in msg or "corrupted" in msg or "invalid_value" in msg

    @staticmethod
    def _ffmpeg_path(tool: str) -> str | None:
        return shutil.which(tool)

    @classmethod
    def _require_ffmpeg(cls) -> None:
        if cls._ffmpeg_path("ffmpeg") is None:
            raise OpenAIPhase6Error(
                "ffmpeg ist nicht verfügbar. Für Audio-Chunking und WAV-Fallback bitte ffmpeg installieren."
            )
        if cls._ffmpeg_path("ffprobe") is None:
            raise OpenAIPhase6Error(
                "ffprobe ist nicht verfügbar. Für Audio-Chunking bitte ffmpeg/ffprobe installieren."
            )

    @classmethod
    def _probe_duration_seconds(cls, path: Path) -> float | None:
        ffprobe = cls._ffmpeg_path("ffprobe")
        if ffprobe is None:
            return None

        # 1) Robuste JSON-Abfrage: format + streams
        cmd_json = [
            ffprobe,
            "-v", "error",
            "-print_format", "json",
            "-show_entries", "format=duration:stream=duration",
            str(path),
        ]
        proc = subprocess.run(cmd_json, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if proc.returncode == 0 and proc.stdout.strip():
            try:
                payload = json.loads(proc.stdout)
                fmt = payload.get("format", {}) if isinstance(payload, dict) else {}
                dur = fmt.get("duration")
                if dur not in (None, "", "N/A"):
                    value = float(dur)
                    if value > 0:
                        return value

                streams = payload.get("streams", []) if isinstance(payload, dict) else []
                best = None
                for s in streams:
                    if not isinstance(s, dict):
                        continue
                    sd = s.get("duration")
                    if sd in (None, "", "N/A"):
                        continue
                    try:
                        val = float(sd)
                    except Exception:
                        continue
                    if val > 0 and (best is None or val > best):
                        best = val
                if best is not None:
                    return best
            except Exception:
                pass

        # 2) Klassische ffprobe-Textabfrage
        cmd_text = [
            ffprobe,
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ]
        proc = subprocess.run(cmd_text, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if proc.returncode == 0:
            try:
                value = float(proc.stdout.strip())
                if value > 0:
                    return value
            except Exception:
                pass

        # 3) Fallback: ffmpeg stderr "Duration: 00:12:34.56"
        ffmpeg = cls._ffmpeg_path("ffmpeg")
        if ffmpeg is None:
            return None

        cmd_ffmpeg = [ffmpeg, "-i", str(path)]
        proc = subprocess.run(cmd_ffmpeg, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        text = proc.stderr or ""
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
        if m:
            hh = int(m.group(1))
            mm = int(m.group(2))
            ss = float(m.group(3))
            return hh * 3600 + mm * 60 + ss

        return None

    @classmethod
    def _transcode_to_wav(cls, src: Path, out_path: Path) -> Path:
        cls._require_ffmpeg()
        cmd = [
            "ffmpeg", "-y",
            "-i", str(src),
            "-ac", "1",
            "-ar", "16000",
            "-c:a", "pcm_s16le",
            str(out_path),
        ]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if proc.returncode != 0 or not out_path.exists():
            raise OpenAIPhase6Error(f"ffmpeg-Transcode fehlgeschlagen.\n{proc.stderr}")
        return out_path

    @classmethod
    def _cut_chunk_to_wav(
        cls,
        src: Path,
        out_path: Path,
        *,
        start_seconds: float,
        duration_seconds: float,
    ) -> Path:
        cls._require_ffmpeg()
        cmd = [
            "ffmpeg", "-y",
            "-ss", f"{start_seconds:.3f}",
            "-t", f"{duration_seconds:.3f}",
            "-i", str(src),
            "-ac", "1",
            "-ar", "16000",
            "-c:a", "pcm_s16le",
            str(out_path),
        ]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if proc.returncode != 0 or not out_path.exists():
            raise OpenAIPhase6Error(f"ffmpeg-Chunking fehlgeschlagen.\n{proc.stderr}")
        return out_path

    def _post_transcription(
        self,
        *,
        file_path: Path,
        upload_name: str,
        mime_type: str,
        model: str,
        language: str,
    ) -> dict[str, Any]:
        with file_path.open("rb") as f:
            resp = requests.post(
                TRANSCRIPTIONS_URL,
                headers=self._headers(),
                data={"model": model, "language": language, "response_format": "json"},
                files={"file": (upload_name, f, mime_type)},
                timeout=max(self.timeout, 600),
            )
        if not resp.ok:
            raise OpenAIPhase6Error(
                f"OpenAI Audio Transcription fehlgeschlagen: HTTP {resp.status_code}\n{resp.text}"
            )
        return resp.json()

    @staticmethod
    def _word_overlap_len(left: str, right: str, max_words: int = 40) -> int:
        left_words = left.split()
        right_words = right.split()
        limit = min(max_words, len(left_words), len(right_words))
        for n in range(limit, 0, -1):
            if [w.lower() for w in left_words[-n:]] == [w.lower() for w in right_words[:n]]:
                return n
        return 0

    @classmethod
    def _merge_chunk_texts(cls, texts: list[str]) -> str:
        merged: list[str] = []
        for idx, text in enumerate([t.strip() for t in texts if t.strip()]):
            if idx == 0:
                merged.append(text)
                continue
            prev = merged[-1]
            overlap = cls._word_overlap_len(prev, text)
            if overlap > 0:
                new_words = text.split()[overlap:]
                if new_words:
                    merged[-1] = prev.rstrip()
                    merged.append(" ".join(new_words))
            else:
                merged.append(text)
        return "\n\n".join(part.strip() for part in merged if part.strip()).strip()

    def _transcribe_single_file(self, *, path: Path, model: str, language: str) -> dict[str, Any]:
        detected = self._detect_audio_format(path)
        upload_name = f"{path.stem}.{detected if detected != 'bin' else 'mp3'}"
        payload = self._post_transcription(
            file_path=path,
            upload_name=upload_name,
            mime_type=self._mime_for_format(detected),
            model=model,
            language=language,
        )
        payload.setdefault("_transcription_meta", {})
        payload["_transcription_meta"].update({
            "source_path": str(path),
            "uploaded_filename": upload_name,
            "detected_format": detected,
            "used_fallback_transcode": False,
            "used_chunking": False,
            "chunk_count": 1,
        })
        return payload

    def _transcribe_with_wav_fallback(self, *, path: Path, model: str, language: str) -> dict[str, Any]:
        temp_dir = Path(tempfile.mkdtemp(prefix="a2m_phase6_audio_fallback_"))
        wav_path = temp_dir / f"{path.stem}.wav"
        try:
            self._transcode_to_wav(path, wav_path)
            payload = self._post_transcription(
                file_path=wav_path,
                upload_name=wav_path.name,
                mime_type="audio/wav",
                model=model,
                language=language,
            )
            payload.setdefault("_transcription_meta", {})
            payload["_transcription_meta"].update({
                "source_path": str(path),
                "uploaded_filename": wav_path.name,
                "detected_format": "wav",
                "used_fallback_transcode": True,
                "used_chunking": False,
                "chunk_count": 1,
            })
            return payload
        finally:
            try:
                wav_path.unlink(missing_ok=True)
                temp_dir.rmdir()
            except Exception:
                pass

    def _transcribe_in_chunks(
        self,
        *,
        path: Path,
        model: str,
        language: str,
        chunk_seconds: int,
        overlap_seconds: int,
    ) -> dict[str, Any]:
        if chunk_seconds <= 0:
            raise OpenAIPhase6Error("audio_chunk_seconds muss > 0 sein.")
        if overlap_seconds < 0 or overlap_seconds >= chunk_seconds:
            raise OpenAIPhase6Error("audio_overlap_seconds muss >= 0 und < audio_chunk_seconds sein.")

        temp_dir = Path(tempfile.mkdtemp(prefix="a2m_phase6_audio_chunks_"))
        chunk_paths: list[Path] = []
        chunk_meta: list[dict[str, Any]] = []
        chunk_texts: list[str] = []

        # Robuster als direkt vom Container zu schneiden:
        # zuerst alles nach WAV transkodieren, dann Dauer bestimmen und chunken.
        working_wav = temp_dir / f"{path.stem}__full.wav"
        try:
            self._transcode_to_wav(path, working_wav)
            duration = self._probe_duration_seconds(working_wav)
            if duration is None:
                raise OpenAIPhase6Error(
                    "Konnte Audiodauer für lokales Chunking nicht bestimmen "
                    "(auch nicht nach Volltranskodierung nach WAV)."
                )

            step = chunk_seconds - overlap_seconds
            start = 0.0
            idx = 0

            while start < duration - 0.25:
                idx += 1
                actual_dur = min(float(chunk_seconds), max(0.25, duration - start))
                chunk_path = temp_dir / f"chunk_{idx:03d}.wav"
                self._cut_chunk_to_wav(
                    working_wav,
                    chunk_path,
                    start_seconds=start,
                    duration_seconds=actual_dur,
                )
                chunk_paths.append(chunk_path)

                payload = self._post_transcription(
                    file_path=chunk_path,
                    upload_name=chunk_path.name,
                    mime_type="audio/wav",
                    model=model,
                    language=language,
                )
                chunk_texts.append(str(payload.get("text", "")).strip())
                chunk_meta.append({
                    "chunk_index": idx,
                    "start_seconds": round(start, 3),
                    "duration_seconds": round(actual_dur, 3),
                    "file": chunk_path.name,
                    "text_length": len(str(payload.get("text", ""))),
                })
                start += step

            merged_text = self._merge_chunk_texts(chunk_texts)
            return {
                "text": merged_text,
                "_transcription_meta": {
                    "source_path": str(path),
                    "uploaded_filename": path.name,
                    "detected_format": self._detect_audio_format(path),
                    "used_fallback_transcode": True,
                    "used_chunking": True,
                    "chunk_count": len(chunk_meta),
                    "audio_duration_seconds": round(duration, 3),
                    "chunk_seconds": chunk_seconds,
                    "overlap_seconds": overlap_seconds,
                    "chunking_source_format": "wav",
                    "chunks": chunk_meta,
                },
            }
        finally:
            for cp in chunk_paths:
                try:
                    cp.unlink(missing_ok=True)
                except Exception:
                    pass
            try:
                working_wav.unlink(missing_ok=True)
            except Exception:
                pass
            try:
                temp_dir.rmdir()
            except Exception:
                pass

    def transcribe_audio(
        self,
        *,
        audio_path: Path,
        model: str = "gpt-4o-mini-transcribe",
        language: str = "en",
        chunk_seconds: int = 300,
        overlap_seconds: int = 2,
        force_chunking: bool = False,
    ) -> dict[str, Any]:
        path = Path(audio_path).expanduser().resolve()
        if not path.exists() or path.stat().st_size <= 0:
            raise OpenAIPhase6Error(f"Audio file missing or empty: {path}")

        file_size = path.stat().st_size
        if file_size > 25 * 1024 * 1024:
            force_chunking = True

        duration = self._probe_duration_seconds(path)
        should_chunk = force_chunking or (duration is not None and duration > float(chunk_seconds))

        if should_chunk:
            return self._transcribe_in_chunks(
                path=path,
                model=model,
                language=language,
                chunk_seconds=chunk_seconds,
                overlap_seconds=overlap_seconds,
            )

        try:
            return self._transcribe_single_file(path=path, model=model, language=language)
        except OpenAIPhase6Error as exc:
            if not self._should_try_transcode(exc):
                raise

        try:
            return self._transcribe_with_wav_fallback(path=path, model=model, language=language)
        except OpenAIPhase6Error:
            # Falls Single-File trotz WAV-Fallback scheitert, versuche Chunking als letzte Stufe
            return self._transcribe_in_chunks(
                path=path,
                model=model,
                language=language,
                chunk_seconds=chunk_seconds,
                overlap_seconds=overlap_seconds,
            )