"""Isolated optional engines. Called with validated local files by the backend."""
import hashlib
import importlib.metadata
import json
import logging
import os
from pathlib import Path
import sys


def _validate_speech_pattern(samples):
    voiced=sum(value>0 for value in samples)
    if voiced<10 or len(samples)-voiced<10:
        raise RuntimeError('Reference has insufficient speech and silence to establish subtitle timing; no result published')


def run(task):
    if task['task']=='sync':
        import numpy as np
        from ffsubsync.ffsubsync import make_parser, make_reference_pipe, run as synchronize
        args=[task['reference'],'-i',task['subtitle'],'-o',task['output'],
              '--ffmpeg-path',task['ffmpeg_dir'],'--encoding','utf-8',
              '--output-encoding','utf-8','--vad','webrtc','--max-offset-seconds',str(task['max_offset']),
              '--skip-sync-on-low-quality','--quality-max-offset-seconds',str(task['max_offset'])]
        if not task['fix_framerate']:args.append('--no-fix-framerate')
        parsed=make_parser().parse_args(args)
        reference=make_reference_pipe(parsed)
        reference.fit(parsed.reference)
        speech=reference.transform(parsed.reference)
        _validate_speech_pattern(speech)
        # Reuse the exact VAD result; a silent reference must never become a fake offset.
        activity=Path(task['output']).with_suffix('.npz')
        np.savez_compressed(activity,speech=speech)
        parsed.reference=str(activity);parsed.vad=None
        result=synchronize(parsed)
        if result.get('retval') or not result.get('sync_was_successful'):
            raise RuntimeError('ffsubsync could not establish a usable alignment; no synchronized result published')
        return dict(engine='ffsubsync',engine_version=importlib.metadata.version('ffsubsync'),
                    offset_seconds=result['offset_seconds'],framerate_scale_factor=result['framerate_scale_factor'])
    if task['task']=='separate':
        # Only the installed ONNX checkpoint is allowed, never arbitrary pickle weights.
        cache=Path(task['cache'])
        manifest=json.loads(Path(task['manifest']).read_text(encoding='utf-8'))
        for row in manifest['assets']:
            path=cache/row['filename']
            with path.open('rb') as handle:digest=hashlib.file_digest(handle,'sha256').hexdigest()
            if digest!=row['sha256']:raise RuntimeError('Installed separation model or metadata changed; reinstall assets')
        os.environ['AUDIO_SEPARATOR_MODEL_DIR']=str(cache)
        os.environ['CUDA_VISIBLE_DEVICES']=''
        import torch
        torch.set_num_threads(2)
        from audio_separator.separator import Separator
        separator=Separator(log_level=logging.WARNING,model_file_dir=str(cache),
                            output_dir=task['output_dir'],output_format='WAV',use_soundfile=True,
                            normalization_threshold=1.0,amplification_threshold=0.0,
                            mdx_params=dict(hop_length=1024,segment_size=256,overlap=.25,batch_size=1,enable_denoise=False))
        # Every required file is already present and verified. Never fetch at inference time.
        def local_only(url,path):
            if not Path(path).is_file():raise RuntimeError('Missing installed model resource; run the optional installer')
        separator.download_file_if_not_exists=local_only
        separator.load_model(model_filename=manifest['model'])
        files=separator.separate(task['source'],custom_output_names={'Vocals':'vocals','Instrumental':'instrumental'})
        return dict(engine='Audio Separator',engine_version=importlib.metadata.version('audio-separator'),
                    model=manifest['model'],files=files,device='cpu')
    raise ValueError('Unknown audio tool task')


if __name__=='__main__':
    request,result=map(Path,sys.argv[1:3])
    try:
        data=run(json.loads(request.read_text(encoding='utf-8')))
        result.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
    except Exception as error:
        result.write_text(json.dumps({'error':str(error)}),encoding='utf-8')
        raise
