"""Stream BGR frames through the attested CLI, never OpenCV's media plugins."""
import subprocess
import tempfile
import math

from opencut.helpers import get_ffmpeg_path, get_video_info


class _Process:
    def _start(self, args, **kwargs):
        self.errors = tempfile.TemporaryFile()
        self.process = subprocess.Popen([get_ffmpeg_path(), '-hide_banner', '-loglevel', 'error',
                                         *args], stderr=self.errors, **kwargs)
        self.closed = False

    def _finish(self, abort=False):
        if self.closed: return
        self.closed = True
        try:
            if abort and self.process.poll() is None: self.process.terminate()
            try: code = self.process.wait(timeout=60)
            except subprocess.TimeoutExpired:
                self.process.kill(); self.process.wait()
                raise RuntimeError('Video frame process timed out') from None
            if code and not abort:
                self.errors.seek(0, 2)
                self.errors.seek(max(0, self.errors.tell()-1800))
                raise RuntimeError(self.errors.read().decode('utf-8', errors='replace'))
        finally:
            self.errors.close()


def start_frame_index(value,frame_count):
    """Validate a zero-based source frame without silently clamping user input."""
    try:
        number=float(value)
    except (ValueError,TypeError,OverflowError):
        raise ValueError('Start frame must be a non-negative integer') from None
    if isinstance(value,bool) or not math.isfinite(number) or not number.is_integer() or number<0:
        raise ValueError('Start frame must be a non-negative integer')
    if number>=frame_count:raise ValueError(f'Start frame must be before frame {frame_count}')
    return int(number)


class FrameReader(_Process):
    def __init__(self, filepath, info=None, start_frame=0):
        self.info = info or get_video_info(filepath)
        self.width, self.height = self.info['width'], self.info['height']
        self.source_frame_count = max(1,round(self.info['duration'] * self.info['fps']))
        self.start_frame = start_frame_index(start_frame,self.source_frame_count)
        self.frame_count = self.source_frame_count-self.start_frame
        filters=f"fps={self.info['fps']:.12f}"
        if self.start_frame:
            # Trim AFTER fps conversion: posters and tracking use the same frame
            # grid, including VFR input. No keyframe-only seek approximation.
            filters+=f',trim=start_frame={self.start_frame},setpts=PTS-STARTPTS'
        self._start(['-threads', '1', '-noautorotate', '-i', filepath, '-an', '-sn',
                     '-vf', filters, '-pix_fmt', 'bgr24',
                     '-f', 'rawvideo', '-'], stdout=subprocess.PIPE, stdin=subprocess.DEVNULL)

    def read(self):
        import numpy as np
        size = self.width * self.height * 3
        data = bytearray()
        while len(data) < size:
            block = self.process.stdout.read(size-len(data))
            if not block: break
            data.extend(block)
        if not data:
            self._finish()
            return False, None
        if len(data) != size:
            self.release()
            raise RuntimeError('Decoder returned an incomplete video frame')
        return True, np.frombuffer(data, dtype=np.uint8).reshape(self.height, self.width, 3).copy()

    def release(self):
        self._finish(abort=True)
        self.process.stdout.close()


class FrameWriter(_Process):
    def __init__(self, output, info):
        self.width, self.height = info['width'], info['height']
        self._start(['-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24',
                     '-s:v', f'{self.width}x{self.height}', '-r', f"{info['fps']:.12f}",
                     '-i', '-', '-an', '-c:v', 'libx264', '-preset', 'fast',
                     '-crf', '18', '-pix_fmt', 'yuv420p', output],
                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)

    def write(self, frame):
        if frame.shape != (self.height, self.width, 3):
            raise ValueError('Frame dimensions changed during processing')
        try: self.process.stdin.write(frame.tobytes())
        except BrokenPipeError:
            self._finish()
            raise RuntimeError('Video frame encoder closed unexpectedly') from None

    def release(self, abort=False):
        if self.closed: return
        try: self.process.stdin.close()
        except BrokenPipeError: pass
        self._finish(abort=abort)
