"""Real FFmpeg smoke check; does not require or modify a Premiere project."""
import argparse
import array
import json
import math
import os
from pathlib import Path
import sys
import wave
import xml.etree.ElementTree as ET


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ffmpeg-dir', required=True)
    parser.add_argument('--output', required=True, help='New directory for generated fixtures')
    args = parser.parse_args()
    out = Path(args.output).resolve()
    out.mkdir(parents=True, exist_ok=False)
    os.environ['OPENCUT_HOME'] = str(out / 'app-data')
    os.environ['OPENCUT_FFMPEG_DIR'] = str(Path(args.ffmpeg_dir).resolve())
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from opencut.helpers import get_ffmpeg_path, get_ffprobe_path
    from opencut.core.silence import detect_silences, detect_speech
    from opencut.export.premiere import export_premiere_xml
    from opencut.utils.config import SilenceConfig
    # Both binaries must pass the normal provenance gate.
    binaries = {'ffmpeg': get_ffmpeg_path(), 'ffprobe': get_ffprobe_path()}
    sample_rate = 48000
    samples = array.array('h', (
        int(12000 * math.sin(2 * math.pi * 440 * i / sample_rate))
        if i < sample_rate * 2 or i >= sample_rate * 4 else 0
        for i in range(sample_rate * 6)
    ))
    if sys.byteorder != 'little':
        samples.byteswap()
    source = out / 'tone-silence-tone.wav'
    with wave.open(str(source), 'wb') as wav:
        wav.setparams((1, 2, sample_rate, 0, 'NONE', 'not compressed'))
        wav.writeframes(samples.tobytes())
    silences = detect_silences(str(source), threshold_db=-35, min_duration=0.5)
    assert len(silences) == 1, silences
    assert abs(silences[0].start - 2) < 0.02 and abs(silences[0].end - 4) < 0.02
    kept = detect_speech(str(source), config=SilenceConfig(
        threshold_db=-35, padding_before=0, padding_after=0), method='energy')
    assert len(kept) == 2, kept
    kept_duration = sum(s.duration for s in kept)
    assert abs(kept_duration - 4) < 0.04, kept_duration
    xml = out / 'edited-timeline.xml'
    export_premiere_xml(str(source), kept, str(xml))
    tree = ET.parse(xml)
    assert tree.getroot().tag == 'xmeml'
    assert len(tree.findall('.//audio/track/clipitem')) == 2
    report = {'result': 'passed', 'binaries': binaries, 'source_seconds': 6,
              'silences': [{'start': s.start, 'end': s.end} for s in silences],
              'kept_seconds': kept_duration, 'audio_clips_in_xml': 2,
              'premiere_host_tested': False}
    (out / 'result.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
