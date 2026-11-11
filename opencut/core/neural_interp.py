"""
OpenCut Neural Frame Interpolation (RIFE + fallback)

Video frame rate up-conversion using RIFE (Real-Time Intermediate Flow
Estimation) when available. Falls back to FFmpeg's ``minterpolate``
optical-flow interpolation when a RIFE backend is not installed.

Supported backends, in priority order:

1. ``rife-ncnn-vulkan`` CLI (optional, one-model package ~18 MB installed, runs on CPU or supported GPU via
   Vulkan; optional CPU preview). Resolved from a configured folder or PATH. Project page:
   https://github.com/nihui/rife-ncnn-vulkan
2. Torch-based RIFE via the ``rife`` pip package (heavier, needs CUDA for
   real-time speed).
3. FFmpeg ``minterpolate`` as the last-resort fallback. Always available
   because FFmpeg is bundled.

The module exposes a single high-level ``interpolate(...)`` function that
auto-selects the backend.  It returns ``{output, backend, input_fps,
output_fps, duration, frames_added}``.

Design notes
------------
- Zero new **required** pip deps — the module degrades to FFmpeg when
  neural backends are absent.
- The RIFE CLI path writes PNG frames to a temp dir, runs RIFE to double
  the frame count (repeatedly if needed to reach the target), then
  re-encodes via FFmpeg with libx264 + AAC passthrough (muxed from the
  original).
- The RIFE CLI path copies compatible source audio packets and validates
  output duration. FFmpeg fallback re-encodes audio; it is not neural RIFE.
- FFmpeg fallback re-uses the existing ``framerate_convert`` preset
  semantics so users see consistent quality knobs.
"""

from __future__ import annotations

import logging
import math
import os
from pathlib import Path
import shutil
import subprocess as _sp
import tempfile
import threading
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from opencut.helpers import (
    FFmpegCmd,
    _try_import,
    get_ffmpeg_path,
    get_video_info,
    output_path,
    run_ffmpeg,
)

logger = logging.getLogger("opencut")


# ---------------------------------------------------------------------------
# Backend discovery
# ---------------------------------------------------------------------------

RIFE_CLI_BIN = "rife-ncnn-vulkan"

# Backend-availability cache.  Guarded by ``_BACKEND_LOCK`` so concurrent
# requests can't observe the "checked=True but values not yet written"
# window — cheap, but a correctness nit worth closing on a server that
# can serve many parallel requests.
_BACKEND_CACHE: Dict[str, Optional[str]] = {
    "rife_cli": None,    # Path to rife-ncnn-vulkan or ""
    "rife_torch": None,  # "yes" if `rife` pip pkg importable, "" otherwise
    "checked": False,
}
_BACKEND_LOCK = threading.Lock()


def _detect_backends() -> Dict[str, bool]:
    """Return {rife_cli: bool, rife_torch: bool, ffmpeg: bool}.

    Cached at module level so bulk calls don't spawn subprocesses per item.
    Concurrent callers serialise through ``_BACKEND_LOCK``; once the cache
    is populated, subsequent reads still acquire the lock but the
    contention window is trivial.
    """
    with _BACKEND_LOCK:
        if not _BACKEND_CACHE["checked"]:
            folder=Path(os.environ.get("OPENCUT_RIFE_DIR", Path(__file__).resolve().parents[3]/"rife-small"))
            local=folder/"rife-ncnn-vulkan.exe"
            _BACKEND_CACHE["rife_cli"] = str(local.resolve()) if local.is_file() else (shutil.which(RIFE_CLI_BIN) or "")
            # The Torch adapter below is a stub, not an available engine.
            _BACKEND_CACHE["rife_torch"] = ""
            # Set ``checked`` last so a reader that sees the flag sees
            # the populated values too.
            _BACKEND_CACHE["checked"] = True
        rife_cli = _BACKEND_CACHE["rife_cli"]
        rife_torch = _BACKEND_CACHE["rife_torch"]
    return {
        "rife_cli": bool(rife_cli),
        "rife_torch": bool(rife_torch),
        "ffmpeg": bool(get_ffmpeg_path()),
    }


def check_neural_interp_available() -> bool:
    """True when *any* interpolation backend is usable (FFmpeg always is)."""
    return _detect_backends()["ffmpeg"]


def available_backends() -> List[str]:
    """Return backend names in priority order, filtered to what's installed."""
    det = _detect_backends()
    out = []
    if det["rife_cli"]:
        out.append("rife_cli")
    if det["rife_torch"]:
        out.append("rife_torch")
    if det["ffmpeg"]:
        out.append("ffmpeg")
    return out


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class InterpResult:
    """Structured result of a neural interpolation job."""
    output: str = ""
    backend: str = ""
    input_fps: float = 0.0
    output_fps: float = 0.0
    duration: float = 0.0
    frames_added: int = 0
    notes: List[str] = field(default_factory=list)

    def __getitem__(self, key):
        return getattr(self, key)

    def __contains__(self, key):
        return key in self.__dataclass_fields__

    def keys(self):
        return self.__dataclass_fields__.keys()


# ---------------------------------------------------------------------------
# FFmpeg minterpolate fallback
# ---------------------------------------------------------------------------

def _interp_ffmpeg(
    video_path: str,
    target_fps: float,
    out_path: str,
    on_progress: Optional[Callable] = None,
) -> None:
    """FFmpeg-only optical-flow interpolation (minterpolate)."""
    if on_progress:
        on_progress(15, "Interpolating via FFmpeg minterpolate")
    vf = (
        f"minterpolate=fps={target_fps}:"
        "mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
    )
    cmd = (
        FFmpegCmd()
        .input(video_path)
        .video_filter(vf)
        .video_codec("libx264", crf=18, preset="medium")
        .audio_codec("aac", bitrate="192k")
        .faststart()
        .output(out_path)
        .build()
    )
    run_ffmpeg(cmd, timeout=7200)


# ---------------------------------------------------------------------------
# RIFE CLI backend
# ---------------------------------------------------------------------------

def _rife_doubling_passes(input_fps: float, target_fps: float) -> int:
    """RIFE doubles per pass. Return the number of passes needed to reach
    or exceed ``target_fps`` starting from ``input_fps``.  Capped at 3
    (8x) — beyond that, quality degrades and disk use explodes."""
    if target_fps <= input_fps or input_fps <= 0:
        return 0
    ratio = target_fps / input_fps
    passes = int(math.ceil(math.log2(max(ratio, 1.0001))))
    return max(1, min(passes, 3))


def _extract_frames(video_path: str, frame_dir: str, on_progress=None) -> float:
    """Extract PNG frames from ``video_path`` into ``frame_dir``.

    Returns the source FPS so the caller can compute the output frame
    rate after RIFE processing.
    """
    os.makedirs(frame_dir, exist_ok=True)
    info = get_video_info(video_path)
    src_fps = float(info.get("fps") or 30.0)
    if on_progress:
        on_progress(20, "Extracting source frames")
    cmd = (
        FFmpegCmd()
        .input(video_path)
        .option("fps_mode", "passthrough")
        .output(os.path.join(frame_dir, "frame_%08d.png"))
        .build()
    )
    run_ffmpeg(cmd, timeout=3600)
    return src_fps


def _rife_cli_pass(rife_bin: str, in_dir: str, out_dir: str, timeout: int) -> None:
    """Use a named model, explicit CPU mode and matching frame filenames."""
    from opencut.core.whisper_cpp_light import _run
    root=Path(rife_bin).resolve().parent
    if not (root/'rife-v4.6/flownet.bin').is_file():
        raise RuntimeError('Install the optional RIFE v4.6 model with scripts/fetch_rife_small.py')
    os.makedirs(out_dir,exist_ok=True)
    # Relative ASCII names work under Arabic Windows account/workspace paths.
    command=[str(Path(rife_bin).resolve()),'-i',os.path.relpath(in_dir,root),'-o',os.path.relpath(out_dir,root),
        '-m','rife-v4.6','-f','frame_%08d.png','-g','-1','-j','1:1:1']
    _run(command,root,timeout)


def _reassemble(frame_dir: str, fps: float, audio_source: str, out_path: str) -> None:
    """Keep original compatible audio packets and full video-frame duration."""
    from opencut.core.neural_voice import _ffmpeg
    _ffmpeg(['-v','error','-framerate',str(fps),'-i',str(Path(frame_dir)/'frame_%08d.png'),
        '-i',audio_source,'-map','0:v:0','-map','1:a:0?','-c:v','libx264','-crf','18','-preset','medium',
        '-pix_fmt','yuv420p','-c:a','copy','-movflags','+faststart',out_path])


def _hard_cut_boundaries(paths):
    import cv2
    import numpy as np
    from opencut.core.neural_voice import _check_cancelled

    previous = None
    previous_change = None
    pending_cut = None
    boundaries = []
    for index, path in enumerate(paths):
        _check_cancelled()
        frame = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise RuntimeError('Could not inspect source frame for scene cuts')
        frame = cv2.resize(frame, (64, 36), interpolation=cv2.INTER_AREA)
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        histogram = cv2.calcHist([hsv], [0, 1, 2], None, [8, 4, 8], [0, 180, 0, 256, 0, 256])
        histogram /= histogram.sum()
        if previous is not None:
            old_frame, old_histogram = previous
            changed = np.mean(np.max(cv2.absdiff(old_frame, frame), axis=2) > 55)
            distance = cv2.compareHist(old_histogram, histogram, cv2.HISTCMP_BHATTACHARYYA)
            # A similar palette can hide a cut from the histogram. Require quiet
            # transitions on both sides before treating it as a hard cut.
            if pending_cut is not None and changed < .2:
                boundaries.append(pending_cut)
            pending_cut = None
            if changed > .6 and distance > .45:
                boundaries.append(index)
            elif changed > .6 and previous_change is not None and previous_change < .2:
                pending_cut = index
            previous_change = changed
        previous = frame, histogram
    return boundaries


def _hold_frames_at_cuts(source, result, cuts):
    for boundary in cuts:
        shutil.copyfile(source[boundary - 1], result[2 * boundary - 1])


def _interp_rife_cli(video_path: str,target_fps: float,out_path: str,on_progress=None) -> Dict[str,int]:
    """Bounded neural preview, atomic output, cancellable child processes."""
    from opencut.core.neural_voice import _check_cancelled,_ffmpeg
    from opencut.core.workflow_review import digest
    from opencut.utils.media import probe
    rife_bin=_BACKEND_CACHE.get('rife_cli') or shutil.which(RIFE_CLI_BIN)
    if not rife_bin:raise RuntimeError('rife-ncnn-vulkan not available')
    info=probe(video_path)
    if not info.has_real_video or not .1<=info.duration<=10:
        raise ValueError('RIFE preview currently accepts video up to 10 seconds')
    if not 1<=info.video.fps<=60 or target_fps>120 or target_fps>info.video.fps*8:
        raise ValueError('RIFE preview supports source 1-60fps, target up to 120fps and 8x')
    if info.video.width*info.video.height>1280*720:
        raise ValueError('RIFE preview currently supports up to 1280x720 pixels')
    original=digest(video_path)
    root=Path(rife_bin).resolve().parent
    passes=_rife_doubling_passes(info.video.fps,target_fps)
    required=math.ceil(info.duration*info.video.fps)*(2**(passes+1)-1)*info.video.width*info.video.height*4
    if shutil.disk_usage(root).free<required+256*1024**2:
        raise RuntimeError('Insufficient temporary disk space for RIFE preview frames')
    with tempfile.TemporaryDirectory(prefix='trial_',dir=root) as temp:
        tmp_root=Path(temp);src_dir=tmp_root/'src'
        src_fps=_extract_frames(video_path,str(src_dir),on_progress)
        count=_count_frames(str(src_dir));passes=_rife_doubling_passes(src_fps,target_fps)
        if count<2 or count*2**passes>1200:raise ValueError('RIFE preview frame limit exceeded')
        cur_dir=src_dir;effective_fps=src_fps
        try:
            cut_boundaries=_hard_cut_boundaries(sorted(src_dir.glob('frame_*.png')))
            protected_cuts=len(cut_boundaries)
        except ImportError:
            cut_boundaries=[]
            protected_cuts=None
        for index in range(passes):
            _check_cancelled()
            if on_progress:on_progress(25+int(50*index/passes),f'RIFE CPU pass {index+1}/{passes}')
            next_dir=tmp_root/f'pass_{index+1}'
            _rife_cli_pass(rife_bin,str(cur_dir),str(next_dir),timeout=7200)
            if _count_frames(str(next_dir))!=_count_frames(str(cur_dir))*2:
                raise RuntimeError('RIFE returned an unexpected frame count')
            if cut_boundaries:
                _hold_frames_at_cuts(sorted(cur_dir.glob('frame_*.png')), sorted(next_dir.glob('frame_*.png')), cut_boundaries)
                cut_boundaries=[2*boundary for boundary in cut_boundaries]
            cur_dir=next_dir;effective_fps*=2
        staged=tmp_root/'interpolated.mp4'
        _reassemble(str(cur_dir),effective_fps,video_path,str(staged))
        if abs(effective_fps-target_fps)>1e-6:
            converted=tmp_root/'resampled.mp4'
            _ffmpeg(['-v','error','-i',str(staged),'-vf',f'fps={target_fps}','-c:v','libx264','-crf','18',
                '-c:a','copy',str(converted)])
            staged=converted
        _ffmpeg(['-v','error','-xerror','-i',str(staged),'-f','null','-'])
        final=probe(str(staged))
        if abs(final.duration-info.duration)>max(.1,1/src_fps) or abs(final.video.fps-target_fps)>.01:
            raise RuntimeError('RIFE output timing validation failed')
        if digest(video_path)!=original:raise RuntimeError('Source changed during RIFE processing')
        _check_cancelled()
        target=Path(out_path).resolve();target.parent.mkdir(parents=True,exist_ok=True)
        # Output may be on another disk; move atomically within its own folder.
        with tempfile.TemporaryDirectory(prefix='rife_publish_',dir=target.parent) as publishing:
            candidate=Path(publishing)/'result.mp4';shutil.copy2(staged,candidate)
            candidate.replace(target)
        return dict(src_frames=count,interp_frames=round(final.video.duration*target_fps),passes=passes,protected_cuts=protected_cuts)


def _count_frames(directory: str) -> int:
    try:
        return sum(1 for n in os.listdir(directory) if n.endswith(".png"))
    except OSError:
        return 0


# ---------------------------------------------------------------------------
# Torch RIFE backend (stub — delegates to CLI if available, else FFmpeg)
# ---------------------------------------------------------------------------

def _interp_rife_torch(
    video_path: str,
    target_fps: float,
    out_path: str,
    on_progress: Optional[Callable] = None,
) -> Dict[str, int]:
    """Torch-based RIFE backend.

    The ``rife`` pip package API varies across forks; rather than
    hard-coding a specific fork, we try to import and raise
    NotImplementedError if no recognised entry point is present.  Callers
    should fall through to ``_interp_rife_cli`` or FFmpeg.
    """
    try:
        import rife  # type: ignore  # noqa: F401
    except Exception as exc:
        raise RuntimeError(f"rife pip package not importable: {exc}") from exc

    # No stable public API to rely on here — keep this path as an
    # explicit "not implemented" so users who prefer CLI get consistent
    # behaviour, and torch users don't get silent drift.
    raise NotImplementedError(
        "Torch-based RIFE fork detected but no stable API wrapper is provided. "
        "Install rife-ncnn-vulkan CLI for GPU-accelerated neural interpolation."
    )


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def interpolate(
    video_path: str,
    target_fps: Optional[float] = None,
    backend: str = "auto",
    output: Optional[str] = None,
    on_progress: Optional[Callable] = None,
) -> InterpResult:
    """Upsample ``video_path`` to ``target_fps`` using the best available
    backend.

    Args:
        video_path: Input video.  Must exist.
        target_fps: Desired output frame rate.  If *None*, doubles input.
        backend: One of ``"auto"``, ``"rife_cli"``, ``"rife_torch"``,
            ``"ffmpeg"``.  ``"auto"`` picks the highest-priority backend
            that is installed.
        output: Explicit output path.
        on_progress: Optional ``(pct, msg)`` callback.

    Returns:
        :class:`InterpResult` — subscriptable so routes can ``return result``
        straight to Flask's ``jsonify``.

    Raises:
        FileNotFoundError: ``video_path`` missing.
        ValueError: ``target_fps`` <= source fps (nothing to interpolate).
        RuntimeError: Selected backend failed.
    """
    if not os.path.isfile(video_path):
        raise FileNotFoundError(f"File not found: {video_path}")

    info = get_video_info(video_path)
    src_fps = float(info.get("fps") or 30.0)
    duration = float(info.get("duration") or 0.0)
    if target_fps is None:
        target_fps = src_fps * 2.0
    target_fps = float(target_fps)
    if not math.isfinite(target_fps) or target_fps <= 0:
        raise ValueError(f"Invalid target_fps: {target_fps}")
    if target_fps <= src_fps:
        raise ValueError(
            f"target_fps ({target_fps}) must exceed source fps ({src_fps}) "
            "for interpolation. Use /video/framerate-convert for downsampling."
        )

    out = output or output_path(video_path, f"interp_{int(target_fps)}")
    if os.path.normcase(os.path.abspath(out)) == os.path.normcase(os.path.abspath(video_path)):
        raise ValueError('Choose a new output path; the source video cannot be overwritten')
    det = _detect_backends()

    explicit_backend = backend != "auto"
    if backend == "auto":
        if det["rife_cli"]:
            backend = "rife_cli"
        elif det["rife_torch"]:
            backend = "rife_torch"
        else:
            backend = "ffmpeg"

    notes: List[str] = []
    frames_added = 0

    if on_progress:
        on_progress(5, f"Interpolating {src_fps:.2f} → {target_fps:.2f} fps via {backend}")

    if backend == "rife_cli":
        if not det["rife_cli"]:
            if explicit_backend: raise RuntimeError("Requested RIFE backend is not installed; no FFmpeg substitute was used")
            notes.append("rife_cli not installed; falling back to FFmpeg")
            _interp_ffmpeg(video_path, target_fps, out, on_progress)
            backend = "ffmpeg"
        else:
            try:
                stats = _interp_rife_cli(video_path, target_fps, out, on_progress)
                frames_added = max(0, stats.get("interp_frames", 0) - stats.get("src_frames", 0))
                notes.append(f"RIFE CLI CPU / v4.6: {stats.get('passes', 0)} doubling pass(es); compatible audio copied; preview max 10 seconds")
                protected_cuts = stats.get("protected_cuts")
                if protected_cuts is None:
                    notes.append("Hard-cut protection unavailable without OpenCV")
                else:
                    notes.append(f"Hard cuts protected: {protected_cuts}")
            except Exception as exc:
                from opencut.core.neural_voice import _check_cancelled
                _check_cancelled()
                if explicit_backend: raise
                logger.warning("RIFE CLI failed (%s); falling back to FFmpeg", exc)
                notes.append(f"RIFE CLI failed ({exc}); fell back to FFmpeg")
                _interp_ffmpeg(video_path, target_fps, out, on_progress)
                backend = "ffmpeg"
    elif backend == "rife_torch":
        try:
            stats = _interp_rife_torch(video_path, target_fps, out, on_progress)
            frames_added = max(0, stats.get("interp_frames", 0) - stats.get("src_frames", 0))
            notes.append("RIFE torch backend")
        except Exception as exc:
            from opencut.core.neural_voice import _check_cancelled
            _check_cancelled()
            if explicit_backend: raise
            logger.warning("RIFE torch failed (%s); falling back to FFmpeg", exc)
            notes.append(f"RIFE torch failed ({exc}); fell back to FFmpeg")
            _interp_ffmpeg(video_path, target_fps, out, on_progress)
            backend = "ffmpeg"
    elif backend == "ffmpeg":
        _interp_ffmpeg(video_path, target_fps, out, on_progress)
    else:
        raise ValueError(f"Unknown backend: {backend}")

    if on_progress:
        on_progress(100, "Interpolation complete")

    if frames_added == 0 and duration > 0:
        frames_added = max(0, int(round((target_fps - src_fps) * duration)))

    return InterpResult(
        output=out,
        backend=backend,
        input_fps=round(src_fps, 3),
        output_fps=round(target_fps, 3),
        duration=round(duration, 3),
        frames_added=frames_added,
        notes=notes,
    )


def list_backends() -> List[Dict[str, object]]:
    """Return a UI-friendly description of every backend, installed or not."""
    det = _detect_backends()
    return [
        {
            "name": "rife_cli",
            "description": "RIFE-NCNN-Vulkan CLI (recommended, CPU or GPU via Vulkan; tested CPU preview).",
            "installed": det["rife_cli"],
            "hint": "Install scripts/fetch_rife_small.py or set OPENCUT_RIFE_DIR. Preview <=10s / 720p. Project: https://github.com/nihui/rife-ncnn-vulkan",
        },
        {
            "name": "rife_torch",
            "description": "Torch adapter is not implemented; use the tested CLI.",
            "installed": det["rife_torch"],
            "hint": "pip install rife (API varies across forks — CLI is preferred).",
        },
        {
            "name": "ffmpeg",
            "description": "FFmpeg minterpolate optical-flow fallback.",
            "installed": det["ffmpeg"],
            "hint": "Bundled with OpenCut.",
        },
    ]
