# Reviewed editing workflows

The shared UXP/CEP panel now exposes six local workflows. Native-host acceptance uses FilmCraft's public CLI and new project copies. Source projects and media are not overwritten.

| Workflow | Behaviour | Boundary |
|---|---|---|
| Transcript editing | Delete word cells, reorder paragraphs, undo preview selections, regenerate a sealed review, then render and export editable source-cut XML plus remapped transcript | Up to 20,000 non-overlapping timed words, 200 cuts and two hours of video. Word timing must be reviewed; no invented alignment |
| Arabic caption QA | Existing OpenCut QA checks measure reading speed, line length, line count, gaps and adjacent overlaps; combining vowel marks/bidi formatting are excluded from reading-character counts | Analysis does not repair text/timing. Import normalization flattens styling. Preset names do not certify broadcaster compliance |
| Face reframing | Bundled OpenCV frontal-face detector, continuity gate, existing smoothing, reviewed trajectory and manual normalized center anchors | Up to five minutes; detection is not speaker identity. Missing/multiple-face samples are reported. No-face input requires manual anchors |
| Music ducking | Existing FFmpeg sidechain compression approach, separate voice/music, adjustable base level, ratio, threshold, attack and release, followed by a limited stereo mix | Short music loops; any loud audio on the voice track can trigger compression. Video output replaces its first audio stream and retains video duration |
| Attached proxies | Existing OpenCut proxy generator creates half/quarter H.264+PCM MOV; public FilmCraft commands attach it to the selected source in a project copy | Source must already belong to the project. Original source link and timeline remain intact. Full-quality export is tested against the original |
| Pipeline resume | Atomic per-step checkpoints store transcript/timing state and hashes; reviewed resume reuses verified completed outputs under the exact same source and plan | New receipts only. Changed/missing source, output or state is rejected. Live runs are locked. Resume is explicit, not automatic |

Transcript deletion removes each selected word's time cell, bounded by the midpoint of neighbouring gaps. A no-op retains the full original including pauses and tail. Reordering operates on original source coordinates and does not restore deleted speech. Preview undo changes the selection state; it does not rewrite an already exported host project. Keeping the source project provides the host-level reversal.

Every text-edit plan is rebuilt from its inputs before applying; changing the video or transcript invalidates the review. Crop plans validate numeric trajectories and the source hash. Text rendering, ducking and crop rendering use registered cancellable FFmpeg processes. The existing proxy runner also registers its process with the current job. The general editing pipeline checks cancellation between stages and saves completed stages for resumption.

The native cascade reader uses in-memory XML through OpenCV FileStorage to support Arabic Windows paths. Decoding/encoding uses the verified FFmpeg frame bridge, not OpenCV's media codecs. Manual crop anchors interpolate inside the explicit anchor interval; one anchor holds a fixed center. Automatic positions remain outside a multi-anchor interval.

## Routes

All mutation/generation POST routes use the normal CSRF and async-job controls:

- `/editing/text-edit/preview`, `/editing/text-edit/apply`
- `/editing/subtitle-review`
- `/editing/face-reframe/preview`, `/editing/face-reframe/apply`
- `/editing/duck-music`
- `/editing/attached-proxy`
- `/editing/pipeline/resume-preview`, `/editing/pipeline/resume`

For resume, use `pipeline-receipt.json` printed in the failed job message. Preview returns a `resume_id`; source/plan and every reused output/checkpoint are verified again before execution. Receipts record a process lock with PID and process creation time so stale crash locks can be distinguished from a live run.

## Evidence

`scripts/workflow_expansion_smoke.py` creates deterministic media and a moving public-domain NASA portrait, then exercises real source cuts, ducking, proxy attachment, face framing, explicit corrections and controlled-failure resume with native FilmCraft export. The caption QA acceptance also imports and exports valid Arabic captions as a native track. This is short-fixture acceptance, not a long-project, real-world face or Arabic-dialect benchmark.

The task-level `outputs/Editing-Expansion-2026-10-30/Workflow-Acceptance.json` records paths and results. Proxy and original export frames had mean absolute pixel difference 0 in the recorded fixture. The resumed first-step render retained its original hash and modification time.
