// SPDX-License-Identifier: GPL-3.0-or-later
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { formatHostGateBlock, remappingPathsForMode } from "../js/panels.js";
import { advancedNav } from "../js/advanced.js";
import { parseRoute } from "../js/router.js";
import { optionalEvidenceIssues } from "../js/state.js";

const TEST_DIR = path.dirname(fileURLToPath(import.meta.url));
const JS_DIR = path.join(TEST_DIR, "..", "js");

test("a ready remapping panel remains paired when competition changes", () => {
  const panel = { panel_id: "a", remapping_reference: "/a/panel.fa", remapping_index: "/a/bowtie2/panel",
    competition_db: "/a/blast/panel", competition_labels: "/a/labels.tsv" };
  const wizard = {
    readyPanels: [panel], remappingEnabled: true, competitionEnabled: true,
    remappingReference: panel.remapping_reference, remappingIndex: panel.remapping_index,
    competitionDb: panel.competition_db, competitionLabels: panel.competition_labels,
  };
  assert.deepEqual(optionalEvidenceIssues(wizard), []);
  assert.match(optionalEvidenceIssues({ ...wizard, competitionDb: "/b/blast/panel" })[0], /mesmo painel 'a'/);
  assert.match(optionalEvidenceIssues({ ...wizard, competitionEnabled: false })[0], /mesmo painel 'a'/);
  assert.deepEqual(optionalEvidenceIssues({ ...wizard, remappingEnabled: false, competitionDb: "/b/blast/panel" }), []);
});

test("remappingPathsForMode maps viral_db, panel, and manual cleanly", () => {
  assert.deepEqual(
    remappingPathsForMode("viral_db", { viralDb: { reference: "/ref/ptv.fa", index: "/bt2/ptv" } }),
    { remappingReference: "/ref/ptv.fa", remappingIndex: "/bt2/ptv" },
  );
  assert.deepEqual(
    remappingPathsForMode("panel", { panelItem: { remapping_reference: "/p/panel.fa", remapping_index: "/p/bt2/panel" } }),
    { remappingReference: "/p/panel.fa", remappingIndex: "/p/bt2/panel" },
  );
  assert.deepEqual(
    remappingPathsForMode("manual", { manual: { remappingReference: "/m/r.fa", remappingIndex: "/m/idx" } }),
    { remappingReference: "/m/r.fa", remappingIndex: "/m/idx" },
  );
});

test("formatHostGateBlock surfaces both actionable buttons and panels route exists", () => {
  const block = formatHostGateBlock({ host_bases: 120_000_000, host_limit_bases: 50_000_000 });
  assert.deepEqual(block.actions, ["Revisar sequências HOST", "Abrir Builder para depleção"]);
  assert.match(block.detail, /120\.0 Mb/);

  const source = fs.readFileSync(path.join(JS_DIR, "panels.js"), "utf8");
  assert.doesNotMatch(source, /https?:\/\//);
  assert.doesNotMatch(source, /\.innerHTML\s*=/);

  assert.equal(parseRoute("#/panels").route, "panels");

  const previous = globalThis.document;
  globalThis.document = {
    createElement(tag) {
      return {
        tagName: tag.toUpperCase(),
        attributes: new Map(),
        children: [],
        dataset: {},
        className: "",
        textContent: "",
        setAttribute(k, v) { this.attributes.set(k, String(v)); },
        getAttribute(k) { return this.attributes.get(k) || null; },
        addEventListener() {},
        append(...items) { this.children.push(...items); },
      };
    },
    createTextNode(v) { return { nodeType: 3, textContent: String(v) }; },
  };
  try {
    const nav = advancedNav("panels");
    const hrefs = nav.children.map((node) => node.getAttribute("href"));
    assert.ok(hrefs.includes("#/panels"));
  } finally {
    globalThis.document = previous;
  }
});
