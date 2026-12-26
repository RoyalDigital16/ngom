import subprocess
from pathlib import Path
from typing import Optional

import numpy as np
import pyrubberband as pyrb
import soundfile as sf

from app.config import settings


def apply_fade(audio: np.ndarray, sr: int, fade_ms: float = 20.0) -> np.ndarray:
    """
    Apply smooth linear fade-in and fade-out (default 20 ms) to prevent clicks/pops
    when placing segments or overlapping multiple speakers.
    """
    if len(audio) == 0:
        return audio
    fade_samples = min(int((fade_ms / 1000.0) * sr), len(audio) // 2)
    if fade_samples <= 1:
        return audio

    out = audio.astype(np.float32, copy=True)
    fade_in = np.linspace(0.0, 1.0, fade_samples, dtype=np.float32)
    fade_out = np.linspace(1.0, 0.0, fade_samples, dtype=np.float32)
    out[:fade_samples] *= fade_in
    out[-fade_samples:] *= fade_out
    return out


def time_stretch_and_mix(
    job_dir: Path,
    original_video: Path,
    accompaniment_wav: Path,
    segments: list[dict],
    max_speedup_ratio: Optional[float] = None,
    ducking_db: Optional[float] = None,
) -> tuple[Path, Path, Path, list[dict]]:
    """
    1. Align each synthesized TTS segment to its [start, end] timecode.
    2. If the synthesized audio is longer than the slot, apply pitch-preserving
       time-stretching (pyrubberband), capped at max_speedup_ratio.
    3. Apply 20ms fade-in/out smoothing and mix multi-speaker segments cleanly.
    4. Mix the dubbed vocal track with the Demucs accompaniment (music/SFX) using ducking.
    5. Mux the final mixed audio back onto the original video with ffmpeg.
    6. Export translated .srt subtitles.
    Returns: (dubbed_video_path, mixed_wav_path, srt_path, updated_segments)
    """
    tts_dir = job_dir / "tts"
    bg_audio, bg_sr = sf.read(str(accompaniment_wav))
    if bg_audio.ndim == 1:
        bg_audio = np.stack([bg_audio, bg_audio], axis=1)

    effective_max_speed = (
        max_speedup_ratio if max_speedup_ratio is not None else settings.max_speedup_ratio
    )
    effective_ducking_db = ducking_db if ducking_db is not None else settings.ducking_db

    total_samples = len(bg_audio)
    dubbed_vocals = np.zeros(total_samples, dtype=np.float32)
    duck_mask = np.ones(total_samples, dtype=np.float32)
    duck_gain = 10.0 ** (effective_ducking_db / 20.0)

    for idx, seg in enumerate(segments):
        seg_id = seg["id"]
        seg_wav_path = tts_dir / f"seg_{seg_id:04d}.wav"
        if not seg_wav_path.exists():
            seg["speed_ratio"] = 1.0
            continue

        audio, sr = sf.read(str(seg_wav_path))
        if audio.ndim > 1:
            audio = np.mean(audio, axis=1)

        if sr != bg_sr:
            resampled_path = tts_dir / f"seg_{seg_id:04d}_resamp.wav"
            subprocess.run(
                ["ffmpeg", "-y", "-i", str(seg_wav_path), "-ar", str(bg_sr), str(resampled_path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )
            audio, sr = sf.read(str(resampled_path))
            if audio.ndim > 1:
                audio = np.mean(audio, axis=1)

        slot_duration = max(0.2, seg["end"] - seg["start"])
        next_start = (
            segments[idx + 1]["start"] if idx + 1 < len(segments) else (total_samples / bg_sr)
        )
        available_duration = max(slot_duration, next_start - seg["start"] - 0.05)

        current_duration = len(audio) / bg_sr
        speed_ratio = 1.0

        if current_duration > available_duration:
            needed_ratio = current_duration / available_duration
            speed_ratio = min(needed_ratio, effective_max_speed)
            audio = pyrb.time_stretch(audio, bg_sr, speed_ratio)

        audio = apply_fade(audio, bg_sr, fade_ms=20.0)
        seg["speed_ratio"] = round(speed_ratio, 2)

        start_sample = max(0, int(seg["start"] * bg_sr))
        end_sample = min(total_samples, start_sample + len(audio))
        write_len = end_sample - start_sample
        if write_len > 0:
            dubbed_vocals[start_sample:end_sample] += audio[:write_len].astype(np.float32)
            duck_mask[start_sample:end_sample] = np.minimum(
                duck_mask[start_sample:end_sample], duck_gain
            )

    ducked_bg = bg_audio * duck_mask[:, np.newaxis]
    mixed = ducked_bg + dubbed_vocals[:, np.newaxis]

    peak = np.max(np.abs(mixed))
    if peak > 0.98:
        mixed = mixed * (0.98 / peak)

    mixed_wav = job_dir / "mixed_dub.wav"
    sf.write(str(mixed_wav), mixed, bg_sr)

    dubbed_video = job_dir / "dubbed.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", str(original_video),
            "-i", str(mixed_wav),
            "-c:v", "copy",
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-shortest",
            str(dubbed_video),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )

    srt_path = job_dir / "dubbed.srt"
    _write_srt(srt_path, segments)

    return dubbed_video, mixed_wav, srt_path, segments


def _write_srt(srt_path: Path, segments: list[dict]) -> None:
    lines: list[str] = []
    for i, seg in enumerate(segments, start=1):
        start_ts = _sec_to_srt_time(seg["start"])
        end_ts = _sec_to_srt_time(seg["end"])
        text = seg.get("translated_text") or seg.get("original_text", "")
        lines.append(f"{i}\n{start_ts} --> {end_ts}\n{text}\n")
    srt_path.write_text("\n".join(lines), encoding="utf-8")


def _sec_to_srt_time(sec: float) -> str:
    ms = int(round((sec % 1) * 1000))
    total_s = int(sec)
    s = total_s % 60
    m = (total_s // 60) % 60
    h = total_s // 3600
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
