# Local image and video carousels

The existing Three.js 0.186.1 renderer now supports sixteen structural layouts:

`ring`, `cover_flow`, `fan`, `helix`, `vertical_ring`, `cylinder`, `grid`, `wall`, `wave`, `tunnel`, `stack`, `deck`, `arc`, `spiral`, `ribbon`, `ticker`.

Camera choices are layout-driven motion, static, a gentle orbit, push-in and pull-out. Controls include card spacing (0.6–2), card size (0.6–1.4), video start (0–120 seconds), duration (1–10 seconds), and landscape/portrait/square output. Widths are 360, 640, 720 and 960; height is rounded to an even pixel. For example, 360 portrait is 360×640; 640 portrait is 640×1138.

Use 3–8 local cards: PNG/JPEG/WebP images up to 25 MB and 20 megapixels, or MP4/MOV/WebM/MKV videos up to 250 MB. Video duration is bounded to two hours and the selected start must be inside it. Only the needed output window is decoded. All cards are padded to a 600×400 image area; source aspect ratios are retained with padding.

Video cards are actual changing frames, not posters or browser-timed playback. FFmpeg decodes a fixed 24 fps sequence; each rendered frame explicitly selects its source image. A short source repeats its prepared frames. Card audio is omitted. The local browser can request only fixed prepared files over loopback; remote requests are blocked. Static image-only scenes reuse the first rendered frame.

Output is a fully decoded ProRes 4444 MOV with verified alpha, a PNG preview and a JSON recipe containing source paths/hashes and settings. It can be placed on a new FilmCraft video track after review. It is rendered video, not native editable host 3D objects. The recipe records regeneration settings; it does not embed source media.

`scripts/carousel_expansion_smoke.py` renders all sixteen layouts, checks distinct previews and alpha, confirms blue→red→blue video-card changes/repetition under a static camera, renders portrait camera/spacing/scale controls, then places and exports the transparent result on FilmCraft. The acceptance contact sheet and JSON are under task-level `outputs/Editing-Expansion-2026-10-30`.
