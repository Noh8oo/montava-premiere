"""
OpenCut Motion Tracking & Object Annotation Module v0.9.0

Track a click-selected region or explicit bounding box with OpenCV CSRT/KCF:
- Frame-by-frame bounding-box tracking
- Overlay/annotation attachment to tracked regions
- Track data export (JSON) for downstream compositing

Requires: an OpenCV contrib distribution providing CSRT/KCF.
"""

import json
import hashlib
import logging
import os
import tempfile
from dataclasses import asdict, dataclass, field
from typing import Callable, List, Optional, Tuple

from opencut.helpers import ensure_package, get_video_info, run_ffmpeg
from opencut.core.verified_video_frames import FrameReader, FrameWriter, start_frame_index

logger = logging.getLogger("opencut")


# ---------------------------------------------------------------------------
# Data Classes
# ---------------------------------------------------------------------------
@dataclass
class TrackPoint:
    """A single tracked point/region in a frame."""
    frame_idx: int
    timestamp: float
    x: int
    y: int
    width: int
    height: int
    confidence: float = 1.0
    mask: Optional[List] = None
    segment_id: int = 0
    reinitialized: bool = False
    manually_hidden: bool = False


@dataclass
class TrackResult:
    """Full tracking result across all frames."""
    points: List[TrackPoint] = field(default_factory=list)
    fps: float = 30.0
    frame_count: int = 0
    video_width: int = 0
    video_height: int = 0


# ---------------------------------------------------------------------------
# Motion Tracking via OpenCV CSRT/KCF
# ---------------------------------------------------------------------------
def _recovery_selections(selections, start, count, width, height):
    """Validate every manual anchor before opening a decoder or writing output."""
    if selections is None:
        return {}
    if not isinstance(selections, list) or len(selections) > 32:
        raise ValueError('Provide at most 32 recovery selections')
    result = {}
    previous = start
    for selection in selections:
        if not isinstance(selection, dict):
            raise ValueError('Recovery selection must contain frame_idx and bbox')
        frame = selection.get('frame_idx')
        if type(frame) is not int or not previous < frame < start + count:
            raise ValueError('Recovery frames must increase after the start and fit inside the measured range')
        box = selection.get('bbox')
        if not isinstance(box, (list, tuple)) or len(box) != 4 or any(type(v) is not int for v in box):
            raise ValueError('Recovery bounding box needs four integer coordinates')
        x, y, w, h = box
        if x < 0 or y < 0 or w < 2 or h < 2 or x + w > width or y + h > height:
            raise ValueError('Recovery bounding box must fit inside the video frame')
        hide = selection.get('hide_from_frame')
        if hide is not None and (type(hide) is not int or not previous < hide < frame):
            raise ValueError('Manual hide frame must follow the previous selection and precede its recovery')
        result[frame] = dict(bbox=tuple(box), hide_from_frame=hide)
        previous = frame
    return result


def _new_tracker(cv2, frame, bbox):
    factory = (getattr(cv2, 'TrackerCSRT_create', None)
               or getattr(getattr(cv2, 'legacy', None), 'TrackerCSRT_create', None)
               or getattr(cv2, 'TrackerKCF_create', None))
    if factory is None:
        raise RuntimeError('No suitable OpenCV tracker found. Install opencv-contrib-python for CSRT/KCF tracking.')
    tracker = factory()
    if tracker.init(frame, bbox) is False:
        raise RuntimeError('Could not initialize the tracker on the selected box')
    return tracker


def track_object(
    video_path: str,
    initial_point: Tuple[int, int],
    output_path: Optional[str] = None,
    output_dir: str = "",
    model_size: str = "small",
    max_frames: int = 0,
    on_progress: Optional[Callable] = None,
    initial_bbox: Optional[Tuple[int, int, int, int]] = None,
    start_frame: int = 0,
    recovery_points: Optional[List[dict]] = None,
) -> dict:
    """
    Track an object starting from a click point through video frames.

    Uses OpenCV CSRT/KCF tracking. No SAM2 model is loaded by this function.

    Args:
        video_path: Path to input video.
        initial_point: (x, y) pixel coordinate of the object to track.
        output_path: Path for JSON track data output. Auto-generated if None.
        output_dir: Output directory.
        model_size: Legacy API compatibility parameter; no SAM2 model is loaded.
        max_frames: Limit tracking to N frames (0 = all frames).
        on_progress: Progress callback(pct, msg).
        start_frame: Zero-based source frame containing the initial box. Tracks
            forwards from there; frame indices/timestamps stay source-relative.
        recovery_points: Up to 32 ordered {frame_idx, bbox} manual reselections.
            A failed tracker stays hidden until the next manual selection.
            Optional hide_from_frame starts a manual hidden interval before a
            recovery even if the tracker reports success on a wrong object.

    Returns:
        Dict with track_data (list of TrackPoint dicts), output_path, frame_count.
    """
    if not ensure_package("cv2", "opencv-python"):
        raise RuntimeError("Failed to install opencv-python")
    import cv2

    if not os.path.isfile(video_path):
        raise FileNotFoundError(f"Video not found: {video_path}")

    if output_path is None:
        base = os.path.splitext(os.path.basename(video_path))[0]
        directory = output_dir or os.path.dirname(video_path)
        output_path = os.path.join(directory, f"{base}_track.json")

    if on_progress:
        on_progress(5, "Opening video for tracking...")

    info = get_video_info(video_path)
    fps = info.get("fps", 30.0)
    vid_w = info.get("width", 0)
    vid_h = info.get("height", 0)

    source_frames = max(1, round(info.get('duration', 0) * fps))
    start_frame = start_frame_index(start_frame, source_frames)
    if type(max_frames) is not int or max_frames < 0:
        raise ValueError('Maximum frames must be a non-negative integer')
    total_frames = source_frames - start_frame
    if max_frames > 0:
        total_frames = min(total_frames, max_frames)
    recoveries = _recovery_selections(recovery_points, start_frame, total_frames, vid_w, vid_h)
    manual_hides = {r['hide_from_frame'] for r in recoveries.values() if r['hide_from_frame'] is not None}

    ix, iy = int(initial_point[0]), int(initial_point[1])
    cap = FrameReader(video_path, info, start_frame=start_frame)

    # Read first frame and initialise tracker
    ret, first_frame = cap.read()
    if not ret:
        cap.release()
        raise RuntimeError("Cannot read first frame from video")

    # Use a region around the click point as initial template
    region_size = max(30, min(vid_w, vid_h) // 8)
    half = region_size // 2
    rx1 = max(0, ix - half)
    ry1 = max(0, iy - half)
    rx2 = min(vid_w, ix + half)
    ry2 = min(vid_h, iy + half)
    rw = rx2 - rx1
    rh = ry2 - ry1
    if initial_bbox is not None:
        if not isinstance(initial_bbox,(list,tuple)) or len(initial_bbox)!=4:
            cap.release()
            raise ValueError('Bounding box needs x, y, width and height')
        try:
            rx1,ry1,rw,rh=[int(v) for v in initial_bbox]
        except (ValueError,TypeError,OverflowError):
            cap.release()
            raise ValueError('Bounding box coordinates must be finite integers') from None
        if rx1<0 or ry1<0 or rw<2 or rh<2 or rx1+rw>vid_w or ry1+rh>vid_h:
            cap.release()
            raise ValueError('Bounding box must fit inside the video frame')
    elif rw<2 or rh<2:
        cap.release()
        raise ValueError('Initial tracking point must be inside the video frame')

    bbox = (rx1, ry1, rw, rh)
    try:tracker = _new_tracker(cv2, first_frame, bbox)
    except Exception:
        cap.release();raise

    if on_progress:
        on_progress(10, "Tracking object through frames...")

    track_points = [
        TrackPoint(
            frame_idx=start_frame,
            timestamp=start_frame / fps,
            x=rx1, y=ry1,
            width=rw, height=rh,
            confidence=1.0,
        )
    ]

    frame_idx = start_frame + 1
    lost = False
    manually_hidden = False
    segment_id = 0
    try:
        while frame_idx < start_frame + total_frames:
            ret, frame = cap.read()
            if not ret:
                break

            reinitialized = frame_idx in recoveries
            if frame_idx in manual_hides:
                lost = True
                manually_hidden = True
            if reinitialized:
                new_bbox = recoveries[frame_idx]['bbox']
                tracker = _new_tracker(cv2, frame, new_bbox)
                segment_id += 1
                lost = False
                manually_hidden = False
                success = True
            elif lost:
                success, new_bbox = False, None
            else:
                success, new_bbox = tracker.update(frame)
            if success:
                bx, by, bw, bh = [int(v) for v in new_bbox]
                conf = 1.0
            else:
                # Never attach to a guessed reacquisition of a different object.
                lost = True
                prev = track_points[-1]
                bx, by, bw, bh = prev.x, prev.y, prev.width, prev.height
                conf = 0.0

            track_points.append(TrackPoint(
                frame_idx=frame_idx,
                timestamp=frame_idx / fps,
                x=bx, y=by,
                width=bw, height=bh,
                confidence=conf,
                segment_id=segment_id,
                reinitialized=reinitialized,
                manually_hidden=manually_hidden,
            ))

            frame_idx += 1
            if on_progress and frame_idx % 30 == 0:
                pct = 10 + int(((frame_idx-start_frame) / total_frames) * 80)
                on_progress(min(pct, 92), f"Tracking source frame {frame_idx}/{cap.source_frame_count}...")
    finally:
        cap.release()

    # Write track data to JSON
    track_dicts = [asdict(p) for p in track_points]
    with open(video_path,'rb') as source_handle:
        source_sha256=hashlib.file_digest(source_handle,'sha256').hexdigest()
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump({
            "source_path": os.path.abspath(video_path),
            "source_sha256": source_sha256,
            "fps": fps,
            "frame_count": len(track_points),
            "source_frame_count": cap.source_frame_count,
            "start_frame": start_frame,
            "timestamp_origin": "source",
            "loss_policy": "hide_until_reselection",
            "recovery_points": recovery_points or [],
            "video_width": vid_w,
            "video_height": vid_h,
            "points": track_dicts,
        }, f, indent=2)

    if on_progress:
        on_progress(100, "Tracking complete!")

    lost_ranges = []
    for point in track_points:
        if point.confidence != 0:
            continue
        if lost_ranges and lost_ranges[-1]['end_frame'] == point.frame_idx - 1:
            lost_ranges[-1]['end_frame'] = point.frame_idx
        else:
            lost_ranges.append(dict(start_frame=point.frame_idx, end_frame=point.frame_idx))
    return {
        "output_path": output_path,
        "track_data": track_dicts,
        "frame_count": len(track_points),
        "source_frame_count": cap.source_frame_count,
        "start_frame": start_frame,
        "start_time": start_frame / fps,
        "end_time": track_points[-1].timestamp,
        "timestamp_origin": "source",
        "fps": fps,
        "source_sha256": source_sha256,
        "lost_frames": sum(p.confidence == 0 for p in track_points),
        "lost_ranges": lost_ranges,
        "hidden_ranges": lost_ranges,
        "manual_hidden_frames": sum(p.manually_hidden for p in track_points),
        "tracker_lost_frames": sum(p.confidence == 0 and not p.manually_hidden for p in track_points),
        "recovery_count": segment_id,
        "recovery_frames": [p.frame_idx for p in track_points if p.reinitialized],
        "loss_policy": "hide_until_reselection",
        "confidence_kind": "tracker success flag, not a calibrated probability",
        "warning": ("Some tracking frames are hidden after tracker loss or manual exclusion until reselection. Review the result."
                    if any(p.confidence == 0 for p in track_points) else ""),
    }


# ---------------------------------------------------------------------------
# Annotate Tracked Object
# ---------------------------------------------------------------------------
def annotate_tracked(
    video_path: str,
    track_data: List[dict],
    annotation: dict,
    output_path: Optional[str] = None,
    output_dir: str = "",
    on_progress: Optional[Callable] = None,
) -> str:
    """
    Render annotations/overlays on tracked object regions.

    Args:
        video_path: Source video path.
        track_data: List of TrackPoint dicts (from track_object).
        annotation: Annotation config dict with keys:
            - type: "box", "circle", "label", "blur"
            - color: (B, G, R) tuple (default: green)
            - thickness: Line thickness (default: 2)
            - label: Text label (for type="label")
        output_path: Output video path. Auto-generated if None.
        output_dir: Output directory.
        on_progress: Progress callback(pct, msg).

    Returns:
        Path to annotated output video.
    """
    if not ensure_package("cv2", "opencv-python"):
        raise RuntimeError("Failed to install opencv-python")
    import cv2

    if not os.path.isfile(video_path):
        raise FileNotFoundError(f"Video not found: {video_path}")
    if not track_data:
        raise ValueError("track_data is empty")

    if output_path is None:
        base = os.path.splitext(os.path.basename(video_path))[0]
        directory = output_dir or os.path.dirname(video_path)
        output_path = os.path.join(directory, f"{base}_annotated.mp4")

    ann_type = annotation.get("type", "box")
    color = tuple(annotation.get("color", (0, 255, 0)))
    thickness = int(annotation.get("thickness", 2))
    label_text = annotation.get("label", "")
    if ann_type not in {'box','circle','blur','label','image','stabilize'}:
        raise ValueError('Unknown tracking attachment type')
    overlay_image=None
    if ann_type=='image':
        from PIL import Image
        overlay_image=Image.open(annotation['image_path']).convert('RGBA')
    if ann_type=='label':
        from PIL import ImageFont
        from opencut.core.editing_toolkit import shape_title_text
        label_text=shape_title_text(label_text)
        label_font=ImageFont.truetype('arial.ttf',max(12,min(120,int(annotation.get('font_size',24)))))

    # Build frame_idx -> track_point lookup
    track_lookup = {}
    for pt in track_data:
        track_lookup[pt["frame_idx"]] = pt

    if on_progress:
        on_progress(5, "Annotating tracked regions...")

    info = get_video_info(video_path)
    w, h, fps = info["width"], info["height"], info["fps"]

    cap = FrameReader(video_path, info)

    _ntf = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
    tmp_video = _ntf.name
    _ntf.close()

    try: writer = FrameWriter(tmp_video, info)
    except Exception:
        cap.release(); raise

    total_frames = cap.frame_count
    frame_idx = 0

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            pt = track_lookup.get(frame_idx)
            if pt and pt.get("confidence", 0) > 0.3:
                px, py = pt["x"], pt["y"]
                pw, ph = pt["width"], pt["height"]

                if ann_type == "box":
                    cv2.rectangle(frame, (px, py), (px + pw, py + ph), color, thickness)
                elif ann_type == "circle":
                    cx = px + pw // 2
                    cy = py + ph // 2
                    radius = max(pw, ph) // 2
                    cv2.circle(frame, (cx, cy), radius, color, thickness)
                elif ann_type == "blur":
                    roi = frame[py:py + ph, px:px + pw]
                    if roi.size > 0:
                        blurred = cv2.GaussianBlur(roi, (31, 31), 0)
                        frame[py:py + ph, px:px + pw] = blurred
                elif ann_type == "label":
                    if label_text:
                        from PIL import Image,ImageDraw
                        image=Image.fromarray(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB))
                        draw=ImageDraw.Draw(image)
                        draw.text((max(0,px),max(0,py-30)),label_text,font=label_font,
                                  fill=(255,255,255),stroke_width=1,stroke_fill=(0,0,0))
                        import numpy as np
                        frame=cv2.cvtColor(np.asarray(image),cv2.COLOR_RGB2BGR)
                elif ann_type == 'image':
                    from PIL import Image
                    import numpy as np
                    image=Image.fromarray(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)).convert('RGBA')
                    stamp=overlay_image.resize((max(2,pw),max(2,ph)))
                    image.alpha_composite(stamp,(int(px),int(py)))
                    frame=cv2.cvtColor(np.asarray(image.convert('RGB')),cv2.COLOR_RGB2BGR)
                elif ann_type == 'stabilize':
                    import numpy as np
                    reference=track_data[0]
                    shift=np.float32([[1,0,reference['x']+reference['width']/2-px-pw/2],
                                      [0,1,reference['y']+reference['height']/2-py-ph/2]])
                    frame=cv2.warpAffine(frame,shift,(w,h),borderMode=cv2.BORDER_REFLECT_101)

            writer.write(frame)
            frame_idx += 1

            if on_progress and frame_idx % 30 == 0:
                pct = 5 + int((frame_idx / max(1, total_frames)) * 85)
                on_progress(min(pct, 92), f"Annotating frame {frame_idx}/{total_frames}...")

    finally:
        cap.release()
        writer.release()

    if on_progress:
        on_progress(93, "Encoding annotated video...")

    try:
        run_ffmpeg([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-threads", "1", "-i", tmp_video, "-threads", "1", "-i", video_path,
            "-map", "0:v", "-map", "1:a?",
            "-c:v", "copy",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-aac_coder", "fast", "-b:a", "192k",
            "-shortest", output_path,
        ], timeout=7200)
    finally:
        try:
            os.unlink(tmp_video)
        except OSError:
            pass

    if on_progress:
        on_progress(100, "Annotation complete!")
    return output_path


# ---------------------------------------------------------------------------
# Export Track Data
# ---------------------------------------------------------------------------
def export_track_data(
    track_data: List[dict],
    output_path: str,
    format: str = "json",
    on_progress: Optional[Callable] = None,
) -> str:
    """
    Export tracking data to a file.

    Args:
        track_data: List of TrackPoint dicts.
        output_path: Destination file path.
        format: "json" or "csv".
        on_progress: Progress callback(pct, msg).

    Returns:
        Path to exported file.
    """
    if not track_data:
        raise ValueError("track_data is empty")

    if on_progress:
        on_progress(10, f"Exporting track data as {format}...")

    if format == "csv":
        import csv
        with open(output_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=[
                "frame_idx", "timestamp", "x", "y", "width", "height", "confidence",
            ])
            writer.writeheader()
            for pt in track_data:
                writer.writerow({
                    "frame_idx": pt["frame_idx"],
                    "timestamp": pt["timestamp"],
                    "x": pt["x"],
                    "y": pt["y"],
                    "width": pt["width"],
                    "height": pt["height"],
                    "confidence": pt.get("confidence", 1.0),
                })
    else:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(track_data, f, indent=2)

    if on_progress:
        on_progress(100, "Track data exported!")
    return output_path
