(function (root) {
    "use strict";
    var fonts = {
        segoe: ["Segoe UI", "Arial"],
        tahoma: ["Tahoma", "Arial"],
        arial: ["Arial", "Segoe UI"]
    };
    var maxLogo = 512 * 1024;
    var maxImport = 750 * 1024;
    var templates = {
        "episode-title": {name: "عنوان الحلقة", sample: "الحلقة ١٢ مع Sara", preview: "الحلقة ١٢", layout: "center"},
        "guest-card": {name: "بطاقة الضيف", sample: "ضيف الحلقة", preview: "ضيف الحلقة", layout: "lower"},
        "quote-card": {name: "اقتباس", sample: "لكل قصة بداية", preview: "«اقتباس»", layout: "quote"},
        "breaking-news": {name: "خبر عاجل", sample: "أبرز أخبار اليوم", preview: "عاجل", layout: "news"},
        "chapter-card": {name: "فاصل فصل", sample: "الفصل الأول", preview: "الفصل الأول", layout: "chapter"},
        "location-card": {name: "اسم المكان", sample: "عمّان، الأردن", preview: "عمّان", layout: "location"},
        "question-card": {name: "بطاقة سؤال", sample: "كيف بدأت الحكاية؟", preview: "؟", layout: "question"},
        "subscribe-card": {name: "دعوة للاشتراك", sample: "اشترك في القناة", preview: "اشترك", layout: "subscribe"},
        "outro-card": {name: "ختام الحلقة", sample: "نلتقي في الحلقة القادمة", preview: "إلى اللقاء", layout: "outro"}
    };
    var cardLayouts = {
        center: [.88, .06, .29, .42, "bar"],
        lower: [.62, .32, .61, .30, "bar"],
        quote: [.88, .06, .29, .42, "quote"],
        news: [.88, .06, .62, .29, "news"],
        chapter: [.78, .11, .27, .46, "chapter"],
        location: [.56, .38, .10, .28, "location"],
        question: [.84, .08, .35, .44, "question"],
        subscribe: [.64, .18, .61, .26, "subscribe"],
        outro: [.84, .08, .23, .54, "outro"]
    };
    var digits = "٠١٢٣٤٥٦٧٨٩";

    function formatNumber(value, style) {
        return value.replace(/[0-9٠-٩۰-۹]/g, function (character) {
            var code = character.charCodeAt(0);
            var index = code >= 0x6f0 ? code - 0x6f0 : code >= 0x660 ? code - 0x660 : code - 48;
            return style === "arabicIndic" ? digits.charAt(index) : String(index);
        });
    }

    function requireText(value, limit, label, required) {
        if (typeof value !== "string" || value.length > limit ||
            /[\u0000-\u001f\u007f\u2028\u2029\u202a-\u202e]/.test(value) || (required && !value.trim())) {
            throw new Error("راجع حقل «" + label + "» (الحد " + limit + " حرفًا).");
        }
        return value;
    }

    function validateBrandKit(value) {
        if (!value || value.schemaVersion !== 1 || typeof value.brandId !== "string" ||
            !/^[a-zA-Z0-9_-]{1,64}$/.test(value.brandId)) throw new Error("ملف هوية غير صالح أو إصدار غير مدعوم.");
        var font = value.typography && value.typography.fontId;
        if (!Object.prototype.hasOwnProperty.call(fonts, font)) throw new Error("اختر خطًا من القائمة المدعومة.");
        var color = /^#[0-9a-f]{6}$/i;
        if (!value.colors || typeof value.colors.primary !== "string" || typeof value.colors.accent !== "string" ||
            !color.test(value.colors.primary) || !color.test(value.colors.accent)) throw new Error("ألوان الهوية غير صالحة.");
        if (value.numerals !== "western" && value.numerals !== "arabicIndic") throw new Error("نمط الأرقام غير مدعوم.");
        var logo = value.logo;
        if (logo !== null) {
            if (!logo || (logo.mimeType !== "image/png" && logo.mimeType !== "image/jpeg") ||
                typeof logo.base64 !== "string" || !logo.base64.length || logo.base64.length > Math.ceil(maxLogo / 3) * 4 ||
                logo.base64.length % 4 !== 0 || !/^[A-Za-z0-9+/]+={0,2}$/.test(logo.base64)) {
                throw new Error("الشعار يجب أن يكون PNG أو JPEG حتى 512 كيلوبايت.");
            }
            var bytes = root.atob(logo.base64);
            var valid = logo.mimeType === "image/png" ? bytes.slice(0, 8) === "\x89PNG\r\n\x1a\n" :
                bytes.slice(0, 3) === "\xff\xd8\xff";
            if (!valid || bytes.length > maxLogo) throw new Error("صيغة بيانات الشعار لا تطابق الملف.");
            logo = { mimeType: logo.mimeType, base64: logo.base64 };
        }
        return {
            schemaVersion: 1, brandId: value.brandId, channelName: requireText(value.channelName, 80, "اسم القناة", true),
            logo: logo, typography: { fontId: font, family: fonts[font][0], fallbackFamily: fonts[font][1] },
            colors: { primary: value.colors.primary, accent: value.colors.accent },
            numerals: value.numerals
        };
    }

    function resolveTemplate(input) {
        var brand = validateBrandKit(input.brandKit);
        var fields = input.fields || {};
        if (!Object.prototype.hasOwnProperty.call(templates, input.templateId) ||
            (input.aspectRatio !== "16:9" && input.aspectRatio !== "9:16")) throw new Error("القالب أو المقاس غير مدعوم.");
        var primaryText = requireText(fields.primaryText, 130, templates[input.templateId].name, true);
        var secondaryText = requireText(fields.secondaryText || "", 100, "السطر الثانوي", false);
        var episode = input.templateId === "episode-title" ? (fields.episodeNumber || "") : "";
        if (typeof episode !== "string" || !/^[0-9٠-٩۰-۹]{0,6}$/.test(episode)) throw new Error("رقم الحلقة: ست خانات رقمية كحد أقصى.");
        return {
            schemaVersion: 1, templateId: input.templateId, aspectRatio: input.aspectRatio, brandKit: brand,
            primaryText: primaryText, secondaryText: secondaryText, episodeLabel: episode ? formatNumber(episode, brand.numerals) : ""
        };
    }

    function kashidaPoints(text) {
        if (!root.MontavaKashida) return [];
        return root.MontavaKashida.points(text).sort(function (a, b) { return b.priority - a.priority; });
    }
    function stretchText(text, offset, count) {
        if (!kashidaPoints(text).some(function (point) { return point.offset === offset; })) return text;
        return text.slice(0, offset) + "\u0640".repeat(Math.max(0, Math.min(4, count))) + text.slice(offset);
    }
    function artworkCanvas(request, size, useSequenceAspect) {
        var width = size.width, height = size.height;
        if (Math.min(width, height) < 64 || Math.max(width, height) > 1920 || width * height > 1920 * 1080) {
            throw new Error("اختر تايملاين حتى 1080p للتصدير الشفاف.");
        }
        var expected = request.aspectRatio === "9:16" ? 9 / 16 : 16 / 9;
        if (!useSequenceAspect && Math.abs(width / height - expected) > .02) {
            throw new Error("اختر مقاس القالب المطابق للتايملاين.");
        }
        var canvas = document.createElement("canvas");
        canvas.width = width; canvas.height = height;
        canvas.dir = "rtl";
        return canvas;
    }
    function renderStretchFrames(request, offset, size) {
        var canvas = artworkCanvas(request, size);
        var width = canvas.width, height = canvas.height;
        var ctx = canvas.getContext("2d");
        var brand = request.brandKit;
        var variants = [0, 1, 2, 3, 4].map(function (count) {
            return stretchText(request.sourcePrimaryText, offset, count);
        });
        var fontSize = Math.min(width, height) * .12;
        var family = '"' + brand.typography.family + '", "' + brand.typography.fallbackFamily + '", sans-serif';
        ctx.font = "700 " + fontSize + "px " + family;
        var maxWidth = Math.max.apply(null, variants.map(function (text) { return ctx.measureText(text).width; }));
        fontSize = Math.floor(fontSize * Math.min(1, width * .8 / Math.max(1, maxWidth)));
        if (fontSize < 14) throw new Error("اختصر العنوان حتى يبقى مقروءًا.");
        ctx.font = "700 " + fontSize + "px " + family;
        ctx.direction = "rtl";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.strokeStyle = contrastText(brand.colors.accent);
        ctx.lineWidth = Math.max(1, fontSize * .045);
        ctx.lineJoin = "round";
        ctx.fillStyle = brand.colors.accent;
        return variants.map(function (text) {
            ctx.clearRect(0, 0, width, height);
            ctx.strokeText(text, width / 2, height / 2);
            ctx.fillText(text, width / 2, height / 2);
            return canvas.toDataURL("image/png").split(",")[1];
        });
    }

    function renderBrandCard(request, size, logo, useSequenceAspect) {
        var canvas = artworkCanvas(request, size, useSequenceAspect);
        var ctx = canvas.getContext("2d");
        var width = canvas.width, height = canvas.height;
        var brand = request.brandKit;
        var layout = cardLayouts[templates[request.templateId].layout];
        var variant = layout[4];
        var panelWidth = width * (width > height ? layout[0] : .88);
        var panelHeight = height * layout[3];
        var x = width * (width > height ? layout[1] : .06);
        var y = height * layout[2];
        var pad = panelWidth * .065;
        var right = x + panelWidth - pad;
        var textWidth = panelWidth - 2 * pad;
        var family = '"' + brand.typography.family + '", "' + brand.typography.fallbackFamily + '", sans-serif';
        ctx.direction = "rtl"; ctx.textAlign = "right"; ctx.textBaseline = "middle";

        function write(value, baseline, preferred, weight, rows, available) {
            if (!value) return;
            for (var fontSize = Math.max(12, Math.floor(preferred)); fontSize >= 12; fontSize--) {
                ctx.font = weight + " " + fontSize + "px " + family;
                var lines = [];
                var line = "";
                value.trim().split(/\s+/).forEach(function (word) {
                    var next = line ? line + " " + word : word;
                    if (line && ctx.measureText(next).width > available) { lines.push(line); line = word; }
                    else line = next;
                });
                if (line) lines.push(line);
                if (lines.length <= rows && lines.every(function (text) { return ctx.measureText(text).width <= available; })) {
                    lines.forEach(function (text, index) {
                        ctx.fillText(text, right, baseline + (index - (lines.length - 1) / 2) * fontSize * 1.2);
                    });
                    return;
                }
            }
            throw new Error("اختصر النص أو اختر المقاس الأفقي.");
        }

        var filled = variant === "subscribe";
        ctx.fillStyle = filled ? brand.colors.accent : brand.colors.primary;
        ctx.fillRect(x, y, panelWidth, panelHeight);
        var accent = brand.colors.accent;
        ctx.fillStyle = filled ? brand.colors.primary : accent;
        var bar = Math.max(3, width * .006);
        if (variant === "bar" || variant === "quote") {
            ctx.fillRect(x + panelWidth - bar, y, bar, panelHeight);
        } else if (variant === "question" || variant === "outro") {
            ctx.lineWidth = bar / 2;
            ctx.strokeStyle = accent;
            ctx.strokeRect(x + bar, y + bar, panelWidth - bar * 2, panelHeight - bar * 2);
        } else {
            ctx.fillRect(x, y + (variant === "chapter" ? panelHeight - bar : 0), panelWidth, bar);
        }
        if (variant === "news") {
            ctx.save();
            ctx.globalAlpha = .18;
            for (var i = 0; i < 5; i++) {
                ctx.save();
                ctx.translate(x + pad + bar * 2 + i * bar * 3, y + panelHeight * .18);
                ctx.rotate(Math.PI / 4);
                ctx.fillRect(-bar, -bar, bar * 2, bar * 2);
                ctx.restore();
            }
            ctx.restore();
        }
        var mark = panelHeight * .14;
        if (logo) {
            var scale = Math.min(mark / logo.naturalWidth, mark / logo.naturalHeight);
            ctx.drawImage(logo, x + pad, y + panelHeight * .11, logo.naturalWidth * scale, logo.naturalHeight * scale);
        }
        var channelAccent = contrastText(filled ? accent : brand.colors.primary);
        ctx.fillStyle = channelAccent;
        var brandline = brand.channelName + (request.episodeLabel ? "  •  " + request.episodeLabel : "");
        write(brandline, y + panelHeight * .19, panelHeight * .12, 600, 1, textWidth - (logo ? mark + pad : 0));
        var title = variant === "quote" ? "«" + request.primaryText + "»" : request.primaryText;
        write(title, y + panelHeight * (request.secondaryText ? .50 : .59), panelHeight * .22, 700, 2, textWidth);
        write(request.secondaryText, y + panelHeight * .82, panelHeight * .12, 400, 2, textWidth);
        return [canvas.toDataURL("image/png").split(",")[1]];
    }

    function reviewFlags(words, glossary) {
        var normal = function (value) {
            return value.normalize("NFKC").replace(/[\u064b-\u065f\u0670\u0640]/g, "")
                .replace(/[أإآ]/g, "ا").replace(/^[\s.,:؛،!?؟()[\]«»]+|[\s.,:؛،!?؟()[\]«»]+$/g, "").toLowerCase();
        };
        var months = ("يناير فبراير مارس ابريل مايو يونيو يوليو اغسطس سبتمبر اكتوبر نوفمبر ديسمبر كانون شباط " +
            "اذار نيسان ايار حزيران تموز اب ايلول تشرين محرم صفر ربيع جمادى رجب شعبان رمضان شوال الحجة القعدة").split(" ");
        var numbers = ("صفر واحد وحدة واحدة اثنان اثنين اتنين تنين اثنتين تلاتة ثلاثة اربع اربعة خمس خمسة ست ستة سبع سبعة " +
            "تمان تمانية ثمان ثمانية تسع تسعة عشرة عشر احد احدى عشرين ثلاثين تلاتين اربعين خمسين ستين سبعين تمانين ثمانين تسعين " +
            "مية مائة مئة ميتين مئتين خمسماية خمسمئة الف الفين الاف مليون مليار").split(" ");
        var flags = words.map(function (word) {
            var text = normal(word.text);
            var base = text.replace(/^(?:و?ب|و)/, "");
            if (months.indexOf(text) >= 0 || months.indexOf(base) >= 0 ||
                /[0-9٠-٩۰-۹]{1,4}[/.-][0-9٠-٩۰-۹]/.test(word.text)) return ["التاريخ"];
            if (/[0-9٠-٩۰-۹]/.test(text) || numbers.indexOf(text) >= 0 || numbers.indexOf(base) >= 0) return ["الرقم"];
            return [];
        });
        var tokens = words.map(function (word) { return normal(word.text); });
        var terms = Object.create(null);
        glossary.split(/[,،\r\n]/).slice(0, 100).forEach(function (value) {
            var parts = value.trim().split(/\s+/).map(normal).filter(Boolean);
            if (parts.length && parts.length <= 8) (terms[parts[0]] || (terms[parts[0]] = [])).push(parts);
        });
        tokens.forEach(function (token, index) {
            (terms[token] || []).forEach(function (parts) {
                if (parts.every(function (part, offset) { return tokens[index + offset] === part; })) {
                    parts.forEach(function (_, offset) {
                        if (flags[index + offset].indexOf("الاسم") < 0) flags[index + offset].push("الاسم");
                    });
                }
            });
        });
        return flags;
    }

    function defaultKit() {
        return {
            schemaVersion: 1, brandId: "montava-channel", channelName: "بودكاست مونتافا",
            logo: null, typography: { fontId: "segoe" },
            colors: { primary: "#142527", accent: "#ffc879" }, numerals: "arabicIndic"
        };
    }

    function logoSrc(logo) { return "data:" + logo.mimeType + ";base64," + logo.base64; }
    function contrastText(color) {
        var weights = [.2126, .7152, .0722];
        var luminance = [1, 3, 5].reduce(function (sum, index, channel) {
            var value = parseInt(color.slice(index, index + 2), 16) / 255;
            return sum + weights[channel] * (value <= .04045 ? value / 12.92 : Math.pow((value + .055) / 1.055, 2.4));
        }, 0);
        return luminance >= .179 ? "#000000" : "#ffffff";
    }
    function verifyLogo(logo) {
        if (!logo) return Promise.resolve();
        return new Promise(function (resolve, reject) {
            var image = new root.Image();
            image.onload = function () {
                if (image.naturalWidth <= 4096 && image.naturalHeight <= 4096) resolve(image);
                else reject(new Error("أبعاد الشعار تتجاوز 4096 بكسل."));
            };
            image.onerror = function () { reject(new Error("تعذّر قراءة صورة الشعار.")); };
            image.src = logoSrc(logo);
        });
    }
    function read(file, asData) {
        return new Promise(function (resolve, reject) {
            var reader = new root.FileReader();
            reader.onload = function () { resolve(reader.result); };
            reader.onerror = function () { reject(new Error("تعذّر قراءة الملف.")); };
            if (asData) reader.readAsDataURL(file); else reader.readAsText(file);
        });
    }

    function mount(container, host) {
        if (!container || container.dataset.brandMounted) return;
        container.dataset.brandMounted = "true";
        container.dir = "rtl";
        container.lang = "ar";
        container.classList.add("montava-brand");
        container.innerHTML = '<style>' +
            '.montava-brand .mb-fields{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:9px}' +
            '.montava-brand label{display:grid;gap:4px;margin:0}.montava-brand input,.montava-brand select{width:100%;min-width:0}' +
            '.montava-brand .mb-actions{display:flex;flex-wrap:wrap;gap:8px;margin-block:10px}' +
            '.montava-brand .mb-template-tools{margin-block-start:16px;padding-block-start:13px;border-top:1px solid var(--border,#3a4b4d)}' +
            '.montava-brand .mb-template-tools h3{margin:0 0 6px}.montava-brand .mb-template-tools p{margin:6px 0}' +
            '.montava-brand .mb-template-meta{color:var(--text-muted,#c2d0c6);line-height:1.45}' +
            '.montava-brand .mb-template-meta a{color:inherit;text-decoration:underline}' +
            '.montava-brand .mb-catalog-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(148px,1fr));gap:8px}' +
            '.montava-brand [data-mb="catalog"]>label{margin:8px 0}' +
            '.montava-brand .mb-catalog-card{display:flex;flex-direction:column;align-items:stretch;text-align:right;' +
            'padding:8px;min-width:0;gap:5px;background:var(--bg-card,#1c2729);border:1px solid var(--border-light,#3a4b4d);' +
            'border-radius:8px;color:var(--text-primary,#e6eeeb);cursor:pointer}' +
            '.montava-brand .mb-catalog-card:hover,.montava-brand .mb-catalog-card:focus-visible{border-color:var(--border-focus,#8eaadb)}' +
            '.montava-brand .mb-catalog-card:disabled{opacity:.52;cursor:default}' +
            '.montava-brand .mb-catalog-card small{color:var(--text-secondary,#b8c8c5);font-size:11px;white-space:normal}' +
            '.montava-brand .mb-catalog-art{display:flex;align-items:center;justify-content:center;min-height:37px;' +
            'border-radius:4px;background:#142527;color:#ffc879;font-size:19px;font-weight:700}' +
            '.montava-brand .mb-catalog-card[data-catalog="adobe"] .mb-catalog-art{background:#30223b;color:#ebd3ff;font-size:12px}' +
            '.montava-brand [hidden]{display:none!important}' +
            '.montava-brand .mb-preview{position:relative;box-sizing:border-box;background:var(--mb-primary);color:white;' +
            'width:100%;max-width:520px;margin:10px auto;overflow:hidden;padding:6%;display:flex;flex-direction:column;justify-content:center;border-radius:8px}' +
            '.montava-brand .mb-preview.mb-vertical{max-width:260px;padding:7%}' +
            '.montava-brand .mb-preview.mb-guest{justify-content:flex-end}' +
            '.montava-brand .mb-brandline{background:var(--mb-accent);color:var(--mb-accent-ink);padding:4px 8px;display:flex;align-items:center;gap:8px;margin-bottom:10px;max-width:100%;overflow-wrap:anywhere}' +
            '.montava-brand .mb-brandline img{width:38px;height:38px;object-fit:contain}.montava-brand img[hidden]{display:none}' +
            '.montava-brand .mb-text{font-size:clamp(16px,4vw,25px);font-weight:700;line-height:1.45;overflow-wrap:anywhere;' +
            'display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}' +
            '.montava-brand .mb-secondary{font-size:14px;font-weight:400;margin-top:5px}.montava-brand .mb-status{overflow-wrap:anywhere}' +
            '.montava-brand pre{max-height:150px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere}</style>' +
            '<h2>هوية القناة العربية</h2><p>استخدم ألوان قناتك وخطّها وشعارها في القوالب.</p>' +
            '<section data-mb="catalog" aria-label="مكتبة القوالب" hidden><h3>مكتبة القوالب</h3>' +
            '<p class="mb-template-meta">اضغط على القالب لإدراجه عند المؤشر في مشروع Premiere المفتوح.</p>' +
            '<label>ابحث في القوالب <input type="search" dir="auto" data-mb="catalogSearch"></label>' +
            '<div class="mb-actions" data-mb="mixkitLibraryTools" hidden><button class="btn-secondary" type="button" data-mb="mixkitCollect">أضف تنزيلاتي من Mixkit</button></div>' +
            '<div class="mb-catalog-grid" data-mb="catalogGrid"></div>' +
            '<p data-mb="catalogEmpty" hidden>لم نجد قالبًا بهذا الاسم.</p>' +
            '<p class="mb-status" role="status" aria-live="polite" data-mb="catalogStatus"></p></section>' +
            '<div class="mb-fields">' +
            '<label>القناة <input data-mb="channel" dir="auto" maxlength="80"></label>' +
            '<label>الخط <select class="no-custom" data-mb="font"><option value="segoe">Segoe UI</option><option value="tahoma">Tahoma</option><option value="arial">Arial</option></select></label>' +
            '<label>الأساسي <input data-mb="primary" type="color"></label><label>التمييز <input data-mb="accent" type="color"></label>' +
            '<label>الأرقام <select class="no-custom" data-mb="numerals"><option value="arabicIndic">١٢٣</option><option value="western">123</option></select></label>' +
            '<label>شعار PNG أو JPEG <input data-mb="logo" type="file" accept="image/png,image/jpeg"></label>' +
            '<label>القالب <select class="no-custom" data-mb="template"><option value="episode-title">عنوان الحلقة</option><option value="guest-card">بطاقة الضيف</option><option value="quote-card">اقتباس</option></select></label>' +
            '<label>المقاس <select class="no-custom" data-mb="aspect"><option>16:9</option><option>9:16</option></select></label>' +
            '<label>النص الرئيسي <input data-mb="text" dir="auto" maxlength="130" value="الحلقة ١٢ مع Sara"></label>' +
            '<label>نص ثانوي <input data-mb="secondary" dir="auto" maxlength="100"></label>' +
            '<label>موضع الكشيدة <select class="no-custom" data-mb="kashida"><option value="">بلا مدّ</option></select></label>' +
            '<label data-mb="episodeRow">رقم الحلقة <input data-mb="episode" dir="ltr" inputmode="numeric" maxlength="6" value="12"></label>' +
            '</div><div class="mb-preview" data-mb="preview"><div class="mb-brandline"><img data-mb="image" alt="" hidden>' +
            '<bdi data-mb="brandline"></bdi><bdi data-mb="number"></bdi></div><div class="mb-text" data-mb="headline" dir="auto"></div>' +
            '<div class="mb-text mb-secondary" data-mb="subline" dir="auto"></div></div>' +
            '<div class="mb-actions"><button type="button" data-mb="export">صدّر الهوية</button>' +
            '<label>استورد هوية <input type="file" accept=".json,application/json" data-mb="import"></label>' +
            '<button type="button" data-mb="clearLogo">أزل الشعار</button>' +
            '<button type="button" data-mb="stretchPreview">عاين حركة المدّ</button>' +
            '<button class="btn-primary" type="button" data-mb="insert"></button></div>' +
            '<div class="mb-actions" data-mb="animationRow" hidden style="display:none">' +
            '<label>وقت العنوان (ث) <input data-mb="animationTime" type="number" min="0" max="86400" step=".01" value="0"></label>' +
            '<button type="button" data-mb="animate">أضف حركة المدّ الشفافة</button></div>' +
            '<div class="mb-actions" data-mb="flashRow" hidden style="display:none">' +
            '<button type="button" data-mb="flash">أضف فلاش الشخص عند المؤشر</button></div>' +
            '<details class="mb-template-tools" data-mb="templateTools" hidden>' +
            '<summary>استيراد ملفات وقوالب خارجية</summary>' +
            '<div class="mb-actions"><button class="btn-primary" type="button" data-mb="mixkitAuto" hidden>Mixkit · نزّل وأدرج تلقائيًا</button>' +
            '<button class="btn-secondary" type="button" data-mb="mixkit" hidden>تصفّح قوالب Mixkit</button>' +
            '<button class="btn-secondary" type="button" data-mb="localTemplate">استورد ZIP أو MOGRT</button></div>' +
            '<p class="mb-template-meta" data-mb="mixkitHelp" hidden>مع الإدراج التلقائي يكفي ضغط تنزيل في Mixkit. يلتقط Montava تنزيلًا واحدًا من Mixkit في مجلد تنزيلات ويندوز خلال ثلاث دقائق.</p>' +
            '<p class="mb-template-meta">يحتاج MOGRT إلى مسار فيديو علوي ومسار صوت فارغين.</p>' +
            '<div data-mb="zipChoices" hidden><label>القالب داخل ZIP <select class="no-custom" data-mb="zipPick"></select></label>' +
            '<div class="mb-actions"><button class="btn-primary" type="button" data-mb="zipConfirm">أدرج القالب المحدد</button>' +
            '<button class="btn-secondary" type="button" data-mb="zipCancel">إلغاء</button></div></div>' +
            '<p class="mb-status" role="status" aria-live="polite" data-mb="templateStatus"></p></details>' +
            '<p data-mb="note"></p><p class="mb-status" role="status" aria-live="polite" data-mb="status"></p><pre data-mb="request" hidden dir="ltr"></pre>';
        var get = function (key) { return container.querySelector('[data-mb="' + key + '"]'); };
        var kit = validateBrandKit(defaultKit());
        var request = null;
        var pending = false;
        var fileAction = 0;
        var lastText = null;
        var motionToken = 0;
        var canAnimate = host && typeof host.animate === "function";
        get("animationRow").hidden = !canAnimate;
        if (canAnimate) get("animationRow").style.display = "";
        var canFlash = host && typeof host.flash === "function";
        if (canFlash) { get("flashRow").hidden = false; get("flashRow").style.display = ""; }
        var canImportTemplates = host && typeof host.template === "function";
        var canInsertBrand = host && typeof host.brand === "function";
        var catalogCards = [];
        var mixkitCards = [];
        var canUseMixkitLibrary = host && typeof host.mixkitList === "function";
        get("mixkitLibraryTools").hidden = !canUseMixkitLibrary;
        get("templateTools").hidden = !canImportTemplates;
        get("catalog").hidden = !canImportTemplates && !canInsertBrand;
        var canBrowseMixkit = canImportTemplates && typeof host.browseMixkit === "function";
        get("mixkit").hidden = !canBrowseMixkit;
        get("mixkitAuto").hidden = !canBrowseMixkit || typeof host.mixkitAuto !== "function";
        get("mixkitHelp").hidden = !canBrowseMixkit;
        function message(text) { get("status").textContent = text; }
        function updateActionButtons() {
            get("insert").disabled = pending || !request;
            get("animate").disabled = pending || !request || !request.sourcePrimaryText;
            get("flash").disabled = pending;
            get("localTemplate").disabled = pending;
            get("mixkitAuto").disabled = pending;
            get("mixkitCollect").disabled = pending;
            get("catalog").setAttribute("aria-busy", String(pending));
            catalogCards.forEach(function (button) { button.disabled = pending; });
        }

        function addCatalogCard(id, title, preview, detail, click) {
            var button = document.createElement("button");
            button.type = "button"; button.className = "mb-catalog-card"; button.dataset.catalog = id;
            var art = document.createElement("span"), name = document.createElement("strong"), meta = document.createElement("small");
            art.className = "mb-catalog-art"; art.setAttribute("aria-hidden", "true"); art.textContent = preview;
            name.textContent = title; meta.textContent = detail;
            button.appendChild(art); button.appendChild(name); button.appendChild(meta);
            button.onclick = click;
            get("catalogGrid").appendChild(button);
            catalogCards.push(button);
            return button;
        }
        function current() {
            return validateBrandKit({
                schemaVersion: 1, brandId: kit.brandId, channelName: get("channel").value, logo: kit.logo,
                typography: { fontId: get("font").value }, colors: { primary: get("primary").value, accent: get("accent").value },
                numerals: get("numerals").value
            });
        }
        function refresh() {
            ++motionToken;
            var original = get("text").value;
            if (original !== lastText) {
                var picker = get("kashida");
                picker.textContent = "";
                picker.add(new Option("بلا مدّ", ""));
                kashidaPoints(original).slice(0, 30).forEach(function (point) {
                    picker.add(new Option(stretchText(original, point.offset, 1), String(point.offset)));
                });
                lastText = original;
            }
            get("stretchPreview").disabled = !get("kashida").value;
            get("episodeRow").hidden = get("template").value !== "episode-title";
            get("episodeRow").style.display = get("episodeRow").hidden ? "none" : "";
            get("request").hidden = true;
            try {
                request = resolveTemplate({ brandKit: current(), templateId: get("template").value, aspectRatio: get("aspect").value,
                    fields: { primaryText: get("text").value, secondaryText: get("secondary").value, episodeNumber: get("episode").value } });
                if (get("kashida").value) {
                    request.sourcePrimaryText = request.primaryText;
                    request.primaryText = stretchText(request.primaryText, Number(get("kashida").value), 2);
                }
                var brand = request.brandKit;
                var preview = get("preview");
                var vertical = request.aspectRatio === "9:16";
                preview.classList.toggle("mb-vertical", vertical);
                preview.classList.toggle("mb-guest", request.templateId === "guest-card");
                var width = preview.clientWidth;
                preview.style.height = Math.round(width * (vertical ? 16 / 9 : 9 / 16)) + "px";
                preview.style.padding = Math.round(width * (vertical ? .075 : .065)) + "px";
                get("headline").style.fontSize = Math.max(14, Math.min(25, width * .082)) + "px";
                preview.style.fontFamily = '"' + brand.typography.family + '", "' + brand.typography.fallbackFamily + '", sans-serif';
                preview.style.setProperty("--mb-primary", brand.colors.primary);
                preview.style.setProperty("--mb-accent", brand.colors.accent);
                preview.style.setProperty("--mb-accent-ink", contrastText(brand.colors.accent));
                preview.style.color = contrastText(brand.colors.primary);
                get("brandline").textContent = brand.channelName;
                get("number").textContent = request.episodeLabel ? "• " + request.episodeLabel : "";
                get("headline").textContent = request.primaryText;
                get("subline").textContent = request.secondaryText;
                get("image").hidden = !brand.logo;
                if (brand.logo) get("image").src = logoSrc(brand.logo); else get("image").removeAttribute("src");
                var overflow = ["headline", "subline"].some(function (key) {
                    var part = get(key);
                    return part.scrollHeight > part.clientHeight + 2;
                });
                if (overflow) request = null;
                if (!pending) message(overflow ? "النص أطول من سطرين بهذا المقاس؛ اختصره قبل الإدراج." : "");
            } catch (error) { request = null; if (!pending) message(error.message); }
            updateActionButtons();
        }
        function set(brand) {
            kit = brand;
            get("channel").value = brand.channelName;
            get("font").value = brand.typography.fontId;
            get("primary").value = brand.colors.primary;
            get("accent").value = brand.colors.accent;
            get("numerals").value = brand.numerals;
            refresh();
        }
        function onFile(key, limit, callback) {
            get(key).onchange = function () {
                var element = get(key);
                var file = element.files[0];
                element.value = "";
                if (!file) return;
                var token = ++fileAction;
                if (file.size > limit) { message("حجم الملف يتجاوز الحد."); return; }
                callback(file, token).catch(function (error) { if (token === fileAction) message(error.message); });
            };
        }
        onFile("import", maxImport, function (file, token) {
            return read(file, false).then(function (data) {
                var brand = validateBrandKit(JSON.parse(data.replace(/^\uFEFF/, "")));
                return verifyLogo(brand.logo).then(function () {
                    if (token === fileAction) { set(brand); message("تم استيراد الهوية."); }
                });
            });
        });
        onFile("logo", maxLogo, function (file, token) {
            return read(file, true).then(function (data) {
                var brand = current();
                brand.logo = { mimeType: file.type, base64: data.split(",")[1] };
                brand = validateBrandKit(brand);
                return verifyLogo(brand.logo).then(function () {
                    if (token === fileAction) { kit.logo = brand.logo; refresh(); }
                });
            });
        });
        get("clearLogo").onclick = function () { ++fileAction; kit.logo = null; refresh(); };
        get("stretchPreview").onclick = function () {
            if (!request || !request.sourcePrimaryText) return;
            var token = ++motionToken;
            var original = request.sourcePrimaryText;
            var offset = Number(get("kashida").value);
            [0, 1, 2, 3, 4, 3, 2].forEach(function (count, index) {
                root.setTimeout(function () {
                    if (token === motionToken) get("headline").textContent = stretchText(original, offset, count);
                }, index * 85);
            });
        };
        get("export").onclick = function () {
            try {
                var url = root.URL.createObjectURL(new Blob([JSON.stringify(current(), null, 2)], {type:"application/json"}));
                var link = document.createElement("a");
                link.href = url; link.download = "montava-brand-kit.json";
                document.body.appendChild(link); link.click(); link.remove();
                root.setTimeout(function () { root.URL.revokeObjectURL(url); }, 30000);
            } catch (error) { message(error.message); }
        };
        get("insert").textContent = canInsertBrand ? "أدرج القالب العربي عند المؤشر" :
            host && !host.premiere ? "أضف القالب إلى نسخة FilmCraft" : "اعرض طلب الدمج التجريبي";
        get("note").textContent = host && host.premiere ?
            "قوالب Montava العربية تُدرج كفيديو شفاف مدته ٣ ثوانٍ على مسار فيديو علوي فارغ. لتغيير النص عدّله هنا ثم أعد الإدراج." : host ?
            "FilmCraft: يضيف النص والألوان في بداية نسخة من المشروع. الشعار يظهر في المعاينة فقط؛ اختر مقاس المشروع نفسه." :
            "معاينة Premiere: يعرض الطلب الذي سترسله الإضافة؛ لا يغيّر التايملاين.";
        function addBrandArtwork(snapshot, setStatus, useSequenceAspect) {
            pending = true; updateActionButtons();
            setStatus("جارٍ تجهيز القالب وإضافته…");
            Promise.resolve().then(function () {
                if (!canInsertBrand) return host(snapshot);
                return host.brand(function (size) {
                    return Promise.resolve(document.fonts && document.fonts.ready).then(function () {
                        return verifyLogo(snapshot.brandKit.logo);
                    }).then(function (logo) { return renderBrandCard(snapshot, size, logo, useSequenceAspect); });
                });
            }).then(function (result) {
                setStatus(canInsertBrand ? "أُدرج القالب عند " + result.start + " ثانية." : "حُفظت النسخة: " + result.path);
            }).catch(function (error) { setStatus(error.message); }).then(function () {
                pending = false; updateActionButtons();
            });
        }
        get("insert").onclick = function () {
            if (!request || pending) return;
            if (!host || (host.premiere && !canInsertBrand)) {
                get("request").textContent = JSON.stringify(request, null, 2);
                get("request").hidden = false;
                message("طلب تجريبي؛ لم يُعدّل مشروع Premiere.");
                return;
            }
            addBrandArtwork(request, message, false);
        };
        get("animate").onclick = function () {
            if (!canAnimate || !request || !request.sourcePrimaryText || pending) return;
            var snapshot = request;
            var offset = Number(get("kashida").value);
            var time = get("animationTime").valueAsNumber;
            if (!Number.isFinite(time) || time < 0 || time > 86400) {
                message("اكتب وقت إدراج العنوان بالثواني.");
                return;
            }
            pending = true; updateActionButtons();
            message("جارٍ تصدير العنوان المتحرّك وإدراجه…");
            Promise.resolve().then(function () {
                return host.animate(function (size) {
                    return Promise.resolve(document.fonts && document.fonts.ready).then(function () {
                        return renderStretchFrames(snapshot, offset, size);
                    });
                }, time);
            }).then(function (result) {
                message("أُضيف العنوان الشفاف عند " + result.start + " ثانية." + (host.premiere ? "" : " النسخة " + result.path));
            }).catch(function (error) { message(error.message); }).then(function () {
                pending = false; updateActionButtons();
            });
        };
        get("flash").onclick = function () {
            if (!canFlash || pending) return;
            pending = true; updateActionButtons();
            message("جارٍ عزل الشخص وإعداد الفلاش والصوت…");
            Promise.resolve().then(function () { return host.flash(); }).then(function (result) {
                message("أُضيف الفلاش مع صوته عند " + result.start + " ثانية.");
            }).catch(function (error) { message(error.message); }).then(function () {
                pending = false; updateActionButtons();
            });
        };
        function importTemplate(external, status) {
            if (!canImportTemplates || pending) return;
            pending = true; updateActionButtons();
            status.textContent = external ? "جارٍ تنزيل عينة Adobe وإدراجها…" : "اختر ملف ZIP أو MOGRT من جهازك.";
            Promise.resolve().then(function () { return host.template(external, chooseZipTemplate); }).then(function (result) {
                status.textContent = result.cancelled ? "أُلغي اختيار الملف." : "أُدرج القالب عند " + result.start + " ثانية.";
                if (!external && !result.cancelled) refreshMixkit();
            }).catch(function (error) { status.textContent = error.message; }).then(function () {
                pending = false; updateActionButtons();
            });
        }
        function chooseZipTemplate(choices) {
            var picker = get("zipPick");
            picker.textContent = "";
            choices.forEach(function (item) { picker.add(new Option(item.name, String(item.id))); });
            get("zipChoices").hidden = false;
            get("templateStatus").textContent = "هذا الملف يحتوي أكثر من قالب. اختر القالب المراد إدراجه.";
            picker.focus();
            return new Promise(function (resolve) {
                function finish(value) {
                    get("zipChoices").hidden = true;
                    get("zipConfirm").onclick = null;
                    get("zipCancel").onclick = null;
                    get("templateStatus").textContent = value === null ? "" : "جارٍ استخراج القالب وإدراجه…";
                    resolve(value);
                }
                get("zipConfirm").onclick = function () { finish(Number(picker.value)); };
                get("zipCancel").onclick = function () { finish(null); };
            });
        }
        get("localTemplate").onclick = function () { importTemplate(false, get("templateStatus")); };
        if (canInsertBrand) {
            var presetIds = Object.keys(templates);
            presetIds.forEach(function (id) {
                var preset = templates[id];
                var select = get("template");
                if (!Array.prototype.some.call(select.options, function (option) { return option.value === id; })) {
                    select.add(new Option(preset.name, id));
                }
                addCatalogCard(id, preset.name, preset.preview, "عربي · تجهيز محلي", function () {
                    if (pending) return;
                    get("template").value = id;
                    var text = get("text");
                    if (!text.value.trim() || presetIds.some(function (key) { return text.value === templates[key].sample; })) {
                        text.value = preset.sample;
                    }
                    refresh();
                    var status = get("catalogStatus");
                    if (!request) { status.textContent = get("status").textContent; return; }
                    addBrandArtwork(request, function (line) { status.textContent = line; }, true);
                });
            });
        }
        if (canImportTemplates) {
            addCatalogCard("adobe", "قالب عناوين Adobe", "MOGRT", "تنزيل من Adobe · دعم العربي غير مؤكد",
                function () { importTemplate(true, get("catalogStatus")); });
        }
        function filterCatalog() {
            var query = get("catalogSearch").value.trim().toLowerCase();
            var found = 0;
            catalogCards.forEach(function (button) {
                button.hidden = button.textContent.toLowerCase().indexOf(query) < 0;
                if (!button.hidden) found++;
            });
            get("catalogEmpty").hidden = found > 0;
        }
        get("catalogSearch").oninput = filterCatalog;
        function showMixkit(items) {
            catalogCards = catalogCards.filter(function (button) { return mixkitCards.indexOf(button) === -1; });
            mixkitCards.forEach(function (button) { button.remove(); });
            mixkitCards = items.map(function (entry) {
                return addCatalogCard("mixkit-" + entry.id, entry.name, "Mixkit", "من تنزيلاتك · MOGRT", function () {
                    if (pending) return;
                    pending = true; updateActionButtons();
                    var status = get("catalogStatus");
                    status.textContent = "جارٍ تجهيز القالب وإدراجه…";
                    host.mixkitPlace(entry.id).then(function (result) {
                        status.textContent = "أُدرج القالب عند " + result.start + " ثانية.";
                    }).catch(function (error) { status.textContent = error.message; }).then(function () {
                        pending = false; updateActionButtons();
                    });
                });
            });
            filterCatalog();
            updateActionButtons();
        }
        function refreshMixkit() {
            if (canUseMixkitLibrary) host.mixkitList().then(showMixkit).catch(function () {});
        }
        get("mixkitCollect").onclick = function () {
            if (!canUseMixkitLibrary || pending) return;
            pending = true; updateActionButtons();
            var status = get("catalogStatus");
            status.textContent = "جارٍ فحص تنزيلات Mixkit…";
            host.mixkitCollect().then(function (result) {
                showMixkit(result.items);
                status.textContent = result.items.length ? "قوالب Mixkit في مكتبتك: " + result.items.length + "." :
                    "لم نجد تنزيلات Mixkit في مجلد تنزيلات ويندوز.";
                if (result.skipped) status.textContent += " يمكن فتح الحزم المستثناة من الاستيراد اليدوي.";
            }).catch(function (error) { status.textContent = error.message; }).then(function () {
                pending = false; updateActionButtons();
            });
        };
        get("mixkit").onclick = function () {
            if (canBrowseMixkit && !host.browseMixkit() && !pending) {
                get("templateStatus").textContent = "تعذّر فتح Mixkit في المتصفح.";
            }
        };
        get("mixkitAuto").onclick = function () {
            if (pending || !canBrowseMixkit) return;
            pending = true; updateActionButtons();
            var status = get("templateStatus");
            status.textContent = "بانتظار تنزيل القالب من Mixkit…";
            Promise.resolve().then(function () { return host.mixkitAuto(); }).then(function (result) {
                status.textContent = "أُدرج قالب Mixkit عند " + result.start + " ثانية.";
                refreshMixkit();
            }).catch(function (error) { status.textContent = error.message; }).then(function () {
                pending = false; updateActionButtons();
            });
        };
        ["channel", "font", "primary", "accent", "numerals", "template", "aspect", "text", "secondary", "episode", "kashida"].forEach(function (key) {
            get(key).addEventListener("input", refresh);
            if (get(key).tagName === "SELECT") get(key).addEventListener("change", refresh);
        });
        root.addEventListener("resize", refresh);
        if (root.ResizeObserver) {
            var lastWidth = -1;
            new root.ResizeObserver(function () {
                if (get("preview").clientWidth !== lastWidth) {
                    lastWidth = get("preview").clientWidth;
                    refresh();
                }
            }).observe(container);
        }
        set(kit);
        return { readKit: current, refreshMixkit: refreshMixkit };
    }
    function createPremiereHost(bridge) {
        function readHost(command) {
            return new Promise(function (resolve, reject) {
                if (!bridge.isConnected()) return reject(new Error("شغّل خدمة Montava أولًا."));
                bridge.jsx(command, function (raw) {
                    try {
                        var result = JSON.parse(raw);
                        if (!result || result.error) throw new Error(result && result.error || "تعذّرت قراءة التايملاين.");
                        resolve(result);
                    } catch (error) { reject(error); }
                });
            });
        }
        function context(audio) { return readHost("montavaVisualContext(" + String(audio) + ")"); }
        function render(route, payload) {
            return new Promise(function (resolve, reject) {
                bridge.startJob(route, payload, {
                    onComplete: resolve,
                    onError: function (job) { reject(new Error(job.error || "تعذّر إعداد التأثير.")); },
                    onCancel: function () { reject(new Error("أُلغي إعداد التأثير.")); }
                });
            });
        }
        function place(target, result, audio, template) {
            return new Promise(function (resolve, reject) {
                if (!result || typeof result.output_path !== "string") return reject(new Error("ملف التأثير غير متاح."));
                var payload = JSON.stringify(Object.assign({}, target, {path: result.output_path, audio: audio}));
                bridge.checkpoint({
                    action: "import_media",
                    label: template ? "Insert Montava motion graphics template" :
                        audio ? "Insert Montava portrait flash" : "Insert Montava Kashida motion",
                    clipPath: target.source || "",
                    preview: {settings: {artifact: result.output_path, timeline: target.sequence, start: target.start}}
                }, function (cb) {
                    var command = template ? "montavaInsertTemplate" : "montavaInsertVisual";
                    bridge.jsx(command + "('" + bridge.escape(payload) + "')", cb);
                }, function (reply) {
                    if (reply.error || reply.verification_status !== "verified") {
                        reject(new Error(reply.error || "تعذّر تأكيد الإدراج."));
                    } else resolve(reply);
                });
            });
        }
        function mediaFolder(target) { return target.project.replace(/[^/\\]+$/, "") + "Montava Media"; }
        function browseMixkit() {
            return bridge.openExternal("https://mixkit.co/free-premiere-pro-templates/mogrt/");
        }
        function placeArtwork(target, frames, artwork) {
            return frames(target).then(function (images) {
                return render("/editing/montava-kashida", {no_input: true, frames: images, artwork: artwork,
                    width: target.width, height: target.height, output_dir: mediaFolder(target)});
            }).then(function (result) { return place(target, result, false); });
        }
        return {
            premiere: true,
            mixkitList: typeof bridge.api === "function" ? function () {
                return new Promise(function (resolve, reject) {
                    bridge.api("POST", "/editing/montava-mixkit-library", {}, function (error, data) {
                        if (error || !data || !Array.isArray(data.items)) reject(new Error("تعذّرت قراءة مكتبة Mixkit."));
                        else resolve(data.items);
                    });
                });
            } : null,
            mixkitCollect: function () {
                if (!bridge.isConnected()) return Promise.reject(new Error("شغّل خدمة Montava أولًا."));
                return render("/editing/montava-mixkit-collect", {no_input: true});
            },
            mixkitPlace: function (identifier) {
                return readHost("montavaTemplateContext()").then(function (target) {
                    return render("/editing/montava-mixkit-place", {no_input: true, template_id: identifier,
                        output_dir: mediaFolder(target)}).then(function (result) { return place(target, result, false, true); });
                });
            },
            browseMixkit: typeof bridge.openExternal === "function" ? browseMixkit : null,
            mixkitAuto: function () {
                return readHost("montavaTemplateContext()").then(function (target) {
                    var since = Date.now() / 1000;
                    if (!browseMixkit()) throw new Error("تعذّر فتح Mixkit في المتصفح.");
                    return render("/editing/montava-mixkit-watch", {
                        no_input: true, since: since, output_dir: mediaFolder(target)
                    }).then(function (result) { return place(target, result, false, true); });
                });
            },
            brand: function (frames) {
                return context(false).then(function (target) { return placeArtwork(target, frames, "brand-card"); });
            },
            template: function (external, choose) {
                return readHost("montavaTemplateContext()").then(function (target) {
                    var source = external ? render("/editing/montava-template-download", {no_input: true,
                        template_id: "adobe-cep-sample", output_dir: mediaFolder(target)
                    }) : readHost("montavaChooseTemplate()").then(function (result) {
                        if (result.cancelled || !/\.zip$/i.test(result.path)) {
                            return {cancelled: result.cancelled, output_path: result.path};
                        }
                        var route = "/editing/montava-template-zip";
                        var payload = {filepath: result.path, output_dir: mediaFolder(target)};
                        return render(route, payload).then(function (archive) {
                            if (!archive.choices) return archive;
                            return choose(archive.choices).then(function (member) {
                                if (member === null) return {cancelled: true};
                                return render(route, Object.assign({}, payload, {member: member, archive_sha: archive.archive_sha}));
                            });
                        });
                    });
                    return source.then(function (result) {
                        return result.cancelled ? result : place(target, result, false, true);
                    });
                });
            },
            animate: function (frames, start) {
                return context(false).then(function (target) {
                    target.start = start;
                    return placeArtwork(target, frames, "kashida");
                });
            },
            flash: function () {
                return context(true).then(function (target) {
                    return render("/editing/montava-person-flash", {filepath: target.source, start: target.sourceStart,
                        width: target.width, height: target.height, output_dir: mediaFolder(target)
                    }).then(function (result) { return place(target, result, true); });
                });
            }
        };
    }
    var api = { validateBrandKit: validateBrandKit, resolveTemplate: resolveTemplate, reviewFlags: reviewFlags,
        kashidaPoints: kashidaPoints, stretchText: stretchText, mount: mount, createPremiereHost: createPremiereHost };
    root.MontavaBrandKit = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
