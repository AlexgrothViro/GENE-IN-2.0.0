// SPDX-License-Identifier: GPL-3.0-or-later
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { filterEulerianCandidates, renderEulerianReportSection } from "../js/eulerian.js";
import { advancedNav } from "../js/advanced.js";
import { parseRoute } from "../js/router.js";

const TEST_DIR = path.dirname(fileURLToPath(import.meta.url));
const JS_DIR = path.join(TEST_DIR, "..", "js");

test("filterEulerianCandidates isolates alert rows without altering original data", () => {
  const rows = [
    { qseqid: "q1", alert: false },
    { qseqid: "q2", alert: true },
    { qseqid: "q3", alert: false },
    { qseqid: "q4", alert: true },
  ];
  assert.equal(filterEulerianCandidates(rows, false).length, 4);
  assert.deepEqual(
    filterEulerianCandidates(rows, true).map((row) => row.qseqid),
    ["q2", "q4"],
  );
  assert.equal(rows.length, 4);
});

test("eulerian module keeps terminology clean and exposes advanced nav route", () => {
  const source = fs.readFileSync(path.join(JS_DIR, "eulerian.js"), "utf8");
  assert.doesNotMatch(source, /teto do embaralhamento/i);
  assert.match(source, /Maior escore observado no decoy/);
  assert.match(source, /Mostrar apenas candidatos com alerta/);
  assert.match(source, /Gerar controle e comparar/);

  const parsed = parseRoute("#/eulerian");
  assert.equal(parsed.route, "eulerian");

  const previous = globalThis.document;
  const previousNode = globalThis.Node;
  class FakeNode {}
  globalThis.Node = FakeNode;
  globalThis.document = {
    createElement(tag) {
      return Object.assign(new FakeNode(), {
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
        replaceChildren(...items) { this.children = [...items]; },
      });
    },
    createTextNode(v) { return Object.assign(new FakeNode(), { nodeType: 3, textContent: String(v) }); },
  };
  try {
    const nav = advancedNav("eulerian");
    const hrefs = nav.children.map((node) => node.getAttribute("href"));
    assert.ok(hrefs.includes("#/eulerian"));

    const section = renderEulerianReportSection({
      provenance: { replicates: 1, base_seed: 20261202 },
      summary: { total_queries: 2, original_hit_candidates: 1, alert_candidates: 0 },
      by_length_bin: [],
      candidates: [
        { qseqid: "q_hit", query_length: 100, original_best_bitscore: 120.0, max_observed_decoy_bitscore: 25.0, replicates_meeting_or_exceeding_original: 0, replicates: 1, alert: false, alert_message: "Em 0 de 1 réplica." },
        { qseqid: "q_none", query_length: 40, original_best_bitscore: null, max_observed_decoy_bitscore: 24.0, replicates_meeting_or_exceeding_original: 0, replicates: 1, alert: false, alert_message: "Sem alinhamento original." },
      ],
    });
    const collectText = (node) => [node?.textContent || "", ...(node?.children || []).map(collectText)].join(" ");
    const rendered = collectText(section);
    assert.match(rendered, /Sem hit original/);
    assert.match(rendered, /Acima do decoy/);
  } finally {
    globalThis.document = previous;
    globalThis.Node = previousNode;
  }
});
