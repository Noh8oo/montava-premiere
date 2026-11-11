"""A local recipe gallery built from OpenCut engines; AI edits a bounded spec."""
import json
import math
from pathlib import Path
import re
from contextlib import contextmanager
import os
import shutil
import uuid

from opencut.core import editing_toolkit as kit

TEXT=('bounce','elastic','typewriter','wave','cascade','spiral','explode','assemble','fade_in','slide_up','slide_left','scale_pop')
DATA=('bar_chart','line_chart','counter','label','pie_chart','progress_bar')
SHAPE=('morph','draw_stroke','fill_fade','scale_rotate')
COMPOSITE=('comparison','milestones')
THEMES=tuple(kit.TITLE_STYLES)


@contextmanager
def _scratch(output_dir):
    # Windows tempfile.mkdtemp retries PermissionError up to TMP_MAX when
    # access(W_OK) reports true. That can spin for minutes on a denied parent.
    # Keep private temp permissions, but make permission failures immediate.
    parent=Path(output_dir).resolve();scratch=parent/('gallery_'+uuid.uuid4().hex)
    try:os.mkdir(scratch,0o700)
    except PermissionError:raise RuntimeError('Cannot create private render folder; select a writable output subfolder') from None
    try:yield scratch
    finally:
        if scratch.is_symlink():scratch.unlink()
        elif scratch.resolve().parent==parent:shutil.rmtree(scratch)


def catalog():
    return [dict(id=kind+'_'+preset+'_'+theme,kind=kind,preset=preset,theme=theme,
                 author='OpenCut engines / local recipe',
                 prompt='Create a '+preset.replace('_',' ')+' scene with '+theme+' colours and my channel name',
                 editable_spec=True,native_editable_layers=False)
            for kind,presets in [('text',TEXT),('data',DATA),('shape',SHAPE),('composite',COMPOSITE)]
            for preset in presets for theme in THEMES]


def validate_spec(spec):
    if not isinstance(spec,dict) or set(spec)-{'recipe','title','brand','values','duration','accent'}:
        raise ValueError('Scene spec contains unsupported fields')
    choices={r['id']:r for r in catalog()}
    if spec.get('recipe') not in choices: raise ValueError('Select an existing gallery recipe')
    result=dict(recipe=spec['recipe'])
    for field,default,limit in [('title','Your story',160),('brand','',80)]:
        value=spec.get(field,default)
        if not isinstance(value,str) or len(value)>limit or '\x00' in value: raise ValueError('Invalid '+field)
        result[field]=' '.join(value.split())
    if not result['title']: raise ValueError('Enter a scene title')
    values=spec.get('values',[10,35,70,100])
    if not isinstance(values,list) or not 1<=len(values)<=12: raise ValueError('Provide 1–12 numeric data values')
    result['values']=[kit.number(v,0,1e9,'scene data value') for v in values]
    if not max(result['values']): raise ValueError('At least one scene value must be positive')
    result['duration']=kit.number(spec.get('duration',3),.5,15,'scene duration')
    accent=spec.get('accent',kit.TITLE_STYLES[choices[result['recipe']]['theme']]['color'])
    if not isinstance(accent,str) or not re.fullmatch('#[0-9A-Fa-f]{6}',accent): raise ValueError('Accent must be a six-digit hex colour')
    result['accent']=accent
    return result


def plan_scene(description,recipe,config=None):
    from dataclasses import replace
    from opencut.core.llm_settings import resolve_llm_config
    from opencut.core.llm import query_llm,validate_openrouter_model
    if not isinstance(description,str) or not description.strip() or len(description)>2000: raise ValueError('Describe the scene in 1–2000 characters')
    cfg=config or resolve_llm_config()
    if cfg.provider!='openrouter': raise ValueError('Scene AI requires OpenRouter / Qwen3.8 Flash')
    validate_openrouter_model(cfg.model)
    if not cfg.api_key: raise ValueError('Set the OpenRouter key in Settings')
    base=validate_spec(dict(recipe=recipe))
    system='Return a JSON scene specification, never code, paths or instructions. Allowed keys only: recipe,title,brand,values,duration,accent. recipe must remain the supplied recipe. title<=160 chars,brand<=80,values 1–12 numbers between 0 and 1e9,duration .5–15 seconds,accent #RRGGBB. Follow the user language and requested brand. Values must be supplied by the user; otherwise use demonstration data [10,35,70,100].'
    response=query_llm(json.dumps(dict(request=description,base_spec=base),ensure_ascii=False),
                       replace(cfg,max_tokens=1500,temperature=.2),system_prompt=system)
    if response.error: raise RuntimeError(response.error)
    raw=re.sub(r'^```(?:json)?\s*|\s*```$','',response.text.strip())
    try: spec=validate_spec(json.loads(raw))
    except (json.JSONDecodeError,ValueError): raise ValueError('Scene model returned an invalid spec; nothing was rendered') from None
    if spec['recipe']!=recipe: raise ValueError('Scene model changed the selected recipe')
    return dict(spec=spec,model=response.model,provider=response.provider,tokens_used=response.tokens_used,
                requires_review=True,code_generated=False)


def _composite(output,recipe,spec,w,h,fps,bg):
    from PIL import Image,ImageDraw,ImageFont
    import numpy as np
    from opencut.core.verified_video_frames import FrameWriter
    font=ImageFont.truetype('arial.ttf',max(12,h//14))
    writer=FrameWriter(output,dict(width=w,height=h,fps=fps))
    try:
        for frame in range(round(spec['duration']*fps)):
            t=frame/max(1,round(spec['duration']*fps)-1);p=kit.bezier_progress(t)
            image=Image.new('RGB',(w,h),bg);draw=ImageDraw.Draw(image)
            if recipe=='typewriter_ar':
                phrase=' '.join(spec['title'].split()[:math.ceil(p*len(spec['title'].split()))])
                phrase=kit.shape_title_text(phrase)
                title_font=ImageFont.truetype('arial.ttf',max(14,h//9))
                bounds=draw.textbbox((0,0),phrase,font=title_font)
                draw.text(((w-bounds[2])/2,h*.4),phrase,font=title_font,fill=spec['accent'])
            elif recipe=='comparison':
                for i in range(2):
                    x=int(w*(.08+i*.48));value=spec['values'][i%len(spec['values'])]
                    draw.rounded_rectangle([x,int(h*.2),x+int(w*.36),int(h*.7)],radius=max(2,h//20),outline=spec['accent'],width=2)
                    draw.rectangle([x+5,int(h*.65-h*.35*p*(value/max(spec['values']))),x+int(w*.36)-5,int(h*.65)],fill=spec['accent'])
                    draw.text((x+8,h*.25),str(round(value*p)),font=font,fill='white')
            else:
                draw.line([(w*.1,h*.5),(w*(.1+.8*p),h*.5)],fill=spec['accent'],width=max(2,h//40))
                for i in range(3):
                    if p>=i/3:
                        x=int(w*(.15+i*.35));r=max(3,h//20)
                        draw.ellipse([x-r,h*.5-r,x+r,h*.5+r],fill=spec['accent'])
                        draw.text((x-r,h*.28),str(round(spec['values'][i%len(spec['values'])])),font=font,fill='white')
            writer.write(np.asarray(image)[:,:,::-1].copy())
    finally: writer.release()


def render_scene(spec,output_dir,width=640,height=360,fps=24):
    spec=validate_spec(spec)
    width=int(kit.number(width,160,1920,'scene width'));height=int(kit.number(height,90,1920,'scene height'))
    fps=int(kit.number(fps,8,60,'scene frame rate'))
    if width%2 or height%2: raise ValueError('Scene dimensions must be even')
    entry=next(r for r in catalog() if r['id']==spec['recipe']);style=kit.TITLE_STYLES[entry['theme']]
    Path(output_dir).mkdir(parents=True,exist_ok=True)
    output=kit.artifact(output_dir,'gallery_scene','mp4')
    with _scratch(output_dir) as temporary:
        scratch=Path(temporary);intermediate=str(scratch/'scene.mp4')
        if entry['kind']=='text':
            from opencut.core.kinetic_typography import render_kinetic_text
            text=kit.shape_title_text(spec['title'])
            rtl=any('\u0600'<=c<='\u06ff' for c in spec['title'])
            mode='line' if rtl else ('char' if entry['preset']=='typewriter' else 'word')
            if rtl and entry['preset']=='typewriter':
                _composite(intermediate,'typewriter_ar',spec,width,height,fps,style['background_color'])
            else:
                render_kinetic_text(text,preset=entry['preset'],mode=mode,duration=spec['duration'],fps=fps,
                    resolution=(width,height),color=spec['accent'],background_color=style['background_color'],
                    font_size=max(14,height//9),output_path=intermediate,output_dir=str(scratch))
        elif entry['kind']=='data':
            from opencut.core.data_animation import render_data_animation
            preset=entry['preset'];maximum=max(spec['values'])
            element=dict(type=preset,value='${data.value}',color=spec['accent'],max_value=maximum,
                         x=int(width*.1),y=int(height*.12),width=int(width*.8),height_max=int(height*.55))
            if preset=='label': element['text']='${data.text}'
            if preset=='pie_chart': element.update(values='${data.parts}',colors=[spec['accent'],'#68758A','#EEF3FA'])
            data=[dict(value=v,text=kit.shape_title_text(spec['title']+' '+str(round(v))),parts=[v,maximum,maximum/2]) for v in spec['values']]
            render_data_animation(dict(elements=[element]),data=data,duration_per_row=spec['duration']/len(data),
                 transition_duration=spec['duration']/len(data)*.8,fps=fps,resolution=(width,height),bg_color=style['background_color'],
                 font_size=max(12,height//8),output_path=intermediate,output_dir=str(scratch))
        elif entry['kind']=='shape':
            from opencut.core.shape_animation import render_shape_animation
            shapes=[dict(type='circle',cx=width*.5,cy=height*.4,radius=height*.24),
                    dict(type='star',cx=width*.5,cy=height*.4,outer_radius=height*.27,inner_radius=height*.12,spikes=5)]
            render_shape_animation(shapes,animation=entry['preset'],duration=spec['duration'],fps=fps,resolution=(width,height),
                stroke_color=spec['accent'],fill_color=spec['accent'],fill_color_end='#FFFFFF',bg_color=style['background_color'],
                scale_start=.3,scale_end=1.1,rotation_end=120,output_path=intermediate,output_dir=str(scratch))
        else: _composite(intermediate,entry['preset'],spec,width,height,fps,style['background_color'])
        # Common, deterministic lower-third brand/title overlay; keeps Arabic as one shaping run.
        from PIL import Image,ImageDraw,ImageFont
        overlay=Image.new('RGBA',(width,height),(0,0,0,0));draw=ImageDraw.Draw(overlay)
        text=kit.shape_title_text(spec['brand'] or spec['title']);size=max(12,height//14)
        font=ImageFont.truetype('arial.ttf',size)
        while draw.textbbox((0,0),text,font=font)[2]>width*.9 and size>10:
            size-=1;font=ImageFont.truetype('arial.ttf',size)
        box=draw.textbbox((0,0),text,font=font);x=(width-box[2])/2
        draw.rounded_rectangle([width*.03,height*.78,width*.97,height*.98],radius=max(2,height//30),fill=style['background_color'])
        draw.text((x,height*.81),text,font=font,fill='white')
        png=scratch/'brand.png';overlay.save(png)
        kit._ffmpeg(['-i',intermediate,'-i',str(png),'-filter_complex','[0:v][1:v]overlay=0:0[v]',
                     '-map','[v]','-an','-c:v','libx264','-pix_fmt','yuv420p',output])
    sidecar=Path(output).with_suffix('.scene.json');sidecar.write_text(json.dumps(spec,ensure_ascii=False,indent=2),encoding='utf-8')
    return dict(output_path=output,spec_path=str(sidecar),spec=spec,recipe=entry,requires_host_review=True,
                rendered_media=True,native_editable_layers=False,source_engines='OpenCut typography, data and shape engines')
