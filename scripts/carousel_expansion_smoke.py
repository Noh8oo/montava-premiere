"""Sixteen real layouts, changing video textures, alpha and FilmCraft export."""
import json
import os
from pathlib import Path
import shutil
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
WORK=ROOT.parent/'carousel-expansion';WORK.mkdir(exist_ok=True)
os.environ.setdefault('OPENCUT_HOME',str(WORK/'profile'))


def main():
    import numpy as np
    from PIL import Image,ImageDraw
    from opencut.core import carousel,editing_toolkit as kit
    from opencut.core.workflow_review import digest
    from opencut.core.filmcraft_graphics import place_asset
    from opencut.core.filmcraft_project_tools import _run
    from opencut.utils.media import probe
    out=ROOT.parents[1]/'outputs/Editing-Expansion-2026-10-30';out.mkdir(exist_ok=True)
    report=dict(layouts=[],checks=[])
    def save():(out/'Carousel-Acceptance.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    def check(name,**data):report['checks'].append(dict(name=name,status='passed',**data));save();print('PASS',name,flush=True)
    assets=[]
    for i,color in enumerate(['#169c70','#deac36','#6a4aca','#e874a0','#6098c0']):
        image=Image.new('RGB',(600,400),color);draw=ImageDraw.Draw(image)
        draw.rectangle((20,20,580,380),outline='white',width=8);draw.text((45,45),'CARD '+str(i+1),fill='white',font_size=55)
        path=WORK/f'card-{i}.png';image.save(path);assets.append(str(path))
    before=[digest(p) for p in assets]
    contact=Image.new('RGB',(360*4,240*4),'#15202d');draw=ImageDraw.Draw(contact)
    hashes=[]
    for i,look in enumerate(carousel.LOOKS):
        rendered=carousel.render_carousel(assets,str(WORK),look=look,duration=1,width=360,camera='static')
        assert rendered['decode_ok'] and rendered['alpha_verified']
        image=Image.open(rendered['preview_path']).convert('RGBA')
        assert image.getchannel('A').getextrema()==(0,255)
        hashes.append(digest(rendered['preview_path']))
        x,y=(i%4)*360,(i//4)*240
        base=Image.new('RGBA',image.size,'#15202d');base.alpha_composite(image)
        contact.paste(base.convert('RGB'),(x,y+25));draw.text((x+8,y+6),look,fill='white',font_size=16)
        report['layouts'].append(dict(look=look,output=rendered['output_path'],preview=rendered['preview_path'],alpha_verified=True))
        save();print('PASS layout',look,flush=True)
    assert len(set(hashes))==16
    contact_path=out/'Carousel-16-Layouts.png';contact.save(contact_path)
    check('sixteen_distinct_layouts_rendered_with_alpha',contact_sheet=str(contact_path))
    clip=WORK/'changing-colors.mp4'
    kit._ffmpeg(['-f','lavfi','-i','color=c=blue:s=320x240:r=24:d=0.5',
                 '-f','lavfi','-i','color=c=red:s=320x240:r=24:d=0.5',
                 '-filter_complex','[0:v][1:v]concat=n=2:v=1:a=0[v]','-map','[v]',
                 '-an','-c:v','libx264','-preset','fast',str(clip)])
    video=carousel.render_carousel([assets[0],str(clip),assets[1]],str(WORK),look='grid',duration=2,width=640,aspect='square',camera='static')
    assert video['video_cards']==1 and probe(video['output_path']).video.height==640
    samples=[]
    for i,t in enumerate([.1,.7,1.1]):
        path=WORK/f'video-frame-{i}.png';kit._ffmpeg(['-ss',str(t),'-i',video['output_path'],'-frames:v','1',str(path)])
        rgba=np.asarray(Image.open(path).convert('RGBA'));rgb=rgba[:,:,:3].astype(int)
        blue=int(np.sum((rgb[:,:,2]>150)&(rgb[:,:,2]>rgb[:,:,0]+60)&(rgba[:,:,3]>0)))
        samples.append(blue)
    assert samples[0]>samples[1]+500 and abs(samples[0]-samples[2])<100,samples
    check('video_cards_change_frames_and_repeat_deterministically',result=video,blue_pixel_counts=samples)
    portrait=carousel.render_carousel(assets,str(WORK),look='helix',duration=1,width=360,aspect='portrait',camera='orbit',spacing=1.2,card_scale=.9)
    assert (portrait['width'],portrait['height'])==(360,640)
    check('portrait_orbit_spacing_and_size_controls_render',result=portrait)
    project=ROOT.parent/'workflow-expansion/proxy-source.fcproj';project_hash=digest(project)
    placed=place_asset(str(project),str(WORK),video['output_path'],start=1,duration=2)
    assert placed['verification_status']=='verified'
    movie=out/'Video-Carousel-FilmCraft.mp4'
    _run(placed['output_path'],WORK/'host-data','file.exportMedia',dict(path=str(movie),format='h264',wait=True))
    kit._ffmpeg(['-v','error','-xerror','-i',str(movie),'-f','null','-'])
    assert abs(probe(str(movie)).duration-6)<.05 and digest(project)==project_hash
    assert [digest(p) for p in assets]==before
    shutil.copyfile(video['output_path'],out/'Video-Cards-Transparent.mov')
    check('transparent_video_carousel_placed_on_new_track_and_exported',project=placed['output_path'],movie=str(movie),original_project_unchanged=True)


if __name__=='__main__':main()
