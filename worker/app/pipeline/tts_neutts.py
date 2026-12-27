import logging
import re
from pathlib import Path
from typing import Optional

import numpy as np
import soundfile as sf

from app.config import settings
from app.pipeline.phonetics import resolve_segment_tts_input

logger = logging.getLogger(__name__)
_tts_engines: dict[str, object] = {}


def get_neutts_engine(model_repo: Optional[str] = None):
    repo = (model_repo or settings.neutts_model).strip()
    if repo in _tts_engines:
        return _tts_engines[repo]

    try:
        from neutts import NeuTTSAir

        logger.info("Loading NeuTTS model=%s on CPU...", repo)
        engine = NeuTTSAir(
            backbone_repo=repo,
            backbone_device="cpu",
            codec_repo="neuphonic/neucodec",
            codec_device="cpu",
        )
        _tts_engines[repo] = engine
        return engine
    except ImportError as exc:
        raise RuntimeError(
            "NeuTTS package is not installed. Install with: pip install git+https://github.com/neuphonic/neutts.git"
        ) from exc


def chunk_text_for_neutts(text: str, max_chars: int = 240) -> list[str]:
    """
    Split long segments into sentence-aware chunks so NeuTTS's 2048-token
    context window (~30s audio including reference prompt) is never exceeded.
    """
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_chars:
        return [cleaned] if cleaned else []

    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    chunks: list[str] = []
    current = ""
    for sent in sentences:
        if not current:
            current = sent
        elif len(current) + 1 + len(sent) <= max_chars:
            current = f"{current} {sent}"
        else:
            chunks.append(current)
            current = sent
    if current:
        chunks.append(current)
    return chunks


def synthesize_segments_with_neutts(
    job_dir: Path,
    speakers: list[dict],
    segments: list[dict],
    neutts_model: Optional[str] = None,
    target_lang: str = "fr",
    pronunciation_lexicon: Optional[dict[str, str]] = None,
) -> list[Path]:
    """
    Clone each speaker's voice using their reference WAV + reference text via NeuTTS,
    and synthesize each translated segment into job_dir/tts/seg_<id>.wav with phonetic normalization.
    """
    tts_dir = job_dir / "tts"
    tts_dir.mkdir(parents=True, exist_ok=True)

    engine = get_neutts_engine(neutts_model)
    speaker_map = {s["id"]: s for s in speakers}
    encoded_refs: dict[str, object] = {}

    for spk_id, spk in speaker_map.items():
        ref_rel: Optional[str] = spk.get("reference_audio_url")
        if not ref_rel:
            continue
        ref_path = job_dir / ref_rel
        if ref_path.exists():
            encoded_refs[spk_id] = engine.encode_reference(str(ref_path))

    output_paths: list[Path] = []
    for seg in segments:
        seg_id = seg["id"]
        spk_id = seg["speaker_id"]
        tts_text, _ = resolve_segment_tts_input(
            seg,
            target_lang=target_lang,
            custom_lexicon=pronunciation_lexicon,
            allow_ipa=False,
        )
        out_path = tts_dir / f"seg_{seg_id:04d}.wav"

        chunks = chunk_text_for_neutts(tts_text)
        if not chunks:
            continue

        ref_codes = encoded_refs.get(spk_id)
        ref_text = speaker_map.get(spk_id, {}).get("reference_text", "")

        audio_parts = []
        for chunk in chunks:
            wav = engine.infer(chunk, ref_codes, ref_text if ref_codes is not None else "")
            audio_parts.append(np.asarray(wav, dtype=np.float32))

        combined = np.concatenate(audio_parts) if len(audio_parts) > 1 else audio_parts[0]
        sf.write(str(out_path), combined, 24000)
        output_paths.append(out_path)

    return output_paths
