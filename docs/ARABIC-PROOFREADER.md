# Optional Arabic spelling review

The editing toolkit includes **مراجعة إملاء الفصحى محليًا — AraSpellX**. It is optional and does not replace transcription, manual editing or the project glossary.

Choose an existing word-timed JSON transcript, optionally enter protected names/phrases separated by commas, and generate suggestions. All checkboxes start unchecked. Select the changes you have reviewed; applying creates a new words-based JSON transcript and selects it for subsequent caption operations. The source file is unchanged. Word count and every start/end timestamp remain unchanged. The tool does not merge/split words, alter digits/Latin characters/punctuation or edit diacritized words. Protected names are user-supplied, not automatically recognized entities. A changed transcript, plan or review settings requires new review.

The model targets standard-Arabic spelling. It is not a grammar, dialect or semantic ASR repair model. A correctly spelled word that was misheard as another valid word may remain wrong, and a proposed spelling can be inappropriate for a name or dialect; suggestions require review.

## Installation

```powershell
./scripts/Install-Arabic-Tools.ps1 -Python <Python-3.11-x64>
# Offline wheels / verification:
./scripts/Install-Arabic-Tools.ps1 -Python <Python-3.11-x64> -WheelDirectory <wheel-folder>
./scripts/Install-Arabic-Tools.ps1 -Python <Python-3.11-x64> -CheckOnly
```

The final isolated environment uses three hash-pinned packages: NumPy 2.4.6, RapidFuzz 3.14.6 and safetensors 0.8.0. It does not require Torch or Transformers. The experimental Torch environment was removed after Windows paging-file pressure affected loading. No changes were made to the main editing or Audio Separator runtimes. Model acquisition is explicit in the installer; inference blocks network connections and checks source/weight hashes. CPU inference is serialized, BLAS threads are bounded, and one text window is evaluated at a time. Requests are limited to 2000 words / 12000 characters and a three-minute worker timeout.

## Provenance

The MIT [AraSpellX](https://github.com/mahmoudalrefaey/AraSpellX) source was reviewed at commit `d5d66c736b974c81215645468af40a5253c651e6`; model assets are pinned at `c17b45bbecd80cc68c2d5e8907225949294d1ff0`. The 60,282,216-byte model uses safetensors. `third_party/arabic-proofreader-assets.json` records actual source and weight hashes. Only the pure text/edit utility dependency closure is bundled; the upstream GPU training setup and Torch inference modules are not part of runtime.

`opencut/tools/araspell_numpy.py` implements the pinned BERT arithmetic in NumPy and follows the MIT upstream window/label aggregation. Its source attribution and MIT notice are retained. It rejects an unexpected architecture or nonfinite output. Torch reference correction outputs were captured before removing that experimental environment. The NumPy backend matches correction spans, labels and calibrated confidence within 1e-5 on five reference cases; this does not establish full tensor equivalence on all inputs. Relative-position indexing is also checked against a direct mathematical lookup.

## Verification and limits

`scripts/arabic_proofreader_smoke.py` runs real local inference on six authored spelling/control fixtures, including protected names, numbers, Latin words, diacritics and one dialect sentence. Three spelling fixtures had 12 reference errors corrected in the accepted suggestions; the three unchanged control fixtures remained unchanged. These small authored cases are not an independent accuracy benchmark. Actual ASR output from three FLEURS clips was previewed without automatically applying changes.

Selected-only application, changed-file rejection and exact word timestamp preservation are covered by Python and Chromium tests. A reviewed transcript was imported as three native Arabic caption cues into a FilmCraft project copy, exported to H.264 and fully decoded. Maximum native timestamp rounding difference was 15.67 ms; the original project remained byte-identical. The final screenshot was visually checked.

Detailed results and the exported movie are in `outputs/Arabic-Proofreader-2026-10-30/` at the task root. The work and research plan is `outputs/Execution-And-Research-Plan-AR.md`. A candidate is removed or kept experimental when its measured benefit does not justify instability or resource cost.
