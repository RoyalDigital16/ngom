import subprocess
from pathlib import Path

import numpy as np
import pyrubberband as pyrb
import soundfile as sf

from app.config import settings


def time_stretch_and_mix(
    job_dir: Path,
    original_video: Path,
    accompaniment_wav: Path,
    segments: list[dict],
) -> tuple[Path, Path, list[dict]]:
    """
    1. Align each synthesized TTS segment to its [start, end] timecode.
    2. If the synthesized audio is longer than the slot, apply pitch-preserving
       time-stretching (pyrubberband), capped at MAX_SPEEDUP_RATIO.
    3. Mix the dubbed vocal track with the Demucs accompaniment (music/SFX) using gentle ducking.
    4. Mux the final mixed audio back onto the original video with ffmpeg.
    5. Export translated .srt subtitles.
    """
    tts_dir = job_dir / "tts"
    bg_audio, bg_sr = sf.read(str(accompaniment_wav))
    if bg_audio.ndim == 1:
        bg_audio = np.stack([bg_audio, bg_audio], axis=1)

    total_samples = len(bg_audio)
    dubbed_vocals = np.zeros(total_samples, dtype=np.float32)
    duck_mask = np.ones(total_samples, dtype=np.float32)
    duck_gain = 10.0 ** (settings.ducking_db / 20.0)

    for idx, seg in enumerate(segments):
        seg_id = seg["id"]
        seg_wav_path = tts_dir / f"seg_{seg_id:04d}.wav"
        if not seg_wav_path.exists():
            seg["speed_ratio"] = 1.0
            continue

        audio, sr = sf.read(str(seg_wav_path))
        if audio.ndim > 1:
            audio = np.mean(audio, axis=1)

        # Resample to match accompaniment sample rate via ffmpeg if needed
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
        # Allow spilling slightly into silence before the next segment
        next_start = segments[idx + 1]["start"] if idx + 1 < len(segments) else (total_samples / bg_sr)
        available_duration = max(slot_duration, next_start - seg["start"] - 0.05)

        current_duration = len(audio) / bg_sr
        speed_ratio = 1.0

        if current_duration > available_duration:
            needed_ratio = current_duration / available_duration
            speed_ratio = min(needed_ratio, settings.max_speedup_ratio)
            audio = pyrb.time_stretch(audio, bg_sr, speed_ratio)

        seg["speed_ratio"] = round(speed_ratio, 2)

        start_sample = max(0, int(seg["start"] * bg_sr))
        end_sample = min(total_samples, start_sample + len(audio))
        write_len = end_sample - start_sample
        if write_len > 0:
            dubbed_vocals[start_sample:end_sample] += audio[:write_len].astype(np.float32)
            duck_mask[start_sample:end_sample] = duck_gain

    # Mix ducked accompaniment + dubbed vocals
    ducked_bg = bg_audio * duck_mask[:, np.newaxis]
    mixed = ducked_bg + dubbed_vocals[:, np.newaxis]

    # Prevent clipping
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

    return dubbed_video, srt_path, segments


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
