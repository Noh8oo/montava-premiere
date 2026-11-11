"""Bounded local media previews for the user's library, without file moves."""
import base64
from pathlib import Path

from opencut.core import editing_toolkit as kit


def preview_media(filepath,output_dir):
    from opencut.utils.media import probe
    info=probe(filepath)
    if info.has_real_video:
        suffix=Path(filepath).suffix.lower()
        if suffix in {'.jpg','.jpeg','.png','.webp','.bmp','.tif','.tiff'}:
            output=Path(kit.artifact(output_dir,'library_preview','jpg'));mime='image/jpeg';kind='image'
            args=['-i',filepath,'-vf','scale=480:480:force_original_aspect_ratio=decrease','-frames:v','1',str(output)]
        else:
            output=Path(kit.artifact(output_dir,'library_preview','mp4'));mime='video/mp4';kind='video'
            args=['-i',filepath,'-t','5','-vf','scale=480:480:force_original_aspect_ratio=decrease:force_divisible_by=2',
                  '-c:v','libx264','-preset','fast','-crf','28','-c:a','aac','-b:a','64k','-movflags','+faststart',str(output)]
    elif info.has_audio:
        output=Path(kit.artifact(output_dir,'library_preview','wav'));mime='audio/wav';kind='audio'
        args=['-i',filepath,'-t','5','-vn','-ac','1','-ar','22050','-c:a','pcm_s16le',str(output)]
    else: raise ValueError('Preview supports decodable videos, images and audio')
    try:
        kit._ffmpeg(args)
        if output.stat().st_size>8_000_000: raise ValueError('Preview exceeds 8 MB; use a shorter source')
        data=base64.b64encode(output.read_bytes()).decode('ascii')
        return dict(preview_data_url='data:'+mime+';base64,'+data,kind=kind,
                    source=str(Path(filepath).resolve()),seconds_max=5,original_unchanged=True)
    finally: output.unlink(missing_ok=True)


def poster_frame(filepath,output_dir,start_frame=0):
    from io import BytesIO
    from PIL import Image
    from opencut.core.verified_video_frames import FrameReader
    from opencut.utils.media import probe
    info=probe(filepath)
    if not info.has_real_video: raise ValueError('Choose a video or image for the tracking box')
    reader=FrameReader(filepath,start_frame=start_frame)
    try:
        ok,frame=reader.read()
        if not ok:raise ValueError('Cannot decode the selected start frame')
        image=Image.fromarray(frame[:,:,::-1]);image.thumbnail((480,480))
        output=BytesIO();image.save(output,format='JPEG',quality=90)
        return dict(preview_data_url='data:image/jpeg;base64,'+base64.b64encode(output.getvalue()).decode('ascii'),
                    source_width=reader.width,source_height=reader.height,start_frame=reader.start_frame,
                    timestamp=reader.start_frame/reader.info['fps'],fps=reader.info['fps'],source_frame_count=reader.source_frame_count)
    finally:reader.release()
