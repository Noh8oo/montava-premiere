"""Optional MODNet portrait alpha mattes. No chroma-key fallback."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import time

from opencut.core import editing_toolkit as kit
from opencut.core.neural_voice import _check_cancelled, _ffmpeg
from opencut.core.workflow_review import digest
from opencut.security import validate_filepath

SHA='07c308cf0fc7e6e8b2065a12ed7fc07e1de8febb7dc7839d7b7f15dd66584df9'
_busy=threading.BoundedSemaphore(1)


def model_path():
    root=Path(__file__).resolve()
    bundled=root.parents[2]/'runtime/modnet/modnet.onnx'
    fallback=bundled if bundled.is_file() else root.parents[3]/'modnet-review/modnet.onnx'
    return Path(os.environ.get('OPENCUT_MODNET_MODEL',fallback)).resolve()


def status():
    p=model_path()
    return dict(available=p.is_file() and p.stat().st_size==25888640,engine='MODNet ONNX CPU',
        model_bytes=25888640,offline=True,experimental=True,
        warning='مخصص للأشخاص؛ راجع الشعر والأطراف وتذبذب القناع. معاينة الفيديو حتى 10 ثوانٍ، دون صوت.')


def inference_size(height,width):
    if min(height,width)<32 or max(height,width)/min(height,width)>3:
        raise ValueError('Portrait matting requires both dimensions >=32 and aspect ratio <=3')
    scale=512/min(height,width)
    return max(32,int(width*scale)//32*32),max(32,int(height*scale)//32*32)


def _session():
    if not status()['available'] or digest(model_path())!=SHA:
        raise RuntimeError('Install verified MODNet using scripts/fetch_modnet.py')
    import onnxruntime as ort
    options=ort.SessionOptions();options.intra_op_num_threads=2;options.inter_op_num_threads=1
    session=ort.InferenceSession(str(model_path()),sess_options=options,providers=['CPUExecutionProvider'])
    if len(session.get_inputs())!=1 or len(session.get_outputs())!=1:
        raise RuntimeError('Unexpected MODNet model contract')
    return session


def _read(path):
    import cv2,numpy as np
    image=cv2.imdecode(np.fromfile(str(path),dtype=np.uint8),cv2.IMREAD_COLOR)
    if image is None or image.size>20_000_000*3:
        raise ValueError('Choose a decodable image up to 20 megapixels')
    return image


def _write(path,image):
    import cv2
    ok,raw=cv2.imencode('.png',image)
    if not ok:raise RuntimeError('Could not encode matte PNG')
    raw.tofile(str(path))


def _alpha(session,bgr):
    import cv2,numpy as np
    h,w=bgr.shape[:2];rw,rh=inference_size(h,w)
    rgb=cv2.cvtColor(bgr,cv2.COLOR_BGR2RGB).astype(np.float32)
    tensor=np.transpose(cv2.resize((rgb-127.5)/127.5,(rw,rh),interpolation=cv2.INTER_AREA),(2,0,1))[None]
    raw=session.run(None,{session.get_inputs()[0].name:np.ascontiguousarray(tensor)})[0]
    if raw.shape!=(1,1,rh,rw) or not np.isfinite(raw).all():
        raise RuntimeError('Invalid MODNet alpha output')
    return np.uint8(np.rint(np.clip(cv2.resize(raw[0,0],(w,h),interpolation=cv2.INTER_LINEAR),0,1)*255))


def _preview(bgr,alpha):
    import numpy as np
    h,w=alpha.shape;y,x=np.indices((h,w));checker=np.where(((x//24+y//24)%2)[:,:,None],70,110)
    weight=alpha[:,:,None].astype(np.float32)/255
    return np.uint8(np.rint(bgr*weight+checker*(1-weight)))


def clean_islands(alpha,mode='off'):
    """Explicit single-subject cleanup; preserve original edge alpha values."""
    import cv2,numpy as np
    if not isinstance(alpha,np.ndarray) or alpha.ndim!=2 or alpha.dtype!=np.uint8:
        raise ValueError('Cleanup expects a two-dimensional uint8 alpha matte')
    if mode not in {'off','largest'}:raise ValueError('Choose off or largest matte cleanup')
    if mode=='off':return alpha.copy(),dict(mode=mode,removed_pixels=0,components=0)
    count,labels,stats,_=cv2.connectedComponentsWithStats((alpha>=32).astype(np.uint8),8)
    if count<=1:return alpha.copy(),dict(mode=mode,removed_pixels=0,components=0)
    main=1+int(np.argmax(stats[1:,cv2.CC_STAT_AREA]))
    # Scale the soft-edge margin with output resolution to retain fine hair.
    # This mode deliberately retains only one connected subject.
    radius=max(3,min(8,round(min(alpha.shape)/180)))
    support=cv2.dilate((labels==main).astype(np.uint8),np.ones((2*radius+1,2*radius+1),dtype=np.uint8))
    cleaned=alpha*support
    return cleaned,dict(mode=mode,removed_pixels=int(np.count_nonzero((alpha>0)&(cleaned==0))),
        components=count-1,retained_component_area=int(stats[main,cv2.CC_STAT_AREA]),
        warning='Single component cleanup can remove other people or detached hair/accessories; review the raw mask.')


def matte(filepath,output_dir,start=0,duration=3,on_progress=None,*,cleanup='off',temporal='off'):
    from opencut.utils.media import probe
    import cv2,numpy as np
    source=Path(validate_filepath(filepath));out=Path(output_dir).resolve();out.mkdir(parents=True,exist_ok=True)
    if cleanup not in {'off','largest'}:raise ValueError('Choose off or largest matte cleanup')
    if temporal not in {'off','motion'}:raise ValueError('Choose off or motion temporal matte')
    start=kit.number(start,0,86400,'preview start');duration=kit.number(duration,.1,10,'preview duration')
    is_image=source.suffix.lower() in {'.png','.jpg','.jpeg','.webp','.bmp'}
    original=digest(source)
    if not _busy.acquire(blocking=False):raise RuntimeError('Another MODNet preview is running')
    began=time.monotonic()
    try:
        session=_session()
        with tempfile.TemporaryDirectory(prefix='modnet_',dir=out) as temp:
            work=Path(temp);publish=work/'publish';publish.mkdir();frames=work/'frames';frames.mkdir()
            fps=24;count=1
            if is_image:
                image=_read(source)
                # Bound output and inference work while preserving aspect ratio.
                factor=min(1,1280/max(image.shape[:2]))
                if factor<1:image=cv2.resize(image,None,fx=factor,fy=factor,interpolation=cv2.INTER_AREA)
                inputs=[None]
            else:
                info=probe(str(source))
                if not info.has_real_video or start>=info.duration:raise ValueError('Choose a video and a start before its end')
                duration=min(duration,info.duration-start)
                if shutil.disk_usage(out).free<2*1024**3:raise RuntimeError('Matte preview needs 2 GiB free temporary disk space')
                _ffmpeg(['-v','error','-ss',str(start),'-i',str(source),'-t',str(duration),'-an',
                    '-vf',"fps=24,scale=w='min(1280,iw)':h='min(1280,ih)':force_original_aspect_ratio=decrease",str(frames/'input_%06d.png')])
                inputs=sorted(frames.glob('input_*.png'));count=len(inputs)
                if not 1<=count<=240:raise ValueError('Matte preview exceeds 240 frames')
            h=w=0;cleanup_records=[];temporal_records=[]
            stabilizer=None
            if temporal=='motion' and not is_image:
                from opencut.core.matte_temporal import TemporalMatte
                stabilizer=TemporalMatte()
            for index,path in enumerate(inputs):
                _check_cancelled()
                if path is not None:image=_read(path)
                h,w=image.shape[:2];raw_alpha=_alpha(session,image)
                alpha,cleanup_record=clean_islands(raw_alpha,cleanup);cleanup_records.append(cleanup_record)
                if stabilizer is not None:
                    alpha,temporal_record=stabilizer.filter(image,alpha);temporal_records.append(temporal_record)
                _check_cancelled()
                if index==0:
                    _write(publish/'preview.png',_preview(image,alpha));_write(publish/'mask.png',alpha)
                    _write(publish/'raw_mask.png',raw_alpha);_write(publish/'raw_preview.png',_preview(image,raw_alpha))
                rgba=np.dstack([image,alpha])
                _write(publish/'person.png' if is_image else work/f'alpha_{index:06d}.png',rgba)
                if on_progress:on_progress(10+80*(index+1)/count,'عزل الشخص محليًا؛ راجع القناع قبل الإدراج')
            if not is_image:
                _ffmpeg(['-v','error','-framerate',str(fps),'-i',str(work/'alpha_%06d.png'),'-an',
                    '-c:v','prores_ks','-profile:v','4','-pix_fmt','yuva444p10le','-alpha_bits','16',str(publish/'person.mov')])
                _ffmpeg(['-v','error','-xerror','-i',str(publish/'person.mov'),'-f','null','-'])
            if digest(source)!=original:raise RuntimeError('Source changed during portrait matting')
            result=dict(engine='MODNet ONNX CPU',model_sha256=SHA,source_sha256=original,neural_matting=True,cloud_used=False,
                asset_sha256=digest(publish/('person.png' if is_image else 'person.mov')),
                width=w,height=h,frames=count,fps=None if is_image else fps,duration=None if is_image else count/fps,
                source_start=start if not is_image else 0,seconds=round(time.monotonic()-began,3),
                alpha_mode='straight',audio_included=False,temporally_stabilized=any(r['changed_pixels'] for r in temporal_records),human_review_required=True,
                temporal_mode=temporal,temporal_records=temporal_records,
                temporal_method='OpenCV flow-assisted alpha filtering; not another neural model' if stabilizer is not None else None,
                cleanup=cleanup,cleanup_records=cleanup_records,
                warning='قناع شخص عصبي يحتاج مراجعة الشعر والأطراف. الفيديو معاينة شفافة 24fps حتى 10 ثوانٍ دون صوت؛ احتفظ بصوت المصدر.'+
                    (' تخفيف التذبذب مع تعويض الحركة تجريبي؛ راجع التأخر والأشباح.' if stabilizer is not None else ' تخفيف التذبذب مغلق.')+
                    (' تنظيف الشخص الواحد قد يزيل أشخاصًا أو عناصر منفصلة؛ قارن القناع الأصلي.' if cleanup=='largest' else ''))
            (publish/'receipt.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            _check_cancelled();final=Path(kit.artifact(out,'person_matte','work'));publish.rename(final)
            return dict(result,output_path=str(final/('person.png' if is_image else 'person.mov')),
                poster_path=str(final/'preview.png'),mask_path=str(final/'mask.png'),raw_mask_path=str(final/'raw_mask.png'),
                raw_poster_path=str(final/'raw_preview.png'),receipt_path=str(final/'receipt.json'))
    finally:_busy.release()
