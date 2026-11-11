import pytest
from opencut.core import carousel


@pytest.mark.parametrize('option',[dict(camera='unknown'),dict(aspect='bad'),dict(spacing=float('nan')),
    dict(card_scale=2),dict(video_start=True),dict(video_start=-1),dict(card_scale=False)])
def test_invalid_new_controls_never_start_browser(tmp_path,monkeypatch,option):
    monkeypatch.setattr(carousel,'_render',lambda *a,**k:pytest.fail('Invalid carousel reached browser'))
    with pytest.raises(ValueError):carousel.render_carousel(['a.png','b.png','c.png'],str(tmp_path),**option)
