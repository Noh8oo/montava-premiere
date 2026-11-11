# Local speech cleanup

Use **تنظيف الكلام العصبي** in the editing panel. The existing verified DeepFilterNet 0.5.6 CPU binary remains the sole neural denoiser. No new runtime or model is required by this batch.

- Attenuation limits model suppression, from 0 to 100 dB.
- Cleanup mix blends the aligned processed signal with the original mono signal, from 1 to 100%. Lower values can retain natural detail and also retain more noise. It is not an estimated noise-removal percentage.
- Comparison start selects a shared position for two previews of up to five seconds. Each preview is normalized toward −16 LUFS, with measured levels shown. The UI reports a match only when both are within 0.5 LU of the target and within 0.5 LU of each other. Silence and very short clips may have no measurable integrated loudness.
- Load the comparison explicitly. Both players have controls and do not autoplay. Playing one pauses the other. Starting a new job stops and removes the old players.
- The full processed output follows the selected platform loudness target. The comparison uses its own common listening target, not the platform target.

The local workflow accepts 0.1 seconds to 30 minutes of decoded audio. It converts to mono PCM16 at 48 kHz, retains the decoded sample count, compensates the native model delay, supplies 100 ms of trailing context, then trims to the exact original count. This prevents the observed 30 ms tail loss from native `-D` processing. Video audio offsets are represented as leading silence relative to the video start. A longer video is retained when the audio ends sooner.

Every rendering/model stage is registered with job cancellation and has a timeout. The final output is fully decoded before publication, and the input hash is checked again. Failure/cancellation removes the partial work folder. Successful work retains the enhanced waveform, normalized output and two comparison WAVs; extraction/context/mixing intermediates are removed. Original media are never overwritten. Video output copies the first video stream and replaces its audio; alternate audio tracks/subtitles/chapters are not carried over.

This is speech denoising, not musical source separation or guaranteed echo repair. The result is mono; human listening remains necessary. This batch does not establish quality for all Arabic dialects, reverberant rooms or real background music.

## Validation and research evidence

Run the focused integrity suite with the verified FFmpeg directory configured:

```powershell
$env:PYTHONUTF8='1'
$env:OPENCUT_FFMPEG_DIR='<verified FFmpeg bin directory>'
../qa-venv/Scripts/python.exe -m pytest tests/test_neural_voice.py tests/test_voice_diagnostics.py -q
../qa-venv/Scripts/python.exe scripts/neural_voice_smoke.py
```

`scripts/compare_voice_denoisers.py` and `scripts/measure_voice_resources.py` use explicit review assets outside the application runtime. No inference path downloads models. Candidate hashes, pinned revisions, measurements and decisions are recorded under `outputs/Audio-Polish-2026-10-30` at the task root. GTCRN and RNNoise remain review-only; neither was made a product dependency.
