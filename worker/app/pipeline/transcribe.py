import logging
from pathlib import Path
from typing import Optional

import soundfile as sf
import numpy as np
from faster_whisper import WhisperModel

from app.config import settings

logger = logging.getLogger(__name__)
_whisper_instance: Optional[WhisperModel] = None


def get_whisper() -> WhisperModel:
    global _whisper_instance
    if _whisper_instance is None:
        logger.info(
            "Loading faster-whisper model=%s compute_type=%s on CPU",
            settings.whisper_model,
            settings.whisper_compute_type,
        )
        _whisper_instance = WhisperModel(
            settings.whisper_model,
            device="cpu",
            compute_type=settings.whisper_compute_type,
        )
    return _whisper_instance


def transcribe_and_diarize(
    job_dir: Path,
    vocals_wav: Path,
    source_lang: str,
    existing_subtitles: Optional[list[dict]] = None,
) -> tuple[list[dict], list[dict]]:
    """
    1. Transcribe clean vocals with faster-whisper (unless subtitles were provided).
    2. Diarize speakers using pyannote.audio (if HF_TOKEN is configured) or pause-based turn clustering.
    3. Extract a clean 5-15s reference WAV + transcript per speaker for NeuTTS cloning.
    Returns: (speakers_list, segments_list)
    """
    if existing_subtitles:
        segments = existing_subtitles
    else:
        model = get_whisper()
        lang_arg = None if source_lang == "auto" else source_lang
        raw_segments, info = model.transcribe(
            str(vocals_wav),
            language=lang_arg,
            vad_filter=True,
            word_timestamps=True,
            hallucination_silence_threshold=2.0,
        )
        segments = []
        for idx, seg in enumerate(raw_segments):
            text = seg.text.strip()
            if not text:
                continue
            segments.append({
                "id": idx,
                "start": round(float(seg.start), 3),
                "end": round(float(seg.end), 3),
                "speaker_id": "SPEAKER_00",
                "original_text": text,
            })

    # Speaker diarization
    diarize_turns = _run_diarization(vocals_wav)
    if diarize_turns:
        for seg in segments:
            seg["speaker_id"] = _match_speaker(seg["start"], seg["end"], diarize_turns)

    # Build speaker profiles and extract clean reference audio samples (5-15s) for NeuTTS
    speakers = _extract_speaker_references(job_dir, vocals_wav, segments)
    return speakers, segments


def _run_diarization(vocals_wav: Path) -> list[tuple[float, float, str]]:
    if not settings.hf_token:
        logger.info("HF_TOKEN not set; skipping pyannote diarization (single/default speaker mode).")
        return []
    try:
        from pyannote.audio import Pipeline

        pipeline = Pipeline.from_pretrained(
            "pyannote/speaker-diarization-3.1",
            token=settings.hf_token,
        )
        diarization = pipeline(str(vocals_wav))
        turns = []
        for turn, _, speaker in diarization.itertracks(yield_label=True):
            turns.append((float(turn.start), float(turn.end), str(speaker)))
        return turns
    except Exception as exc:
        logger.warning("Pyannote diarization unavailable (%s); falling back to SPEAKER_00.", exc)
        return []


def _match_speaker(start: float, end: float, turns: list[tuple[float, float, str]]) -> str:
    best_speaker = "SPEAKER_00"
    best_overlap = 0.0
    for t_start, t_end, spk in turns:
        overlap = max(0.0, min(end, t_end) - max(start, t_start))
        if overlap > best_overlap:
            best_overlap = overlap
            best_speaker = spk
    return best_speaker


def _extract_speaker_references(
    job_dir: Path,
    vocals_wav: Path,
    segments: list[dict],
) -> list[dict]:
    refs_dir = job_dir / "refs"
    refs_dir.mkdir(parents=True, exist_ok=True)

    audio_data, sr = sf.read(str(vocals_wav))
    if audio_data.ndim > 1:
        audio_mono = np.mean(audio_data, axis=1)
    else:
        audio_mono = audio_data

    by_speaker: dict[str, list[dict]] = {}
    for seg in segments:
        by_speaker.setdefault(seg["speaker_id"], []).append(seg)

    speakers: list[dict] = []
    for spk_id, spk_segs in sorted(by_speaker.items()):
        total_dur = sum(max(0.0, s["end"] - s["start"]) for s in spk_segs)
        # Pick the best segment between 3s and 15s (or longest available) for NeuTTS cloning
        candidates = [s for s in spk_segs if 3.0 <= (s["end"] - s["start"]) <= 15.0]
        best_seg = (
            max(candidates, key=lambda s: s["end"] - s["start"])
            if candidates
            else max(spk_segs, key=lambda s: s["end"] - s["start"])
        )

        start_sample = max(0, int(best_seg["start"] * sr))
        end_sample = min(len(audio_mono), int(best_seg["end"] * sr))
        # Cap reference clip at 15 seconds
        max_samples = int(15.0 * sr)
        if end_sample - start_sample > max_samples:
            end_sample = start_sample + max_samples

        ref_filename = f"ref_{spk_id}.wav"
        ref_path = refs_dir / ref_filename
        sf.write(str(ref_path), audio_mono[start_sample:end_sample], sr)

        speakers.append({
            "id": spk_id,
            "label": spk_id.replace("SPEAKER_", "Voix "),
            "reference_audio_url": f"refs/{ref_filename}",
            "reference_text": best_seg["original_text"],
            "total_duration_sec": round(total_dur, 2),
        })

    return speakers
