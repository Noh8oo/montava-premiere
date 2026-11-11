"""Plan boundaries and edit-time arithmetic are independent of media engines."""
import pytest

from opencut.core.editing_pipeline import compose_spans, normalize_plan, protect_ranges, remap_words


@pytest.mark.parametrize('plan', [None, [], [{'action':'/settings/llm'}],
    [{'type':'grade','params':{'mood':'noir','output_path':'user.mp4'}}],
    [{'type':'silence','params':{'method':'auto'}}],
    [{'type':'reframe','params':{'width':181}}],
    [{'type':'motion','params':{'curve':[0,0,float('nan'),1]}}],
    [{'type':'captions'},{'type':'silence'}],
    [{'type':'reel','params':{'start':4,'end':2}}],
    [{'type':'grade'}]*13])
def test_invalid_plan_is_rejected_before_processing(plan):
    with pytest.raises(ValueError): normalize_plan(plan)


@pytest.mark.parametrize('value',[-1,51,float('inf'),'invalid'])
def test_join_fade_is_bounded(value):
    with pytest.raises(ValueError): normalize_plan([dict(type='silence',params={'audio_fade_ms':value})])


def test_word_boundary_is_extended_before_frame_rounding():
    words=[dict(start=.95,end=1.2,text='whole')]
    ranges=protect_ranges([[0,1],[2,3]],words,3,25)
    assert ranges==[[0,1.2],[2,3]]
    assert remap_words(words,ranges)==words


def test_removed_words_drop_and_later_words_follow_the_actual_cut():
    words=[dict(start=.3,end=.6,text='one'),dict(start=2,end=2.5,text='removed'),dict(start=4.3,end=4.8,text='two')]
    assert remap_words(words,[[0,1],[4,5]])==[
        dict(start=.3,end=.6,text='one'),dict(start=1.3,end=1.8,text='two')]


def test_second_trim_composes_back_to_original_source():
    spans=[dict(source_start=0,source_end=2,timeline_start=0,timeline_end=2),
           dict(source_start=4,source_end=7,timeline_start=2,timeline_end=5)]
    assert compose_spans(spans,[[1,3]])==[
        dict(source_start=1,source_end=2,timeline_start=0,timeline_end=1),
        dict(source_start=4,source_end=5,timeline_start=1,timeline_end=2)]


def test_frame_quantization_merges_touching_ranges():
    assert protect_ranges([[0,1.001],[1.02,2]],[],3,25)==[[0,2]]


def test_frame_rounding_cannot_leave_a_fragment_of_a_neighbouring_word():
    words=[dict(start=.96,end=1.01,text='one'),dict(start=1.015,end=1.1,text='two')]
    assert protect_ranges([[0,.97]],words,3,25)==[[0,1.12]]


def test_invalid_request_does_not_create_job(client,csrf_token):
    response=client.post('/editing/pipeline',json={'filepath':'unused.mp4','steps':[{'action':'/settings/llm'}]},
                         headers={'X-OpenCut-Token':csrf_token})
    assert response.status_code==400
    assert 'job_id' not in response.json
