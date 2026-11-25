"""Small editing-suite surface; reuses OpenCut engines and normal job controls."""
from flask import Blueprint, jsonify

from opencut.jobs import async_job
from opencut.security import get_json_dict, require_csrf, safe_bool, validate_filepath, validate_path

editing_toolkit_bp = Blueprint('editing_toolkit', __name__)


@editing_toolkit_bp.post('/editing/word-timing')
@require_csrf
@async_job('word_timing')
def word_timing(job_id, filepath, data):
    from opencut.core.workflow_review import word_timing_review
    corrections = data.get('corrections')
    if 'revision' in data and corrections is None:
        raise ValueError('Provide timing corrections')
    return word_timing_review(filepath, data.get('transcript_path', ''), _directory(data, filepath),
                              corrections=corrections, revision=data.get('revision'))


@editing_toolkit_bp.post('/editing/person-matte/editor-preview')
@require_csrf
@async_job('matte_editor_preview',filepath_required=False)
def matte_editor_preview(job_id,filepath,data):
    from opencut.core.matte_corrections import preview
    return preview(data.get('receipt_path',''),data.get('preview_time',0))


@editing_toolkit_bp.post('/editing/person-matte/correct')
@require_csrf
@async_job('matte_correct',filepath_required=False)
def matte_correct(job_id,filepath,data):
    from opencut.core.matte_corrections import apply
    return apply(data.get('receipt_path',''),data.get('receipt_sha256',''),data.get('asset_sha256',''),
        data.get('strokes'),_directory(data))


@editing_toolkit_bp.post('/editing/rife-preview')
@require_csrf
@async_job('rife_preview')
def rife_preview(job_id, filepath, data):
    from opencut.core import editing_toolkit as kit
    from opencut.core.neural_interp import interpolate
    from opencut.jobs import _update_job
    output=kit.artifact(_directory(data,filepath),'rife','mp4')
    result=interpolate(filepath,backend='rife_cli',output=output,
        on_progress=lambda pct,msg:_update_job(job_id,progress=pct,message=msg))
    return dict(output_path=result.output,backend=result.backend,input_fps=result.input_fps,
        output_fps=result.output_fps,duration=result.duration,frames_added=result.frames_added,
        neural_interpolation=True,cloud_used=False,notes=result.notes,
        warning='RIFE عصبي محلي يضاعف معدل الإطارات مع حفظ المدة؛ ليس سلو موشن. معاينة حتى 10 ثوانٍ؛ راجع الأشباح والحركة والصوت.')


@editing_toolkit_bp.get('/editing/person-matte/status')
def person_matte_status():
    from importlib.util import find_spec

    from opencut.core.person_matte import status
    result = status()
    result["runtime_ready"] = result["available"] and find_spec("onnxruntime") is not None
    return jsonify(result)


@editing_toolkit_bp.post('/editing/person-matte')
@require_csrf
@async_job('person_matte')
def person_matte(job_id, filepath, data):
    from opencut.core.person_matte import matte
    from opencut.jobs import _update_job
    return matte(filepath, _directory(data, filepath), data.get('start',0), data.get('duration',3),
        lambda pct,msg:_update_job(job_id,progress=pct,message=msg),cleanup=data.get('cleanup','off'),temporal=data.get('temporal','off'))


@editing_toolkit_bp.post('/editing/montava-kashida')
@require_csrf
@async_job('montava_kashida', filepath_required=False)
def montava_kashida(job_id, filepath, data):
    from opencut.core.transparent_title import render_title

    artwork = data.get('artwork', 'kashida')
    if artwork not in ('kashida', 'brand-card'):
        raise ValueError('نوع القالب غير مدعوم.')
    output = render_title(data.get('frames'), (data.get('width'), data.get('height')), _directory(data),
                          card=artwork == 'brand-card')
    return {'output_path': str(output), 'requires_host_review': True}


@editing_toolkit_bp.post('/editing/montava-person-flash')
@require_csrf
@async_job('montava_person_flash')
def montava_person_flash(job_id, filepath, data):
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from opencut.core.editing_toolkit import number
    from opencut.core.person_matte import matte
    from opencut.core.portrait_flash import attach_flash_sound, render_flash
    from opencut.jobs import _update_job
    from opencut.utils.media import probe

    start = number(data.get('start'), 0, 86400, 'source start')
    source = probe(filepath)
    if not source.has_real_video or start + .5 > source.duration + .001:
        raise ValueError('اختر لقطة يتبقّى فيها نصف ثانية على الأقل بعد المؤشر.')
    width, height = data.get('width'), data.get('height')
    if any(type(side) is not int or not 64 <= side <= 1920 or side % 2 for side in (width, height)) or width * height > 1920 * 1080:
        raise ValueError('الفلاش يدعم مقاس تايملاين حتى 1080p.')
    if abs(source.video.width / source.video.height - width / height) > .02:
        raise ValueError('اختر لقطة بأبعاد تناسب مقاس التايملاين.')
    output = _directory(data)
    hit = Path(__file__).resolve().parents[2] / 'assets/montava-sfx/impactPunch_medium_001.wav'
    with TemporaryDirectory(prefix='montava-flash-', dir=output) as scratch:
        cutout = matte(filepath, scratch, start, .5, temporal='motion',
                      on_progress=lambda pct, msg: _update_job(job_id, progress=pct, message=msg))
        flash = render_flash(cutout['output_path'], scratch)
        result = attach_flash_sound(flash, hit, output, (width, height))
    return {'output_path': str(result), 'requires_host_review': True}


@editing_toolkit_bp.get('/editing/transcribe-light/status')
def transcribe_light_status():
    from opencut.core.whisper_cpp_light import status
    return jsonify(status())


@editing_toolkit_bp.post('/editing/montava-template-download')
@require_csrf
@async_job('montava_template_download', filepath_required=False)
def montava_template_download(job_id, filepath, data):
    from opencut.core.montava_templates import download_template

    output = download_template(data.get('template_id'), _directory(data))
    return {'output_path': str(output), 'requires_host_review': True}


@editing_toolkit_bp.post('/editing/montava-template-zip')
@require_csrf
@async_job('montava_template_zip')
def montava_template_zip(job_id, filepath, data):
    from pathlib import Path
    from opencut.core.montava_templates import _from_mixkit, mixkit_download_title, remember_mixkit_template, template_from_zip

    result = template_from_zip(filepath, _directory(data), member=data.get('member'), archive_sha=data.get('archive_sha'))
    if result.get("output_path") and _from_mixkit(Path(filepath)):
        remember_mixkit_template(result["output_path"], mixkit_download_title(Path(filepath)))
    return {**result, 'requires_host_review': True}


@editing_toolkit_bp.post('/editing/montava-mixkit-watch')
@require_csrf
@async_job('montava_mixkit_watch', filepath_required=False)
def montava_mixkit_watch(job_id, filepath, data):
    import sys
    import time

    from opencut.core.editing_toolkit import number
    from opencut.core.montava_templates import wait_for_mixkit, windows_downloads
    from opencut.jobs import _update_job

    if sys.platform != 'win32':
        raise ValueError('التقاط التنزيلات تلقائيًا متاح على ويندوز.')
    now = time.time()
    start = number(data.get('since'), now - 30, now + 2, 'download start time')
    _update_job(job_id, message='بانتظار التنزيل من Mixkit في المتصفح…')
    result = wait_for_mixkit(windows_downloads(), _directory(data), start)
    return {**result, 'requires_host_review': True}


@editing_toolkit_bp.post('/editing/montava-mixkit-library')
@require_csrf
def montava_mixkit_library():
    from opencut.core.montava_templates import list_mixkit_library

    return jsonify(items=list_mixkit_library())


@editing_toolkit_bp.post('/editing/montava-mixkit-collect')
@require_csrf
@async_job('montava_mixkit_collect', filepath_required=False)
def montava_mixkit_collect(job_id, filepath, data):
    import sys
    from opencut.core.montava_templates import collect_mixkit_library, windows_downloads

    if sys.platform != 'win32':
        raise ValueError('إضافة تنزيلات Mixkit تلقائيًا متاحة على ويندوز.')
    return {**collect_mixkit_library(windows_downloads()), 'requires_host_review': True}


@editing_toolkit_bp.post('/editing/montava-mixkit-place')
@require_csrf
@async_job('montava_mixkit_place', filepath_required=False)
def montava_mixkit_place(job_id, filepath, data):
    from opencut.core.montava_templates import place_mixkit_library_template

    output = place_mixkit_library_template(data.get('template_id'), _directory(data))
    return {'output_path': str(output), 'requires_host_review': True}


@editing_toolkit_bp.post('/editing/transcribe-light')
@require_csrf
@async_job('transcribe_light')
def transcribe_light(job_id, filepath, data):
    from opencut.core.whisper_cpp_light import transcribe
    return transcribe(filepath, _directory(data, filepath), data.get('language') or 'auto', data.get('hotwords', ''))


@editing_toolkit_bp.get('/editing/neural-sfx/status')
def neural_sfx_status():
    from opencut.core.neural_sfx import status
    return jsonify(status(verify=False))


@editing_toolkit_bp.post('/editing/neural-sfx/setup-plan')
@require_csrf
def neural_sfx_setup_plan():
    return neural_sfx_status()


@editing_toolkit_bp.post('/editing/neural-sfx/install')
@require_csrf
@async_job('neural_sfx_install',filepath_required=False)
def neural_sfx_install(job_id,filepath,data):
    from opencut.core.neural_sfx import install
    from opencut.jobs import _update_job
    return install(data.get('declaration'),lambda pct,msg:_update_job(job_id,progress=pct,message=msg))


@editing_toolkit_bp.post('/editing/neural-sfx')
@require_csrf
@async_job('neural_sfx',filepath_required=False)
def neural_sfx(job_id,filepath,data):
    from opencut.core.neural_sfx import generate
    from opencut.jobs import _update_job
    return generate(data.get('prompt',''),_directory(data),data.get('duration',2),data.get('seed',42),
                    lambda pct,msg:_update_job(job_id,progress=pct,message=msg),gain_db=data.get('gain_db',-9))


@editing_toolkit_bp.post('/editing/text-edit/preview')
@require_csrf
@async_job('text_edit_preview')
def text_edit_preview(job_id,filepath,data):
    from opencut.core.workflow_review import text_preview
    return text_preview(filepath,data.get('transcript_path',''),_directory(data,filepath),
                        data.get('deleted_indices'),data.get('block_order'))


@editing_toolkit_bp.post('/editing/text-edit/apply')
@require_csrf
@async_job('text_edit_apply',filepath_required=False)
def text_edit_apply(job_id,filepath,data):
    from opencut.core.workflow_review import apply_text_edit
    return apply_text_edit(data.get('plan_path',''),data.get('plan_id',''),_directory(data))


@editing_toolkit_bp.post('/editing/subtitle-review')
@require_csrf
@async_job('subtitle_review',filepath_required=False)
def subtitle_review(job_id,filepath,data):
    from opencut.core.workflow_review import subtitle_review
    return subtitle_review(data.get('subtitle_path',''),_directory(data),data.get('profile','youtube'))


@editing_toolkit_bp.post('/editing/duck-music')
@require_csrf
@async_job('duck_music')
def duck_music(job_id,filepath,data):
    from opencut.core.workflow_media import duck_music
    from opencut.jobs import _update_job
    return duck_music(filepath,data.get('music_path',''),_directory(data,filepath),data.get('music_db',-15),
                      data.get('threshold',.02),data.get('ratio',8),data.get('attack',30),data.get('release',400),
                      lambda pct,msg:_update_job(job_id,progress=pct,message=msg))


@editing_toolkit_bp.post('/editing/attached-proxy')
@require_csrf
@async_job('attached_proxy')
def attached_proxy(job_id,filepath,data):
    from opencut.core.workflow_media import create_attached_proxy
    from opencut.jobs import _update_job
    return create_attached_proxy(data.get('project_path',''),filepath,_directory(data,filepath),data.get('preset','half'),
                                 lambda pct,msg:_update_job(job_id,progress=pct,message=msg))


@editing_toolkit_bp.post('/editing/face-reframe/preview')
@require_csrf
@async_job('face_reframe_preview')
def face_reframe_preview(job_id,filepath,data):
    from opencut.core.workflow_media import reframe_preview
    from opencut.jobs import _update_job
    return reframe_preview(filepath,_directory(data,filepath),data.get('width',360),data.get('corrections'),
                           lambda pct,msg:_update_job(job_id,progress=pct,message=msg))


@editing_toolkit_bp.post('/editing/face-reframe/apply')
@require_csrf
@async_job('face_reframe_apply',filepath_required=False)
def face_reframe_apply(job_id,filepath,data):
    from opencut.core.workflow_media import apply_reframe
    return apply_reframe(data.get('plan_path',''),data.get('plan_id',''),_directory(data))


@editing_toolkit_bp.post('/editing/pipeline/resume-preview')
@require_csrf
@async_job('pipeline_resume_preview',filepath_required=False)
def pipeline_resume_preview(job_id,filepath,data):
    from opencut.core.editing_pipeline import preview_resume
    return preview_resume(data.get('receipt_path',''))


@editing_toolkit_bp.post('/editing/pipeline/resume')
@require_csrf
@async_job('pipeline_resume',filepath_required=False)
def pipeline_resume(job_id,filepath,data):
    from opencut.core.editing_pipeline import _load_resume,execute_pipeline
    from opencut.jobs import _update_job,_is_cancelled
    path,receipt,_,_= _load_resume(data.get('receipt_path',''),data.get('resume_id',''))
    return execute_pipeline(receipt['source'],receipt['plan'],str(path.parent.parent),
                            resume_path=str(path),resume_id=data.get('resume_id',''),
                            on_progress=lambda pct,msg:_update_job(job_id,progress=pct,message=msg),
                            cancelled=lambda:_is_cancelled(job_id))


@editing_toolkit_bp.post('/editing/arabic-spelling/preview')
@require_csrf
@async_job('arabic_spelling_preview',filepath_required=False)
def arabic_spelling_preview(job_id,filepath,data):
    from opencut.core.arabic_proofreader import preview_proofreading
    return preview_proofreading(data.get('transcript_path',''),_directory(data),data.get('protected_terms',[]),data.get('minimum',.9))


@editing_toolkit_bp.post('/editing/arabic-spelling/apply')
@require_csrf
@async_job('arabic_spelling_apply',filepath_required=False)
def arabic_spelling_apply(job_id,filepath,data):
    from opencut.core.arabic_proofreader import apply_proofreading
    return apply_proofreading(data.get('plan_path',''),data.get('plan_id',''),data.get('selected'),_directory(data))


@editing_toolkit_bp.post('/editing/carousel')
@require_csrf
@async_job('carousel',filepath_required=False,disk_operation='video_export')
def carousel(job_id,filepath,data):
    from opencut.core.carousel import render_carousel
    from opencut.jobs import _update_job,_is_cancelled
    return render_carousel(data.get('images'),_directory(data),data.get('look','ring'),data.get('duration',2),data.get('width',640),
                            lambda pct,msg:_update_job(job_id,progress=pct,message=msg),lambda:_is_cancelled(job_id),
                            aspect=data.get('aspect','landscape'),camera=data.get('camera','auto'),spacing=data.get('spacing',1),
                            card_scale=data.get('card_scale',1),video_start=data.get('video_start',0))


@editing_toolkit_bp.post('/editing/transcript-quality')
@require_csrf
@async_job('transcript_quality',filepath_required=False)
def transcript_quality(job_id,filepath,data):
    from opencut.core.transcript_quality import compare_transcripts
    return compare_transcripts(data.get('reference_path',''),data.get('transcript_path',''),_directory(data),data.get('normalization','strict'))


@editing_toolkit_bp.post('/editing/speech-cut/preview')
@require_csrf
@async_job('speech_cut_preview')
def speech_cut_preview(job_id,filepath,data):
    from opencut.core.speech_activity import preview_speech_cut
    from opencut.jobs import _update_job
    return preview_speech_cut(filepath,_directory(data,filepath),data.get('threshold',.5),data.get('min_silence',.5),
                              data.get('padding',.15),lambda pct,msg:_update_job(job_id,progress=pct,message=msg),
                              words=_words(data),keep_pause=data.get('keep_pause',.35))


@editing_toolkit_bp.post('/editing/speech-cut/apply')
@require_csrf
@async_job('speech_cut_apply',filepath_required=False,disk_operation='video_export')
def speech_cut_apply(job_id,filepath,data):
    from opencut.core.speech_activity import apply_speech_cut
    from opencut.jobs import _update_job,_is_cancelled
    return apply_speech_cut(data.get('plan_path',''),data.get('plan_id',''),_directory(data),
                            lambda pct,msg:_update_job(job_id,progress=pct,message=msg),lambda:_is_cancelled(job_id))


@editing_toolkit_bp.post('/editing/sync-subtitles')
@require_csrf
@async_job('sync_subtitles')
def sync_subtitles(job_id,filepath,data):
    from opencut.core.audio_tools import synchronize_subtitles
    from opencut.jobs import _update_job
    return synchronize_subtitles(filepath,_directory(data,filepath),data.get('subtitle_path',''),
                                 data.get('max_offset',60),data.get('fix_framerate',False),
                                 lambda pct,msg:_update_job(job_id,progress=pct,message=msg))


@editing_toolkit_bp.post('/editing/separate-audio')
@require_csrf
@async_job('separate_audio')
def separate_audio(job_id,filepath,data):
    from opencut.core.audio_tools import separate_audio as separate
    from opencut.jobs import _update_job
    return separate(filepath,_directory(data,filepath),data.get('stems','both'),
                    lambda pct,msg:_update_job(job_id,progress=pct,message=msg))


@editing_toolkit_bp.post('/editing/scene-changes')
@require_csrf
@async_job('scene_changes')
def scene_changes(job_id,filepath,data):
    from opencut.core.open_editing_tools import detect_scene_changes
    from opencut.jobs import _update_job
    return detect_scene_changes(filepath,_directory(data,filepath),data.get('method','adaptive'),
                                data.get('threshold'),data.get('min_seconds',.5),
                                lambda pct,msg:_update_job(job_id,progress=pct,message=msg))


@editing_toolkit_bp.post('/editing/filmcraft/scene-markers')
@require_csrf
@async_job('scene_markers')
def scene_markers(job_id,filepath,data):
    from opencut.core.open_editing_tools import apply_scene_markers
    return apply_scene_markers(filepath,_directory(data,filepath),data.get('analysis_path',''),_clip_id(data))


@editing_toolkit_bp.post('/editing/filmcraft/import-subtitles')
@require_csrf
@async_job('import_subtitles')
def filmcraft_import_subtitles(job_id,filepath,data):
    from opencut.core.open_editing_tools import import_subtitles
    return import_subtitles(filepath,_directory(data,filepath),data.get('subtitle_path',''),
                            data.get('offset_seconds',0),data.get('font_pixels',28),data.get('language','ar'))


@editing_toolkit_bp.errorhandler(ValueError)
def editing_input_error(error):
    return jsonify(error=str(error)),400


def _directory(data, filepath=''):
    from pathlib import Path
    from opencut.helpers import _resolve_output_dir
    requested=validate_path(data['output_dir']) if data.get('output_dir') else ''
    # abspath('') is cwd; dirname(abspath('')) would escape to its parent.
    folder=_resolve_output_dir(filepath,requested) if filepath or requested else str(Path.cwd())
    if not data.get('output_dir') and not Path(filepath).is_file():
        generated=Path(folder)/'OpenCut-Generated';generated.mkdir(exist_ok=True);return str(generated)
    return folder


def _words(data):
    import json
    from pathlib import Path
    from opencut.security import validate_filepath
    if data.get('transcript_path'):
        source=Path(validate_filepath(data['transcript_path']))
        if source.stat().st_size>10_000_000: raise ValueError('Transcript file is too large')
        payload=json.loads(source.read_text(encoding='utf-8-sig'))
        if isinstance(payload,dict):
            if isinstance(payload.get('words'),list): return payload['words']
            return [w for s in payload.get('segments',[]) for w in s.get('words',[])]
        raise ValueError('Transcript JSON must contain words or segments with words')
    return data.get('words')


@editing_toolkit_bp.get('/editing/catalog')
def catalog():
    from opencut.core.editing_toolkit import MOTION_NAMES, title_catalog
    return jsonify(motion_presets=list(MOTION_NAMES),title_presets=title_catalog(),
                   strengths=['gentle','medium','strong'],
                   limitations=['Premiere host verification pending',
                                'FilmCraft native tools are verified separately from Premiere',
                                'PCM sound synthesis is not neural sound generation',
                                'Neural voice needs the verified optional DeepFilterNet binary',
                                'Open stock search is restricted to Wikimedia CC0'])


def _paid_content(task,data):
    if task=='semantic':
        return dict(words=_words(data),request=data.get('request','نظّم الفيديو واحذف التكرار واختر بداية قوية'),dialect=data.get('dialect','standard'))
    if task=='gallery':return dict(description=data.get('description',''),recipe=data.get('recipe',''))
    raise ValueError('Unknown AI task')


@editing_toolkit_bp.post('/editing/ai/cost-preview')
@require_csrf
def ai_cost_preview():
    from opencut.core.ai_cost_preview import create_quote
    from opencut.core.llm_settings import resolve_llm_config
    data=get_json_dict();task=data.get('task')
    return jsonify(create_quote(task,_paid_content(task,data),resolve_llm_config(data.get('llm_config'))))


def _paid_config(task,data):
    from opencut.core.ai_cost_preview import accept_quote
    from opencut.core.llm_settings import resolve_llm_config
    config=resolve_llm_config(data.get('llm_config'))
    return accept_quote(data.get('quote_id'),task,_paid_content(task,data),config)


@editing_toolkit_bp.post('/editing/motion')
@require_csrf
@async_job('editing_motion')
def motion(job_id,filepath,data):
    from opencut.core.editing_toolkit import render_motion
    return render_motion(filepath,_directory(data,filepath),data.get('preset','push_in'),
                         data.get('strength','medium'),data.get('curve'))


@editing_toolkit_bp.post('/editing/title')
@require_csrf
@async_job('editing_title',filepath_required=False)
def title(job_id,filepath,data):
    from opencut.core.editing_toolkit import number,render_title
    width=int(number(data.get('width',640),320,1920,'width'))
    height=int(number(data.get('height',360),240,1080,'height'))
    if width%2 or height%2: raise ValueError('Video dimensions must be even')
    return render_title(data.get('text',''),data.get('preset','clean_fade_in'),
                        _directory(data,filepath),data.get('duration',2),width,height)


@editing_toolkit_bp.post('/editing/voice')
@require_csrf
@async_job('editing_voice')
def voice(job_id,filepath,data):
    from opencut.core.editing_toolkit import studio_voice,voice_analysis
    if data.get('mode')=='analyze': return voice_analysis(filepath)
    return studio_voice(filepath,_directory(data,filepath),data.get('platform','youtube'))


@editing_toolkit_bp.post('/editing/voice-diagnosis')
@require_csrf
@async_job('voice_diagnosis')
def voice_diagnosis(job_id,filepath,data):
    from opencut.core.voice_diagnostics import analyze_voice
    return analyze_voice(filepath,_directory(data,filepath),data.get('max_seconds',60))


@editing_toolkit_bp.get('/editing/neural-voice/status')
def neural_voice_status():
    from opencut.core.neural_voice import binary_status
    return jsonify(binary_status())


@editing_toolkit_bp.post('/editing/neural-voice')
@require_csrf
@async_job('neural_voice')
def neural_voice(job_id,filepath,data):
    from opencut.core.neural_voice import enhance_voice
    from opencut.jobs import _update_job
    return enhance_voice(filepath,_directory(data,filepath),data.get('platform','youtube'),data.get('attenuation_db',60),
                         data.get('mix_percent',100),data.get('preview_start',0),
                         lambda pct,msg:_update_job(job_id,progress=pct,message=msg))


@editing_toolkit_bp.post('/editing/curve')
@require_csrf
def curve():
    from opencut.core.editing_toolkit import bezier_progress
    data=get_json_dict() or {}
    try:
        control=data.get('control',[.25,.1,.25,1])
        return jsonify(samples=[dict(time=i/60,value=bezier_progress(i/60,control)) for i in range(61)])
    except ValueError as exc:
        return jsonify(error=str(exc)),400


@editing_toolkit_bp.post('/editing/library')
@require_csrf
@async_job('editing_library',filepath_required=False)
def library(job_id,filepath,data):
    from opencut.core.editing_toolkit import library_scan
    return library_scan(validate_path(data.get('directory','')),str(data.get('query','')))


@editing_toolkit_bp.post('/editing/word-captions')
@require_csrf
@async_job('word_captions',filepath_required=False)
def word_captions(job_id,filepath,data):
    from opencut.core.editing_toolkit import write_word_captions
    if safe_bool(data.get('render_video'),False):
        from opencut.core.editing_toolkit import render_word_captions
        return render_word_captions(validate_filepath(filepath),_words(data),_directory(data,filepath),
                                    data.get('max_words',1),data.get('max_duration',2.5))
    return write_word_captions(_words(data),_directory(data,filepath),
                               data.get('max_words',3),data.get('max_duration',2.5))


@editing_toolkit_bp.post('/editing/transcript-search')
@require_csrf
def search():
    from opencut.core.editing_toolkit import transcript_search
    data=get_json_dict() or {}
    try: return jsonify(transcript_search(_words(data),data.get('query','')))
    except ValueError as exc: return jsonify(error=str(exc)),400


@editing_toolkit_bp.post('/editing/sfx')
@require_csrf
@async_job('editing_sfx',filepath_required=False)
def sfx(job_id,filepath,data):
    from opencut.core.editing_toolkit import render_sfx
    return render_sfx(data.get('category','whoosh'),_directory(data,filepath),data.get('duration',.5))


@editing_toolkit_bp.post('/editing/auto-sfx')
@require_csrf
@async_job('editing_auto_sfx',filepath_required=False)
def auto_sfx(job_id,filepath,data):
    from opencut.core.editing_toolkit import render_sfx_track
    return render_sfx_track(_words(data),_directory(data,filepath),data.get('duration',6))


@editing_toolkit_bp.post('/editing/speech-zoom')
@require_csrf
@async_job('editing_speech_zoom')
def speech_zoom(job_id,filepath,data):
    from opencut.core.editing_toolkit import speech_zoom as run
    return run(filepath,_words(data),_directory(data,filepath),
               data.get('mode','smooth'),data.get('amount',1.12))


@editing_toolkit_bp.post('/editing/multicam')
@require_csrf
@async_job('editing_multicam',filepath_required=False)
def multicam(job_id,filepath,data):
    from opencut.core.editing_toolkit import multicam_audio
    from opencut.security import validate_filepath
    sources=data.get('sources')
    if not isinstance(sources,list): raise ValueError('Provide camera sources')
    return multicam_audio([validate_filepath(s) for s in sources],_directory(data,filepath),
                          data.get('min_cut_duration',.8))


@editing_toolkit_bp.post('/editing/grade')
@require_csrf
@async_job('editing_grade')
def grade(job_id,filepath,data):
    from opencut.core.auto_color import auto_grade
    from opencut.core.editing_toolkit import artifact
    result=auto_grade(filepath,mood=data.get('mood','teal orange'),
                       output_path=artifact(_directory(data,filepath),'color_grade','mp4'))
    return dict(result,requires_host_review=True)


@editing_toolkit_bp.post('/editing/reel')
@require_csrf
@async_job('editing_reel')
def reel(job_id,filepath,data):
    from opencut.core.editing_toolkit import artifact,number
    from opencut.core.long_to_shorts import _trim_video,_reframe_vertical
    from opencut.helpers import get_video_info
    from pathlib import Path
    duration=get_video_info(filepath)['duration']
    start=number(data.get('start',0),0,duration,'reel start')
    end=number(data.get('end',duration),0,duration,'reel end')
    if end-start<.2: raise ValueError('Reel range must last at least 0.2 seconds')
    directory=_directory(data,filepath)
    trimmed=artifact(directory,'reel_trim','mp4')
    out=artifact(directory,'reel_vertical','mp4')
    width=int(number(data.get('width',1080),180,2160,'reel width'))
    if width%2: raise ValueError('Reel width must be even')
    height=round(width*16/9/2)*2
    try:
        _trim_video(filepath,start,end,trimmed)
        _reframe_vertical(trimmed,out,width,height)
    finally:
        Path(trimmed).unlink(missing_ok=True)
    return dict(output_path=out,start=start,end=end,requires_host_review=True,
                selection_method='user-reviewed range',width=width,height=height)


def _validate_pipeline(data):
    from opencut.core.editing_pipeline import normalize_plan
    try:
        normalize_plan(data.get('steps'))
        if data.get('output_dir'): validate_path(data['output_dir'])
        if data.get('words') is not None:
            from opencut.core.editing_toolkit import validate_words
            validate_words(data['words'])
    except (ValueError, TypeError) as error:
        return str(error)
    return None


@editing_toolkit_bp.post('/editing/pipeline')
@require_csrf
@async_job('editing_pipeline', pre_validate=_validate_pipeline, disk_operation='video_export')
def pipeline(job_id,filepath,data):
    from opencut.core.editing_pipeline import execute_pipeline
    from opencut.jobs import _is_cancelled, _update_job
    words=_words(data) if data.get('words') is not None or data.get('transcript_path') else None
    return execute_pipeline(filepath,data['steps'],_directory(data,filepath),words=words,
                            on_progress=lambda pct,msg: _update_job(job_id,progress=pct,message=msg),
                            cancelled=lambda: _is_cancelled(job_id))


@editing_toolkit_bp.post('/editing/filmcraft/cleanup-preview')
@require_csrf
def filmcraft_cleanup_preview():
    from opencut.core.filmcraft_project_tools import preview_cleanup
    try:
        data=get_json_dict()
        return jsonify(preview_cleanup(validate_filepath(data.get('filepath',''))))
    except (ValueError, TypeError, OSError) as error:
        return jsonify(error=str(error)),400


def _validate_cleanup_apply(data):
    if not isinstance(data.get('plan_id'),str) or len(data['plan_id'])!=64:
        return 'Preview the project organization plan first'
    if data.get('output_dir'):
        try: validate_path(data['output_dir'])
        except ValueError as error: return str(error)
    return None


@editing_toolkit_bp.post('/editing/filmcraft/cleanup-apply')
@require_csrf
@async_job('filmcraft_cleanup',pre_validate=_validate_cleanup_apply)
def filmcraft_cleanup_apply(job_id,filepath,data):
    from opencut.core.filmcraft_project_tools import apply_cleanup
    from opencut.jobs import _is_cancelled, _update_job
    return apply_cleanup(filepath,data['plan_id'],_directory(data,filepath),
                         on_progress=lambda pct,msg:_update_job(job_id,progress=pct,message=msg),
                         cancelled=lambda:_is_cancelled(job_id))


@editing_toolkit_bp.get('/editing/languages')
def editing_languages():
    from opencut.core.semantic_editing import LANGUAGES,DIALECTS
    return jsonify(languages=LANGUAGES,arabic_dialects=DIALECTS,
                   dialect_hint_applies_to='Selected model spelling review; local Whisper uses language ar',
                   accuracy_tested_languages=['en'])


@editing_toolkit_bp.post('/editing/semantic/preview')
@require_csrf
@async_job('semantic_plan')
def semantic_preview(job_id,filepath,data):
    from opencut.core.semantic_editing import create_plan
    mode=data.get('mode','openrouter')
    config=_paid_config('semantic',data) if mode in {'openrouter','deepseek'} else None
    return create_plan(filepath,_words(data),data.get('request','نظّم الفيديو واحذف التكرار واختر بداية قوية'),
                       _directory(data,filepath),mode,data.get('dialect','standard'),config)


@editing_toolkit_bp.post('/editing/semantic/apply')
@require_csrf
@async_job('semantic_edit',filepath_required=False,disk_operation='video_export')
def semantic_apply(job_id,filepath,data):
    from opencut.core.semantic_editing import load_reviewed_plan,apply_plan
    from opencut.jobs import _is_cancelled,_update_job
    path=validate_filepath(data.get('plan_path',''))
    plan=load_reviewed_plan(path,data.get('plan_id',''))
    return apply_plan(plan,_directory(data,plan['source']),
                      on_progress=lambda pct,msg:_update_job(job_id,progress=pct,message=msg),
                      cancelled=lambda:_is_cancelled(job_id),reel=data.get('reel'))


@editing_toolkit_bp.post('/editing/filmcraft/title')
@require_csrf
@async_job('filmcraft_title')
def filmcraft_title(job_id,filepath,data):
    from opencut.core.filmcraft_graphics import create_title
    return create_title(filepath,_directory(data,filepath),data.get('text',''),data.get('preset','clean_fade_in'),
                        data.get('duration',2),data.get('start',0))


@editing_toolkit_bp.post('/editing/filmcraft/captions')
@require_csrf
@async_job('filmcraft_captions')
def filmcraft_captions(job_id,filepath,data):
    from opencut.core.filmcraft_graphics import add_captions
    return add_captions(filepath,_directory(data,filepath),_words(data),data.get('max_words',3),
                        data.get('max_duration',2.5),data.get('font_pixels',28),data.get('language'))


def _clip_id(data):
    value=data.get('clip')
    if value is not None and (isinstance(value,bool) or not isinstance(value,int) or value<1):
        raise ValueError('Clip ID must be a positive integer or blank')
    return value


@editing_toolkit_bp.post('/editing/filmcraft/motion')
@require_csrf
@async_job('filmcraft_motion')
def filmcraft_motion(job_id,filepath,data):
    from opencut.core.filmcraft_motion import apply_motion
    return apply_motion(filepath,_directory(data,filepath),data.get('preset','push_in'),data.get('strength','medium'),
                        _clip_id(data),_words(data) if safe_bool(data.get('sentence_zoom',False)) else None,
                        data.get('mode','smooth'),data.get('amount',1.12),safe_bool(data.get('remove',False)))


@editing_toolkit_bp.post('/editing/filmcraft/markers')
@require_csrf
@async_job('filmcraft_markers')
def filmcraft_markers(job_id,filepath,data):
    from opencut.core.filmcraft_graphics import source_markers
    return source_markers(filepath,_directory(data,filepath),data.get('markers'),_clip_id(data),safe_bool(data.get('seek',False)))


@editing_toolkit_bp.post('/editing/filmcraft/curve-preview')
@require_csrf
def filmcraft_curve_preview():
    from opencut.core.filmcraft_graphics import curve_preview
    try:
        data=get_json_dict()
        return jsonify(curve_preview(validate_filepath(data.get('filepath','')),_clip_id(data),data.get('param','scale')))
    except (ValueError,TypeError,OSError) as error: return jsonify(error=str(error)),400


@editing_toolkit_bp.post('/editing/filmcraft/curve-apply')
@require_csrf
@async_job('filmcraft_curve')
def filmcraft_curve_apply(job_id,filepath,data):
    from opencut.core.filmcraft_graphics import apply_curve
    return apply_curve(filepath,_directory(data,filepath),data.get('plan_id',''),_clip_id(data),data.get('param','scale'),
                       data.get('control'),data.get('end_value'),safe_bool(data.get('remove',False)))


@editing_toolkit_bp.post('/editing/library-preview')
@require_csrf
@async_job('library_preview')
def library_preview(job_id,filepath,data):
    from opencut.core.library_preview import preview_media
    return preview_media(filepath,_directory(data,filepath))


@editing_toolkit_bp.post('/editing/stock/search')
@require_csrf
def stock_search():
    from opencut.core.open_stock import search_stock
    try:
        data=get_json_dict()
        return jsonify(search_stock(data.get('query',''),data.get('kind','image'),data.get('limit',12)))
    except (ValueError,TypeError) as error: return jsonify(error=str(error)),400


@editing_toolkit_bp.post('/editing/stock/download')
@require_csrf
@async_job('open_stock_download',filepath_required=False)
def stock_download(job_id,filepath,data):
    from opencut.core.open_stock import download_stock
    return download_stock(data.get('title',''),_directory(data))


@editing_toolkit_bp.post('/editing/filmcraft/place-asset')
@require_csrf
@async_job('filmcraft_place_asset')
def filmcraft_place_asset(job_id,filepath,data):
    from opencut.core.filmcraft_graphics import place_asset
    return place_asset(filepath,_directory(data,filepath),validate_filepath(data.get('asset_path','')),data.get('start',0),data.get('duration',3))


@editing_toolkit_bp.route('/editing/gallery/catalog',methods=['GET','POST'])
def gallery_catalog():
    from opencut.core.motion_gallery import catalog
    return jsonify(recipes=catalog(),base_templates=24,palettes=5,variants=120,
                   provenance='Local OpenCut recipes, not a creator marketplace',ai_provider='OpenRouter / Qwen3.8 Flash')


@editing_toolkit_bp.post('/editing/gallery/plan')
@require_csrf
@async_job('gallery_plan',filepath_required=False)
def gallery_plan(job_id,filepath,data):
    from opencut.core.motion_gallery import plan_scene
    return plan_scene(data.get('description',''),data.get('recipe',''),_paid_config('gallery',data))


@editing_toolkit_bp.post('/editing/gallery/render')
@require_csrf
@async_job('gallery_render',filepath_required=False,disk_operation='video_export')
def gallery_render(job_id,filepath,data):
    from opencut.core.motion_gallery import render_scene
    return render_scene(data.get('spec'),_directory(data),data.get('width',640),data.get('height',360),data.get('fps',24))


@editing_toolkit_bp.post('/editing/tracking-poster')
@require_csrf
@async_job('tracking_poster')
def tracking_poster(job_id,filepath,data):
    from opencut.core.library_preview import poster_frame
    return poster_frame(filepath,_directory(data,filepath),data.get('start_frame',0))


@editing_toolkit_bp.post('/editing/filmcraft/tracking')
@require_csrf
@async_job('filmcraft_tracking')
def filmcraft_tracking(job_id,filepath,data):
    from opencut.core.filmcraft_tracking import apply_tracking
    return apply_tracking(filepath,_directory(data,filepath),validate_filepath(data.get('track_path','')),
                          data.get('target_clip'),data.get('source_clip'),data.get('mode','attach'),
                          target_clips=data.get('target_clips'),attachment_mode=data.get('attachment_mode','center'),plan_id=data.get('plan_id'))


@editing_toolkit_bp.post('/editing/filmcraft/tracking-targets')
@require_csrf
def filmcraft_tracking_targets():
    from opencut.core.filmcraft_tracking import preview_targets
    try:
        data=get_json_dict()
        video=validate_filepath(data['source_path']) if data.get('source_path') else None
        return jsonify(preview_targets(validate_filepath(data.get('filepath','')),_clip_id({'clip':data.get('source_clip')}),video))
    except (ValueError,TypeError,OSError) as error:return jsonify(error=str(error)),400
