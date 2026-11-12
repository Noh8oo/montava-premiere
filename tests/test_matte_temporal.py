import cv2
import numpy as np
import pytest
from opencut.core.matte_temporal import TemporalMatte


def test_static_flicker_reduced_without_mutating_input():
    rng=np.random.default_rng(42);image=rng.integers(0,256,(96,128,3),dtype=np.uint8)
    filter=TemporalMatte();raw=[];processed=[]
    for index in range(16):
        a=np.full((96,128),128+(16 if index%2 else -16),dtype=np.uint8);before=a.copy()
        result,report=filter.filter(image,a)
        assert np.array_equal(a,before)
        raw.append(a[20:-20,20:-20].mean());processed.append(result[20:-20,20:-20].mean())
    assert np.std(processed[2:])<np.std(raw[2:])*.8
    assert report['max_alpha_change']<=13


def test_hard_color_cut_resets_even_with_similar_gray_values():
    filter=TemporalMatte();old=np.zeros((64,96,3),dtype=np.uint8);old[:,:,0]=255
    new=np.zeros_like(old);new[:,:,2]=255
    filter.filter(old,np.full((64,96),128,dtype=np.uint8))
    alpha=np.full((64,96),110,dtype=np.uint8);result,report=filter.filter(new,alpha)
    assert report['reset']=='scene_change' and np.array_equal(result,alpha)


def test_invalid_flow_falls_back_to_current_alpha(monkeypatch):
    filter=TemporalMatte();image=np.zeros((64,64,3),dtype=np.uint8);a=np.full((64,64),128,dtype=np.uint8)
    filter.filter(image,a)
    monkeypatch.setattr(cv2,'calcOpticalFlowFarneback',lambda *a:np.full((64,64,2),np.nan,dtype=np.float32))
    result,report=filter.filter(image,a)
    assert report['reset']=='invalid_flow' and np.array_equal(result,a)


def test_disappearing_opaque_subject_does_not_leave_trail():
    filter=TemporalMatte();image=np.full((80,120,3),80,dtype=np.uint8)
    previous=np.zeros((80,120),dtype=np.uint8);previous[20:60,20:60]=255
    current=np.zeros_like(previous)
    filter.filter(image,previous);result,_=filter.filter(image,current)
    assert not result.any()


def test_cleared_soft_foreground_does_not_leave_a_faint_trail():
    stabilizer = TemporalMatte()
    image = np.full((80,120,3),80,dtype=np.uint8)
    previous = np.full((80,120),40,dtype=np.uint8)
    current = np.zeros((80,120),dtype=np.uint8)
    stabilizer.filter(image,previous)
    result,_ = stabilizer.filter(image,current)
    assert not result.any()


def test_resize_resets_and_preserves_first_frame():
    filter=TemporalMatte();filter.filter(np.zeros((64,64,3),dtype=np.uint8),np.zeros((64,64),dtype=np.uint8))
    a=np.full((80,120),127,dtype=np.uint8);result,report=filter.filter(np.zeros((80,120,3),dtype=np.uint8),a)
    assert report['reset']=='first_frame_or_size_change' and np.array_equal(result,a)
