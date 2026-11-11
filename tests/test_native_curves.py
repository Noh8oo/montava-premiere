"""Curve input boundaries; native read/write/export is covered by the host smoke."""
import json

import pytest

from opencut.core.filmcraft_graphics import TPS, apply_curve, curve_preview


def project(tmp_path, duration=3*TPS):
    clip = dict(id=4, start=3*TPS, source_in=2*TPS, duration=duration, speed=1,
                effects=[dict(effect='motion', params={
                    'scale': {'value': {'Float': 100}},
                    'rotation': {'value': {'Float': 0}},
                    'position': {'value': {'Vec2': {'x': 160, 'y': 120}}, 'keyframes': [
                        {'time': 2*TPS, 'value': {'Vec2': {'x': 160, 'y': 120}}},
                        {'time': 4*TPS, 'value': {'Vec2': {'x': 230, 'y': 85}}},
                    ]},
                }), dict(effect='opacity', params={'opacity': {'value': {'Float': 100}}})])
    sequence = dict(settings={'frame_rate': {'num': 25, 'den': 1}},
                    video_tracks=[{'items': [clip]}], audio_tracks=[])
    path = tmp_path/'curves.fcproj'
    path.write_text(json.dumps({'view': {'active_sequence': 1}, 'project': {
        'root': {}, 'items': {'1': {'kind': {'Sequence': sequence}}},
    }}), encoding='utf-8')
    return path


def test_vector_preview_keeps_both_axes_and_source_times(tmp_path):
    path = project(tmp_path); before = path.read_bytes()
    preview = curve_preview(path, param='position')
    assert preview['effect'] == 'motion' and preview['static_value'] == [160, 120]
    assert preview['points'] == [dict(time=2*TPS, value=[160, 120]), dict(time=4*TPS, value=[230, 85])]
    assert preview['start'] == 3*TPS and preview['source_in'] == 2*TPS
    assert preview['frame_ticks'] == TPS//25 and path.read_bytes() == before


def test_opacity_preview_uses_its_own_effect(tmp_path):
    preview = curve_preview(project(tmp_path), param='opacity')
    assert preview['effect'] == 'opacity' and preview['static_value'] == 100


@pytest.mark.parametrize('param,end_value', [('opacity', 101), ('opacity', -1), ('opacity', float('nan')),
    ('position', 20), ('position', [20]), ('position', [20, float('inf')])])
def test_invalid_new_curve_values_never_create_output(tmp_path, param, end_value):
    path = project(tmp_path)
    if param == 'position':
        data = json.loads(path.read_text())
        data['project']['items']['1']['kind']['Sequence']['video_tracks'][0]['items'][0]['effects'][0]['params']['position'].pop('keyframes')
        path.write_text(json.dumps(data))
    preview = curve_preview(path, param=param); out = tmp_path/'output'
    with pytest.raises(ValueError):
        apply_curve(path, out, preview['plan_id'], preview['clip'], param=param, end_value=end_value)
    assert not out.exists()


def test_changed_project_cannot_apply_a_reviewed_opacity_curve(tmp_path):
    path = project(tmp_path); preview = curve_preview(path, param='opacity')
    path.write_bytes(path.read_bytes()+b' '); out = tmp_path/'output'
    with pytest.raises(ValueError, match='changed after curve preview'):
        apply_curve(path, out, preview['plan_id'], preview['clip'], param='opacity')
    assert not out.exists()


def test_one_frame_clip_cannot_create_backwards_curve_times(tmp_path):
    path = project(tmp_path, TPS//25); preview = curve_preview(path, param='opacity')
    with pytest.raises(ValueError, match='longer than one frame'):
        apply_curve(path, tmp_path/'output', preview['plan_id'], preview['clip'], param='opacity')


def test_native_curve_preview_api_preserves_vector_shape(client, csrf_token, tmp_path):
    response = client.post('/editing/filmcraft/curve-preview', json={'filepath': str(project(tmp_path)), 'param': 'position'},
                           headers={'X-OpenCut-Token': csrf_token})
    assert response.status_code == 200
    assert response.json['static_value'] == [160, 120] and response.json['points'][-1]['value'] == [230, 85]
