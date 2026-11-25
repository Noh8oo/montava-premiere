const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const host = readFileSync(path.join(__dirname, "../extension/com.opencut.panel/host/index.jsx"), "utf8");
const tps = 254016000000;
const frame = tps / 24;

function fixture() {
    const asset = {nodeId: "new", getMediaPath: () => "C:/media/flash.mov"};
    const source = {mediaType: "Video", start: {seconds: 1}, end: {seconds: 4},
        inPoint: {seconds: 3}, getSpeed: () => 1, isSpeedReversed: () => false,
        projectItem: {getMediaPath: () => "C:/media/person.mp4"}};
    function lane() {
        const clips = [];
        Object.defineProperty(clips, "numItems", {get: () => clips.length});
        return {clips, transitions: {numItems: 0}, overwriteClip(item, ticks) {
            const clip = {projectItem: item, start: {ticks}, remove() { clips.splice(clips.indexOf(clip), 1); },
                setSelected(value, update) { this.highlighted = value === 1 && update === 1; }};
            clips.push(clip);
        }};
    }
    const bottom = lane(), video = lane(), audio = lane();
    bottom.clips.push(source);
    const sequence = {sequenceID: "seq", frameSizeHorizontal: 640, frameSizeVertical: 360, timebase: frame,
        videoTracks: Object.assign([bottom, video], {numTracks: 2}),
        audioTracks: Object.assign([audio], {numTracks: 1}), getSelection: () => [source],
        getPlayerPosition: () => ({seconds: 2, ticks: String(2 * tps)}),
        importMGT(_path, ticks, v, _a) {
            this.videoTracks[v].overwriteClip(asset, ticks);
            return this.videoTracks[v].clips[0];
        },
        overwriteClip(item, seconds, v, a) {
            this.videoTracks[v].overwriteClip(item, Number(seconds) * tps);
            this.audioTracks[a].overwriteClip(item, Number(seconds) * tps);
        }};
    const project = {path: "C:/media/project.prproj", activeSequence: sequence, rootItem: {}};
    const sandbox = vm.createContext({app: {project},
        File: function () { this.exists = true; }});
    vm.runInContext(host, sandbox);
    sandbox._findProjectItemByPath = () => asset;
    const context = withAudio => JSON.parse(sandbox.montavaVisualContext(withAudio));
    const insert = params => JSON.parse(sandbox.montavaInsertVisual(JSON.stringify(params)));
    const templateContext = () => JSON.parse(sandbox.montavaTemplateContext());
    const insertTemplate = params => JSON.parse(sandbox.montavaInsertTemplate(JSON.stringify(params)));
    return {context, insert, sequence, bottom, video, audio, templateContext, insertTemplate};
}

test("Kashida is frame-aligned on the empty video track", () => {
    const {context, insert, video, bottom} = fixture();
    const result = insert({...context(false), start: 2.01, path: "C:/media/title.mov", audio: false});
    assert.equal(result.verification_status, "verified");
    assert.equal(result.start, 2);
    assert.equal(video.clips.length, 1);
    assert.equal(video.clips[0].highlighted, true);
    assert.equal(bottom.clips.length, 1);
});

test("flash reads timeline selection and verifies synchronous picture and sound", () => {
    const {context, insert, video, audio} = fixture();
    const target = context(true);
    assert.equal(target.sourceStart, 4);
    const result = insert({...target, path: "C:/media/flash.mov", audio: true});
    assert.equal(result.verified_count, 2);
    assert.equal(video.clips[0].start.ticks, audio.clips[0].start.ticks);
});

test("late project changes and occupied tracks are rejected, partial placement is rolled back", () => {
    const {context, insert, sequence, video, audio} = fixture();
    const target = {...context(true), path: "C:/media/flash.mov", audio: true};
    sequence.sequenceID = "other";
    assert.ok(insert(target).error);
    sequence.sequenceID = "seq";
    video.clips.push({name: "existing title"});
    assert.ok(insert(target).error);
    assert.equal(video.clips[0].name, "existing title");
    video.clips.pop();
    audio.overwriteClip = () => {};
    assert.ok(insert(target).error);
    assert.equal(video.clips.length, 0);
});

test("old CEP runtimes can suggest Arabic stretch points without splitting diacritics", () => {
    const vendor = readFileSync(path.join(__dirname,
        "../extension/com.opencut.panel/client/montava-kashida-vendor.js"), "utf8");
    const sandbox = vm.createContext({Intl: {}});
    vm.runInContext(vendor, sandbox);
    const text = "أهلاً بكم مع Sara ١٢";
    const points = sandbox.MontavaKashida.points(text);
    assert.ok(points.length > 0);
    for (const {offset} of points) assert.doesNotMatch(text[offset], /[\u064b-\u065f]/);
});

test("MOGRT uses Premiere's template API at the captured playhead", () => {
    const {templateContext, insertTemplate, sequence, video, bottom} = fixture();
    sequence.getPlayerPosition = () => ({seconds: 2.01, ticks: String(2.01 * tps)});
    const target = templateContext();
    assert.equal(target.ticks, String(2 * tps));
    const result = insertTemplate({...target, path: "C:/media/title.mogrt"});
    assert.equal(result.verification_status, "verified");
    assert.equal(video.clips[0].start.ticks, String(2 * tps));
    assert.equal(video.clips[0].highlighted, true);
    assert.equal(bottom.clips.length, 1);
});

test("Arabic card uses the current playhead and does not require an empty audio track", async () => {
    const {createPremiereHost} = require("../extension/com.opencut.panel/client/montava-brand-kit.js");
    const target = {project: "C:/media/edit.prproj", sequence: "seq", width: 640, height: 360, start: 3.5};
    const factory = createPremiereHost({
        isConnected: () => true, escape: value => value,
        jsx(command, callback) {
            if (command === "montavaVisualContext(false)") callback(JSON.stringify(target));
            else {
                assert.match(command, /^montavaInsertVisual/);
                assert.match(command, /"start":3.5/);
                assert.match(command, /"audio":false/);
                callback(JSON.stringify({verification_status: "verified", start: 3.5}));
            }
        },
        startJob(route, payload, callback) {
            assert.equal(route, "/editing/montava-kashida");
            assert.equal(payload.artwork, "brand-card");
            assert.deepEqual(payload.frames, ["png"]);
            callback.onComplete({output_path: "C:/media/card.mov"});
        },
        checkpoint(_spec, operation, callback) { operation(raw => callback(JSON.parse(raw))); }
    });
    assert.equal((await factory.brand(async size => {
        assert.equal(size.width, 640);
        return ["png"];
    })).start, 3.5);
});

test("external template uses a single catalog download and verified insertion", async () => {
    const {createPremiereHost} = require("../extension/com.opencut.panel/client/montava-brand-kit.js");
    const target = {project: "C:/media/edit.prproj", sequence: "seq", width: 640, height: 360, start: 2, ticks: String(2 * tps)};
    const calls = [];
    const factory = createPremiereHost({
        isConnected: () => true, escape: value => value,
        jsx(command, callback) {
            calls.push(command);
            if (command === "montavaTemplateContext()") callback(JSON.stringify(target));
            else callback(JSON.stringify({verification_status: "verified", start: 2}));
        },
        startJob(route, payload, callback) {
            calls.push([route, payload]);
            callback.onComplete({output_path: "C:/media/Montava Media/Templates/sample.mogrt"});
        },
        checkpoint(_spec, operation, callback) { operation(raw => callback(JSON.parse(raw))); }
    });
    assert.equal((await factory.template(true)).start, 2);
    assert.equal(calls.length, 3);
    assert.deepEqual(calls[1], ["/editing/montava-template-download", {
        no_input: true, template_id: "adobe-cep-sample", output_dir: "C:/media/Montava Media"
    }]);
    assert.match(calls[2], /montavaInsertTemplate\('.*sample\.mogrt/);
});

test("ZIP import awaits a choice for a multi-template archive", async () => {
    const {createPremiereHost} = require("../extension/com.opencut.panel/client/montava-brand-kit.js");
    const target = {project: "C:/media/edit.prproj", sequence: "seq", width: 640, height: 360, start: 2, ticks: String(2 * tps)};
    const requests = [];
    const choices = [{id: 0, name: "a.mogrt"}, {id: 2, name: "b.mogrt"}];
    const factory = createPremiereHost({
        isConnected: () => true, escape: value => value,
        jsx(command, callback) {
            if (command === "montavaTemplateContext()") callback(JSON.stringify(target));
            else if (command === "montavaChooseTemplate()") callback(JSON.stringify({path: "C:/downloads/titles.ZIP"}));
            else {
                assert.match(command, /montavaInsertTemplate\('.*b\.mogrt/);
                callback(JSON.stringify({verification_status: "verified", start: 2}));
            }
        },
        startJob(route, payload, callback) {
            assert.equal(route, "/editing/montava-template-zip");
            assert.equal(payload.filepath, "C:/downloads/titles.ZIP");
            requests.push(payload);
            callback.onComplete(requests.length === 1 ?
                {archive_sha: "expected", choices} : {output_path: "C:/media/b.mogrt"});
        },
        checkpoint(_spec, operation, callback) { operation(raw => callback(JSON.parse(raw))); }
    });
    const result = await factory.template(false, async entries => {
        assert.deepEqual(entries, choices);
        return 2;
    });
    assert.equal(result.start, 2);
    assert.equal(requests[1].member, 2);
    assert.equal(requests[1].archive_sha, "expected");
});

test("Mixkit automatic import opens the catalog and inserts the observed download", async () => {
    const {createPremiereHost} = require("../extension/com.opencut.panel/client/montava-brand-kit.js");
    const calls = [];
    const factory = createPremiereHost({
        isConnected: () => true, escape: value => value,
        openExternal(url) { calls.push(url); return true; },
        jsx(command, callback) {
            calls.push(command);
            if (command === "montavaTemplateContext()") callback(JSON.stringify({
                project: "C:/media/edit.prproj", sequence: "seq", width: 640, height: 360, start: 2
            }));
            else callback(JSON.stringify({verification_status: "verified", start: 2}));
        },
        startJob(route, payload, callback) {
            calls.push(route);
            assert.ok(payload.no_input && payload.since > 0);
            callback.onComplete({output_path: "C:/media/Montava Media/Templates/verified.mogrt"});
        },
        checkpoint(_spec, operation, callback) { operation(raw => callback(JSON.parse(raw))); }
    });
    assert.equal((await factory.mixkitAuto()).start, 2);
    assert.deepEqual(calls.slice(0, 3), ["montavaTemplateContext()", "https://mixkit.co/free-premiere-pro-templates/mogrt/",
        "/editing/montava-mixkit-watch"]);
    assert.match(calls[3], /^montavaInsertTemplate/);
});
