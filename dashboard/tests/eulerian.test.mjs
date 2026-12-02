// SPDX-License-Identifier: GPL-3.0-or-later
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { filterEulerianCandidates } from "../js/eulerian.js";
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
    const nav = advancedNav("eulerian");
    const hrefs = nav.children.map((node) => node.getAttribute("href"));
    assert.ok(hrefs.includes("#/eulerian"));
  } finally {
    globalThis.document = previous;
  }
});
