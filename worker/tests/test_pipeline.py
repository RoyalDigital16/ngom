import tempfile
import unittest
from pathlib import Path

import numpy as np

from app.pipeline.ingest import _vtt_time_to_sec
from app.pipeline.mix import _sec_to_srt_time, _write_srt, apply_fade
from app.pipeline.translate import _dubbing_prompt
from app.pipeline.tts_neutts import chunk_text_for_neutts


class TestPipelineHelpers(unittest.TestCase):
    def test_vtt_time_parsing(self):
        self.assertAlmostEqual(_vtt_time_to_sec("00:01:02.500"), 62.5)
        self.assertAlmostEqual(_vtt_time_to_sec("02:10.250"), 130.25)

    def test_srt_formatting(self):
        self.assertEqual(_sec_to_srt_time(62.5), "00:01:02,500")
        with tempfile.TemporaryDirectory() as tmp:
            srt_path = Path(tmp) / "out.srt"
            _write_srt(
                srt_path,
                [{"start": 1.0, "end": 3.5, "translated_text": "Bonjour tout le monde"}],
            )
            content = srt_path.read_text(encoding="utf-8")
            self.assertIn("00:00:01,000 --> 00:00:03,500", content)
            self.assertIn("Bonjour tout le monde", content)

    def test_dubbing_prompt_includes_duration_budget(self):
        prompt = _dubbing_prompt("Hello world", "en", "fr", 2.0)
        self.assertIn("2.0 seconds", prompt)
        self.assertIn("28 characters", prompt)

    def test_chunk_text_for_neutts(self):
        short = "Bonjour."
        self.assertEqual(chunk_text_for_neutts(short, max_chars=240), ["Bonjour."])

        long_text = (
            "Première phrase assez longue pour tester le découpage automatique. "
            "Deuxième phrase qui doit être séparée proprement. "
            "Troisième phrase finale."
        )
        chunks = chunk_text_for_neutts(long_text, max_chars=80)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c) <= 80 for c in chunks))

    def test_apply_fade_smoothing(self):
        sr = 24000
        signal = np.ones(sr, dtype=np.float32)  # 1 second constant 1.0
        faded = apply_fade(signal, sr, fade_ms=20.0)
        self.assertAlmostEqual(float(faded[0]), 0.0, places=5)
        self.assertAlmostEqual(float(faded[-1]), 0.0, places=5)
        self.assertAlmostEqual(float(faded[sr // 2]), 1.0, places=5)


if __name__ == "__main__":
    unittest.main()
