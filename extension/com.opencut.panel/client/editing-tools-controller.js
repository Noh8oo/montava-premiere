/* Editing tools UI shared with UXP. Keep the UXP copy byte-identical. */
(function (root, factory) {
    var api = factory();
    if (typeof module === "object" && module.exports) module.exports = api;
    if (root) root.OpenCutEditingTools = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
    "use strict";
    function createEditingTools(options) {
        var transport = options.run, pending = Promise.resolve();
        options = Object.assign({}, options, {run: function (route, payload, sync) {
            var result = pending.then(function () { return transport(route, payload, sync); });
            pending = result.catch(function () {}); return result;
        }});
        var doc = options.document, mount = doc.getElementById("editingToolkit");
        if (!mount || mount.dataset.bound) return;
        mount.dataset.bound = "true";
        function node(tag, text, parent) {
            var el = doc.createElement(tag);
            if (text) el.textContent = text;
            if (parent) parent.appendChild(el);
            return el;
        }
        node("h3", "أدوات المونتاج الإضافية", mount);
        node("p", "راجع الناتج قبل استيراده. تبقى ملفاتك الأصلية محفوظة.", mount);
        var fields = {};
        function control(id, label, choices, value) {
            var row = node("label", label, mount);
            row.style.display = "block";
            row.style.margin = "10px 0";
            var input = node(choices ? "select" : "input", "", row);
            input.id = "editing-" + id;
            input.setAttribute("aria-label", label);
            input.className = "oc-input input";
            input.style.width = "100%";
            if (choices) choices.forEach(function (choice) {
                var item = node("option", choice[1], input);
                item.value = choice[0];
            });
            else input.type = "text";
            if (["source", "output", "project", "transcript", "directory", "camera1", "camera2", "overlay"].indexOf(id) !== -1) { input.dir = "ltr"; input.style.textAlign = "left"; }
            if (value !== undefined) input.value = value;
            fields[id] = {input: input, row: row};
            return input;
        }
        var operation = control("operation", "الأداة", [
            ["pipeline", "مونتاج متكامل — خطوات متتابعة على نسخة جديدة"],
            ["text-edit", "مونتاج من النص — حذف وترتيب وتراجع ثم مراجعة القص"],
            ["subtitle-review", "فاحص الكابشن العربي — قراءة وتوقيت دون تغيير النص"],
            ["face-reframe", "تحويل عمودي يتابع الوجه — تحليل وتصحيح ثم تطبيق"],
            ["duck-music", "خفض الموسيقى أثناء الكلام — مزيج جديد"],
            ["attached-proxy", "بروكسي خفيف مربوط بنسخة مشروع FilmCraft"],
            ["pipeline-resume", "استكمال مونتاج متوقف — تحقق من المراحل المحفوظة"],
            ["semantic", "مونتاج حسب الكلام — هوك وتكرار وفصول وريلز"],
            ["gallery", "معرض الحركة — 24 قالبًا بخمس لوحات ألوان"],
            ["filmcraft-cleanup", "تنظيم نسخة مشروع FilmCraft — معاينة ثم تطبيق"],
            ["filmcraft-title", "عنوان قابل للتعديل داخل FilmCraft — 25 وصفة"],
            ["filmcraft-captions", "كابشن عربي أصلي قابل للتعديل داخل FilmCraft"],
            ["import-subtitles", "استيراد SRT أو VTT أو ASS وضبط توقيتها داخل FilmCraft"],
            ["sync-subtitles", "مزامنة الترجمة تلقائيًا مع الصوت — ffsubsync"],
            ["separate-audio", "فصل الكلام/الغناء والموسيقى — Audio Separator"],
            ["speech-cut", "قص حسب مواضع الكلام — Silero VAD؛ معاينة ثم تطبيق"],
            ["word-timing", "مراجعة وتعديل توقيت الكلمات"],
            ["transcript-quality", "قياس أخطاء التفريغ مقابل نص مرجعي — JiWER"],
            ["arabic-spelling", "مراجعة إملاء الفصحى محليًا — AraSpellX؛ اقتراحات للمراجعة"],
            ["carousel", "كاروسيل صور وفيديو — 16 ترتيبًا وكاميرا وخلفية شفافة"],
            ["scene-changes", "اكتشاف تغيّر اللقطات محليًا — PySceneDetect"],
            ["filmcraft-curve", "قراءة منحنى FilmCraft وتعديله أو إزالة حركته"],
            ["filmcraft-motion", "حركة أصلية في FilmCraft — 28 قالبًا وثلاث قوى"],
            ["filmcraft-zoom", "زوم الجمل الأصلي في FilmCraft — إضافة أو إزالة"],
            ["motion", "قوالب الحركة — مع XML ونسخة معاينة"],
            ["title", "العناوين المتحركة — فيديو"],
            ["voice", "تحسين الصوت المحلي ومقارنة القياس"],
            ["neural-voice", "تنظيف الكلام العصبي — DeepFilterNet على الجهاز"],
            ["voice-diagnosis", "فحص الصوت المحلي — تشبع وطنيـن محتمل وطاقة الترددات"],
            ["rife-preview", "سلاسة الفيديو — RIFE عصبي محلي ×2"],
            ["person-matte", "عزل الشخص بالذكاء الاصطناعي — MODNet محلي"],
            ["transcribe", "تفريغ محلي بتوقيت الكلمات"],
            ["captions", "كابشن بعدد كلمات تختاره"],
            ["search", "البحث في الكلام"],
            ["beats", "اكتشاف إيقاع الموسيقى — مراجعة ثم علامات FilmCraft"],
            ["sfx", "مؤثرات صوتية محلية"],
            ["neural-sfx", "توليد مؤثر من وصف — محلي؛ Powered by Stability AI"],
            ["auto-sfx", "مؤثرات من كلمات التفريغ — تجريبي"],
            ["library", "مكتبتك ولقطات B-Roll المحلية"],
            ["stock", "B-Roll — صور ولقطات CC0 من Wikimedia"],
            ["curve", "منحنى الحركة"],
            ["safe", "حدود المنصات — معاينة فقط"],
            ["tracking", "تتبع صندوق على جسم متحرك"]
            ,["speech-zoom", "زوم تلقائي حسب الجمل"]
            ,["multicam", "تبديل الكاميرات حسب الصوت المعزول"]
            ,["grade", "تدريج الألوان — معاينة مظهر"]
            ,["reel", "ريل عمودي من مقطع تختاره"]
        ]);
        control("source", "مسار الفيديو — اتركه فارغًا لاستخدام الفيديو المحدد");
        control("output", "مجلد النتائج — اختياري");
        control("project", "مسار مشروع FilmCraft المحفوظ — .fcproj");
        control("musicFile", "مسار ملف الموسيقى المنفصل");
        control("musicDb", "مستوى الموسيقى الأساسي — dB من −40 إلى 0", null, "-15");
        control("duckThreshold", "عتبة خفض الموسيقى — من 0.001 إلى 0.5", null, "0.02");
        control("duckRatio", "قوة ضغط الموسيقى — من 2 إلى 20", null, "8");
        control("duckAttack", "بدء خفض الموسيقى — مللي ثانية", null, "30");
        control("duckRelease", "رجوع الموسيقى — مللي ثانية", null, "400");
        control("proxyPreset", "حجم البروكسي", [["half", "نصف أبعاد الأصل"], ["quarter", "ربع أبعاد الأصل"]]);
        control("resumeReceipt", "مسار سجل الاستكمال — pipeline-receipt.json");
        control("qaProfile", "حدود قراءة الكابشن", [["youtube", "YouTube"], ["netflix", "Netflix"], ["bbc", "BBC"], ["ebu_ttd", "EBU"]]);
        control("cropWidth", "دقة الفيديو العمودي", [["360", "360 × 640 — معاينة"], ["720", "720 × 1280"], ["1080", "1080 × 1920"]]);
        control("cropCorrections", "تصحيح القص — ثانية,X,Y؛ من 0 إلى 1؛ مثال 0,0.3,0.5;3,0.7,0.5");
        control("fade", "تلاشي صوتي عند وصلات القص — مللي ثانية (0–50)", null, "5");
        var motionNames = "push_in pull_out pulse double_pulse breathing snap_in snap_out pan_left pan_right pan_up pan_down diagonal_up diagonal_down drift_left drift_right orbit rock shake bounce_in bounce_out slide_left slide_right slide_up slide_down spin_in spin_out tilt_left tilt_right".split(" ");
        control("motion", "الحركة", motionNames.map(function (id) { return [id, id.replace(/_/g, " ")]; }));
        control("strength", "قوة الحركة", [["gentle", "هادئة"], ["medium", "متوسطة"], ["strong", "قوية"]], "medium");
        var titleNames = [];
        ["clean", "gold", "mint", "bold", "warm"].forEach(function (style) {
            ["fade_in", "slide_up", "slide_left", "scale_pop", "cascade"].forEach(function (motion) {
                titleNames.push([style + "_" + motion, style + " / " + motion.replace(/_/g, " ")]);
            });
        });
        control("title", "نمط العنوان", titleNames);
        control("text", "نص العنوان", null, "مرحبًا بالعالم");
        control("sfxPrompt", "وصف المؤثر الصوتي — يفضّل إنجليزي قصير", null, "A small metal bell ringing once, clean recording, no speech");
        control("sfxSeed", "بذرة توليد الصوت — نفس الوصف والبذرة يعيدان التجربة", null, "42");
        control("sfxGain", "مستوى المؤثر قبل الإدراج — dB من −30 إلى 0", null, "-9");
        var galleryRecipes = [];
        [
            ["text", "bounce elastic typewriter wave cascade spiral explode assemble fade_in slide_up slide_left scale_pop"],
            ["data", "bar_chart line_chart counter label pie_chart progress_bar"],
            ["shape", "morph draw_stroke fill_fade scale_rotate"],
            ["composite", "comparison milestones"]
        ].forEach(function (group) { group[1].split(" ").forEach(function (preset) { ["clean", "gold", "mint", "bold", "warm"].forEach(function (theme) {
            var id = group[0] + "_" + preset + "_" + theme; galleryRecipes.push([id, id.replace(/_/g, " ")]);
        }); }); });
        control("galleryRecipe", "وصفة المعرض المحلية", galleryRecipes);
        control("galleryMode", "طريقة تخصيص المشهد", [["local", "النص والأرقام مباشرة — محلي"], ["openrouter", "تعديل بالوصف عبر Qwen / OpenRouter — ثم مراجعة"]]);
        control("galleryPrompt", "وصف تعديل المشهد", null, "مشهد بألوان ذهبية وعنوان عربي واسم قناتي");
        control("brand", "اسم القناة أو العلامة", null, "قناتي");
        control("galleryValues", "أرقام المشهد — الافتراضي بيانات تجريبية", null, "10,35,70,100");
        control("duration", "المدة بالثواني", null, "2");
        control("platform", "مستوى الصوت", [["youtube", "YouTube"], ["podcast", "Podcast"], ["streaming", "Streaming"]]);
        control("analysisSeconds", "مدة عينة فحص الصوت — من البداية", [["10", "10 ثوانٍ"], ["30", "30 ثانية"], ["60", "60 ثانية"]], "60");
        control("attenuation", "حد تخفيض الضجيج العصبي — dB (0–100)", null, "60");
        control("voiceMix", "نسبة الصوت المنظّف — 1 إلى 100%؛ خفّضها لإبقاء صوت طبيعي أكثر", null, "100");
        control("voicePreviewStart", "بداية مقارنة الاستماع بالثواني — حتى 5 ثوانٍ من الموضع", null, "0");
        control("fontPixels", "حجم الكابشن في الناتج — بكسل", null, "28");
        control("nativeClip", "معرف مقطع FilmCraft — فارغ لأول مقطع فيديو");
        control("nativeMotionAction", "عملية الحركة الأصلية", [["apply", "إضافة إلى مقطع بلا حركة سابقة"], ["remove", "إزالة مفاتيح Motion مع إبقاء القيمة الأساسية"]]);
        control("nativeParam", "معامل الحركة", [["scale", "الحجم"], ["rotation", "الدوران"], ["position", "الموضع — X وY بالبكسل"], ["opacity", "الشفافية — من 0 إلى 100"]]);
        control("curveEnd", "قيمة النهاية — X للموضع؛ فارغ للقيمة الافتراضية");
        control("curveEndY", "موضع النهاية Y بالبكسل — فارغ لإبقاء الموضع الحالي");
        control("transcript", "ملف تفريغ JSON بتوقيت الكلمات — ناتج أداة التفريغ");
        control("subtitleFile", "مسار ملف الكابشن — SRT أو VTT أو ASS أو SSA");
        control("subtitleOffset", "إزاحة توقيت الكابشن بالثواني — السالب يقدّمه", null, "0");
        control("syncMaxOffset", "أكبر تصحيح لتوقيت الترجمة بالثواني", null, "60");
        control("syncFramerate", "تصحيح تمدد توقيت الترجمة", [["no", "إزاحة التوقيت فقط"], ["yes", "إزاحة وتصحيح معدل التوقيت"]]);
        control("separationStems", "المسارات الصوتية المطلوبة", [["both", "الكلام/الغناء والموسيقى — مساران"], ["vocals", "الكلام/الغناء فقط"], ["instrumental", "الموسيقى فقط"]]);
        control("referenceFile", "ملف النص المرجعي الصحيح — TXT أو SRT أو JSON");
        control("qualityNormalization", "سياسة المقارنة", [["strict", "حروف وعلامات النص كما هي"], ["arabic_basic", "تبسيط عربي معلن — مع إبقاء القياس الأصلي"]]);
        control("vadThreshold", "عتبة كشف الكلام — من 0.1 إلى 0.95", null, "0.5");
        control("vadKeepPause", "الاحتفاظ بالوقفات الأقصر من — ثانية (0–2)", null, "0.35");
        control("vadSilence", "أقل وقفة للفصل بالثواني", null, "0.5");
        control("vadPadding", "هامش حماية حول الكلام بالثواني", null, "0.15");
        control("carouselImages", "مسارات 3–8 صور أو فيديوهات محلية — افصل بينها بعلامة | ");
        control("carouselLook", "شكل الكاروسيل", [["ring", "حلقة"], ["cover_flow", "صف مائل"], ["fan", "مروحة"], ["helix", "لولب"], ["vertical_ring", "حلقة عمودية"], ["cylinder", "أسطوانة"], ["grid", "شبكة"], ["wall", "جدار متدرج"], ["wave", "موجة"], ["tunnel", "نفق"], ["stack", "رزمة"], ["deck", "أوراق متداخلة"], ["arc", "قوس"], ["spiral", "دوامة"], ["ribbon", "شريط ملتف"], ["ticker", "شريط بطاقات"]]);
        control("carouselWidth", "عرض فيديو الكاروسيل", [["640", "640 بكسل"], ["960", "960 بكسل"], ["360", "360 بكسل — معاينة"], ["720", "720 بكسل"]]);
        control("carouselAspect", "مقاس الكاروسيل", [["landscape", "أفقي 16:9"], ["portrait", "عمودي 9:16"], ["square", "مربع 1:1"]]);
        control("carouselCamera", "حركة كاميرا الكاروسيل", [["auto", "حركة مناسبة للترتيب"], ["static", "ثابتة"], ["orbit", "مدار خفيف"], ["push_in", "اقتراب"], ["pull_out", "ابتعاد"]]);
        control("carouselSpacing", "تباعد البطاقات — من 0.6 إلى 2", null, "1");
        control("carouselCardScale", "حجم البطاقة — من 0.6 إلى 1.4", null, "1");
        control("carouselVideoStart", "بداية بطاقات الفيديو من مصدرها — بالثواني", null, "0");
        control("sceneMethod", "طريقة اكتشاف تغيّر اللقطات", [["adaptive", "متكيّفة مع الحركة"], ["content", "فرق محتوى الإطارات"]]);
        control("sceneThreshold", "حساسية اللقطات — رقم أقل يكشف تغيّرات أكثر", null, "3");
        control("sceneMinimum", "أقل مسافة بين تغيّرين بالثواني", null, "0.5");
        fields.sceneMethod.input.addEventListener("change", function () { fields.sceneThreshold.input.value = value("sceneMethod") === "adaptive" ? "3" : "27"; });
        control("language", "لغة التفريغ", [["ar", "العربية"], ["en", "English"], ["es", "Español"], ["fr", "Français"], ["de", "Deutsch"], ["it", "Italiano"], ["pt", "Português"], ["ru", "Русский"], ["tr", "Türkçe"], ["hi", "हिन्दी"], ["ur", "اردو"], ["fa", "فارسی"], ["zh", "中文"], ["ja", "日本語"], ["ko", "한국어"], ["id", "Indonesia"], ["nl", "Nederlands"]]);
        control("semanticMode", "محرك الاقتراح", [["openrouter", "Qwen3.8 Flash عبر OpenRouter — يحتاج مفتاحك"], ["local", "قواعد محلية — دون نموذج لغوي"]]);
        control("dialect", "لهجة مراجعة الإملاء — تلميح للنموذج", [["standard", "الفصحى"], ["egyptian", "المصرية"], ["levantine", "الشامية"], ["gulf", "الخليجية"], ["iraqi", "العراقية"], ["maghrebi", "المغاربية"], ["sudanese", "السودانية"]]);
        control("editRequest", "طلب المونتاج", null, "اختر بداية قوية واحذف التكرار وصحح الإملاء واقترح فصولًا وريلز ومؤثرات صوتية مناسبة");
        control("matteTemporal", "تخفيف تذبذب القناع", [["off", "مغلق — الافتراضي"], ["motion", "تعويض حركة تجريبي — راجع الأشباح والتأخر"]], "off");
        control("matteCleanup", "تنظيف قناع الشخص", [["off", "إبقاء القناع الأصلي — الافتراضي"], ["largest", "شخص واحد — إزالة الأجزاء المنفصلة؛ راجع الشعر والعناصر"]], "off");
        control("asrMode", "محرك التفريغ", [["standard", "المحلي الحالي — Faster-Whisper"], ["light", "محلي خفيف تجريبي — Small Q5، نموذج 190 MB"]], "standard");
        control("model", "نموذج التفريغ المحلي — يُنزّل عند أول استخدام", [["tiny", "tiny — تجربة سريعة"], ["base", "base — أسرع وأقل دقة في عينتنا العربية"], ["small", "small — متوازن"], ["large-v3-turbo", "Turbo — تجريبي، نحو 1.6 GB وأبطأ على CPU"]], "small");
        control("asrTerms", "أسماء ومصطلحات متوقعة — تلميح اختياري للتفريغ");
        control("protectedTerms", "أسماء ومصطلحات لا يغيّرها المراجع — افصل بينها بفاصلة");
        control("spellingConfidence", "أقل ثقة لاقتراح الإملاء — من 0.9 إلى 0.999", null, "0.9");
        fields.asrTerms.input.maxLength = 1000;
        control("words", "عدد الكلمات في الكابشن", [["1", "كلمة بكلمة"], ["3", "ثلاث كلمات"], ["5", "خمس كلمات"]]);
        control("captionMode", "نتيجة الكابشن", [["srt", "ملف SRT قابل للتعديل"], ["video", "فيديو بكابشن مرسوم + ملف SRT"]]);
        control("query", "الكلمة أو العبارة المطلوبة");
        control("stockKind", "نوع البحث المفتوح", [["image", "صور CC0"], ["video", "لقطات CC0"]]);
        control("category", "نوع الصوت المحلي", ["whoosh", "impact", "ambient", "mechanical", "nature", "musical_hit", "riser", "drop", "glitch", "sweep", "texture", "stinger"].map(function (id) { return [id, id]; }));
        control("directory", "مجلد مكتبتك");
        control("camera1", "مسار الكاميرا الأولى — متزامنة مع الثانية");
        control("camera2", "مسار الكاميرا الثانية");
        control("zoomMode", "طريقة الزوم", [["smooth", "ناعم"], ["cut", "قطع مباشر"]]);
        control("attachment", "ما الذي يتبع الجسم؟", [["box", "صندوق"], ["label", "نص"], ["image", "صورة أو شعار"], ["blur", "تمويه"], ["stabilize", "تثبيت الجسم في الكادر"]]);
        control("trackingOutput", "نتيجة التتبع", [["render", "فيديو مرسوم"], ["native", "إطارات أصلية على عناصر في نسخة FilmCraft"]]);
        control("trackingNativeMode", "عملية التتبع الأصلية", [["attach", "إلحاق عناوين أو شعارات موجودة"], ["stabilize", "تثبيت مقطع المصدر"]]);
        control("trackingSource", "معرف مقطع المصدر في FilmCraft — فارغ لأول مقطع");
        control("trackingPlacement", "موضع العناصر أثناء الإلحاق", [["relative", "إبقاء ترتيب العناصر وتحريكها مع الجسم"], ["center", "وضع العناصر على مركز الجسم"]]);
        control("trackingFrame", "إطار بداية التتبّع في ملف الفيديو — يبدأ العد من 0", null, "0");
        control("trackingRecoveryFrame", "إطار إعادة تحديد الجسم بعد فقده — يبدأ العد من 0");
        control("trackingHideFrame", "اختياري: أول إطار لإخفاء المرفقات قبل إعادة التحديد");
        control("overlay", "مسار الصورة أو الشعار — عند اختيار صورة");
        control("mood", "مظهر اللون", ["warm sunset", "teal orange", "noir", "vintage", "cool blue", "horror", "cyberpunk", "bleach bypass"].map(function (id) { return [id, id]; }));
        control("start", "بداية الريل بالثواني", null, "0");
        control("end", "نهاية الريل بالثواني", null, "3");
        control("resolution", "دقة الريل", [["360", "360 × 640 — معاينة"], ["720", "720 × 1280"], ["1080", "1080 × 1920"]], "1080");
        control("recipe", "خطة المونتاج", [["clean", "حذف السكتات ← ضبط الصوت ← اللون"], ["social", "حذف السكتات ← ضبط الصوت ← عمودي ← كابشن"], ["interview", "حذف السكتات ← تحسين الصوت ← حركة ← كابشن"]]);
        control("zonePlatform", "المنصة", [["tiktok", "TikTok"], ["reels", "Reels"], ["shorts", "Shorts"]]);
        control("zoneLanguage", "اتجاه واجهة المنصة التقريبي", [["en", "English"], ["ar", "العربية"]]);
        ["x1", "y1", "x2", "y2"].forEach(function (id, i) { control(id, "منحنى " + id, null, [.25, .1, .25, 1][i]); });
        ["x", "y", "w", "h"].forEach(function (id, i) { control(id, "صندوق التتبع " + id, null, [40, 40, 80, 80][i]); });
        var note = node("p", "", mount), run = node("button", "إنشاء النتيجة", mount);
        run.type = "button"; run.className = "oc-btn oc-btn-primary btn btn-primary";
        var previewRecipe = node("button", "معاينة القالب محليًا قبل طلب الذكاء الاصطناعي", mount);
        previewRecipe.type = "button"; previewRecipe.hidden = true;
        previewRecipe.addEventListener("click", async function () {
            previewRecipe.disabled = true; run.disabled = true;
            var selectedRecipe = value("galleryRecipe");
            try {
                var rendered = await options.run("/editing/gallery/render", {output_dir: value("output"), width: 640, height: 360, fps: 24,
                    spec: {recipe: selectedRecipe, title: value("text"), brand: value("brand"), duration: 2, values: [10,35,70,100]}}, false);
                node("p", selectedRecipe + " — محركات OpenCut ووصفة محلية. وصف المعاينة: قالب بنفس الألوان مع عنوان واسم القناة؛ الأرقام بيانات تجريبية.", results);
                previewButton(rendered.output_path);
                status.textContent = "أُنشئت معاينة محلية؛ لم يُرسل طلب مدفوع.";
            } catch (error) { status.textContent = String(error.message || error); }
            finally { previewRecipe.disabled = false; run.disabled = false; }
        });
        var status = node("p", "", mount);
        status.setAttribute("role", "status"); status.setAttribute("aria-live", "polite");
        var canvas = node("canvas", "", mount);
        canvas.width = 300; canvas.height = 220; canvas.hidden = true;
        canvas.setAttribute("aria-label", "معاينة منحنى الحركة أو مناطق المنصة");
        var nativeCurveState = null;
        function curveEndValue(param) {
            if (param === "position") return ["curveEnd", "curveEndY"].map(function (id, index) {
                return value(id) === "" ? nativeCurveState.static_value[index] : num(id);
            });
            return value("curveEnd") === "" ? {scale: 115, rotation: 5, opacity: 0}[param] : num("curveEnd");
        }
        function curveValueBetween(a, b, progress, param) {
            if (param === "position") return a.map(function (v, index) { return v + (b[index] - v) * progress; });
            var v = a + (b-a) * progress;
            return param === "opacity" ? Math.max(0, Math.min(100, v)) : v;
        }
        function drawNativeCurve() {
            if (!nativeCurveState || operation.value !== "filmcraft-curve") return;
            var controls = curve(), original = nativeCurveState.points.slice(), modified = [];
            if (controls.some(function (v) { return !Number.isFinite(v); }) || controls[0] < 0 || controls[0] > 1 || controls[2] < 0 || controls[2] > 1) return;
            if (original.length < 2) original = [{time: nativeCurveState.source_in, value: original.length ? original[0].value : nativeCurveState.static_value}, {time: nativeCurveState.source_in + Math.max(0, nativeCurveState.duration - nativeCurveState.frame_ticks), value: curveEndValue(nativeCurveState.param)}];
            var cubic = function (t, a, b) { return 3 * (1-t) * (1-t) * t * a + 3 * (1-t) * t * t * b + t*t*t; };
            for (var i = 0; i < original.length - 1; i++) {
                for (var sample = 0; sample <= 4; sample++) {
                    var t = sample / 4, lo = 0, hi = 1;
                    for (var j = 0; j < 30; j++) { var middle = (lo+hi)/2; if (cubic(middle,controls[0],controls[2]) < t) lo = middle; else hi = middle; }
                    var progress = t === 0 ? 0 : t === 1 ? 1 : cubic((lo+hi)/2,controls[1],controls[3]);
                    modified.push({time: original[i].time + t * (original[i+1].time-original[i].time), value: curveValueBetween(original[i].value, original[i+1].value, progress, nativeCurveState.param)});
                }
            }
            var values = [];
            original.concat(modified).forEach(function (p) { values = values.concat(p.value); });
            var minimum = Math.min.apply(null,values), maximum = Math.max.apply(null,values);
            var span = Math.max(.01,maximum-minimum), first = original[0].time, duration = Math.max(1,original[original.length-1].time-first);
            var context = canvas.getContext("2d"); canvas.hidden = false;
            context.fillStyle = "#14202c"; context.fillRect(0,0,300,220);
            var lines = [[original,"#91a7bf",0],[modified,"#5ce0b4",0]];
            if (nativeCurveState.param === "position") lines.push([original,"#c5af91",1],[modified,"#70b9ff",1]);
            lines.forEach(function (line) {
                context.strokeStyle = line[1]; context.beginPath();
                line[0].forEach(function (p,k) { var v = Array.isArray(p.value) ? p.value[line[2]] : p.value; var x = 12 + (p.time-first)/duration*276, y = 200 - (v-minimum)/span*180; if (k) context.lineTo(x,y); else context.moveTo(x,y); });
                context.stroke();
            });
        }
        ["x1","y1","x2","y2","curveEnd","curveEndY"].forEach(function (id) { fields[id].input.addEventListener("input", function () { try { drawNativeCurve(); } catch (_error) { /* Wait for a complete numeric value. */ } }); });
        var results = node("div", "", mount);
        var trackingSelection = null, trackingChoices = [];
        var readTargets = node("button", "قراءة عناصر المشروع لاختيار ما يتبع الجسم", mount); readTargets.type = "button";
        var targetList = node("div", "", mount);
        function trackingContext() { return JSON.stringify([value("project"), value("source") || (options.getSource ? options.getSource() : ""), value("trackingSource")]); }
        function clearTargets() {
            trackingSelection = null; trackingChoices = [];
            while (targetList.firstChild) targetList.removeChild(targetList.firstChild);
            node("p", "اقرأ المشروع ثم اختر العناوين أو الشعارات التي تتبع الجسم.", targetList);
        }
        clearTargets();
        readTargets.addEventListener("click", async function () {
            readTargets.disabled = true; run.disabled = true;
            try {
                if (!value("project")) throw new Error("اختر مسار مشروع FilmCraft المحفوظ أولًا");
                var context = trackingContext();
                var data = await options.run("/editing/filmcraft/tracking-targets", {filepath: value("project"), source_path: value("source") || (options.getSource ? options.getSource() : ""), source_clip: value("trackingSource") ? num("trackingSource") : null}, true);
                if (context !== trackingContext()) throw new Error("تغير المشروع أو المصدر؛ أعد قراءة عناصر المشروع");
                clearTargets(); trackingSelection = {context: context, data: data};
                node("p", "اختر حتى 16 عنصرًا. تظهر أسماء العناصر ومساراتها ومددها؛ مصدر التتبّع مستبعد من القائمة.", targetList);
                data.targets.forEach(function (item) {
                    var label = item.name + " — V" + item.track + " — " + item.start.toFixed(2) + " إلى " + (item.start + item.duration).toFixed(2) + " ثانية";
                    var row = node("label", label, targetList); row.style.display = "block";
                    var checkbox = node("input", "", row); checkbox.type = "checkbox"; checkbox.setAttribute("aria-label", label);
                    checkbox.id = "editing-tracking-item-" + item.id; checkbox.disabled = !item.available;
                    trackingChoices.push({input: checkbox, id: item.id, available: item.available});
                    checkbox.addEventListener("change", function () {
                        if (trackingChoices.filter(function (choice) { return choice.input.checked; }).length > 16) {
                            checkbox.checked = false; status.textContent = "يمكن إلحاق 16 عنصرًا كحد أقصى في كل تشغيل.";
                        }
                    });
                    if (item.reason) node("p", item.reason, row);
                });
                if (!data.targets.length) node("p", "لا توجد عناصر أخرى في المشروع. أضف عنوانًا أو شعارًا ثم احفظ المشروع وأعد قراءته.", targetList);
                status.textContent = "اختر العناصر ثم أنشئ النتيجة على نسخة المشروع.";
            } catch (error) { clearTargets(); status.textContent = String(error.message || error); }
            finally { readTargets.disabled = false; run.disabled = false; }
        });
        ["project","source","trackingSource"].forEach(function (id) { fields[id].input.addEventListener("input", clearTargets); });
        var trackPoster = null, posterSource = "", posterFrame = -1, dragStart = null, dragEnd = null;
        function trackingFrame() {
            var frame = num("trackingFrame");
            if (!Number.isInteger(frame) || frame < 0) throw new Error("إطار البداية يجب أن يكون عددًا صحيحًا من 0 فأعلى");
            return frame;
        }
        function trackingTargets() {
            if (!trackingSelection || trackingSelection.context !== trackingContext()) throw new Error("اقرأ عناصر المشروع واخترها قبل بدء التتبّع");
            var ids = trackingChoices.filter(function (choice) { return choice.input.checked && choice.available; }).map(function (choice) { return choice.id; });
            if (!ids.length || ids.length > 16) throw new Error("اختر من 1 إلى 16 عنصرًا يتبع الجسم");
            return ids;
        }
        var loadPoster = node("button", "تحميل إطار الفيديو ثم ارسم صندوق الجسم بالماوس", mount); loadPoster.type = "button";
        var recoveryPanel = node("div", "", mount), recoveries = [], recoveryPoster = null, recoveryBox = null, recoveryDrag = null;
        var loadRecovery = node("button", "تحميل إطار إعادة التحديد", recoveryPanel); loadRecovery.type = "button";
        var recoveryCanvas = node("canvas", "", recoveryPanel); recoveryCanvas.width = 300; recoveryCanvas.height = 220; recoveryCanvas.hidden = true;
        recoveryCanvas.setAttribute("aria-label", "ارسم صندوق الجسم في إطار إعادة التحديد");
        var saveRecovery = node("button", "حفظ إعادة التحديد", recoveryPanel); saveRecovery.type = "button";
        var recoveryList = node("div", "", recoveryPanel);
        function recoveryContext() { return JSON.stringify([value("source") || (options.getSource ? options.getSource() : ""), value("trackingFrame")]); }
        function drawRecovery() {
            if (!recoveryPoster) return;
            var context = recoveryCanvas.getContext("2d"); context.clearRect(0,0,300,220);
            context.drawImage(recoveryPoster.image,0,0,300,220);
            if (recoveryBox) { context.strokeStyle = "#5ce0b4"; context.lineWidth = 2; context.strokeRect(recoveryBox[0]*300/recoveryPoster.width,recoveryBox[1]*220/recoveryPoster.height,recoveryBox[2]*300/recoveryPoster.width,recoveryBox[3]*220/recoveryPoster.height); }
        }
        function showRecoveries() {
            while (recoveryList.firstChild) recoveryList.removeChild(recoveryList.firstChild);
            node("p", "عند فقد التتبّع تختفي المرفقات حتى إعادة التحديد. إذا تبع جسمًا خطأ، حدد أول إطار لإخفاء المرفقات حتى العودة. ارسم الجسم ثم احفظه. الحد 32 تحديدًا.", recoveryList);
            recoveries.forEach(function (item) {
                var row = node("p", "إعادة تحديد عند إطار " + item.frame_idx + " — الصندوق " + item.bbox.join(", "), recoveryList);
                if (item.hide_from_frame !== undefined) node("span", " — إخفاء من إطار " + item.hide_from_frame + " إلى " + (item.frame_idx-1), row);
                var remove = node("button", "حذف إعادة التحديد عند إطار " + item.frame_idx, row); remove.type = "button";
                remove.addEventListener("click", function () { recoveries = recoveries.filter(function (other) { return other !== item; }); showRecoveries(); });
            });
        }
        showRecoveries();
        loadRecovery.addEventListener("click", async function () {
            loadRecovery.disabled = true; loadPoster.disabled = true; run.disabled = true; saveRecovery.disabled = true;
            recoveryPoster = null; recoveryBox = null; recoveryCanvas.hidden = true;
            try {
                var frame = num("trackingRecoveryFrame"), context = recoveryContext();
                if (!value("trackingRecoveryFrame") || !Number.isInteger(frame) || frame <= trackingFrame()) throw new Error("اختر إطار إعادة تحديد صحيحًا بعد إطار البداية");
                var poster = await options.run("/editing/tracking-poster", {filepath: value("source") || (options.getSource ? options.getSource() : ""), output_dir: value("output"), start_frame: frame}, false);
                if (poster.start_frame !== frame) throw new Error("إطار إعادة التحديد لا يطابق المعاينة");
                var image = await new Promise(function (resolve,reject) {
                    var img = doc.createElement("img"); img.onload = function () { resolve(img); };
                    img.onerror = function () { reject(new Error("تعذر عرض إطار إعادة التحديد")); }; img.src = poster.preview_data_url;
                });
                if (operation.value !== "tracking" || context !== recoveryContext() || frame !== num("trackingRecoveryFrame")) throw new Error("تغير المصدر أو الإطار؛ أعد تحميل إطار إعادة التحديد");
                recoveryPoster = {image:image,width:poster.source_width,height:poster.source_height,frame:frame,context:context};
                recoveryCanvas.hidden = false; drawRecovery(); status.textContent = "إعادة تحديد عند إطار " + frame + " — ارسم صندوق الجسم ثم احفظه.";
            } catch (error) { status.textContent = String(error.message || error); }
            finally { loadRecovery.disabled = false; loadPoster.disabled = false; run.disabled = false; saveRecovery.disabled = false; }
        });
        function recoveryPoint(event) {
            var rect = recoveryCanvas.getBoundingClientRect();
            return [Math.max(0,Math.min(recoveryPoster.width-1,Math.floor((event.clientX-rect.left)*recoveryPoster.width/rect.width))),Math.max(0,Math.min(recoveryPoster.height-1,Math.floor((event.clientY-rect.top)*recoveryPoster.height/rect.height)))];
        }
        recoveryCanvas.addEventListener("mousedown", function (event) { if (recoveryPoster && !run.disabled) { recoveryDrag = recoveryPoint(event); recoveryBox = null; } });
        recoveryCanvas.addEventListener("mousemove", function (event) {
            if (!recoveryDrag || !recoveryPoster) return;
            var end = recoveryPoint(event); recoveryBox = [Math.min(end[0],recoveryDrag[0]),Math.min(end[1],recoveryDrag[1]),Math.abs(end[0]-recoveryDrag[0]),Math.abs(end[1]-recoveryDrag[1])]; drawRecovery();
        });
        recoveryCanvas.addEventListener("mouseup", function () { recoveryDrag = null; });
        fields.trackingRecoveryFrame.input.addEventListener("input", function () { recoveryPoster = null; recoveryBox = null; recoveryDrag = null; recoveryCanvas.hidden = true; });
        saveRecovery.addEventListener("click", function () {
            try {
                if (!recoveryPoster || recoveryPoster.context !== recoveryContext() || recoveryPoster.frame !== num("trackingRecoveryFrame") || !recoveryBox || recoveryBox[2] < 2 || recoveryBox[3] < 2) throw new Error("حمّل إطار إعادة التحديد وارسم صندوقًا جديدًا قبل الحفظ");
                if (recoveries.length >= 32) throw new Error("الحد الأقصى 32 إعادة تحديد");
                if (recoveries.some(function (item) { return item.frame_idx === recoveryPoster.frame; })) throw new Error("هذا الإطار محفوظ؛ احذف التحديد السابق لتغييره");
                var candidate = {frame_idx:recoveryPoster.frame,bbox:recoveryBox.slice(),context:recoveryPoster.context};
                if (value("trackingHideFrame")) {
                    candidate.hide_from_frame = num("trackingHideFrame");
                    if (!Number.isInteger(candidate.hide_from_frame)) throw new Error("إطار الإخفاء يجب أن يكون عددًا صحيحًا");
                }
                var next = recoveries.concat([candidate]).sort(function (a,b) { return a.frame_idx-b.frame_idx; }), previous = trackingFrame();
                next.forEach(function (item) {
                    if (item.hide_from_frame !== undefined && !(previous < item.hide_from_frame && item.hide_from_frame < item.frame_idx)) throw new Error("إطار الإخفاء يجب أن يأتي بعد التحديد السابق وقبل إعادة التحديد المرتبطة به");
                    previous = item.frame_idx;
                });
                recoveries = next; showRecoveries();
                status.textContent = "حُفظت إعادة التحديد عند إطار " + recoveryPoster.frame + ". أنشئ النتيجة لتطبيقها.";
            } catch (error) { status.textContent = String(error.message || error); }
        });
        function canvasPoint(event) {
            var rect = canvas.getBoundingClientRect();
            return [Math.max(0, Math.min(canvas.width, (event.clientX - rect.left) * canvas.width / rect.width)), Math.max(0, Math.min(canvas.height, (event.clientY - rect.top) * canvas.height / rect.height))];
        }
        function paintTracking() {
            if (!trackPoster) return;
            var context = canvas.getContext("2d"); context.clearRect(0, 0, canvas.width, canvas.height);
            context.drawImage(trackPoster.image, 0, 0, canvas.width, canvas.height);
            if (dragStart && dragEnd) { context.strokeStyle = "#5ce0b4"; context.lineWidth = 2; context.strokeRect(dragStart[0], dragStart[1], dragEnd[0] - dragStart[0], dragEnd[1] - dragStart[1]); }
        }
        loadPoster.addEventListener("click", async function () {
            loadPoster.disabled = true; loadRecovery.disabled = true; run.disabled = true;
            try {
                var path = value("source") || (options.getSource ? options.getSource() : "");
                var frame = trackingFrame();
                var poster = await options.run("/editing/tracking-poster", {filepath: path, output_dir: value("output"), start_frame: frame}, false);
                if (poster.start_frame !== frame) throw new Error("إطار المعاينة لا يطابق إطار البداية؛ أعد تحميله");
                var image = await new Promise(function (resolve,reject) {
                    var img = doc.createElement("img"); img.onload = function () { resolve(img); };
                    img.onerror = function () { reject(new Error("تعذر عرض إطار البداية")); }; img.src = poster.preview_data_url;
                });
                if (operation.value !== "tracking" || path !== (value("source") || (options.getSource ? options.getSource() : "")) || frame !== trackingFrame()) throw new Error("تغير الفيديو أو إطار البداية؛ أعد تحميل المعاينة");
                trackPoster = {image: image, width: poster.source_width, height: poster.source_height};
                posterSource = path; posterFrame = frame; dragStart = null; dragEnd = null; canvas.hidden = false; paintTracking();
                status.textContent = "إطار " + frame + " عند " + poster.timestamp.toFixed(3) + " ثانية — ارسم الصندوق ثم ابدأ التتبّع إلى الأمام.";
            } catch (error) { status.textContent = String(error.message || error); }
            finally { loadPoster.disabled = false; loadRecovery.disabled = false; run.disabled = false; }
        });
        ["trackingFrame","source"].forEach(function (id) { fields[id].input.addEventListener("input", function () {
            recoveries = []; recoveryPoster = null; recoveryBox = null; recoveryDrag = null; recoveryCanvas.hidden = true; showRecoveries();
            trackPoster = null; dragStart = null; dragEnd = null;
            if (operation.value === "tracking") { canvas.hidden = true; status.textContent = "أعد تحميل إطار البداية قبل استخدام الصندوق المرسوم."; }
        }); });
        canvas.addEventListener("mousedown", function (event) { if (operation.value === "tracking" && trackPoster && !run.disabled) { dragStart = canvasPoint(event); dragEnd = dragStart; } });
        canvas.addEventListener("mousemove", function (event) { if (dragStart && operation.value === "tracking") { dragEnd = canvasPoint(event); paintTracking(); } });
        canvas.addEventListener("mouseup", function (event) {
            if (!dragStart || !trackPoster || operation.value !== "tracking") return;
            dragEnd = canvasPoint(event);
            fields.x.input.value = String(Math.floor(Math.min(dragStart[0], dragEnd[0]) * trackPoster.width / canvas.width));
            fields.y.input.value = String(Math.floor(Math.min(dragStart[1], dragEnd[1]) * trackPoster.height / canvas.height));
            fields.w.input.value = String(Math.max(2, Math.round(Math.abs(dragEnd[0] - dragStart[0]) * trackPoster.width / canvas.width)));
            fields.h.input.value = String(Math.max(2, Math.round(Math.abs(dragEnd[1] - dragStart[1]) * trackPoster.height / canvas.height)));
            fields.x.input.value = String(Math.min(trackPoster.width - 2, Number(fields.x.input.value)));
            fields.y.input.value = String(Math.min(trackPoster.height - 2, Number(fields.y.input.value)));
            fields.w.input.value = String(Math.min(trackPoster.width - Number(fields.x.input.value), Number(fields.w.input.value)));
            fields.h.input.value = String(Math.min(trackPoster.height - Number(fields.y.input.value), Number(fields.h.input.value)));
            paintTracking(); dragStart = null;
        });
        var visibility = {
            pipeline: "source output recipe transcript language model words mood motion strength resolution fade",
            semantic: "source output transcript semanticMode dialect editRequest",
            gallery: "output galleryRecipe galleryMode galleryPrompt text brand galleryValues duration",
            "text-edit": "source output transcript",
            "subtitle-review": "output subtitleFile qaProfile",
            "face-reframe": "source output cropWidth cropCorrections",
            "duck-music": "source output musicFile musicDb duckThreshold duckRatio duckAttack duckRelease",
            "attached-proxy": "source output project proxyPreset",
            "pipeline-resume": "output resumeReceipt",
            "filmcraft-cleanup": "project output",
            "filmcraft-title": "project output title text duration start",
            "filmcraft-captions": "project output transcript words language fontPixels",
            "import-subtitles": "project output subtitleFile subtitleOffset language fontPixels",
            "sync-subtitles": "source output subtitleFile syncMaxOffset syncFramerate project language fontPixels",
            "separate-audio": "source output separationStems project start duration",
            "speech-cut": "source output transcript vadThreshold vadSilence vadPadding vadKeepPause",
            "word-timing": "source output transcript",
            "transcript-quality": "output referenceFile transcript qualityNormalization",
            "arabic-spelling": "output transcript protectedTerms spellingConfidence",
            carousel: "output carouselImages carouselLook carouselWidth carouselAspect carouselCamera carouselSpacing carouselCardScale carouselVideoStart duration project start",
            "neural-sfx": "output sfxPrompt sfxSeed sfxGain duration project start",
            "person-matte": "source output start duration project matteCleanup matteTemporal",
            "rife-preview": "source output project start duration",
            "scene-changes": "source output project nativeClip sceneMethod sceneThreshold sceneMinimum",
            "filmcraft-curve": "project output nativeClip nativeParam curveEnd curveEndY x1 y1 x2 y2",
            motion: "source output motion strength x1 y1 x2 y2", title: "output title text duration",
            voice: "source output platform", transcribe: "source output language asrMode model asrTerms",
            "voice-diagnosis": "source output analysisSeconds",
            "neural-voice": "source output platform attenuation voiceMix voicePreviewStart",
            captions: "source output transcript words captionMode", search: "transcript query project nativeClip output",
            beats: "source output project nativeClip",
            sfx: "output category duration", "auto-sfx": "output transcript duration",
            library: "directory query project start duration output", stock: "query stockKind project start duration output", curve: "x1 y1 x2 y2",
            safe: "source output zonePlatform zoneLanguage", tracking: "source output x y w h attachment text overlay trackingOutput project trackingNativeMode trackingSource trackingPlacement trackingFrame trackingRecoveryFrame trackingHideFrame",
            "filmcraft-motion": "project output nativeClip motion strength nativeMotionAction",
            "filmcraft-zoom": "project output nativeClip transcript zoomMode nativeMotionAction",
            "speech-zoom": "source output transcript zoomMode", multicam: "output camera1 camera2",
            grade: "source output mood", reel: "source output start end resolution"
        };
        function update() {
            var shown = (visibility[operation.value] || "").split(" ");
            Object.keys(fields).forEach(function (id) { fields[id].row.hidden = id !== "operation" && shown.indexOf(id) === -1; });
            if (operation.value === "filmcraft-curve") fields.curveEndY.row.hidden = value("nativeParam") !== "position";
            if (operation.value === "transcribe" && value("asrMode") === "light") { fields.model.row.hidden = true; fields.asrTerms.row.hidden = true; }
            loadPoster.hidden = operation.value !== "tracking";
            recoveryPanel.hidden = operation.value !== "tracking";
            readTargets.hidden = true; targetList.hidden = true;
            if (operation.value === "tracking") {
                var native = fields.trackingOutput.input.value === "native";
                ["project", "trackingNativeMode", "trackingSource", "trackingPlacement"].forEach(function (id) { fields[id].row.hidden = !native; });
                ["attachment", "text", "overlay"].forEach(function (id) { fields[id].row.hidden = native; });
                if (native && fields.trackingNativeMode.input.value === "stabilize") fields.trackingPlacement.row.hidden = true;
                readTargets.hidden = targetList.hidden = !(native && fields.trackingNativeMode.input.value === "attach");
            }
            canvas.hidden = true;
            nativeCurveState = null;
            previewRecipe.hidden = operation.value !== "gallery";
            note.textContent = ({title: "العنوان فيديو مرسوم؛ نص Essential Graphics القابل للتعديل لم يُختبر.",
                "text-edit": "حدد الكلمات المراد حذفها أو حرك الفقرات. حدّث المعاينة بعد أي تعديل ثم طبّقها على نسخة جديدة. التراجع هنا عن اختيارات القص؛ تبقى ملفات المصدر محفوظة.",
                "subtitle-review": "فحص سرعة القراءة والتداخل والسطور دون تغيير النص أو التوقيت. ليس تقييمًا لصحة التفريغ.",
                "face-reframe": "حلّل مسار الوجه أولًا وراجع الفقد والوجوه المتعددة. التصحيح اليدوي يستخدم مواضع من 0 إلى 1. إذا لم يُكتشف وجه، يلزم تحديد مواضع؛ لا نستخدم قصًا مركزيًا تلقائيًا.",
                "duck-music": "اختر ملف كلام وملف موسيقى منفصلًا. تُكرر الموسيقى القصيرة ويُحفظ طول الفيديو. استمع للمزيج قبل الاستيراد.",
                "attached-proxy": "يولّد معاينة خفيفة ويربطها بنسخة مشروع FilmCraft. يبقى ملف الأصل مربوطًا للتصدير؛ يجب أن ينتمي المصدر للمشروع المحفوظ.",
                "pipeline-resume": "اختر سجل مونتاج متوقف. نفحص بصمات الأصل والمراحل المكتملة قبل استكمال الباقي. لا تعدّل أو تنقل ملفات المراحل المحفوظة.",
                voice: "تنظيف ومعالجة DSP محلية؛ استمع للأصل والنتيجة قبل الاختيار.",
                "neural-voice": "تنظيف كلام محلي عبر DeepFilterNet؛ أحادي القناة، حتى 30 دقيقة. اضبط نسبة التنظيف وقارن قبل/بعد عند هدف شدة موحد. يبقى طول الصوت محفوظًا. يحتاج المثبّت الاختياري مرة واحدة؛ استمع للنتيجة قبل اعتمادها.",
                "filmcraft-title": "ينشئ نسخة مشروع بعنوان عربي ونص وإطارات حركة قابلة للتعديل داخل FilmCraft.",
                "filmcraft-captions": "يستورد SRT كمسار كابشن أصلي في نسخة المشروع، بخط Segoe UI وحجم محسوب لدقة التايملاين. راجع التفريغ والتوقيت قبل التطبيق.",
                "import-subtitles": "يعالج الملفات محليًا عبر pysubs2، ويحفظ النص والتوقيت المعدّل ككابشن أصلي في نسخة المشروع. تنسيقات ASS وزخارفها تتحول إلى نص بسيط؛ يلزم ملف UTF-8 أو UTF-16 مع BOM.",
                "sync-subtitles": "اختر الصوت أو الفيديو المرجعي، أو ملف ترجمة صحيح التوقيت، ثم ملف الترجمة المطلوب تصحيحه. يعمل ffsubsync محليًا دون API؛ راجع الإزاحة والعينة قبل استيراد SRT إلى نسخة FilmCraft. قد تفشل المزامنة مع الموسيقى أو اختلاف نسخ الفيديو. التنسيق يتحول إلى نص بسيط.",
                "separate-audio": "Audio Separator مع نموذج UVR-MDX-NET-Inst_HQ_3 يعمل محليًا على CPU دون مفتاح API. حد المصدر 30 دقيقة. استمع لكل مسار قبل إدراجه؛ قد يتسرب الكلام والمؤثرات بين المسارين. يحتاج المثبّت الاختياري مرة واحدة.",
                "speech-cut": "يكشف Silero مواضع الكلام محليًا، ويحافظ على الوقفات القصيرة. يمكنك توفير تفريغ JSON بتوقيت الكلمات لنفس المصدر لحماية الكلمات المسجلة فيه من القص؛ اتركه فارغًا للكشف فقط. الحماية تعتمد على صحة توقيت التفريغ ولا تثبت دقة التعرف. راجع المقاطع قبل التطبيق على ملف جديد.",
                "transcript-quality": "JiWER يقارن نص التفريغ بمرجع توفره أنت. يعرض أخطاء الكلمات والحروف والحذف والإضافة؛ لا يصحح النص ولا يقيس توقيت الكابشن. يحتفظ بالقياس الأصلي حتى عند اختيار التبسيط العربي.",
                "arabic-spelling": "AraSpellX يعمل محليًا في بيئة اختيارية منفصلة. يقترح إملاء للفصحى؛ لا يصحح اللهجات أو النحو أو أخطاء سماع كلمة بدل أخرى. اختر المقترحات التي راجعتها فقط. الأسماء المحمية والأرقام والتشكيل والترقيم تبقى محفوظة، وعدد الكلمات وتوقيتها لا يتغيران.",
                carousel: "16 ترتيبًا للصور وبطاقات الفيديو المتحركة، مع مقاس وكاميرا وتباعد. الناتج ProRes 4444 شفاف دون صوت البطاقات، مدته 1–10 ثوانٍ؛ الفيديو القصير يتكرر. الوصفة لإعادة التوليد؛ العناصر ليست كائنات 3D أصلية داخل المضيف.",
                "rife-preview": "يضاعف RIFE الإطارات محليًا مع حفظ المدة، وليس سلو موشن. اختر مقطعًا حتى 10 ثوانٍ؛ قد تظهر أشباح أو أخطاء في الحركة. تنزيل اختياري نحو 12 MB؛ لا يحتاج مفتاحًا. حقلا البداية والمدة لموضع الإدراج في المشروع فقط، ولا يقصان مصدر الاختبار.",
                "person-matte": "عزل الأشخاص محليًا بنموذج MODNet اختياري بحجم 26 MB، دون مفتاح. صورة PNG شفافة، أو معاينة فيديو ProRes 4444 حتى 10 ثوانٍ و24fps دون صوت. بداية المقطع تخص المصدر؛ موضع الإدراج اختياري بعد المعاينة. راجع الشعر والأطراف؛ تخفيف التذبذب اختياري وتجريبي ويستخدم تعويض الحركة؛ راجع الأشباح والتأخر.",
                "neural-sfx": "Powered by Stability AI — توليد مؤثر ستيريو محلي من وصف، من 0.5 إلى 10 ثوانٍ، دون رصيد API. يحتاج أوزان Stable Audio 3 Small-SFX الاختيارية وتأكيد متطلبات ترخيص Stability AI. قد يستغرق وقتًا على CPU؛ لا نستبدله بمؤثر DSP عند الفشل.",
                "scene-changes": "PySceneDetect يكشف تغيّر الصورة، ولا يحلل معنى المشاهد. راجع الحدود ثم أضف علامات إلى نسخة FilmCraft؛ المقاطع والصوت لا تُقص تلقائيًا.",
                "filmcraft-curve": "يقرأ الحجم أو الدوران أو الموضع بمحوريه أو الشفافية. الموضع بالبكسل والشفافية من 0 إلى 100. يعيد تشكيل الحركة بإطارات أصلية على نسخة؛ إذا لم توجد حركة، حدد قيمة النهاية. الموضع الفارغ يبقى في مكانه.",
                "voice-diagnosis": "قياس محلي فقط؛ مؤشرات الطنين والطاقة العالية تحتاج استماعًا. لا يشخّص الصدى ولا يفصل الضجيج عن الكلام، ولا يستخدم ذكاء اصطناعيًا عصبيًا.",
                sfx: "أصوات تركيبية محلية؛ هذه ليست خدمة توليد صوت عصبية.",
                stock: "بحث مباشر في Wikimedia Commons دون مفتاح. نعرض CC0 فقط، ونحفظ المصدر والترخيص مع التنزيل. يمكن إدراج العنصر في نسخة مشروع FilmCraft على مسار جديد.",
                gallery: "120 تنويعًا محليًا: 24 قالبًا × خمس لوحات ألوان. مبني على محركات OpenCut، وليس أعمال 120 منشئًا. النموذج يعدل مواصفات مقيدة ثم تراجعها؛ الناتج فيديو وملف وصفة لإعادة الرسم.",
                tracking: "اختر إطار البداية وحمّله ثم ارسم الصندوق؛ التتبّع إلى الأمام فقط. يمكن إلحاق حتى 16 عنصرًا في نسخة واحدة مع إبقاء ترتيبها أو وضعها على مركز الجسم. يبقى حجم كل عنصر الأساسي ونسبة تغيّره مستقلين، ويُخفى خارج المدة المقاسة وعند فقدان الجسم. تستبدل حركة الموضع والحجم والشفافية للعناصر المختارة. تثبيت المصدر يبقى دون حركة خارج مدة القياس.",
                library: "معاينة محلية قصيرة عند المرور أو بالزر، واستيراد أو إدراج على مسار جديد في نسخة FilmCraft عند تحديد مشروعه. تشغيل الصوت التلقائي يخضع لقيود المضيف.",
                "auto-sfx": "يعتمد على قاموس كلمات عربي وإنجليزي محدود؛ راجع التوقيت والصوت.",
                safe: "مناطق تقريبية للمعاينة داخل اللوحة؛ لا تُضاف إلى الفيديو ولا إلى التصدير.",
                motion: "الـ XML يحتوي إطارات حركة. احتفظ بالمعاينة للمقارنة مع نتيجة المضيف.",
                transcribe: "اختر المحلي الحالي أو Small Q5 الخفيف التجريبي الذي يحتاج تنزيلًا اختياريًا بنحو 194 MB للنموذج والمحرك. كلاهما يعمل دون مفتاح؛ راجع النص وتوقيت الكلمات. يتطلب المسار الحالي faster-whisper. اخترنا small افتراضيًا بعد مقارنة عربية محدودة، وهو أبطأ من base. الأسماء والمصطلحات تساعد المحرك ولا تضمن صحة النص؛ راجع التفريغ قبل القص."
                ,pipeline: "تُنفذ الخطة على ملفات جديدة. يُفك ترميز الفيديو النهائي قبل إتاحة الاستيراد؛ تبقى المؤثرات مرسومة في الناتج، وملف القص الأصلي وSRT منفصلان. يمكن ترك التفريغ فارغًا لتوليده محليًا."
                ,semantic: "ابدأ بتفريغ JSON بتوقيت الكلمات. تحليل Qwen / OpenRouter يرسل النص فقط ويستهلك مفتاح OpenRouter؛ لا تُنفذ الخطة قبل مراجعتك. المؤثرات تُركّب محليًا، وليست صوتًا عصبيًا. تلميح اللهجة للمراجعة لا يضمن دقة التفريغ."
                ,"filmcraft-cleanup": "يفحص مشروع FilmCraft محفوظًا، ثم يعرض التصنيف قبل التطبيق على نسخة جديدة. تبقى الوسائط والتايملاين والأصل محفوظة. يتطلب FilmCraft CLI في مسار تثبيته المعتاد."
                ,multicam: "يلزم صوت منفصل لكل متحدث ومزامنة الكاميرات مسبقًا؛ الصوت المختلط نفسه في كل كاميرا لا يحدد المتحدث."
            })[operation.value] || "";
            Object.keys(fields).forEach(function (id) { fields[id].row.style.display = fields[id].row.hidden ? "none" : "block"; });
            run.textContent = operation.value === "semantic" ? "تحليل التفريغ وعرض الخطة" : "إنشاء النتيجة";
        }
        fields.asrMode.input.addEventListener("change", update);
        operation.addEventListener("change", update); update();
        fields.nativeParam.input.addEventListener("change", function () { fields.curveEnd.input.value = ""; fields.curveEndY.input.value = ""; update(); });
        fields.trackingOutput.input.addEventListener("change", update); fields.trackingNativeMode.input.addEventListener("change", update);
        function value(id) { return fields[id].input.value.trim(); }
        function num(id) {
            var n = Number(value(id));
            if (!Number.isFinite(n) || value(id) === "") throw new Error("أدخل قيمة رقمية صحيحة: " + id);
            return n;
        }
        function curve() { return [num("x1"), num("y1"), num("x2"), num("y2")]; }
        function cropCorrections() {
            if (!value("cropCorrections")) return [];
            return value("cropCorrections").split(";").map(function (row) {
                if (row.split(",").some(function (part) { return !part.trim(); })) throw new Error("لا تترك خانة فارغة في تصحيح القص");
                var parts = row.split(",").map(function (part) { return Number(part.trim()); });
                if (parts.length !== 3 || parts.some(function (part) { return !Number.isFinite(part); })) throw new Error("اكتب تصحيح القص بالصيغة ثانية,X,Y");
                return {time: parts[0], x: parts[1], y: parts[2]};
            });
        }
        function sourceValue() { return value("source") || (options.getSource ? options.getSource() : ""); }
        function wordTimingEditor(plan, source) {
            var originalPath = value("transcript");
            var edits = new Map();
            var page = 0;
            var size = 30;
            var holder = node("section", "", results);
            node("p", "طابق بداية الكلمة ونهايتها مع الصوت، ثم احفظ نسخة مصححة.", holder);
            var rows = node("div", "", holder);
            var back = node("button", "الكلمات السابقة", holder);
            var next = node("button", "الكلمات التالية", holder);
            var save = node("button", "حفظ توقيت الكلمات في نسخة", holder);
            back.type = next.type = save.type = "button";
            function render() {
                rows.textContent = "";
                plan.words.slice(page * size, (page + 1) * size).forEach(function (word, offset) {
                    var index = page * size + offset;
                    var row = node("p", word.text + " ", rows);
                    var values = edits.get(index) || word;
                    var start = node("input", "", row);
                    var end = node("input", "", row);
                    start.type = end.type = "number";
                    start.step = end.step = "any";
                    start.min = end.min = "0";
                    start.max = end.max = String(plan.duration);
                    start.setAttribute("aria-label", "بداية الكلمة " + (index + 1));
                    end.setAttribute("aria-label", "نهاية الكلمة " + (index + 1));
                    start.value = values.start;
                    end.value = values.end;
                    function update() {
                        var timing = {index: index, start: start.value.trim() ? Number(start.value) : NaN, end: end.value.trim() ? Number(end.value) : NaN};
                        if (timing.start === word.start && timing.end === word.end) edits.delete(index);
                        else edits.set(index, timing);
                        save.disabled = !edits.size;
                    }
                    start.addEventListener("input", update);
                    end.addEventListener("input", update);
                });
                back.disabled = page === 0;
                next.disabled = (page + 1) * size >= plan.words.length;
                save.disabled = !edits.size;
            }
            back.addEventListener("click", function () { page -= 1; render(); });
            next.addEventListener("click", function () { page += 1; render(); });
            save.addEventListener("click", async function () {
                if (sourceValue() !== source || value("transcript") !== originalPath) {
                    status.textContent = "تغير الملف. افتح مراجعة التوقيت من جديد.";
                    return;
                }
                if (Array.from(edits.values()).some(function (edit) { return !Number.isFinite(edit.start) || !Number.isFinite(edit.end); })) {
                    status.textContent = "أدخل بداية ونهاية لكل كلمة عدّلتها.";
                    return;
                }
                save.disabled = run.disabled = true;
                try {
                    var changed = await options.run("/editing/word-timing", {filepath: source,
                        transcript_path: originalPath, output_dir: value("output"), revision: plan.revision,
                        corrections: Array.from(edits.values())}, false);
                    if (!changed || changed.error || !changed.output_path) throw new Error((changed && changed.error) || "تعذر حفظ التصحيح");
                    artifact(changed.output_path, "نسخة بتوقيت مصحح", false);
                    fields.transcript.input.value = changed.output_path;
                    status.textContent = "حُفظ توقيت " + changed.corrected_words + " كلمة في نسخة جديدة.";
                } catch (error) { status.textContent = String(error.message || error); }
                finally { save.disabled = false; run.disabled = false; }
            });
            render();
        }
        function textEditReview(data, source) {
            var holder = node("div", "", results), list = node("div", "", holder);
            var summary = node("p", "", holder), deleted = data.words.filter(function (w) { return w.deleted; }).map(function (w) { return w.id; });
            var order = data.block_order.slice(), history = [], page = 0, dirty = false, sealed = data;
            var context = JSON.stringify([source, value("transcript"), value("output")]);
            var undo = node("button", "تراجع عن آخر اختيار", holder), refresh = node("button", "تحديث معاينة القص", holder), apply = node("button", "تطبيق القص الذي راجعته", holder);
            undo.type = refresh.type = apply.type = "button";
            function currentContext() { return JSON.stringify([sourceValue(), value("transcript"), value("output")]); }
            function saveHistory() { history.push({deleted: deleted.slice(), order: order.slice()}); dirty = true; apply.disabled = true; undo.disabled = false; }
            function showSummary() { summary.textContent = "حذف " + deleted.length + " كلمة؛ المدة في آخر معاينة " + sealed.duration.toFixed(3) + " ثانية." + (dirty ? " توجد تعديلات؛ حدّث المعاينة قبل التطبيق." : " الخطة جاهزة للمراجعة والتطبيق."); }
            function draw() {
                while (list.firstChild) list.removeChild(list.firstChild);
                var start = page * 100, end = Math.min(data.words.length, start + 100);
                node("p", "الكلمات " + (start + 1) + "–" + end + " من " + data.words.length + ". ضع علامة على الكلمة لحذفها.", list);
                order.forEach(function (ident, position) {
                    var block = data.blocks.filter(function (b) { return b.id === ident; })[0];
                    if (block.last < start || block.first >= end) return;
                    var row = node("div", "", list); node("p", "فقرة " + (position + 1) + ": " + block.text, row);
                    ["تقديم الفقرة", "تأخير الفقرة"].forEach(function (label, direction) {
                        var button = node("button", label, row), target = position + (direction === 0 ? -1 : 1);
                        button.type = "button"; button.disabled = target < 0 || target >= order.length;
                        button.addEventListener("click", function () { saveHistory(); var other = order[target]; order[target] = ident; order[position] = other; draw(); });
                    });
                    data.words.slice(Math.max(start, block.first), Math.min(end, block.last + 1)).forEach(function (word) {
                        var label = node("label", "", row), check = node("input", "", label);
                        check.type = "checkbox"; check.checked = deleted.indexOf(word.id) !== -1;
                        check.setAttribute("aria-label", "حذف: " + word.text + " عند " + word.start);
                        node("span", " " + word.text + " ", label);
                        check.addEventListener("change", function () { saveHistory(); if (check.checked) deleted.push(word.id); else deleted = deleted.filter(function (id) { return id !== word.id; }); showSummary(); });
                    });
                });
                ["الكلمات السابقة", "الكلمات التالية"].forEach(function (label, direction) {
                    var button = node("button", label, list); button.type = "button";
                    button.disabled = direction === 0 ? page === 0 : end === data.words.length;
                    button.addEventListener("click", function () { page += direction === 0 ? -1 : 1; draw(); });
                });
                undo.disabled = history.length === 0; showSummary();
            }
            function busy(enabled) { run.disabled = enabled; Array.prototype.forEach.call(holder.querySelectorAll("button,input"), function (el) { el.disabled = enabled; }); }
            undo.addEventListener("click", function () { var state = history.pop(); if (!state) return; deleted = state.deleted; order = state.order; dirty = true; apply.disabled = true; draw(); });
            refresh.addEventListener("click", async function () {
                busy(true);
                try {
                    if (currentContext() !== context) throw new Error("تغير المصدر أو التفريغ؛ أعد فتح مراجعة النص");
                    sealed = await options.run("/editing/text-edit/preview", {filepath: source, transcript_path: value("transcript"), output_dir: value("output"), deleted_indices: deleted, block_order: order}, false);
                    if (sealed.error) throw new Error(sealed.error);
                    dirty = false; status.textContent = "حُدثت خطة القص؛ راجع المدة ثم طبّقها.";
                } catch (error) { status.textContent = String(error.message || error); }
                finally { busy(false); apply.disabled = dirty; draw(); }
            });
            apply.addEventListener("click", async function () {
                busy(true);
                try {
                    if (dirty || currentContext() !== context) throw new Error("تغيرت الاختيارات أو الملفات؛ حدّث المعاينة أولًا");
                    var edited = await options.run("/editing/text-edit/apply", {plan_path: sealed.plan_path, plan_id: sealed.plan_id, output_dir: value("output")}, false);
                    if (!edited.decode_ok) throw new Error(edited.error || "لم يُتحقق من القص");
                    artifact(edited.output_path, "فيديو القص للمراجعة", false); previewButton(edited.output_path);
                    artifact(edited.xml_path, "تايملاين القص القابل للتعديل من المصدر", true);
                    artifact(edited.transcript_path, "تفريغ بعد القص بتوقيت جديد", false);
                    status.textContent = "حُفظ القص والتفريغ وتايملاين المصدر في ملفات جديدة.";
                } catch (error) { status.textContent = String(error.message || error); }
                finally { busy(false); apply.disabled = dirty; draw(); }
            });
            node("p", data.note_ar || "", holder); draw();
        }
        async function importPath(path, timeline) {
            if (!options.importArtifact) throw new Error("الاستيراد داخل المضيف غير متاح هنا.");
            status.textContent = "جارٍ الاستيراد…";
            var receipt = await options.importArtifact(path, timeline);
            if (!receipt || !receipt.ok) throw new Error((receipt && receipt.reason) || "تعذر الاستيراد");
            status.textContent = receipt.verification_status === "verified" ? "تم الاستيراد والتحقق." : "أُرسل طلب الاستيراد؛ التحقق داخل المضيف غير مكتمل.";
        }
        function artifact(path, label, timeline) {
            node("p", label + ": " + path, results);
            if (/\.(json|fcproj)$/i.test(path)) return;
            var button = node("button", "استيراد " + label, results);
            button.type = "button";
            button.addEventListener("click", async function () {
                button.disabled = true;
                try { await importPath(path, timeline); }
                catch (error) { status.textContent = String(error.message || error); }
                finally { button.disabled = false; }
            });
        }
        function placeButton(path) {
            if (!value("project")) return;
            var button = node("button", "إدراج في نسخة مشروع FilmCraft على مسار جديد", results); button.type = "button";
            button.addEventListener("click", async function () {
                button.disabled = true; run.disabled = true;
                Object.keys(fields).forEach(function (id) { fields[id].input.disabled = true; });
                try {
                    var placed = await options.run("/editing/filmcraft/place-asset", {filepath: value("project"), asset_path: path, start: num("start"), duration: num("duration"), output_dir: value("output")}, false);
                    if (placed.verification_status !== "verified") throw new Error(placed.error || "لم يُتحقق من موضع العنصر");
                    fields.project.input.value = placed.output_path;
                    artifact(placed.output_path, "مشروع FilmCraft بعد الإدراج", false);
                    status.textContent = "أُدرج العنصر بمعرف " + placed.placed_clip + " على مسار جديد؛ توقيت المقاطع الموجودة محفوظ.";
                } catch (error) { status.textContent = String(error.message || error); }
                finally { button.disabled = false; run.disabled = false; Object.keys(fields).forEach(function (id) { fields[id].input.disabled = false; }); }
            });
        }
        function matteEditorButton(data) {
            if (!data.receipt_path) return;
            var open = node("button", "تصحيح القناع بالفرشاة", results); open.type = "button";
            open.addEventListener("click", async function () {
                open.disabled = true;
                var context = JSON.stringify([sourceValue(), value("start"), value("duration"), value("matteCleanup"), value("matteTemporal")]);
                function unchanged() { return operation.value === "person-matte" && context === JSON.stringify([sourceValue(), value("start"), value("duration"), value("matteCleanup"), value("matteTemporal")]); }
                try {
                    var plan = await options.run("/editing/person-matte/editor-preview", {receipt_path: data.receipt_path}, false);
                    if (!unchanged()) throw new Error("تغير المصدر أو إعدادات العزل؛ أعد فتح المصحح");
                    var panel = node("section", "", results); node("p", plan.warning, panel);
                    var mode = node("select", "", panel); mode.setAttribute("aria-label", "نوع فرشاة القناع");
                    [["erase", "إخفاء"], ["show", "إظهار"]].forEach(function (row) { var o=node("option",row[1],mode);o.value=row[0]; });
                    var radius = node("select", "", panel);radius.setAttribute("aria-label", "حجم فرشاة القناع");
                    [["0.007", "صغيرة"], ["0.02", "متوسطة"], ["0.05", "كبيرة"]].forEach(function (row) { var o=node("option",row[1],radius);o.value=row[0]; });radius.value="0.02";
                    var from = node("input", "", panel), to = node("input", "", panel);
                    from.type=to.type="number";from.step=to.step="0.01";from.min=to.min="0";from.max=to.max=String(plan.duration);
                    from.value="0";to.value=String(plan.duration);
                    from.setAttribute("aria-label", "بداية التصحيح داخل المعاينة");to.setAttribute("aria-label", "نهاية التصحيح داخل المعاينة");
                    from.hidden=to.hidden=!plan.is_video;
                    var trackingLabel=node("label","تتبّع حركة المنطقة من الإطار المعروض",panel);
                    var follow=node("input","",trackingLabel);follow.type="checkbox";
                    trackingLabel.hidden=!plan.is_video;
                    var frameTime=node("input","",panel),loadFrame=node("button","تحميل إطار للتصحيح",panel);
                    frameTime.type="number";frameTime.min="0";frameTime.max=String(Math.max(0,plan.duration-1/24));frameTime.step=String(1/24);frameTime.value="0";
                    frameTime.setAttribute("aria-label","وقت إطار التصحيح داخل المعاينة");loadFrame.type="button";
                    frameTime.hidden=loadFrame.hidden=!plan.is_video;var shownTime=0;

                    var canvas=node("canvas","",panel);canvas.setAttribute("aria-label","ارسم تصحيح القناع");
                    canvas.width=plan.width;canvas.height=plan.height;canvas.style.width="100%";canvas.style.maxWidth="640px";canvas.style.touchAction="none";
                    var image=await new Promise(function(resolve,reject){var img=new Image();img.onload=function(){resolve(img);};img.onerror=function(){reject(new Error("تعذر تحميل القناع"));};img.src=plan.preview_data_url;});
                    var strokes=[],active=null,ctx=canvas.getContext("2d");
                    var undo=node("button","تراجع عن ضربة الفرشاة",panel),clear=node("button","مسح التصحيحات",panel),apply=node("button","معاينة التصحيح في نسخة جديدة",panel);
                    undo.type=clear.type=apply.type="button";
                    function draw() {
                        ctx.clearRect(0,0,canvas.width,canvas.height);ctx.drawImage(image,0,0,canvas.width,canvas.height);
                        strokes.forEach(function(stroke){if(!(stroke.start<=shownTime && shownTime<stroke.end) || (stroke.track && Math.abs(stroke.start-shownTime)>1e-6))return;ctx.strokeStyle=ctx.fillStyle=stroke.mode==="erase"?"rgba(255,40,40,0.5)":"rgba(40,255,80,0.5)";ctx.lineWidth=2*stroke.radius*Math.min(canvas.width,canvas.height);ctx.lineCap="round";ctx.lineJoin="round";ctx.beginPath();stroke.points.forEach(function(p,i){if(i)ctx.lineTo(p[0]*canvas.width,p[1]*canvas.height);else ctx.moveTo(p[0]*canvas.width,p[1]*canvas.height);});ctx.stroke();if(stroke.points.length===1){var p=stroke.points[0];ctx.beginPath();ctx.arc(p[0]*canvas.width,p[1]*canvas.height,ctx.lineWidth/2,0,Math.PI*2);ctx.fill();}});
                        undo.disabled=clear.disabled=apply.disabled=strokes.length===0;
                    }
                    loadFrame.addEventListener("click",async function(){
                        loadFrame.disabled=true;apply.disabled=true;canvas.style.pointerEvents="none";
                        try {
                            if(!unchanged())throw new Error("تغيرت إعدادات العزل؛ أعد فتح المصحح");
                            var frame=await options.run("/editing/person-matte/editor-preview",{receipt_path:plan.receipt_path,preview_time:Number(frameTime.value)},false);
                            if(frame.asset_sha256!==plan.asset_sha256 || frame.receipt_sha256!==plan.receipt_sha256)throw new Error("تغير القناع؛ أعد فتح المصحح");
                            image=await new Promise(function(resolve,reject){var img=new Image();img.onload=function(){resolve(img);};img.onerror=function(){reject(new Error("تعذر تحميل الإطار"));};img.src=frame.preview_data_url;});
                            shownTime=frame.preview_time;from.value=String(shownTime);to.value=String(Math.min(plan.duration,shownTime+1/24));
                            status.textContent="اعرض الفترة ثم ارسم؛ التصحيحات الجديدة تخص الفترة الظاهرة.";
                        } catch(error){status.textContent=String(error.message||error);}
                        finally{loadFrame.disabled=false;canvas.style.pointerEvents="";draw();}
                    });
                    function point(event){var r=canvas.getBoundingClientRect();return [Math.max(0,Math.min(1,(event.clientX-r.left)/r.width)),Math.max(0,Math.min(1,(event.clientY-r.top)/r.height))];}
                    canvas.addEventListener("pointerdown",function(event){
                        if(strokes.length>=100 || strokes.reduce(function(n,s){return n+s.points.length;},0)>=10000){status.textContent="الحد 100 ضربة؛ طبّقها أو امسح بعض التصحيحات.";return;}
                        if(!(Number(from.value)>=0 && Number(to.value)>Number(from.value) && Number(to.value)<=plan.duration)){status.textContent="اختر فترة صالحة داخل المعاينة.";return;}
                        if(follow.checked && Math.abs(Number(from.value)-shownTime)>1e-6){status.textContent="ابدأ التتبّع من الإطار المعروض.";return;}
                        if(follow.checked && strokes.filter(function(stroke){return stroke.track;}).length>=8){status.textContent="يمكن تتبّع ثماني ضربات في كل تصحيح.";return;}
                        active={track:follow.checked,mode:mode.value,radius:Number(radius.value),start:Number(from.value),end:Number(to.value),points:[point(event)]};strokes.push(active);if(typeof canvas.setPointerCapture === "function")canvas.setPointerCapture(event.pointerId);draw();
                    });
                    canvas.addEventListener("pointermove",function(event){if(active && active.points.length<300 && strokes.reduce(function(n,s){return n+s.points.length;},0)<10000){active.points.push(point(event));draw();}});
                    canvas.addEventListener("pointerup",function(){active=null;});canvas.addEventListener("pointercancel",function(){active=null;});
                    undo.addEventListener("click",function(){active=null;strokes.pop();draw();});clear.addEventListener("click",function(){active=null;strokes=[];draw();});
                    apply.addEventListener("click",async function(){
                        if(!unchanged()){status.textContent="تغير المصدر أو إعدادات العزل؛ أعد فتح المصحح.";return;}
                        apply.disabled=true;run.disabled=true;canvas.style.pointerEvents="none";undo.disabled=clear.disabled=true;
                        try {
                            var edited=await options.run("/editing/person-matte/correct",{receipt_path:plan.receipt_path,receipt_sha256:plan.receipt_sha256,asset_sha256:plan.asset_sha256,strokes:JSON.parse(JSON.stringify(strokes)),output_dir:value("output")},false);
                            if(edited.error)throw new Error(edited.error);
                            artifact(edited.output_path,"القناع المصحح على نسخة",false);previewButton(edited.output_path);placeButton(edited.output_path);matteEditorButton(edited);
                            node("p",edited.warning,panel);
                            var lost=Object.keys(edited.tracking_lost_at_frame || {});
                            if(lost.length)node("p","توقف تتبّع "+lost.length+" من الضربات عند فقدان المنطقة. راجع الفيديو.",panel);
                            status.textContent="أُنشئت نسخة مصححة؛ راجع الحركة قبل الإدراج.";
                        } catch(error){status.textContent=String(error.message||error);}
                        finally{run.disabled=false;canvas.style.pointerEvents="";draw();}
                    });
                    draw();
                } catch(error){status.textContent=String(error.message||error);open.disabled=false;}
            });
        }
        function previewButton(path) {
            var button = node("button", "معاينة قصيرة — أو مرّر المؤشر", results); button.type = "button";
            var media = null, loading = false;
            var holder = node("div", "", results);
            async function load() {
                if (loading || media) return;
                loading = true; button.disabled = true;
                try {
                    var preview = await options.run("/editing/library-preview", {filepath: path, output_dir: value("output")}, false);
                    media = node(preview.kind === "image" ? "img" : preview.kind, "", holder);
                    media.style.maxWidth = "320px"; media.src = preview.preview_data_url;
                    if (preview.kind === "image") media.alt = "معاينة " + path;
                    else { media.controls = true; media.loop = true; if (preview.kind === "video") media.muted = true; }
                    holder.addEventListener("mouseenter", function () { if (media && typeof media.play === "function") { var p = media.play(); if (p && p.catch) p.catch(function () {}); } });
                    holder.addEventListener("mouseleave", function () { if (media && typeof media.pause === "function") media.pause(); });
                } catch (error) { node("p", String(error.message || error), holder); }
                finally { loading = false; button.disabled = false; }
            }
            button.addEventListener("click", load); button.addEventListener("mouseenter", load);
        }
        function voiceComparison(comparison) {
            node("p", "مقارنة من " + comparison.start_seconds + " ثانية — " + comparison.duration_seconds + " ثانية. " + comparison.note_ar, results);
            function level(value) { return value === null ? "غير قابل للقياس" : value; }
            node("p", "المستوى المقاس: قبل " + level(comparison.measured_lufs.before) + " / بعد " + level(comparison.measured_lufs.after) + " LUFS" + (comparison.loudness_matched ? " — متقاربان" : " — راجع فرق المستوى"), results);
            var button = node("button", "تحميل مقارنة الصوت قبل وبعد", results), players = [];
            button.type = "button";
            button.addEventListener("click", async function () {
                button.disabled = true;
                try {
                    // Decode both previews before exposing either player.
                    var previews = [];
                    for (var i = 0; i < 2; i++) {
                        var key = i === 0 ? "before" : "after";
                        var preview = await options.run("/editing/library-preview", {filepath: comparison.paths[key], output_dir: value("output")}, false);
                        if (preview.kind !== "audio") throw new Error("تعذّر تحميل معاينة الصوت");
                        previews.push(preview.preview_data_url);
                    }
                    previews.forEach(function (url, index) {
                        var label = index === 0 ? "قبل التنظيف" : "بعد التنظيف";
                        node("p", label, results);
                        var player = node("audio", "", results);
                        player.controls = true; player.preload = "metadata"; player.src = url;
                        player.setAttribute("aria-label", label);
                        player.addEventListener("play", function () {
                            players.forEach(function (other) { if (other !== player) other.pause(); });
                        });
                        players.push(player);
                    });
                    button.hidden = true;
                } catch (error) { node("p", String(error.message || error), results); button.disabled = false; }
            });
        }
        async function prepareNeuralSfx() {
            var plan = await options.run("/editing/neural-sfx/setup-plan", {}, true);
            if (plan.installed) return true;
            if (!plan.setup_available) throw new Error(plan.reason_ar || "تعذّر تجهيز Small-SFX على هذا الجهاز.");
            var setup = node("div", "", results);
            var size = (plan.download_bytes / 1e9).toFixed(2);
            node("p", plan.download_bytes ? "أوزان Small-SFX المطلوبة: " + size + " جيجابايت. قد تُنزّل مكتبات التشغيل أيضًا."
                : "أوزان Small-SFX موجودة. سيُستكمل إعداد المحرك المحلي.", setup);
            var prior = plan.license_registration_self_confirmed || plan.rights_holder_permission_user_reported;
            var declaration;
            if (!prior) {
                var terms = node("a", "شروط ترخيص Stability AI", setup);
                terms.href = "https://stability.ai/community-license";
                terms.target = "_blank";
                terms.rel = "noopener noreferrer";
                declaration = node("select", "", setup);
                declaration.setAttribute("aria-label", "تأكيد ترخيص Small-SFX");
                [["", "اختر تأكيد الترخيص"], ["registered", "أتممت التسجيل التجاري المطلوب"],
                    ["permission", "لدي إذن من صاحب الحقوق"]].forEach(function (item) {
                    node("option", item[1], declaration).value = item[0];
                });
            }
            var confirmed = await new Promise(function (resolve) {
                var install = node("button", plan.download_bytes ? "تنزيل Small-SFX" : "إكمال إعداد Small-SFX", setup);
                var cancel = node("button", "إلغاء", setup);
                install.type = cancel.type = "button";
                install.disabled = !prior;
                if (declaration) declaration.addEventListener("change", function () { install.disabled = !declaration.value; });
                install.addEventListener("click", function () { resolve(true); });
                cancel.addEventListener("click", function () { resolve(false); });
            });
            setup.remove();
            if (!confirmed) {
                status.textContent = "أُلغي إعداد Small-SFX.";
                return false;
            }
            status.textContent = "جارٍ تجهيز Small-SFX…";
            var installed = await options.run("/editing/neural-sfx/install", {declaration: declaration ? declaration.value : null});
            if (!installed || !installed.installed) throw new Error("تعذّر تجهيز Small-SFX.");
            status.textContent = "جارٍ توليد المؤثر…";
            return true;
        }

        run.addEventListener("click", async function () {
            loadPoster.disabled = true; loadRecovery.disabled = true; saveRecovery.disabled = true;
            Array.prototype.forEach.call(recoveryList.querySelectorAll("button"), function (button) { button.disabled = true; });
            readTargets.disabled = true;
            trackingChoices.forEach(function (choice) { choice.input.disabled = true; });
            previewRecipe.disabled = true;
            run.disabled = true; status.textContent = "جارٍ المعالجة…";
            Object.keys(fields).forEach(function (id) { fields[id].input.disabled = true; });
            Array.prototype.forEach.call(results.querySelectorAll("audio,video"), function (media) { media.pause(); });
            while (results.firstChild) results.removeChild(results.firstChild);
            try {
                var source = value("source") || (options.getSource ? options.getSource() : "");
                var payload = {filepath: source, output_dir: value("output")}, route, data;
                switch (operation.value) {
                case "text-edit": route = "/editing/text-edit/preview"; payload.transcript_path = value("transcript"); break;
                case "subtitle-review": route = "/editing/subtitle-review"; Object.assign(payload, {subtitle_path: value("subtitleFile"), profile: value("qaProfile")}); break;
                case "face-reframe": route = "/editing/face-reframe/preview"; Object.assign(payload, {width: num("cropWidth"), corrections: cropCorrections()}); break;
                case "duck-music": route = "/editing/duck-music"; Object.assign(payload, {music_path: value("musicFile"), music_db: num("musicDb"), threshold: num("duckThreshold"), ratio: num("duckRatio"), attack: num("duckAttack"), release: num("duckRelease")}); break;
                case "attached-proxy": route = "/editing/attached-proxy"; Object.assign(payload, {project_path: value("project"), preset: value("proxyPreset")}); break;
                case "pipeline-resume": route = "/editing/pipeline/resume-preview"; payload.receipt_path = value("resumeReceipt"); break;
                case "pipeline":
                    route = "/editing/pipeline";
                    payload.steps = buildRecipe(value("recipe"), {language: value("language"), model: value("model"), maxWords: num("words"), mood: value("mood"), motion: value("motion"), strength: value("strength"), width: num("resolution"), fade: num("fade")});
                    if (value("transcript")) payload.transcript_path = value("transcript");
                    break;
                case "semantic": route = "/editing/semantic/preview"; Object.assign(payload, {transcript_path: value("transcript"), mode: value("semanticMode"), dialect: value("dialect"), request: value("editRequest")}); break;
                case "sync-subtitles": route = "/editing/sync-subtitles"; Object.assign(payload, {subtitle_path: value("subtitleFile"), max_offset: num("syncMaxOffset"), fix_framerate: value("syncFramerate") === "yes"}); break;
                case "separate-audio": route = "/editing/separate-audio"; payload.stems = value("separationStems"); break;
                case "speech-cut": route = "/editing/speech-cut/preview"; Object.assign(payload, {threshold: num("vadThreshold"), min_silence: num("vadSilence"), padding: num("vadPadding"), keep_pause: num("vadKeepPause"), transcript_path: value("transcript")}); break;
                case "word-timing": route = "/editing/word-timing"; payload.transcript_path = value("transcript"); break;
                case "transcript-quality": route = "/editing/transcript-quality"; Object.assign(payload, {reference_path: value("referenceFile"), transcript_path: value("transcript"), normalization: value("qualityNormalization")}); break;
                case "arabic-spelling": route = "/editing/arabic-spelling/preview"; Object.assign(payload, {transcript_path: value("transcript"), protected_terms: value("protectedTerms").split(/[,،\n]/).map(function (term) { return term.trim(); }).filter(Boolean), minimum: num("spellingConfidence")}); break;
                case "carousel": route = "/editing/carousel"; Object.assign(payload, {images: value("carouselImages").split("|").map(function (path) { return path.trim(); }).filter(Boolean), look: value("carouselLook"), width: num("carouselWidth"), duration: num("duration"), aspect: value("carouselAspect"), camera: value("carouselCamera"), spacing: num("carouselSpacing"), card_scale: num("carouselCardScale"), video_start: num("carouselVideoStart")}); break;
                case "neural-sfx": route = "/editing/neural-sfx"; Object.assign(payload, {prompt: value("sfxPrompt"), seed: num("sfxSeed"), gain_db: num("sfxGain"), duration: num("duration")}); break;
                case "gallery":
                    if (value("galleryMode") === "openrouter") { route = "/editing/gallery/plan"; Object.assign(payload, {recipe: value("galleryRecipe"), description: value("galleryPrompt")}); }
                    else {
                        route = "/editing/gallery/render";
                        payload.spec = {recipe: value("galleryRecipe"), title: value("text"), brand: value("brand"), duration: num("duration"), values: value("galleryValues").split(/[,،]/).map(function (v) { if (!v.trim() || !Number.isFinite(Number(v))) throw new Error("أدخل أرقامًا مفصولة بفواصل"); return Number(v); })};
                    }
                    break;
                case "filmcraft-cleanup": route = "/editing/filmcraft/cleanup-preview"; payload.filepath = value("project"); break;
                case "filmcraft-title": route = "/editing/filmcraft/title"; Object.assign(payload, {filepath: value("project"), text: value("text"), preset: value("title"), duration: num("duration"), start: num("start")}); break;
                case "filmcraft-captions": route = "/editing/filmcraft/captions"; Object.assign(payload, {filepath: value("project"), transcript_path: value("transcript"), max_words: num("words"), font_pixels: num("fontPixels"), language: value("language")}); break;
                case "import-subtitles": route = "/editing/filmcraft/import-subtitles"; Object.assign(payload, {filepath:value("project"),subtitle_path:value("subtitleFile"),offset_seconds:num("subtitleOffset"),font_pixels:num("fontPixels"),language:value("language")}); break;
                case "scene-changes": route = "/editing/scene-changes"; Object.assign(payload, {method:value("sceneMethod"),threshold:num("sceneThreshold"),min_seconds:num("sceneMinimum")}); break;
                case "filmcraft-curve": route = "/editing/filmcraft/curve-preview"; Object.assign(payload, {filepath: value("project"), clip: value("nativeClip") ? num("nativeClip") : null, param: value("nativeParam")}); break;
                case "filmcraft-motion": case "filmcraft-zoom":
                    route = "/editing/filmcraft/motion"; Object.assign(payload, {filepath: value("project"), clip: value("nativeClip") ? num("nativeClip") : null, preset: value("motion"), strength: value("strength"), remove: value("nativeMotionAction") === "remove", sentence_zoom: operation.value === "filmcraft-zoom" && value("nativeMotionAction") !== "remove", transcript_path: value("transcript"), mode: value("zoomMode")}); break;
                case "motion": route = "/editing/motion"; Object.assign(payload, {preset: value("motion"), strength: value("strength"), curve: curve()}); break;
                case "title": route = "/editing/title"; Object.assign(payload, {preset: value("title"), text: value("text"), duration: num("duration")}); break;
                case "voice": route = "/editing/voice"; payload.platform = value("platform"); break;
                case "neural-voice": route = "/editing/neural-voice"; Object.assign(payload, {platform: value("platform"), attenuation_db: num("attenuation"), mix_percent: num("voiceMix"), preview_start: num("voicePreviewStart")}); break;
                case "voice-diagnosis": route = "/editing/voice-diagnosis"; payload.max_seconds = num("analysisSeconds"); break;
                case "rife-preview": route = "/editing/rife-preview"; break;
                case "person-matte": route = "/editing/person-matte"; Object.assign(payload, {start: num("start"), duration: num("duration"), cleanup: value("matteCleanup"), temporal: value("matteTemporal")}); break;
                case "transcribe": if (value("asrMode") === "light") { route = "/editing/transcribe-light"; payload.language = value("language"); } else { route = "/captions"; Object.assign(payload, {format: "json", language: value("language"), model: value("model"), hotwords: value("asrTerms").trim() || undefined, word_timestamps: true, engine: "faster-whisper", device: "cpu"}); } break;
                case "captions": route = "/editing/word-captions"; Object.assign(payload, {transcript_path: value("transcript"), max_words: num("words"), render_video: value("captionMode") === "video"}); break;
                case "search": route = "/editing/transcript-search"; Object.assign(payload, {transcript_path: value("transcript"), query: value("query")}); break;
                case "beats": route = "/audio/beat-markers"; break;
                case "sfx": route = "/editing/sfx"; Object.assign(payload, {category: value("category"), duration: num("duration")}); break;
                case "auto-sfx": route = "/editing/auto-sfx"; Object.assign(payload, {transcript_path: value("transcript"), duration: num("duration")}); break;
                case "library": route = "/editing/library"; Object.assign(payload, {directory: value("directory"), query: value("query")}); break;
                case "stock": route = "/editing/stock/search"; Object.assign(payload, {query: value("query"), kind: value("stockKind")}); break;
                case "curve": route = "/editing/curve"; payload.control = curve(); break;
                case "safe": route = "/overlay/safe-zones/data"; Object.assign(payload, {width: 1080, height: 1920, platform: value("zonePlatform"), ui_language: value("zoneLanguage")}); break;
                case "tracking":
                    if (posterSource && (source !== posterSource || trackingFrame() !== posterFrame || !trackPoster)) throw new Error("تغير الفيديو أو إطار البداية؛ أعد تحميل إطار التتبّع قبل استخدام الصندوق المرسوم.");
                    var selectedTrackingTargets = value("trackingOutput") === "native" && value("trackingNativeMode") === "attach" ? trackingTargets() : null;
                    var selectedTrackingPlan = selectedTrackingTargets ? trackingSelection.data : null;
                    if (recoveries.some(function (item) { return item.context !== recoveryContext(); })) throw new Error("تغير مصدر إعادة التحديد؛ ارسمه واحفظه من جديد");
                    payload.recovery_points = recoveries.map(function (item) {
                        var point = {frame_idx:item.frame_idx,bbox:item.bbox.slice()};
                        if (item.hide_from_frame !== undefined) point.hide_from_frame = item.hide_from_frame;
                        return point;
                    });
                    route = "/video/track-object"; payload.bbox = [num("x"), num("y"), num("w"), num("h")]; payload.start_frame = trackingFrame(); break;
                case "speech-zoom": route = "/editing/speech-zoom"; Object.assign(payload, {transcript_path: value("transcript"), mode: value("zoomMode")}); break;
                case "multicam": route = "/editing/multicam"; payload.sources = [value("camera1"), value("camera2")]; break;
                case "grade": route = "/editing/grade"; payload.mood = value("mood"); break;
                case "reel": route = "/editing/reel"; Object.assign(payload, {start: num("start"), end: num("end"), width: num("resolution")}); break;
                }
                var synchronous = ["search", "safe", "curve", "filmcraft-cleanup", "filmcraft-curve", "stock"].indexOf(operation.value) !== -1;
                if ((operation.value === "semantic" && value("semanticMode") === "openrouter") || (operation.value === "gallery" && value("galleryMode") === "openrouter")) {
                    var quotation = await options.run("/editing/ai/cost-preview", Object.assign({}, payload, {task: operation.value}), true);
                    node("p", "تقدير محافظ لتكلفة النموذج: $" + quotation.inference_estimate_usd.toFixed(6) + " USD — " + quotation.model + ". يتضمن سقف إخراج " + quotation.max_output_tokens + " توكن. لا يشمل رسوم الحساب أو الضرائب والتحويل. لم يُرسل طلب مدفوع بعد.", results);
                    var confirmed = await new Promise(function (resolve) {
                        var send = node("button", "موافقة وإرسال الطلب إلى النموذج", results), cancel = node("button", "إلغاء الطلب", results);
                        send.type = cancel.type = "button";
                        send.addEventListener("click", function () { send.disabled = cancel.disabled = true; resolve(true); });
                        cancel.addEventListener("click", function () { send.disabled = cancel.disabled = true; resolve(false); });
                    });
                    if (!confirmed) { status.textContent = "أُلغي الطلب؛ لم يُرسل شيء إلى النموذج."; return; }
                    payload.quote_id = quotation.quote_id;
                }
                if (operation.value === "neural-sfx") {
                    if (payload.prompt.trim().length < 3) throw new Error("اكتب وصف المؤثر أولًا.");
                    if (!(await prepareNeuralSfx())) return;
                }
                data = await options.run(route, payload, synchronous);
                if (!data || data.error) throw new Error((data && data.error) || "لم تصل نتيجة صالحة");
                if (operation.value === "text-edit") textEditReview(data, source);
                if (operation.value === "subtitle-review") {
                    node("p", "فُحص " + data.caption_count + " كابشن؛ " + data.issues.length + " ملاحظة. " + data.warning, results);
                    data.issues.slice(0, 300).forEach(function (issue) { node("p", issue.start.toFixed(3) + " ثانية — " + issue.message_ar + " — " + issue.text, results); });
                }
                if (operation.value === "duck-music") { node("p", "استمع للمزيج قبل إدراجه؛ خُفضت الموسيقى حسب مستوى مسار الكلام.", results); previewButton(data.mixed_audio_path); }
                if (operation.value === "attached-proxy") node("p", "رُبط بروكسي " + data.proxy_width + " × " + data.proxy_height + " بنسخة المشروع. الأصل ما زال مربوطًا للتصدير.", results);
                if (operation.value === "pipeline-resume") {
                    var resumePath = value("resumeReceipt"), resumePlan = data;
                    node("p", "مكتمل: " + data.completed_steps + "/" + data.total_steps + ". المتبقي: " + data.remaining.join(" ← "), results);
                    var resumeButton = node("button", "استكمال المراحل المتبقية بعد التحقق", results); resumeButton.type = "button";
                    resumeButton.addEventListener("click", async function () {
                        resumeButton.disabled = true;
                        try {
                            if (value("resumeReceipt") !== resumePath) throw new Error("تغير سجل الاستكمال؛ راجعه مجددًا");
                            var resumed = await options.run("/editing/pipeline/resume", {receipt_path: resumePlan.receipt_path, resume_id: resumePlan.resume_id}, false);
                            if (!resumed.decode_ok) throw new Error(resumed.error || "لم يكتمل الفحص");
                            artifact(resumed.output_path, "نتيجة المونتاج المستكمل", false); artifact(resumed.xml_path, "تايملاين المونتاج المستكمل", true);
                            status.textContent = "اكتمل المونتاج دون إعادة المراحل المحفوظة المتحقق منها.";
                        } catch (error) { status.textContent = String(error.message || error); }
                        finally { resumeButton.disabled = false; }
                    });
                }
                if (operation.value === "face-reframe") {
                    var cropContext = JSON.stringify([source, value("cropWidth"), value("cropCorrections")]), cropPlan = data;
                    node("p", "عينات الوجه: " + data.detected_samples + ". دون كشف: " + data.missing_samples + ". وجوه متعددة: " + data.multiple_face_samples + ". " + data.warning, results);
                    if (data.poster_path) previewButton(data.poster_path);
                    var applyCrop = node("button", "تطبيق مسار القص بعد مراجعته", results); applyCrop.type = "button";
                    applyCrop.addEventListener("click", async function () {
                        applyCrop.disabled = true;
                        try {
                            if (JSON.stringify([sourceValue(), value("cropWidth"), value("cropCorrections")]) !== cropContext) throw new Error("تغير المصدر أو تصحيح القص؛ أعد التحليل");
                            var vertical = await options.run("/editing/face-reframe/apply", {plan_path: cropPlan.plan_path, plan_id: cropPlan.plan_id, output_dir: value("output")}, false);
                            if (!vertical.decode_ok) throw new Error(vertical.error || "لم يُتحقق من الفيديو العمودي");
                            artifact(vertical.output_path, "الفيديو العمودي بعد متابعة الوجه", false); previewButton(vertical.output_path);
                        } catch (error) { status.textContent = String(error.message || error); }
                        finally { applyCrop.disabled = false; }
                    });
                }
                if (operation.value === "carousel") {
                    if (!data.alpha_verified || !data.decode_ok) throw new Error("لم يكتمل فحص الشفافية والفيديو");
                    node("p", "Three.js — " + data.look + "؛ " + data.duration + " ثانية؛ " + data.width + " × " + data.height + "; بطاقات فيديو " + (data.video_cards || 0) + "؛ الخلفية الشفافة متحقَّق منها.", results);
                    previewButton(data.output_path); placeButton(data.output_path);
                    artifact(data.spec_path, "وصفة الكاروسيل", false);
                }
                if (operation.value === "neural-sfx") {
                    if (!data.neural_generation || !data.decode_ok) throw new Error("لم يُتحقق من التوليد العصبي");
                    node("p", "Powered by Stability AI — مؤثر ستيريو محلي؛ البذرة " + data.seed + ". استمع قبل الإدراج.", results);
                    previewButton(data.output_path); placeButton(data.output_path); artifact(data.metadata_path, "وصفة المؤثر ومصدر النموذج", false);
                }
                if (operation.value === "word-timing") wordTimingEditor(data, source);
                if (operation.value === "transcript-quality") {
                    ["strict", "selected"].forEach(function (key) {
                        var score = data[key];
                        node("p", (key === "strict" ? "القياس الأصلي" : "السياسة المختارة") + ": أخطاء الكلمات " + (score.wer * 100).toFixed(2) + "%؛ أخطاء الحروف " + (score.cer * 100).toFixed(2) + "%؛ حذف " + score.deletions + "، إضافة " + score.insertions + "، استبدال " + score.substitutions, results);
                        if (score.empty_reference) node("p", "المرجع فارغ؛ الأعداد هنا تقيس إضافات غير موجودة في المرجع.", results);
                    });
                    (data.selected.differences || []).forEach(function (row) { node("p", row.type + " — المرجع: " + row.reference + "؛ التفريغ: " + row.hypothesis, results); });
                }
                if (operation.value === "arabic-spelling") {
                    function spellingContext() { return JSON.stringify([value("transcript"),value("protectedTerms"),value("spellingConfidence")]); }
                    var spellingReviewContext = spellingContext(), spellingChoices = [];
                    node("p", "مقترحات الإملاء: " + data.suggestions.length + "؛ المحجوب لشروط الحماية والثقة: " + data.suppressed.length, results);
                    if (!data.suggestions.length) node("p", "لا توجد مقترحات مستوفية للشروط. لم يتغير التفريغ.", results);
                    var applySpelling = node("button", "إنشاء تفريغ جديد بالتعديلات المحددة", results); applySpelling.type = "button"; applySpelling.disabled = true;
                    data.suggestions.forEach(function (row) {
                        var label = node("label", row.original + " ← " + row.replacement + " — " + (row.confidence * 100).toFixed(1) + "% — " + row.start.toFixed(2) + "s", results); label.style.display = "block";
                        var checkbox = node("input", "", label); checkbox.type = "checkbox"; checkbox.setAttribute("aria-label", row.original + " إلى " + row.replacement);
                        spellingChoices.push({input: checkbox, id: row.id});
                        checkbox.addEventListener("change", function () { applySpelling.disabled = !spellingChoices.some(function (choice) { return choice.input.checked; }); });
                    });
                    applySpelling.addEventListener("click", async function () {
                        applySpelling.disabled = true; run.disabled = true; var spellingApplied = false;
                        try {
                            if (spellingContext() !== spellingReviewContext) throw new Error("تغير التفريغ أو الأسماء المحمية أو الثقة؛ أعد المراجعة.");
                            var selected = spellingChoices.filter(function (choice) { return choice.input.checked; }).map(function (choice) { return choice.id; });
                            var corrected = await options.run("/editing/arabic-spelling/apply", {plan_path: data.plan_path, plan_id: data.plan_id, selected: selected, output_dir: payload.output_dir}, false);
                            if (!corrected.timing_preserved || !corrected.original_unchanged) throw new Error("لم يكتمل فحص توقيت التفريغ");
                            artifact(corrected.output_path, "تفريغ عربي مراجع بتوقيت الكلمات الأصلي", false);
                            fields.transcript.input.value = corrected.output_path; spellingApplied = true;
                            spellingChoices.forEach(function (choice) { choice.input.disabled = true; });
                            status.textContent = "طبقت التعديلات المحددة على نسخة جديدة. استخدم التفريغ الجديد للكابشن؛ الأصل وتوقيت الكلمات محفوظان.";
                        } catch (error) { status.textContent = String(error.message || error); }
                        finally { run.disabled = false; applySpelling.disabled = spellingApplied || !spellingChoices.some(function (choice) { return choice.input.checked; }); }
                    });
                }
                if (operation.value === "speech-cut") {
                    node("p", "المصدر " + data.source_seconds.toFixed(2) + "s؛ الاحتفاظ " + data.kept_seconds.toFixed(2) + "s؛ الحذف المقترح " + data.removed_seconds.toFixed(2) + "s", results);
                    if (data.word_protection && data.word_protection.enabled) node("p", "حماية توقيت الكلمات: " + data.word_protection.fully_kept_after + "/" + data.word_protection.word_count + "؛ استُعيد أو اكتمل " + data.word_protection.restored_or_completed + " من الكلمات بحسب التفريغ المقدم.", results);
                    else node("p", "لم يُقدّم توقيت كلمات؛ راجع بدايات الكلمات الهادئة قبل القص.", results);
                    data.ranges.forEach(function (range) { node("p", "احتفاظ: " + range[0].toFixed(3) + " – " + range[1].toFixed(3) + "s", results); });
                    function speechContext() { return JSON.stringify([value("source") || (options.getSource && options.getSource()),value("transcript"),value("vadThreshold"),value("vadSilence"),value("vadPadding"),value("vadKeepPause")]); }
                    var speechSource = source, reviewedSpeechContext = speechContext(), speechPlan = {plan_path: data.plan_path, plan_id: data.plan_id, output_dir: payload.output_dir};
                    var applySpeech = node("button", "تطبيق قص الكلام بعد مراجعة المقاطع", results); applySpeech.type = "button";
                    applySpeech.addEventListener("click", async function () {
                        applySpeech.disabled = true; run.disabled = true;
                        try {
                            if ((value("source") || (options.getSource && options.getSource())) !== speechSource) throw new Error("تغيّر المصدر؛ أعد تحليل مواضع الكلام.");
                            if (speechContext() !== reviewedSpeechContext) throw new Error("تغيّر التفريغ أو إعدادات القص؛ أعد المعاينة قبل التطبيق.");
                            var cut = await options.run("/editing/speech-cut/apply", speechPlan, false);
                            if (cut.status !== "complete" || !cut.decode_ok) throw new Error("لم يكتمل التحقق من القص");
                            artifact(cut.output_path, "فيديو قص الكلام", false); artifact(cut.source_xml_path, "مقاطع الأصل بتوقيت القص", true);
                            status.textContent = "اكتمل قص الكلام على ملف جديد؛ راجع بدايات الكلمات والوصلات.";
                        } catch (error) { status.textContent = String(error.message || error); }
                        finally { applySpeech.disabled = false; run.disabled = false; }
                    });
                }
                if (operation.value === "sync-subtitles") {
                    node("p", "ffsubsync — عدد المقاطع: " + data.caption_count + "؛ الإزاحة: " + data.offset_seconds + " ثانية؛ معامل التوقيت: " + data.framerate_scale_factor, results);
                    (data.preview || []).forEach(function (row) { node("p", row.before_start + " ← " + row.after_start + "s — " + row.text, results); });
                    if (value("project")) {
                        var syncProject = value("project"), syncedFile = data.output_path;
                        var importSynced = node("button", "استيراد الترجمة المتزامنة بعد المراجعة إلى نسخة FilmCraft", results); importSynced.type = "button";
                        importSynced.addEventListener("click", async function () {
                            importSynced.disabled = true; run.disabled = true;
                            try {
                                if (value("project") !== syncProject) throw new Error("تغيّر المشروع؛ أعد المزامنة أو اختر المشروع السابق.");
                                var imported = await options.run("/editing/filmcraft/import-subtitles", {filepath: syncProject, subtitle_path: syncedFile, output_dir: value("output"), offset_seconds: 0, font_pixels: num("fontPixels"), language: value("language")}, false);
                                if (imported.verification_status !== "verified") throw new Error("لم يُتحقق من استيراد الكابشن");
                                artifact(imported.output_path, "مشروع FilmCraft بالترجمة المتزامنة", false);
                                status.textContent = "استُوردت الترجمة المتزامنة على نسخة بعد التحقق من التوقيت والنص.";
                            } catch (error) { status.textContent = String(error.message || error); }
                            finally { importSynced.disabled = false; run.disabled = false; }
                        });
                    }
                }
                if (operation.value === "separate-audio") {
                    node("p", data.engine + " / " + data.model + " — " + data.warning, results);
                    (data.stems || []).forEach(function (stem) {
                        artifact(stem.output_path, stem.stem === "vocals" ? "مسار الكلام/الغناء" : "مسار الموسيقى", false);
                        previewButton(stem.output_path); placeButton(stem.output_path);
                    });
                }
                if (operation.value === "gallery" && data.spec && data.requires_review) {
                    node("p", "مواصفات " + data.provider + " / " + data.model + ": " + JSON.stringify(data.spec), results);
                    var renderScene = node("button", "رسم المشهد بعد مراجعة المواصفات", results); renderScene.type = "button";
                    renderScene.addEventListener("click", async function () {
                        renderScene.disabled = true; run.disabled = true;
                        Object.keys(fields).forEach(function (id) { fields[id].input.disabled = true; });
                        try {
                            var scene = await options.run("/editing/gallery/render", {spec: data.spec, output_dir: payload.output_dir}, false);
                            artifact(scene.output_path, "المشهد الناتج", false);
                            node("p", "الوصفة القابلة لإعادة الرسم: " + scene.spec_path, results);
                            status.textContent = "اكتمل الرسم المحلي؛ راجع المشهد قبل إدراجه.";
                        } catch (error) { status.textContent = String(error.message || error); }
                        finally { renderScene.disabled = false; run.disabled = false; Object.keys(fields).forEach(function (id) { fields[id].input.disabled = false; }); }
                    });
                }
                if (operation.value === "filmcraft-curve") {
                    nativeCurveState = data; drawNativeCurve();
                    node("p", "الرمادي: الإطارات المقروءة. الأخضر: معاينة المنحنى؛ للموضع الأخضر X والأزرق Y. التطبيق يعيد أخذ عينات الحركة بين الإطارات الأصلية.", results);
                    node("p", "المقطع " + data.clip + " — " + data.param + " — إطارات أصلية: " + data.points.length + " — قيمة ثابتة: " + data.static_value, results);
                    data.points.slice(0, 12).forEach(function (p) { var display = Array.isArray(p.value) ? p.value.map(function (v) { return v.toFixed(2); }).join(", ") : p.value.toFixed(2); node("p", ((p.time - data.source_in) / 254016000000).toFixed(3) + " ثانية: " + display, results); });
                    var curvePlan = {filepath: data.source_project, plan_id: data.plan_id, clip: data.clip, param: data.param, output_dir: payload.output_dir};
                    [false, true].forEach(function (remove) {
                        var applyCurve = node("button", remove ? "إزالة حركة هذا المعامل في نسخة" : "تطبيق المنحنى على نسخة", results); applyCurve.type = "button";
                        applyCurve.disabled = remove && !data.points.length;
                        applyCurve.addEventListener("click", async function () {
                            applyCurve.disabled = true; run.disabled = true;
                            Object.keys(fields).forEach(function (id) { fields[id].input.disabled = true; });
                            try {
                                if (nativeCurveState !== data) throw new Error("أعد قراءة المنحنى بعد تغيير المعامل أو الأداة");
                                var result = await options.run("/editing/filmcraft/curve-apply", Object.assign({}, curvePlan, {control: curve(), end_value: remove ? null : curveEndValue(data.param), remove: remove}), false);
                                if (result.verification_status !== "verified") throw new Error(result.error || "تعذر التحقق من الإطارات");
                                artifact(result.output_path, "مشروع FilmCraft بعد تعديل المنحنى", false);
                                status.textContent = "تم التحقق من " + result.keyframe_count + " إطار حركة؛ توقيت المقطع محفوظ.";
                            } catch (error) { status.textContent = String(error.message || error); }
                            finally { applyCurve.disabled = false; run.disabled = false; Object.keys(fields).forEach(function (id) { fields[id].input.disabled = false; }); }
                        });
                    });
                }
                if (operation.value === "semantic") {
                    node("p", data.model.provider + " — " + data.selection.reason, results);
                    (data.selection.scenes || []).forEach(function (scene) { node("p", "مشهد عند الكلمة " + scene.word + ": " + scene.spec.title + " — " + scene.spec.recipe + " / " + scene.spec.duration + " ثوانٍ", results); });
                    if (data.selection.hook !== null) node("p", "البداية المقترحة: " + data.segments[data.selection.hook].text, results);
                    data.selection.remove.forEach(function (id) { node("p", "حذف مقترح: " + data.segments[id].text, results); });
                    data.selection.corrections.forEach(function (row) { node("p", "تصحيح: " + data.words[row.word].text + " ← " + row.text, results); });
                    data.selection.chapters.forEach(function (row) { node("p", "فصل: " + row.title, results); });
                    node("p", "مؤثرات مقترحة: " + data.selection.sounds.length + " — اللون: " + data.selection.mood + " — الحركة: " + data.selection.motion, results);
                    artifact(data.plan_path, "الخطة المحفوظة", false);
                    function storyButton(label, reel) {
                        var button = node("button", label, results); button.type = "button";
                        button.addEventListener("click", async function () {
                            button.disabled = true; run.disabled = true;
                            Object.keys(fields).forEach(function (id) { fields[id].input.disabled = true; });
                            status.textContent = "جارٍ تنفيذ الخطة المراجعة…";
                            try {
                                var story = await options.run("/editing/semantic/apply", {plan_path: data.plan_path, plan_id: data.plan_id, output_dir: payload.output_dir, reel: reel}, false);
                                if (story.status !== "complete" || !story.decode_ok) throw new Error(story.error || "لم يكتمل التحقق");
                                artifact(story.output_path, "فيديو المونتاج", false);
                                artifact(story.xml_path, "تايملاين المونتاج والفصول", true);
                                artifact(story.srt_path, "كابشن منفصل", false);
                                node("p", "الفصول النصية: " + story.chapters_path, results);
                                status.textContent = "اكتمل المونتاج على نسخة جديدة؛ راجع الفيديو قبل الاستيراد.";
                            } catch (error) { status.textContent = String(error.message || error); }
                            finally { button.disabled = false; run.disabled = false; Object.keys(fields).forEach(function (id) { fields[id].input.disabled = false; }); }
                        });
                    }
                    storyButton("تطبيق الخطة المراجعة على نسخة جديدة", null);
                    data.selection.reels.forEach(function (row, index) { storyButton("إنشاء ريل: " + row.title, index); });
                }
                if (operation.value === "filmcraft-cleanup") {
                    data.moves.forEach(function (move) { node("p", move.name + " ← " + move.to_bin, results); });
                    var apply = node("button", "تطبيق الخطة على نسخة جديدة من مشروع FilmCraft", results);
                    apply.type = "button";
                    if (!data.moves.length) { apply.disabled = true; node("p", "لا توجد عناصر تحتاج نقلًا؛ المشروع منظم بالفعل.", results); }
                    var reviewed = {filepath: data.source_project, plan_id: data.plan_id, output_dir: payload.output_dir};
                    apply.addEventListener("click", async function () {
                        apply.disabled = true; run.disabled = true;
                        Object.keys(fields).forEach(function (id) { fields[id].input.disabled = true; });
                        status.textContent = "جارٍ تنظيم نسخة المشروع…";
                        try {
                            var organized = await options.run("/editing/filmcraft/cleanup-apply", reviewed, false);
                            if (organized.status !== "complete" || organized.verification_status !== "verified") throw new Error(organized.error || "لم يكتمل التحقق من المشروع");
                            artifact(organized.output_path, "افتح النسخة المنظمة في FilmCraft", false);
                            status.textContent = "تم تنظيم " + organized.moved_items + " عنصرًا والتحقق من بقاء التايملاين والوسائط كما هي. الأصل: " + organized.undo_project;
                        } catch (error) { status.textContent = String(error.message || error); apply.disabled = false; }
                        finally { run.disabled = false; Object.keys(fields).forEach(function (id) { fields[id].input.disabled = false; }); }
                    });
                }
                if (operation.value === "tracking") {
                    var trackingWarning = data.warning;
                    node("p", "بدأ التتبّع من إطار " + data.start_frame + " عند " + data.start_time.toFixed(3) + " ثانية — " + data.frame_count + " إطارًا مقاسًا؛ الأزمنة مرتبطة بملف المصدر.", results);
                    if (data.recovery_count) node("p", "استؤنف التتبّع من " + data.recovery_count + " إعادة تحديد محفوظة.", results);
                    var hiddenRanges = data.hidden_ranges || data.lost_ranges;
                    if (hiddenRanges && hiddenRanges.length) node("p", "فترات إخفاء المرفقات — إطارات المصدر: " + hiddenRanges.slice(0,20).map(function (range) { return range.start_frame + "–" + range.end_frame; }).join("، ") + ". أضف إعادة تحديد عند ظهور الجسم ثم شغّل مجددًا.", results);
                    if (data.manual_hidden_frames) node("p", "أُخفيت المرفقات يدويًا في " + data.manual_hidden_frames + " إطارًا قبل العودة.", results);
                    if (value("trackingOutput") === "native") data = await options.run("/editing/filmcraft/tracking", {filepath: value("project"), output_dir: value("output"), track_path: data.output_path,
                        source_clip: selectedTrackingPlan ? selectedTrackingPlan.source_clip : (value("trackingSource") ? num("trackingSource") : null), target_clips: selectedTrackingTargets,
                        plan_id: selectedTrackingPlan ? selectedTrackingPlan.plan_id : null,
                        attachment_mode: value("trackingPlacement"), mode: value("trackingNativeMode")}, false);
                    else data = await options.run("/video/annotate-tracked", {filepath: source, output_dir: value("output"), track_data: data.track_data, annotation: {type: value("attachment"), label: value("text"), image_path: value("overlay")}}, false);
                    if (trackingWarning) data.warning = trackingWarning;
                    if (data.target_count) node("p", "تم التحقق من حركة " + data.target_count + " عنصرًا في نسخة واحدة؛ بقية المقاطع محفوظة.", results);
                }
                status.textContent = "النتيجة جاهزة للمراجعة. لم يتم تعديل التايملاين تلقائيًا.";
                if (operation.value === "import-subtitles") node("p", "استُورد " + data.caption_count + " مقطع كابشن بإزاحة " + data.offset_seconds + " ثانية. أُسقط " + data.dropped_events + " حدثًا وقُصّ بدء " + data.clipped_events + " حدث عند الصفر؛ النتيجة نص بسيط قابل للتعديل.", results);
                if (operation.value === "scene-changes") {
                    node("p", "وجدت الأداة " + data.scene_count + " لقطة و" + data.cut_count + " تغيّرًا. الأزمنة من ملف المصدر.", results);
                    (data.scenes || []).forEach(function (scene) { node("p", scene.index + ": " + scene.start.toFixed(3) + "–" + scene.end.toFixed(3) + " ثانية", results); });
                    if (data.cut_count && value("project")) {
                        var sceneAnalysisPath = data.output_path, sceneProject = value("project"), sceneClip = value("nativeClip") ? num("nativeClip") : null;
                        var addSceneMarkers = node("button", "إضافة تغيّرات اللقطات بعد المراجعة إلى نسخة FilmCraft", results); addSceneMarkers.type = "button";
                        addSceneMarkers.addEventListener("click", async function () {
                            addSceneMarkers.disabled = true;
                            try {
                                if (value("project") !== sceneProject || (value("nativeClip") ? num("nativeClip") : null) !== sceneClip) throw new Error("تغير المشروع أو المقطع؛ أعد التحليل قبل إضافة العلامات");
                                var marked = await options.run("/editing/filmcraft/scene-markers", {filepath:sceneProject,output_dir:value("output"),analysis_path:sceneAnalysisPath,clip:sceneClip}, false);
                                if (marked.verification_status !== "verified") throw new Error("لم يتم التحقق من علامات اللقطات");
                                artifact(marked.output_path,"نسخة FilmCraft بعلامات اللقطات",false);
                                status.textContent = "أُضيفت " + marked.marker_count + " علامة بعد التحقق من هوية المصدر وتوقيتها.";
                            } catch (error) { status.textContent = String(error.message || error); }
                            finally { addSceneMarkers.disabled = false; }
                        });
                    }
                }
                if (operation.value === "rife-preview" && data.output_path) { previewButton(data.output_path); placeButton(data.output_path); }
                if (operation.value === "person-matte") {
                    matteEditorButton(data);
                    if (data.poster_path) previewButton(data.poster_path);
                    if (data.mask_path) artifact(data.mask_path, "قناع ألفا منفصل للمراجعة", false);
                    if (data.raw_mask_path) artifact(data.raw_mask_path, "القناع الأصلي قبل التنظيف", false);
                    if (data.raw_poster_path) previewButton(data.raw_poster_path);
                    if (data.cleanup === "largest") node("p", "التنظيف يحتفظ بأكبر جسم متصل؛ قد يزيل أشخاصًا آخرين أو شعرًا وعناصر منفصلة. قارن القناع الأصلي قبل الإدراج.", results);
                    if (data.output_path) placeButton(data.output_path);
                }
                if (data.warning) node("p", data.warning, results);
                if (data.output_path) artifact(data.output_path, "الملف الناتج", false);
                if (operation.value === "transcribe" && data.output_path) {
                    fields.transcript.input.value = data.output_path;
                    if (source) fields.source.input.value = source;
                    var next = node("button", "استخدم هذا التفريغ لإنشاء الكابشن", results);
                    next.type = "button";
                    next.addEventListener("click", function () { operation.value = "captions"; update(); });
                }
                if (data.xml_path) artifact(data.xml_path, "تايملاين الحركة", true);
                if (data.srt_path) artifact(data.srt_path, "ملف SRT القابل للتعديل", false);
                if (data.source_xml_path) artifact(data.source_xml_path, "خريطة القص من المصدر الأصلي", true);
                if (data.receipt_path) node("p", "تقرير التنفيذ: " + data.receipt_path, results);
                if (Array.isArray(data.steps)) data.steps.forEach(function (step) { node("p", step.index + ". " + step.type + " — " + step.duration_before.toFixed(2) + " → " + step.duration_after.toFixed(2) + " ثانية", results); });
                if (data.before) node("p", "LUFS: " + data.before.integrated_lufs + " → " + data.after.integrated_lufs, results);
                if (operation.value === "neural-voice" && data.comparison) {
                    node("p", "حُفظ طول الصوت: " + data.audio_samples + " عينة عند " + data.sample_rate + " Hz؛ نسبة التنظيف " + data.mix_percent + "%.", results);
                    voiceComparison(data.comparison);
                }
                if (data.rms_dbfs !== undefined) {
                    node("p", "العينة: " + data.seconds_analyzed + " ثانية — RMS " + data.rms_dbfs + " dBFS — القمة " + data.peak_dbfs + " dBFS", results);
                    node("p", "عينات عند حد التشبع: " + data.clipped_samples_percent + "%", results);
                    (data.issues || []).forEach(function (issue) { node("p", issue.message_ar, results); });
                    if (!data.issues.length) node("p", "لم تظهر المؤشرات المقاسة؛ هذا لا يعني خلو التسجيل من كل مشكلة صوتية.", results);
                }
                var markButton = function (label, markers, seek) {
                    if (!value("project")) return;
                    var button = node("button", label, results); button.type = "button";
                    button.addEventListener("click", async function () {
                        button.disabled = true;
                        try {
                            var marked = await options.run("/editing/filmcraft/markers", {filepath: value("project"), output_dir: value("output"), markers: markers, seek: seek, clip: value("nativeClip") ? num("nativeClip") : null}, false);
                            if (marked.verification_status !== "verified") throw new Error("لم يُتحقق من النتيجة");
                            artifact(marked.output_path, seek ? "افتح نسخة FilmCraft عند موضع الكلمة" : "مشروع FilmCraft مع العلامات", false);
                            status.textContent = seek ? "حُفظ مؤشر نسخة المشروع عند الكلمة؛ افتح النسخة في FilmCraft." : "أضيفت العلامات إلى نسخة المشروع بعد التحقق من توقيتها.";
                        } catch (error) { status.textContent = String(error.message || error); }
                        finally { button.disabled = false; }
                    });
                };
                (data.matches || []).forEach(function (m) { node("p", m.time + "s — " + m.text, results); markButton("الانتقال إلى: " + m.text, [{time: m.time, name: m.text}], true); });
                if (data.markers && data.markers.length) markButton("إضافة نتائج البحث كعلامات — على نسخة جديدة", data.markers, false);
                if (data.beats) {
                    node("p", "الإيقاع المقدّر: " + data.bpm + " BPM — " + data.beats.length + " موضعًا. راجعها: " + data.beats.slice(0, 40).join(", "), results);
                    markButton("إضافة العلامات بعد مراجعة مواضع الإيقاع", data.beats.slice(0,500).map(function (time, i) { return {time: time, name: "Beat " + (i + 1)}; }), false);
                }
                (data.items || []).forEach(function (item) {
                    if (operation.value === "stock") {
                        node("p", item.title + " — " + item.license + " — " + item.author, results);
                        var credit = node("a", "صفحة المصدر والترخيص", results); credit.href = item.page_url; credit.target = "_blank"; credit.rel = "noopener";
                        var download = node("button", "تنزيل الأصل مع الترخيص", results); download.type = "button";
                        download.addEventListener("click", async function () {
                            download.disabled = true;
                            try {
                                var asset = await options.run("/editing/stock/download", {title: item.title, output_dir: value("output")}, false);
                                artifact(asset.output_path, "الوسيط المحمّل", false); previewButton(asset.output_path); placeButton(asset.output_path);
                                node("p", "بيانات الترخيص: " + asset.license_path, results);
                            } catch (error) { node("p", String(error.message || error), results); }
                            finally { download.disabled = false; }
                        });
                    } else {
                        artifact(item.path, item.name, item.type === "timeline");
                        if (["video", "audio", "image"].indexOf(item.type) !== -1) { previewButton(item.path); placeButton(item.path); }
                    }
                });
                if (operation.value === "library") node("p", "خطة تنظيم حسب النوع فقط؛ لم تُنقل الملفات." + (data.truncated ? " تم بلوغ حد النتائج." : ""), results);
                if (data.samples || data.zones) {
                    canvas.hidden = false;
                    var ctx = canvas.getContext("2d"); ctx.clearRect(0, 0, 300, 220);
                    ctx.fillStyle = "#14202c"; ctx.fillRect(0, 0, 300, 220);
                    if (data.samples) {
                        ctx.strokeStyle = "#5ce0b4"; ctx.beginPath();
                        data.samples.forEach(function (p, i) { if (i) ctx.lineTo(p.time * 280 + 10, 210 - p.value * 200); else ctx.moveTo(p.time * 280 + 10, 210 - p.value * 200); });
                        ctx.stroke();
                    } else {
                        if (source) {
                            var zonePoster = await options.run("/editing/tracking-poster", {filepath: source, output_dir: payload.output_dir}, false);
                            var zoneImage = await new Promise(function (resolve, reject) { var img = doc.createElement("img"); img.onload = function () { resolve(img); }; img.onerror = function () { reject(new Error("تعذر عرض الإطار")); }; img.src = zonePoster.preview_data_url; });
                            var cropWidth = Math.min(zoneImage.width, zoneImage.height * 9 / 16), cropHeight = Math.min(zoneImage.height, zoneImage.width * 16 / 9);
                            ctx.drawImage(zoneImage, (zoneImage.width - cropWidth) / 2, (zoneImage.height - cropHeight) / 2, cropWidth, cropHeight, 88, 0, 124, 220);
                            node("p", "معاينة قص عمودي مركزي من إطار المصدر؛ الحدود تقريبية ولا تُرسم في التصدير.", results);
                        }
                        data.zones.forEach(function (z) { ctx.fillStyle = "rgba(255,100,80,.45)"; ctx.fillRect(z.x / 1080 * 124 + 88, z.y / 1920 * 220, z.w / 1080 * 124, z.h / 1920 * 220); });
                    }
                }
            } catch (error) { status.textContent = "لم تكتمل العملية: " + String(error.message || error); }
            finally {
                loadPoster.disabled = false; loadRecovery.disabled = false; saveRecovery.disabled = false;
                Array.prototype.forEach.call(recoveryList.querySelectorAll("button"), function (button) { button.disabled = false; });
                readTargets.disabled = false;
                trackingChoices.forEach(function (choice) { choice.input.disabled = !choice.available; });
                run.disabled = false;
                previewRecipe.disabled = false;
                Object.keys(fields).forEach(function (id) { fields[id].input.disabled = false; });
            }
        });
    }
    function buildRecipe(recipe, values) {
        if (["clean", "social", "interview"].indexOf(recipe) === -1) throw new Error("Unknown editing recipe");
        var steps = [{action: "/silence", params: {method: "energy", threshold: -35, min_duration: .5, padding_before: .08, padding_after: .08, audio_fade_ms: values.fade === undefined ? 5 : values.fade}}];
        steps.push(recipe === "interview" ? {action: "/editing/voice", params: {platform: "youtube"}} : {action: "/audio/normalize", params: {preset: "youtube"}});
        if (recipe === "clean") steps.push({action: "/editing/grade", params: {mood: values.mood}});
        if (recipe === "social") steps.push({action: "/video/reframe", params: {width: values.width, height: Math.round(values.width * 16 / 9 / 2) * 2, mode: "crop"}});
        if (recipe === "interview") steps.push({action: "/editing/motion", params: {preset: values.motion, strength: values.strength}});
        if (recipe !== "clean") steps.push({action: "/captions", params: {language: values.language, model: values.model || "base", max_words: values.maxWords}});
        return steps;
    }
    return {createEditingTools: createEditingTools, buildRecipe: buildRecipe};
});
