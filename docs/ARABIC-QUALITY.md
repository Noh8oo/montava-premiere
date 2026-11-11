# Arabic quality batch, 2026-11-01

Four regressions were addressed: caption truncation despite fitting the total character budget, breaking explicit numeric glue, nested overlaps missed by adjacent-only QA, and pysubs2 discarding a digit-only final subtitle line.

`export/srt.py` now measures actual wrapping before grouping words. Word timing is retained where supplied; fallback timing without words remains proportional and approximate. Long unbreakable Arabic/glued tokens may exceed the line cap; they must not be silently mutilated to meet it. The overlap sweep emits one witness for each conflicting later cue, not all overlapping pairs.

`core/subtitle_reader.py` adapts pysubs2 SRT/WebVTT parsing by adding an unknown, removable HTML end marker during parsing only. This prevents its final-line-as-next-index heuristic from deleting a year. The marker and its extra line break are removed; no marker is written to outputs. The adapter is used by the active local subtitle normalization/import path and transcript quality reader. It does not monkey-patch the dependency or claim to replace every other subtitle parser in the repository.

Acquire the fixed public QA set explicitly with `scripts/fetch_arabic_quality_samples.py` (network required). It reuses three attributed FLEURS samples and retrieves nine small SVQ WAVs. All source licenses, references, environment/locale labels and hashes are recorded in the workspace manifest. It executes no dataset repository code.

With the verified FFmpeg environment and QA Python, run `scripts/arabic_quality_smoke.py`, then `scripts/arabic_caption_host_smoke.py`. `--reuse-transcripts` reuses previous local evaluation transcripts when continuing this development smoke; it is not a product checkpoint or a fresh ASR timing measurement. The main smoke measures ASR reference errors and caption round-trips for 12 recordings, then exports three reviewed-cut/native-caption projects from FilmCraft. The host text fixture verifies names and final-year preservation separately from ASR accuracy.

Acceptance and the Arabic report are under task workspace `outputs/Arabic-Quality-2026-11-01`. The final focused regression group passed 334 tests. Twelve source recordings remained unchanged. The 12-item sample is not a statistically representative dialect benchmark; locale labels do not establish colloquial content, and supplied ASR word timestamps are not independent boundary annotations. ASR decoding/model was not improved or replaced in this batch. Human listening, independent boundary labels and stronger recognition on the weak short queries remain open.

Primary references: [Google SVQ](https://huggingface.co/datasets/google/svq), [Unicode UAX #14](https://www.unicode.org/reports/tr14/), and the installed pysubs2 Subrip/WebVTT source. No additional runtime dependency or API spending was introduced.
