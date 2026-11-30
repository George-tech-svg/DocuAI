import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const root = path.resolve(import.meta.dirname, "..");
const registryPath = path.resolve(root, "../shared/help_registry.json");
const backendRegistryPath = path.resolve(root, "../backend/app/data/help_registry.json");
const registrySource = fs.readFileSync(registryPath, "utf8");
assert.equal(fs.readFileSync(backendRegistryPath, "utf8"), registrySource, "backend packaged help registry is out of sync with shared source");
const HELP_REGISTRY = JSON.parse(registrySource);
const HELP_IDS = Object.keys(HELP_REGISTRY);
const HELP_AREAS = [...new Set(HELP_IDS.map((id) => HELP_REGISTRY[id].area))];

assert.equal(new Set(HELP_IDS).size, HELP_IDS.length, "help IDs must be unique");
for (const id of HELP_IDS) {
  const entry = HELP_REGISTRY[id];
  assert.ok(entry, `missing registry entry: ${id}`);
  assert.ok(HELP_AREAS.includes(entry.area), `invalid area for ${id}`);
  for (const language of ["en", "sw"]) {
    const item = entry[language];
    assert.ok(item, `${id} missing ${language}`);
    for (const field of ["title", "whatItIs", "whenToUse", "steps", "tips", "watchOut", "related", "quickQuestions"]) {
      assert.ok(field in item, `${id}.${language} missing ${field}`);
    }
    assert.ok(item.title.trim().split(/\s+/).length <= 6, `${id}.${language} title exceeds six words`);
    assert.ok(item.whatItIs.length > 0 && item.whenToUse.length > 0, `${id}.${language} has empty descriptions`);
    assert.ok(item.steps.length >= 3 && item.steps.length <= 6, `${id}.${language} needs 3–6 steps`);
    assert.ok(item.tips.length <= 3 && item.watchOut.length <= 2, `${id}.${language} has too many tips or warnings`);
    assert.equal(item.quickQuestions.length, 3, `${id}.${language} needs three quick questions`);
    for (const related of item.related) assert.ok(HELP_IDS.includes(related), `${id} references unknown topic ${related}`);
    for (const text of [item.whatItIs, item.whenToUse, ...item.steps, ...item.tips, ...item.watchOut]) {
      for (const sentence of text.split(/[.!?]+/).filter(Boolean)) {
        assert.ok(sentence.trim().split(/\s+/).length < 15, `${id}.${language} sentence exceeds 14 words: ${sentence}`);
      }
    }
  }
}

const uiIds = new Set();
function walk(dir) {
  for (const item of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, item.name);
    if (item.isDirectory()) walk(full);
    else if (item.name.endsWith(".tsx")) {
      const text = fs.readFileSync(full, "utf8");
      for (const match of text.matchAll(/helpId\s*=\s*(?:\{([^}]+)\}|"([^"]+)")/g)) {
        if (match[2]) { uiIds.add(match[2]); continue; }
        const expression = match[1];
        for (const value of expression.matchAll(/"([a-z][a-z0-9.-]*\.[a-z0-9.-]+)"/g)) uiIds.add(value[1]);
      }
    }
  }
}
walk(path.join(root, "src"));
for (const id of uiIds) assert.ok(HELP_IDS.includes(id), `UI uses unknown help ID: ${id}`);
const helpSystem = fs.readFileSync(path.join(root, "src", "HelpSystem.tsx"), "utf8");
assert.ok(helpSystem.includes("HELP_IDS.filter"), "Help Center must make every registry topic searchable");
assert.ok(helpSystem.includes("onClick={(event) => openHelp(id, event.currentTarget)}"), "Help Center topics must open their matching help entry");
console.log(`Help registry valid: ${HELP_IDS.length} searchable topics in both languages; section Help links use known IDs.`);
