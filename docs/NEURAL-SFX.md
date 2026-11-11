# Local sound effect generation

The editing panel generates sound effects with Stable Audio 3 Small-SFX on CPU
through LiteRT. The three model graphs and tokenizer occupy about 1.20 GB.
The runner is based on Stability AI's MIT-licensed TFLite code at
790793b89ddceea612be9ce42ff6830d18f6fa57, adapted to read the application's
verified assets and support non-ASCII workspace paths on Windows.

Install with the application's Python 3.11 interpreter. Read the model terms
in third_party/stable_audio_3/LICENSE-MODEL and complete the applicable
requirements before using the confirmation flag.

```powershell
./scripts/Install-Neural-SFX.ps1 -CommercialRegistrationConfirmed -Python 'path-to-app-python.exe'
./scripts/Install-Neural-SFX.ps1 -CheckOnly
```

The installer also accepts -RightsHolderPermissionReported to record a user
declaration of separate permission. Neither flag verifies registration or the
scope of that permission. The old ONNX installation is stored separately.

The panel accepts 0.5–10 seconds, a seed, and gain from −30 to 0 dB. It produces
44.1 kHz stereo WAV with model provenance. It works offline after setup and
reports progress through the existing cancellable job. A short English
description is the tested input. Powered by Stability AI.
