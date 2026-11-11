# Optional speech review, transcript metrics and 3D image carousels

Implemented and tested on Windows x64 / Python 3.11 on 2026-10-24. These components are foundations for our implementation. There is no evidence that EditFast uses them.

| Component | Integration | License / source |
|---|---|---|
| JiWER 4.0.0, RapidFuzz 3.14.6 | Compare a transcript with a supplied reference; WER, CER and insert/delete/substitute examples. Optional Arabic normalization always retains strict metrics. | [JiWER Apache-2.0](https://github.com/jitsi/jiwer), [RapidFuzz MIT](https://github.com/rapidfuzz/RapidFuzz) |
| Bundled Silero v5 ONNX | Speech-range preview, followed by a separate reviewed application that validates both plan and source hashes. Exports a new video and source-clip XML. Reuses Faster-Whisper 1.1.1 assets; no new Torch environment or weight download. | [Silero MIT](https://github.com/snakers4/silero-vad), [Faster-Whisper MIT](https://github.com/SYSTRAN/faster-whisper) |
| Three.js 0.186.1 | Ring, Cover Flow and fan layouts; 3–8 images; 1–10 seconds; 24 fps at 640×360 or 960×540. Transparent ProRes 4444 and a saved recipe. Reviewed placement creates a new track in a FilmCraft project copy. | [Three.js MIT](https://github.com/mrdoob/three.js) |

Original inputs remain unchanged. Carousels are rendered overlays, not editable native host 3D objects; video cards and additional layouts are not implemented. Chrome, Node.js and the panel's existing Playwright dependency are required by this local development renderer. It serves only fixed scene files and prepared images over loopback; browser requests to other origins are blocked.

Silero detects speech activity, not important content or speaker identity. The 21-second English speech/music fixture produced six kept ranges totaling 8.818 seconds before frame alignment. A short music onset was also retained: review is necessary. This does not establish Arabic word recall. JiWER does not improve transcription or measure timing, audio quality or correctness of the supplied reference; an empty reference measures insertions and WER can exceed 100%.

## Install / verify

Pass the main editing tool virtualenv Python, with existing Faster-Whisper, NumPy and ONNX Runtime. The installer checks Windows x64 / CPython 3.11 and installs only two hash-pinned wheels with `--no-deps`:

```powershell
./scripts/Install-Polish-Tools.ps1 -Python <editing-venv>/Scripts/python.exe
# Offline alternative after obtaining the official pinned wheels:
./scripts/Install-Polish-Tools.ps1 -Python <editing-venv>/Scripts/python.exe -WheelDirectory <wheel-folder>
./scripts/Install-Polish-Tools.ps1 -Python <editing-venv>/Scripts/python.exe -CheckOnly
```

`third_party/polish-tools-sources.json` records official URLs, exact versions and hashes. `scripts/fetch_polish_dependencies.py` is the explicit dependency acquisition step; inference does not call it. Bundled Three.js files and existing Silero ONNX files are hash-verified before use. License texts are in `third_party/licenses/` and `third_party/threejs/LICENSE`.

## Deferred candidates

WhisperX 3.8.6 was not installed: its published requirements include `huggingface-hub<1.0.0`, `faster-whisper>=1.2.0`, `torch~=2.8.0` and additional heavy dependencies. These conflict with the project's `huggingface-hub>=1.26` security floor and the tested local environment. A separately evaluated compatible environment would be needed; no security-floor downgrade was made. [Official metadata](https://pypi.org/pypi/whisperx/3.8.6/json).

MOSS-SoundEffect and SAM2 remain research candidates. No weights were downloaded or runtime activated in this integration. Stable-ts and noncommercial-weight candidates were not added.

## Verification

`tests/test_polish_tools.py` covers known errors, Arabic normalization, empty references, format limits, changed source/plan rejection, invalid VAD ranges, request bounds, asset hashes, CSRF and integer-versus-NTSC frame rates. `tests/test_polish_tools_ui.cjs` runs Chromium against the shared controller and checks payloads, reviewed application and stale-source rejection.

`scripts/polish_tools_smoke.py` performs real ONNX inference and applies cuts, imports original clip ranges with FilmCraft's public CLI, verifies their source timing, exports and decodes the native project, renders all three Three.js layouts, places them on new tracks, exports from FilmCraft, and checks visible cards against the preserved background. Native source files are checked unchanged. The 24/30 fps interchange misclassification discovered during this test was corrected; fractional NTSC rates retain their multiplier.

## Arabic polish — 2026-10-30

Speech-cut preview now accepts optional `words` or a word-timed `transcript_path` through its route. It preserves supplied words, adds 80 ms context, merges pauses shorter than `keep_pause` (default 350 ms), and publishes frame-aligned ranges. The sealed plan includes the word snapshot; apply remaps these same words through the edit. Missing VAD speech, invalid/overlapping/out-of-source timestamps, oversized plans, changed media and changed review settings are rejected. Protection requires a transcript of the exact source: coverage of supplied timestamps is not independently measured recognition or alignment accuracy. Hallucinated transcript words may also be retained and must be reviewed.

Arabic layout keeps an overlong joined word intact instead of splitting its letters or diacritics. Such a word can exceed the line limit; QC/layout must surface the overflow. Arabic punctuation stays attached, ellipsis avoids partial Arabic words, and word-caption groups respect sentence-ending punctuation without changing words or timestamps.

The editing toolkit's initial model choice is now `small`; `base` and `tiny` remain selectable. On three FLEURS Arabic read-speech test clips, corpus WER was 34.78% versus 24.64% with our existing `arabic_basic` policy (24/69 versus 17/69 errors). Strict NFKC/whitespace WER was 42.42% versus 28.79%. CPU decoding including model loading took 23.219 versus 68.407 seconds. This small sample is not a dialect benchmark or a guarantee of a specific speed/accuracy gain. Application-wide saved model settings are not changed.

Optional `hotwords` are accepted by `/captions`, bounded to 1000 plain-text characters, and passed to the existing Faster-Whisper hint mechanism. Nonempty hints become part of cache identity through a SHA256; a hinted request cannot reuse an unhinted legacy cache entry. UI labels describe hints as guidance, not forced text replacement.

`scripts/fetch_arabic_qa_samples.py` downloads three bounded, attributed CC-BY-4.0 FLEURS samples. The pinned base and small model revisions and actual local file hashes are in `ASR-Comparison.json`. `scripts/compare_arabic_asr.py` measures both models on the same clips; `scripts/arabic_polish_smoke.py --model small` runs real ONNX speech detection, protected cuts, a derived -30 dB quiet variant, original-clip FilmCraft import, remapped Arabic captions, native export and decode checks. In this run all 67 ASR word intervals were retained; three were not fully inside the initial VAD ranges. The native caption import's maximum timestamp rounding difference was 19 ms. Original dataset audio remained unchanged.
