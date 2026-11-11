import numpy as np
import pytest

from opencut.core.voice_diagnostics import analyze_samples


def tone(hz,amplitude=.4):
    return amplitude*np.sin(2*np.pi*hz*np.arange(32000)/16000)


def test_clean_test_tone_has_no_hum_or_clipping_flags():
    result=analyze_samples(tone(440))
    assert result['issues']==[]
    assert result['neural_analysis'] is False
    assert result['rms_dbfs']==pytest.approx(-10.97,abs=.02)


@pytest.mark.parametrize('hz',[50,60])
def test_mains_tone_is_reported_as_a_hint_not_diagnosed(hz):
    result=analyze_samples(tone(hz)+tone(440,.1))
    assert any(i['id']=='possible_hum' for i in result['issues'])
    assert result['hum_band_energy_ratios'][str(hz)]>.9
    assert 'echo' in result['not_assessed']


def test_clipping_and_near_silence_are_separate_findings():
    clipped=analyze_samples(np.clip(tone(440,1.4),-1,1))
    assert clipped['clipped_samples_percent']>30
    assert any(i['id']=='clipping' for i in clipped['issues'])
    silence=analyze_samples(np.zeros(32000))
    assert {i['id'] for i in silence['issues']}=={'near_silence'}


@pytest.mark.parametrize('samples',[[],[float('nan')]*16000,[1]*100])
def test_invalid_audio_is_rejected(samples):
    with pytest.raises(ValueError): analyze_samples(samples)
