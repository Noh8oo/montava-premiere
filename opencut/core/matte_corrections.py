"""Reviewable manual alpha strokes on new copies of bounded MODNet assets."""
import base64
import json
from pathlib import Path
import tempfile
import time

from opencut.core import editing_toolkit as kit
from opencut.core.neural_voice import _check_cancelled, _ffmpeg
from opencut.core.person_matte import _read, _write, _preview
from opencut.core.workflow_review import digest
from opencut.security import validate_filepath


def _load(receipt_path):
    from opencut.utils.media import probe
    receipt=Path(validate_filepath(receipt_path)).resolve()
    if receipt.name!='receipt.json' or receipt.stat().st_size>1_000_000:
        raise ValueError('Choose a MODNet receipt.json')
    data=json.loads(receipt.read_text(encoding='utf-8'))
    if not isinstance(data,dict) or data.get('engine')!='MODNet ONNX CPU' or data.get('neural_matting') is not True:
        raise ValueError('Choose a verified MODNet result')
    movie=receipt.parent/'person.mov';asset=movie if movie.is_file() else receipt.parent/'person.png'
    validate_filepath(str(asset));info=probe(str(asset))
    if movie.is_file():
        if not info.has_real_video or not .01<info.duration<=10.05 or abs(info.video.fps-24)>.01:
            raise ValueError('Manual preview accepts a MODNet video up to ten seconds at 24fps')
        if max(info.video.width,info.video.height)>1280:raise ValueError('Manual matte dimensions exceed preview bounds')
        duration=info.duration
    else:
        _rgba(asset);duration=1
    if data.get('asset_sha256') and digest(asset)!=data['asset_sha256']:
        raise ValueError('MODNet result changed since publication')
    return receipt,data,asset,duration


def _rgba(path):
    import cv2,numpy as np
    image=cv2.imdecode(np.fromfile(str(path),dtype=np.uint8),cv2.IMREAD_UNCHANGED)
    if image is None or image.dtype!=np.uint8 or image.ndim!=3 or image.shape[2]!=4 or max(image.shape[:2])>1280:
        raise ValueError('Choose a bounded image with alpha')
    return image


def preview(receipt_path,preview_time=0):
    receipt,data,asset,duration=_load(receipt_path)
    original_receipt=digest(receipt);original_asset=digest(asset)
    preview_time=kit.number(preview_time,0,max(0,duration-1/24),'preview time')
    frame_index=int(preview_time*24+1e-9) if asset.suffix=='.mov' else 0
    # Model exports already retain the first frame's checker preview.
    poster=receipt.parent/'preview.png'
    if not poster.is_file() or poster.stat().st_size>6_000_000:raise ValueError('Missing bounded matte preview')
    image=_read(poster);h,w=image.shape[:2];encoded=poster.read_bytes()
    if (data.get('width'),data.get('height'))!=(w,h):raise ValueError('Preview dimensions do not match the matte receipt')
    if frame_index:
        with tempfile.TemporaryDirectory(prefix='matte_frame_') as temp:
            frame=Path(temp)/'frame.png'
            _ffmpeg(['-v','error','-ss',str(frame_index/24),'-i',str(asset),'-frames:v','1','-pix_fmt','rgba',str(frame)])
            rgba=_rgba(frame);_write(frame,_preview(rgba[:,:,:3],rgba[:,:,3]));encoded=frame.read_bytes()
    if digest(receipt)!=original_receipt or digest(asset)!=original_asset:raise ValueError('Matte changed while loading editor')
    return dict(receipt_path=str(receipt),receipt_sha256=original_receipt,asset_sha256=original_asset,
        width=w,height=h,duration=duration,is_video=asset.suffix=='.mov',frame_index=frame_index,preview_time=frame_index/24,
        preview_data_url='data:image/png;base64,'+base64.b64encode(encoded).decode('ascii'),
        warning='الفرشاة ثابتة خلال الفترة المحددة. فعّل التتبّع لتجربة تحريك الضربة مع المنطقة من الإطار المعروض.')


def validate_strokes(strokes,duration):
    if not isinstance(strokes,list) or not 1<=len(strokes)<=100:raise ValueError('Draw between 1 and 100 strokes')
    clean=[];total=0
    for stroke in strokes:
        if not isinstance(stroke,dict) or stroke.get('mode') not in {'erase','show'}:raise ValueError('Choose erase or show')
        if any(isinstance(stroke.get(k),bool) for k in ['radius','start','end']):raise ValueError('Invalid numeric brush value')
        radius=kit.number(stroke.get('radius'),.002,.15,'brush radius')
        start=kit.number(stroke.get('start'),0,duration,'stroke start');end=kit.number(stroke.get('end'),0,duration,'stroke end')
        if end<=start:raise ValueError('Stroke end must follow start')
        points=stroke.get('points')
        if not isinstance(points,list) or not 1<=len(points)<=300:raise ValueError('Invalid brush points')
        total+=len(points)
        if total>10000:raise ValueError('Too many brush points')
        coords=[]
        for point in points:
            if not isinstance(point,list) or len(point)!=2:raise ValueError('Invalid brush point')
            if any(isinstance(x,bool) for x in point):raise ValueError('Invalid brush point')
            coords.append([kit.number(x,0,1,'brush coordinate') for x in point])
        track=stroke.get('track',False)
        if type(track) is not bool:raise ValueError('Invalid brush tracking option')
        if track and abs(start*24-round(start*24))>1e-5:raise ValueError('Start a tracked stroke at a video frame')
        clean.append(dict(mode=stroke['mode'],radius=radius,start=start,end=end,points=coords,track=track))
    return clean


def paint(alpha,strokes,timestamp):
    import cv2,numpy as np
    result=alpha.copy();h,w=alpha.shape
    for stroke in strokes:
        # A UI interval built as frame/24 + 1/24 may round a fraction above
        # the next frame. Preserve half-open frame ranges despite float noise.
        if not stroke['start']<=timestamp+1e-12<stroke['end']:continue
        mask=np.zeros_like(alpha);radius=max(1,round(stroke['radius']*min(h,w)))
        points=[(round(p[0]*(w-1)),round(p[1]*(h-1))) for p in stroke['points']]
        for a,b in zip(points,points[1:]):cv2.line(mask,a,b,255,2*radius,cv2.LINE_AA)
        for point in points:cv2.circle(mask,point,radius,255,-1,cv2.LINE_AA)
        result=(np.rint(result.astype(np.float32)*(1-mask.astype(np.float32)/255)).astype(np.uint8)
                if stroke['mode']=='erase' else np.maximum(result,mask))
    return result


def apply(receipt_path,receipt_sha256,asset_sha256,strokes,output_dir):
    began=time.monotonic()
    receipt,data,asset,duration=_load(receipt_path)
    if digest(receipt)!=receipt_sha256 or digest(asset)!=asset_sha256:
        raise ValueError('Matte or receipt changed; reopen the editor')
    strokes=validate_strokes(strokes,duration)
    out=Path(output_dir).resolve();out.mkdir(parents=True,exist_ok=True)
    is_video=asset.suffix=='.mov'
    tracked=[i for i,s in enumerate(strokes) if s['track']]
    if tracked and (not is_video or len(tracked)>8):
        raise ValueError('Follow motion supports up to eight strokes on video')
    if is_video:
        import shutil
        if shutil.disk_usage(out).free<2*1024**3:raise RuntimeError('Manual preview requires 2 GiB temporary space')
    with tempfile.TemporaryDirectory(prefix='matte_edit_',dir=out) as temp:
        work=Path(temp);publish=work/'publish';publish.mkdir()
        if is_video:
            _ffmpeg(['-v','error','-i',str(asset),'-pix_fmt','rgba','-frames:v','241',str(work/'input_%06d.png')])
            inputs=sorted(work.glob('input_*.png'))
            if not 1<=len(inputs)<=240:raise ValueError('Manual correction preview exceeds frame bound')
        else:inputs=[asset]
        affected=0
        tracks={};lost={}
        if tracked:
            import cv2
            from opencut.core.matte_brush_tracking import BrushTrack
        for index,path in enumerate(inputs):
            _check_cancelled();rgba=_rgba(path)
            timestamp=index/24 if is_video else 0
            active=strokes
            if tracked:
                gray=cv2.cvtColor(rgba,cv2.COLOR_BGRA2GRAY)
                active=[]
                for ident,stroke in enumerate(strokes):
                    if not stroke['track']:
                        active.append(stroke)
                    elif stroke['start']<=timestamp+1e-12<stroke['end'] and ident not in lost:
                        if ident not in tracks:
                            tracks[ident]=BrushTrack(gray,rgba[:,:,3],stroke)
                            active.append(stroke)
                        else:
                            points=tracks[ident].step(gray,rgba[:,:,3])
                            if points is None:
                                lost[ident]=index
                            else:
                                active.append(dict(stroke,points=points))
            alpha=paint(rgba[:,:,3],active,timestamp)
            if (alpha!=rgba[:,:,3]).any():affected+=1
            rgba[:,:,3]=alpha
            _write(publish/'person.png' if not is_video else work/f'output_{index:06d}.png',rgba)
            if index==0:
                _write(publish/'preview.png',_preview(rgba[:,:,:3],alpha));_write(publish/'mask.png',alpha)
        if is_video:
            _ffmpeg(['-v','error','-framerate','24','-i',str(work/'output_%06d.png'),'-an','-c:v','prores_ks',
                '-profile:v','4','-pix_fmt','yuva444p10le','-alpha_bits','16',str(publish/'person.mov')])
            _ffmpeg(['-v','error','-xerror','-i',str(publish/'person.mov'),'-f','null','-'])
        if digest(receipt)!=receipt_sha256 or digest(asset)!=asset_sha256:raise ValueError('Matte changed during correction')
        result=dict(data,manual_correction=True,manual_strokes=strokes,affected_frames=affected,
            parent_temporally_stabilized=data.get('temporally_stabilized',False),temporally_stabilized=False,
            temporal_filter_after_manual_edits=False,
            processing_stage='manual_alpha_correction',seconds=round(time.monotonic()-began,3),parent_processing_seconds=data.get('seconds'),
            parent_receipt_path=str(receipt),parent_asset_sha256=asset_sha256,tracked_corrections=bool(tracked),
            tracking_lost_at_frame=lost,
            asset_sha256=digest(publish/('person.mov' if is_video else 'person.png')),
            warning=('التتبّع تجريبي ويتوقف عند فقدان الهدف. راجع كامل المقطع قبل الإدراج.' if tracked else
                     'تصحيح يدوي على نسخة بضربات ثابتة. راجع كامل المقطع قبل الإدراج.'))
        (publish/'receipt.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        _check_cancelled();final=Path(kit.artifact(out,'corrected_matte','work'));publish.rename(final)
        return dict(result,output_path=str(final/('person.mov' if is_video else 'person.png')),
            poster_path=str(final/'preview.png'),mask_path=str(final/'mask.png'),receipt_path=str(final/'receipt.json'))
