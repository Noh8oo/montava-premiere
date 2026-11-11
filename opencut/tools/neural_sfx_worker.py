"""One local ONNX stage per process; no Torch, network or user-supplied code."""
import json
import os
from pathlib import Path
import socket
import sys

os.environ['OMP_NUM_THREADS']='1'
os.environ['OPENBLAS_NUM_THREADS']='1'
os.environ['MKL_NUM_THREADS']='1'


def _offline(*args,**kwargs):
    raise RuntimeError('Neural sound inference is offline')


def main(request_path):
    import numpy as np
    import onnxruntime as ort
    socket.create_connection=_offline
    socket.socket.connect=_offline
    request=json.loads(Path(request_path).read_text(encoding='utf-8'))
    folder=Path(request['scratch']);assets=Path(request['assets'])
    options=ort.SessionOptions();options.intra_op_num_threads=1;options.inter_op_num_threads=1
    options.graph_optimization_level=ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    options.enable_cpu_mem_arena=False;options.enable_mem_pattern=False
    options.add_session_config_entry('session.disable_prepacking','1')
    stage=request['stage']
    if stage=='condition':
        from tokenizers import Tokenizer
        tokenizer=Tokenizer.from_file(str(assets/'tokenizer.json'))
        if len(tokenizer.encode(request['prompt']).ids)>64:
            raise ValueError('Use a shorter sound description (at most 64 model tokens)')
        tokenizer.enable_truncation(max_length=64)
        tokenizer.enable_padding(length=64,pad_id=0,pad_token='<pad>')
        encoding=tokenizer.encode(request['prompt'])
        model=ort.InferenceSession(str(assets/'cond.onnx'),options,providers=['CPUExecutionProvider'])
        cross,glob=model.run(None,dict(input_ids=np.asarray([encoding.ids],np.int64),
            attention_mask=np.asarray([encoding.attention_mask],np.int64),seconds_total=np.asarray([request['duration']],np.float32)))
        if cross.shape!=(1,65,768) or glob.shape!=(1,768) or not np.isfinite(cross).all() or not np.isfinite(glob).all():
            raise RuntimeError('Invalid text conditioning')
        np.savez(folder/'conditioning.npz',cross=cross,glob=glob)
    elif stage=='diffusion':
        condition=np.load(folder/'conditioning.npz',allow_pickle=False)
        model=ort.InferenceSession(str(assets/'dit.onnx'),options,providers=['CPUExecutionProvider'])
        generator=np.random.default_rng(request['seed'])
        x=generator.standard_normal((1,64,256),dtype=np.float32)
        schedule=1/(1+np.exp(-(8.2*np.linspace(1,0,9,dtype=np.float32)-2)))
        schedule[0]=1;schedule[-1]=0
        for i in range(8):
            velocity=model.run(None,{'x':x,'t':np.asarray([schedule[i]],np.float32),
                'cross':condition['cross'],'global':condition['glob']})[0]
            if velocity.shape!=x.shape or not np.isfinite(velocity).all():raise RuntimeError('Invalid diffusion output')
            denoised=x-schedule[i]*velocity
            noise=generator.standard_normal(x.shape,dtype=np.float32)
            x=(1-schedule[i+1])*denoised+schedule[i+1]*noise
            (folder/'progress').write_text(str(i+1))
        np.save(folder/'latent.npy',x,allow_pickle=False)
    elif stage=='decode':
        import wave
        latent=np.load(folder/'latent.npy',allow_pickle=False)
        frames=round(request['duration']*44100)
        length=min(256,int(np.ceil(frames/2048))+2)
        model=ort.InferenceSession(str(assets/'dec.onnx'),options,providers=['CPUExecutionProvider'])
        audio=model.run(None,{'z':np.ascontiguousarray(latent[:,:,:length],dtype=np.float32)})[0]
        if audio.ndim!=3 or audio.shape[:2]!=(1,2) or audio.shape[-1]<frames or not np.isfinite(audio).all():
            raise RuntimeError('Invalid neural audio output')
        audio=audio[0,:,:frames].copy()
        peak=float(np.max(np.abs(audio)))
        if peak<1e-7:raise RuntimeError('Neural generator returned silence')
        gain=min(1.,.95/peak)*10**(request.get('gain_db',-9)/20);audio*=gain
        fade=min(441,frames//4)
        ramp=np.linspace(0,1,fade,dtype=np.float32)
        audio[:,:fade]*=ramp;audio[:,-fade:]*=ramp[::-1]
        output=folder/'generated.wav'
        with wave.open(str(output),'wb') as handle:
            handle.setparams((2,2,44100,0,'NONE','not compressed'))
            handle.writeframes(np.ascontiguousarray((audio.T*32767).astype('<i2')).tobytes())
        (folder/'result.json').write_text(json.dumps(dict(frames=frames,sample_rate=44100,channels=2,raw_peak=peak,gain=gain,
            rms=float(np.sqrt(np.mean(audio**2))),torch_imported='torch' in sys.modules)),encoding='utf-8')
    else:raise ValueError('Unknown neural audio stage')


if __name__=='__main__':main(sys.argv[1])
