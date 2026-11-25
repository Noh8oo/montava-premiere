const assert = require("node:assert/strict");
const test = require("node:test");
const pack = require("./fixtures/montava-arabic-kit.json");
const brand = require("../extension/com.opencut.panel/client/montava-brand-kit.js");

test("brand preset survives a JSON round trip and rejects invalid imports", () => {
    const kit = brand.validateBrandKit(pack.brandKit);
    assert.deepEqual(brand.validateBrandKit(JSON.parse(JSON.stringify(kit))), kit);
    assert.equal(kit.channelName, "بودكاست 2026 · نهاد");
    assert.throws(() => brand.validateBrandKit({...kit, schemaVersion: 2}));
    assert.throws(() => brand.validateBrandKit({...kit, colors: {primary:"#nope", accent:"#ffffff"}}));
    assert.throws(() => brand.validateBrandKit({...kit, logo: {mimeType:"image/png", base64:"AAAA"}}));
});

for (const row of pack.titles) {
    test(row.id + " preserves raw text and formats only numeric fields", () => {
        for (const aspectRatio of ["16:9", "9:16"]) {
            const result = brand.resolveTemplate({
                templateId: row.template, aspectRatio, brandKit: {...pack.brandKit, numerals: row.numerals || "arabicIndic"},
                fields: {primaryText: row.primary, secondaryText: row.secondary, episodeNumber: row.number}
            });
            assert.equal(result.primaryText, row.primary);
            assert.equal(result.secondaryText, row.secondary);
            assert.equal(result.episodeLabel, row.renderedNumber);
        }
    });
}

for (const row of pack.review) {
    test(row.id + " flags terms without changing tokens", () => {
        const words = row.words.map(text => ({text}));
        assert.deepEqual(brand.reviewFlags(words, row.glossary), row.flags);
        assert.deepEqual(words.map(word => word.text), row.words);
    });
}
