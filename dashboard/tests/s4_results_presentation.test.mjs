// SPDX-License-Identifier: GPL-3.0-or-later
import assert from "node:assert/strict";
import test from "node:test";
import { createStore } from "../js/state.js";
import { renderReadSupportOverview, renderResults } from "../js/operational.js";

function fakeDocument() {
  return {
    createElement(tagName) {
      return {
        tagName: tagName.toUpperCase(),
        attributes: new Map(),
        children: [],
        dataset: {},
        className: "",
        textContent: "",
        setAttribute(name, value) { this.attributes.set(name, String(value)); },
        getAttribute(name) { return this.attributes.get(name) || null; },
        addEventListener() {},
        append(...children) { this.children.push(...children); },
      };
    },
    createTextNode(value) { return { nodeType: 3, textContent: String(value) }; },
  };
}

function collectText(node) {
  if (!node) return "";
  return [node.textContent || "", ...(node.children || []).map(collectText)].join(" ");
}

function setupDom(t) {
  const previousDoc = globalThis.document;
  const previousNode = globalThis.Node;
  globalThis.document = fakeDocument();
  globalThis.Node = class {};
  t.after(() => {
    globalThis.document = previousDoc;
    globalThis.Node = previousNode;
  });
}

function s4LocusCandidates({ supportStatus = "SUPPORT_AVAILABLE", uniqueTemplates = 0, coverageStatus = "AVAILABLE", breadth1x = 0 } = {}) {
  return [
    {
      candidate_id: "LOCUS_0a16058ec5e0",
      locus_id: "LOCUS_0a16058ec5e0",
      reference_id: "NC_003985.1",
      segment: "unsegmented",
      reference_intervals: "8-6292;6294-7116",
      covered_reference_bp: 7108,
      specificity_status: "NOT_EVALUATED",
      support: { status: supportStatus, unique_templates: uniqueTemplates },
      coverage: { status: coverageStatus, breadth_1x: breadth1x },
    },
    {
      candidate_id: "LOCUS_32d0844b9509",
      locus_id: "LOCUS_32d0844b9509",
      reference_id: "NC_003985.1",
      segment: "unsegmented",
      reference_intervals: "8-7116",
      covered_reference_bp: 7109,
      specificity_status: "NOT_EVALUATED",
      support: { status: supportStatus, unique_templates: uniqueTemplates },
      coverage: { status: coverageStatus, breadth_1x: breadth1x },
    },
  ];
}

test("S4 01 with remapping executed and zero templates shows specific warning and distinct metrics", async (t) => {
  setupDom(t);
  const candidates = s4LocusCandidates();
  const alerts = [
    { code: "COMPETITION_NOT_TESTED", message: "A especificidade competitiva não foi testada." },
    {
      code: "ZERO_REMAPPING_SUPPORT_WITHOUT_COMPETITION",
      locus_ids: ["LOCUS_0a16058ec5e0", "LOCUS_32d0844b9509"],
      message: "Foram alinhados 7.109 pb à referência por similaridade. O remapeamento registrou 0 templates únicos e 0% de cobertura por reads a 1×. A especificidade competitiva não foi avaliada.",
    },
  ];
  const summary = {
    run_id: "s4-01",
    validation: { valid: true },
    metadata: { sample_id: "S4", analysis_outcome: "CANDIDATES_FOR_REVIEW", evidence_level: "REVIEW", execution_status: "done", reported_conclusion: "CANDIDATES_FOR_REVIEW" },
    metrics: { total_nonredundant_reference_bp: 7109, reference_coverage_status: "AVAILABLE", unique_templates: 0, breadth_1x: 0 },
    controls: { status: "UNCONTROLLED" },
    specificity: { status: "NOT_EVALUATED" },
    coverage: { status: "INSUFFICIENT_COVERAGE" },
    alerts,
    candidates,
  };
  t.mock.method(globalThis, "fetch", async (url) => {
    if (url === "/api/history") return Response.json({ runs: [{ run_id: "s4-01", sample: "S4", status: "done", evidence_v2: true, valid_alpha2: true }] });
    if (url.startsWith("/api/evidence/analytics")) return Response.json(summary);
    if (url.startsWith("/api/evidence/result")) return Response.json({ valid_alpha2: true, artifacts: [], evidence_v2: { ...summary, exploratory_candidates: [] } });
    if (url.startsWith("/api/eulerian-decoy/")) return Response.json({ found: false });
    throw new Error(`Unexpected fetch: ${url}`);
  });

  const text = collectText(await renderResults(createStore({}), "s4-01"));
  assert.match(text, /Foram alinhados 7\.109 pb à referência por similaridade\. O remapeamento registrou 0 templates únicos e 0% de cobertura por reads a 1×\. A especificidade competitiva não foi avaliada\./);
  assert.match(text, /Bases alinhadas à referência por similaridade/);
  assert.match(text, /Templates únicos no remapeamento/);
  assert.match(text, /Cobertura por reads a 1× no locus/);
});

test("S4 00 and legacy missing-support records display read support as not evaluated", (t) => {
  setupDom(t);
  const s400Summary = {
    metadata: { evidence_level: "REVIEW" },
    metrics: { total_nonredundant_reference_bp: 7109, reference_coverage_status: "AVAILABLE", unique_templates: 0, breadth_1x: 0 },
    specificity: { status: "NOT_EVALUATED" },
    coverage: { status: "COVERAGE_UNAVAILABLE" },
    alerts: [{ code: "COMPETITION_NOT_TESTED", message: "A especificidade competitiva não foi testada." }],
    candidates: s4LocusCandidates({ supportStatus: "NOT_EVALUATED", coverageStatus: "NOT_EVALUATED" }),
  };
  const s400Text = collectText(renderReadSupportOverview(s400Summary, null));
  assert.match(s400Text, /Foram alinhados 7\.109 pb à referência por similaridade\. Suporte por reads não avaliado\./);
  assert.match(s400Text, /COMPETITION_NOT_TESTED/);
  assert.doesNotMatch(s400Text, /ZERO_REMAPPING_SUPPORT_WITHOUT_COMPETITION/);
  assert.doesNotMatch(s400Text, /0 templates únicos no remapeamento sem competição avaliada/);

  // Legacy candidate without support/coverage objects and zeros in summary metrics
  const legacyText = collectText(renderReadSupportOverview({
    metrics: { total_nonredundant_reference_bp: 7109, reference_coverage_status: "AVAILABLE", unique_templates: 0, breadth_1x: 0 },
    candidates: [{ candidate_id: "L_OLD", locus_id: "L_OLD", reference_id: "NC_003985.1", covered_reference_bp: 7109, specificity_status: "NOT_EVALUATED" }],
  }));
  assert.match(legacyText, /Suporte por reads não avaliado\./);
  assert.doesNotMatch(legacyText, /O remapeamento registrou 0 templates/);
});

test("S4 10 with competition reports no primary candidates and real remapping status", (t) => {
  setupDom(t);
  const text = collectText(renderReadSupportOverview({
    metadata: { evidence_level: "NO_SIGNAL" },
    metrics: { total_nonredundant_reference_bp: 0, reference_coverage_status: "NO_ELIGIBLE_REFERENCE" },
    coverage: { status: "COVERAGE_UNAVAILABLE" },
    specificity: { status: "NON_TARGET_BEST" },
    candidates: [],
    exploratory_candidates: [{ locus_id: "L_EXP", support: { status: "NOT_EVALUATED" }, coverage: { status: "NOT_EVALUATED" } }],
  }));
  assert.match(text, /Nenhum candidato principal recuperado \(nível NO_SIGNAL\)\. Suporte por reads não avaliado\./);
});

test("Mixed multi-locus positive preserves measured support and isolates zero-support warning to untested locus", (t) => {
  setupDom(t);
  const mixedSummary = {
    metadata: { evidence_level: "DETECTED" },
    metrics: { total_nonredundant_reference_bp: 1200, reference_coverage_status: "AVAILABLE", unique_templates: 152, breadth_1x: 0.899 },
    coverage: { status: "COVERAGE_AVAILABLE" },
    specificity: { status: "AMBIGUOUS" },
    alerts: [],
    candidates: [
      {
        candidate_id: "LOCUS_POS_1",
        locus_id: "LOCUS_POS_1",
        reference_id: "NC_003985.1",
        covered_reference_bp: 900,
        specificity_status: "TARGET_SPECIFIC",
        support: { status: "SUPPORT_AVAILABLE", unique_templates: 152 },
        coverage: { status: "AVAILABLE", breadth_1x: 0.899 },
      },
      {
        candidate_id: "LOCUS_ZERO_2",
        locus_id: "LOCUS_ZERO_2",
        reference_id: "NC_004441.1",
        covered_reference_bp: 300,
        specificity_status: "NOT_EVALUATED",
        support: { status: "SUPPORT_AVAILABLE", unique_templates: 0 },
        coverage: { status: "AVAILABLE", breadth_1x: 0.0 },
      },
    ],
  };
  const node = renderReadSupportOverview(mixedSummary, null);
  const text = collectText(node);
  assert.match(text, /152/);
  assert.match(text, /89,9%/);
  assert.match(text, /No\(s\) locus\(i\) LOCUS_ZERO_2, foram alinhados 300 pb à referência por similaridade\./);
  assert.doesNotMatch(text, /LOCUS_ZERO_2.*LOCUS_POS_1.*ZERO_REMAPPING_SUPPORT/);
});
