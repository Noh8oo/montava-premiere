"""Deterministic image/video card carousels with transparent host-ready output."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from opencut.core import editing_toolkit as kit
from opencut.security import validate_filepath

ROOT=Path(__file__).resolve().parents[2]
LOOKS=('ring','cover_flow','fan','helix','vertical_ring','cylinder','grid','wall',
       'wave','tunnel','stack','deck','arc','spiral','ribbon','ticker')
CAMERAS=('auto','static','orbit','push_in','pull_out')


def _stop(process):
    import psutil
    try:
        root=psutil.Process(process.pid);children=root.children(recursive=True)
        for child in reversed(children):
            try:child.terminate()
            except psutil.NoSuchProcess:pass
        root.terminate()
        _,alive=psutil.wait_procs([*children,root],timeout=3)
        for child in alive:
            try:child.kill()
            except psutil.NoSuchProcess:pass
    except psutil.NoSuchProcess:pass
    process.wait(timeout=10)


def _render(scratch,frames,on_progress=None,cancelled=None):
    node=shutil.which('node') or 'C:/Program Files/nodejs/node.exe'
    deadline=time.monotonic()+600;cancel_time=None
    with (scratch/'renderer.log').open('w',encoding='utf-8') as log:
        process=subprocess.Popen([node,str(ROOT/'scripts/render_carousel.cjs'),str(scratch)],stdout=log,stderr=log,
                                 creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:
            while process.poll() is None:
                if cancelled and cancelled():
                    (scratch/'CANCEL').touch(exist_ok=True)
                    if cancel_time is None:cancel_time=time.monotonic()
                if time.monotonic()>deadline or (cancel_time and time.monotonic()-cancel_time>15):
                    _stop(process);raise RuntimeError('Carousel rendering cancelled or timed out')
                if on_progress:
                    try:count=int((scratch/'progress').read_text());on_progress(10+round(count/frames*65),'Rendering local 3D cards')
                    except (ValueError,OSError):pass
                try:process.wait(timeout=.5)
                except subprocess.TimeoutExpired:pass
        finally:
            if process.poll() is None:_stop(process)
    if process.returncode:
        detail=(scratch/'renderer.log').read_text(encoding='utf-8',errors='replace')[-1500:]
        raise RuntimeError('Local carousel renderer failed: '+detail)
    if cancelled and cancelled():raise RuntimeError('Carousel rendering cancelled')


def render_carousel(images,output_dir,look='ring',duration=2,width=640,on_progress=None,cancelled=None,
                    *,aspect='landscape',camera='auto',spacing=1,card_scale=1,video_start=0):
    from PIL import Image,ImageOps
    from opencut.utils.media import probe
    if look not in LOOKS:raise ValueError('Choose one of the sixteen carousel layouts')
    if camera not in CAMERAS:raise ValueError('Unknown camera motion')
    if aspect not in {'landscape','portrait','square'}:raise ValueError('Choose landscape, portrait or square')
    if not isinstance(images,list) or not 3<=len(images)<=8:raise ValueError('Choose 3–8 local images or videos')
    if isinstance(width,bool) or width not in {360,640,720,960}:raise ValueError('Carousel width must be 360, 640, 720 or 960')
    width=int(width)
    if any(isinstance(v,bool) for v in [duration,spacing,card_scale,video_start]):raise ValueError('Carousel controls must be numeric')
    spacing=kit.number(spacing,.6,2,'card spacing');card_scale=kit.number(card_scale,.6,1.4,'card size')
    video_start=kit.number(video_start,0,120,'video start')
    duration=kit.number(duration,1,10,'carousel duration');fps=24;frames=round(duration*fps);duration=frames/fps
    height=round((width*9/16 if aspect=='landscape' else width*16/9 if aspect=='portrait' else width)/2)*2
    assets=[]
    for value in images:
        path=Path(validate_filepath(value))
        suffix=path.suffix.lower()
        kind='image' if suffix in {'.png','.jpg','.jpeg','.webp'} else 'video' if suffix in {'.mp4','.mov','.webm','.mkv'} else None
        if kind is None:raise ValueError('Choose PNG/JPEG/WebP or MP4/MOV/WebM/MKV cards')
        if path.stat().st_size>(25_000_000 if kind=='image' else 250_000_000):raise ValueError('Image exceeds 25 MB or video exceeds 250 MB')
        if kind=='video':
            info=probe(str(path))
            if not info.has_real_video or info.duration<=video_start or info.duration>7200:raise ValueError('Choose a decodable video and a start inside its duration')
        with path.open('rb') as handle:digest=hashlib.file_digest(handle,'sha256').hexdigest()
        assets.append((path,digest,kind))
    manifest=json.loads((ROOT/'third_party/polish-tools-sources.json').read_text(encoding='utf-8'))['three']
    Path(output_dir).mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='carousel_',dir=output_dir) as temporary:
        scratch=Path(temporary)
        for row in manifest['files']:
            if not row['filename'].endswith('.js'):continue
            source=ROOT/'third_party/threejs'/row['filename'];data=source.read_bytes()
            if hashlib.sha256(data).hexdigest()!=row['sha256']:raise RuntimeError('Three.js files changed; verify the bundled renderer')
            (scratch/row['filename']).write_bytes(data)
        prepared=[];video_cards=[]
        for index,(path,digest,kind) in enumerate(assets):
            if cancelled and cancelled():raise RuntimeError('Carousel preparation cancelled')
            if kind=='image':
                with Image.open(path) as image:
                    if image.width*image.height>20_000_000:raise ValueError('Carousel image exceeds 20 megapixels')
                    image=ImageOps.exif_transpose(image).convert('RGB')
                    card=ImageOps.pad(image,(600,400),color='#14202c',method=Image.Resampling.LANCZOS)
                    name=f'asset_{index}.png';card.save(scratch/name);prepared.append(name)
            else:
                folder=scratch/f'video_{index}';folder.mkdir()
                kit._ffmpeg(['-ss',str(video_start),'-i',str(path),'-an','-vf',
                    'fps=24,scale=600:400:force_original_aspect_ratio=decrease,pad=600:400:(ow-iw)/2:(oh-ih)/2:color=0x14202c',
                    '-frames:v',str(frames),'-q:v','3',str(folder/'%05d.jpg')])
                decoded=sorted(folder.glob('*.jpg'))
                if not decoded:raise RuntimeError('Video card produced no frames')
                names=[p.relative_to(scratch).as_posix() for p in decoded]
                prepared.append(names[0]);video_cards.append(dict(index=index,frames=[names[i%len(names)] for i in range(frames)],source_frames=len(names)))
        config=dict(images=prepared,video_cards=video_cards,look=look,frames=frames,width=width,height=height,
                    camera=camera,spacing=spacing,card_scale=card_scale)
        (scratch/'config.json').write_text(json.dumps(config),encoding='utf-8')
        (scratch/'index.html').write_text('<!doctype html><html><meta charset="utf-8"><style>html,body{margin:0;background:transparent;overflow:hidden}canvas{display:block}</style><script type="module" src="/scene.js"></script></html>',encoding='utf-8')
        shutil.copyfile(ROOT/'scripts/carousel-scene.js',scratch/'scene.js')
        _render(scratch,frames,on_progress,cancelled)
        first=scratch/'frames/00000.png'
        with Image.open(first) as image:
            if image.convert('RGBA').getchannel('A').getextrema()!=(0,255):raise RuntimeError('Carousel did not render both visible cards and transparent background')
        video=scratch/'carousel.mov'
        kit._ffmpeg(['-framerate',str(fps),'-i',str(scratch/'frames/%05d.png'),'-an','-c:v','prores_ks','-profile:v','4',
                     '-pix_fmt','yuva444p10le','-alpha_bits','16',str(video)])
        if cancelled and cancelled():raise RuntimeError('Carousel rendering cancelled')
        info=probe(str(video))
        if not info.has_real_video or abs(info.duration-duration)>.05:raise RuntimeError('Carousel video duration verification failed')
        kit._ffmpeg(['-i',str(video),'-f','null','-'])
        alpha=scratch/'alpha.png';kit._ffmpeg(['-i',str(video),'-vf','alphaextract','-frames:v','1',str(alpha)])
        with Image.open(alpha) as image:
            low,high=image.getextrema()
            if low!=0 or high<=0:raise RuntimeError('Encoded carousel lost its alpha channel')
        for path,digest,kind in assets:
            with path.open('rb') as handle:current=hashlib.file_digest(handle,'sha256').hexdigest()
            if current!=digest:raise ValueError('An image changed during rendering')
        target=Path(kit.artifact(output_dir,'carousel','mov'));preview=target.with_suffix('.png');recipe=target.with_suffix('.json')
        shutil.copyfile(video,target);shutil.copyfile(first,preview)
        result=dict(engine='Three.js',engine_version=manifest['version'],look=look,duration=duration,width=width,height=height,fps=fps,
                    images=[dict(path=str(path.resolve()),sha256=digest,kind=kind) for path,digest,kind in assets],
                    video_cards=len(video_cards),aspect=aspect,camera=camera,spacing=spacing,card_scale=card_scale,video_start=video_start,
                    output_path=str(target),preview_path=str(preview),spec_path=str(recipe),alpha_verified=True,decode_ok=True,
                    native_editable_3d=False,requires_review=True,original_unchanged=True,
                    warning='فيديو شفاف مرسوم من الصور وبطاقات الفيديو دون صوتها؛ البطاقات القصيرة تتكرر. الوصفة تحفظ إعدادات إعادة التوليد، وليست كائنات 3D أصلية داخل المضيف.')
        recipe.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    if on_progress:on_progress(100,'Transparent carousel ready for review')
    return result
