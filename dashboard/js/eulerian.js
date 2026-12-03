// SPDX-License-Identifier: GPL-3.0-or-later
import { getJSON, postJSON } from "./api.js";
import { badge, button, dataTable, field, h, linkButton, metric, pageHeader, panel, statusPanel, toast } from "./components.js";
import { advancedShell } from "./advanced.js";
import { EULERIAN_DEFAULTS } from "./state.js";

export function filterEulerianCandidates(candidates, onlyAlerts = false) {
  const list = Array.isArray(candidates) ? candidates : [];
  return onlyAlerts ? list.filter((item) => item?.alert === true) : list;
}

export function renderEulerianReportSection(report, { downloadLinks = [], mode = "" } = {}) {
  const prov = report?.provenance || {};
  const summary = report?.summary || {};
  const bins = Array.isArray(report?.by_length_bin) ? report.by_length_bin : [];
  const candidates = Array.isArray(report?.candidates) ? report.candidates : [];
  const replicates = Number(prov.replicates || summary.replicates || 1);

  const root = panel("Controle analítico — Decoy euleriano", []);
  root.append(
    statusPanel(
      "info",
      "Controle analítico paralelo (veredito principal inalterado)",
      "As buscas contra as sequências embaralhadas (Altschul–Erickson preservando dinucleotídeos) usam exatamente os mesmos parâmetros de BLAST e cobertura da referência original. O veredito DETECTED / REVIEW / NO_SIGNAL segue inalterado.",
    ),
  );
  const modeText = {
    replay: "Reavaliação com os FASTA e parâmetros do controle integrado.",
    alternative: "Avaliação avulsa com insumos escolhidos para esta comparação.",
    catalog: "Avaliação pós-execução com a referência atual do catálogo.",
  }[mode];
  if (modeText) root.append(h("p", { text: modeText }));
  root.append(h("p", { text: prov.coverage_scope === "original_hit_queries_unambiguous_clusters"
    ? "A cobertura usa as consultas com hit original elegível. Empates entre posições ficam fora da cobertura."
    : "Cobertura calculada na versão anterior. Cada busca podia somar consultas diferentes." }));

  root.append(h("div", { class: "gi-metrics" }, [
    metric("Consultas avaliadas", String(summary.total_queries ?? candidates.length)),
    metric("Candidatos com alerta", `${summary.alert_candidates ?? 0} de ${summary.original_hit_candidates ?? 0}`),
    metric("Cobertura original", `${summary.original_covered_ref_bp ?? 0} pb`),
    metric("Maior cobertura observada no decoy", `${summary.decoy_max_observed_covered_ref_bp ?? 0} pb`),
  ]));

  const provRows = [
    ["Método", prov.method || "altschul_erickson_dinuc_v1"],
    ["Réplicas / Semente base", `${replicates} / ${prov.base_seed ?? "—"}`],
    ["Preservação não-ACGT (N / IUPAC)", prov.non_acgt_preserved ? "Sim (posições preservadas)" : "Não informado"],
    ["SHA-256 da referência original", prov.input_reference_sha256 || "—"],
    ["SHA-256 das consultas", prov.input_queries_sha256 || "—"],
  ];
  root.append(dataTable(
    [{ key: "campo", label: "Rastreabilidade" }, { key: "valor", label: "Registro" }],
    provRows.map(([campo, valor]) => ({ campo, valor })),
    "Proveniência do controle euleriano",
  ));

  if (bins.length) {
    root.append(h("h3", { text: "Estratificação por faixa de comprimento" }));
    root.append(dataTable(
      [
        { key: "label", label: "Faixa" },
        { key: "summary_text", label: "Candidatos com alerta / total" },
        { key: "original_covered_ref_bp", label: "Cobertura original (pb)", numeric: true },
        { key: "decoy_max_observed_covered_ref_bp", label: "Maior cobertura observada no decoy (pb)", numeric: true },
      ],
      bins,
      "Resumo do decoy euleriano por faixa de comprimento",
    ));
  }

  let onlyAlerts = false;
  let showAllRows = false;
  const ROW_CAP = 250;
  const filterId = `eulerian-only-alerts-${Math.random().toString(36).slice(2, 8)}`;
  const filterCheckbox = h("input", { id: filterId, type: "checkbox" });
  const countNote = h("small", { text: `Mostrando ${candidates.length} de ${candidates.length} registros avaliados` });
  const tableHolder = h("div", { class: "stack" });

  const redrawCandidates = () => {
    const visibleAll = filterEulerianCandidates(candidates, onlyAlerts);
    const ordered = [...visibleAll].sort((a, b) => Number(Boolean(b?.alert)) - Number(Boolean(a?.alert)));
    const visible = showAllRows || ordered.length <= ROW_CAP ? ordered : ordered.slice(0, ROW_CAP);
    countNote.textContent = `Mostrando ${visible.length} de ${ordered.length} registros avaliados` + (onlyAlerts ? ` (${candidates.length} totais)` : "");
    if (!visible.length) {
      tableHolder.replaceChildren(statusPanel("empty", "Nenhum candidato corresponde ao filtro selecionado", ""));
      return;
    }
    const tableNode = dataTable(
      [
        { key: "qseqid", label: "Consulta" },
        { key: "query_length", label: "Comprimento (pb)", numeric: true },
        { key: "original_best_bitscore", label: "Melhor bitscore (original)", numeric: true, render: (row) => (row.original_best_bitscore == null ? "—" : Number(row.original_best_bitscore).toFixed(1)) },
        { key: "max_observed_decoy_bitscore", label: "Maior escore observado no decoy", numeric: true, render: (row) => (row.max_observed_decoy_bitscore == null ? "—" : Number(row.max_observed_decoy_bitscore).toFixed(1)) },
        { key: "replicates_meeting_or_exceeding_original", label: "Réplicas ≥ original", render: (row) => `${row.replicates_meeting_or_exceeding_original ?? 0} de ${row.replicates ?? replicates}` },
        {
          key: "alert",
          label: "Status",
          render: (row) => (
            row.original_best_bitscore == null
              ? badge("Sem hit original", "not_applicable")
              : row.alert
                ? badge("Alerta", "warning")
                : badge("Acima do decoy", "done")
          ),
        },
        { key: "alert_message", label: "Interpretação" },
      ],
      visible,
      "Comparação por consulta contra o maior escore observado no decoy",
    );
    const items = [tableNode];
    if (!showAllRows && ordered.length > ROW_CAP) {
      items.push(button(`Mostrar todas as ${ordered.length} linhas`, () => {
        showAllRows = true;
        redrawCandidates();
      }, "secondary"));
    }
    tableHolder.replaceChildren(...items);
  };

  filterCheckbox.addEventListener("change", () => {
    onlyAlerts = Boolean(filterCheckbox.checked);
    showAllRows = false;
    redrawCandidates();
  });
  redrawCandidates();

  root.append(
    h("h3", { text: "Candidatos (original vs. maior escore observado no decoy)" }),
    h("div", { class: "gi-field gi-field--check" }, [
      h("label", { for: filterId }, [filterCheckbox, " Mostrar apenas candidatos com alerta"]),
      countNote,
    ]),
    tableHolder,
  );

  if (downloadLinks.length) {
    const btnRow = h("div", { class: "gi-btnrow" }, downloadLinks.map(([label, href]) => linkButton(label, href, "secondary")));
    root.append(btnRow);
  }
  return root;
}

export function eulerianTriggerForm({
  sourceRunId = "",
  defaultDb = "",
  databases = [],
  onCompleted = null,
} = {}) {
  const form = panel(
    sourceRunId ? "Avaliar esta execução com decoy euleriano" : "Gerar controle euleriano e comparar",
    [h("p", { text: "Gera réplicas locais preservando dinucleotídeos (Altschul–Erickson) a partir do FASTA de referência e executa buscas pareadas idênticas. O veredito principal não é alterado." })],
  );
  const replicatesInput = h("input", { id: `eulerian-rep-${sourceRunId || "tool"}`, type: "number", min: "1", max: "20", value: String(EULERIAN_DEFAULTS.eulerianReplicates) });
  const seedInput = h("input", { id: `eulerian-seed-${sourceRunId || "tool"}`, type: "number", min: "0", value: sourceRunId ? "" : String(EULERIAN_DEFAULTS.eulerianSeed) });

  let dbSelect = null;
  let refPathInput = null;
  if (!sourceRunId && databases.length) {
    dbSelect = h("select", { id: `eulerian-db-${sourceRunId || "tool"}` }, [
      h("option", { value: "", text: sourceRunId ? "Usar referência desta execução (automático)" : "Selecione um banco preparado" }),
      ...databases.map((db) => {
        const val = db.id || db.name || db;
        const lbl = db.label ? `${db.label} (${val})` : (db.name || val);
        return h("option", { value: val, text: lbl });
      }),
    ]);
    if (defaultDb) dbSelect.value = defaultDb;
  }
  if (!sourceRunId) refPathInput = h("input", { id: "eulerian-ref-tool", type: "text", "data-kind": "path", placeholder: "Opcional: caminho local para FASTA (.fa/.fasta)" });

  const statusArea = h("div", { role: "status", "aria-live": "polite" });
  const submitBtn = button("Gerar controle e comparar", async () => {
    try {
      submitBtn.disabled = true;
      const params = {
        replicates: Number(replicatesInput.value || 1),
      };
      if (seedInput.value !== "") params.seed = Number(seedInput.value);
      if (sourceRunId) params.source_run_id = sourceRunId;
      if (dbSelect?.value) params.db = dbSelect.value;
      if (refPathInput?.value.trim()) params.reference_fasta = refPathInput.value.trim();

      const started = await postJSON("/api/run", { action: "eulerian_decoy", params });
      const jobId = started.job_id;
      statusArea.replaceChildren(statusPanel("running", "Comparação euleriana em andamento", `Job ${jobId} iniciado. Aguardando conclusão…`));

      const poll = async () => {
        if (!form.isConnected) return;
        try {
          const job = await getJSON(`/api/job/${encodeURIComponent(jobId)}`);
          if (!form.isConnected) return;
          if (["queued", "starting", "running", "cancelling"].includes(job.status)) {
            window.setTimeout(poll, 1200);
            return;
          }
          submitBtn.disabled = false;
          if (job.status === "done") {
            toast("Controle euleriano concluído.", "success");
            statusArea.replaceChildren(statusPanel("done", "Controle euleriano concluído", `Avaliação ${jobId} concluída com sucesso.`));
            if (onCompleted) await onCompleted(jobId);
          } else {
            const tail = Array.isArray(job.output) ? job.output.slice(-6).join("\n") : (job.output || "");
            const msg = job.failure_message || tail || "Falha ao executar comparação euleriana.";
            statusArea.replaceChildren(statusPanel("error", "Falha no controle euleriano", msg));
          }
        } catch (err) {
          submitBtn.disabled = false;
          statusArea.replaceChildren(statusPanel("error", "Erro ao consultar job", err.message));
        }
      };
      window.setTimeout(poll, 800);
    } catch (error) {
      submitBtn.disabled = false;
      toast(error.payload?.error || error.message, "error");
      statusArea.replaceChildren(statusPanel("error", "Não foi possível iniciar", error.payload?.error || error.message));
    }
  });

  form.append(
    field("Réplicas de embaralhamento (1–20)", replicatesInput, "Padrão: 1 réplica (rápido). Valores maiores medem a frequência em múltiplos embaralhamentos."),
    field("Semente base determinística", seedInput, sourceRunId ? "Em branco, usa a semente do controle integrado, quando disponível." : "Registrada no relatório para reprodutibilidade."),
    dbSelect ? field("Banco preparado (opcional)", dbSelect) : null,
    refPathInput ? field("Arquivo FASTA de referência local (opcional)", refPathInput, "Sobrepõe o banco selecionado quando informado.")
      : linkButton("Avaliar com outra referência", "#/eulerian", "secondary"),
    h("div", { class: "gi-btnrow" }, [submitBtn]),
    statusArea,
  );
  return form;
}

export async function renderEulerianTool(store) {
  const { root, body } = advancedShell(
    pageHeader("Ferramentas", "Decoy euleriano", "Avalie quantos alinhamentos persistem quando as sequências de referência são embaralhadas preservando os dinucleotídeos."),
    "eulerian",
  );

  let historyData = { runs: [] };
  let dbsData = { databases: [] };
  let pastData = { evaluations: [] };
  try {
    [historyData, dbsData, pastData] = await Promise.all([
      getJSON("/api/history"),
      getJSON("/api/dbs"),
      getJSON("/api/eulerian-decoy/runs"),
    ]);
  } catch (err) {
    body.append(statusPanel("warning", "Dados parciais", err.message));
  }

  const runs = (historyData.runs || []).filter(
    (item) => (item.status === "done" || item.status === "done_with_warning")
      && item.action !== "compare_contigs",
  );
  const databases = dbsData.databases || dbsData.dbs || [];
  const resultHost = h("div");

  const loadEvalById = async (evalId) => {
    if (!evalId) return;
    try {
      const payload = await getJSON(`/api/eulerian-decoy/result?id=${encodeURIComponent(evalId)}`);
      if (!payload.found) {
        resultHost.replaceChildren(statusPanel("empty", "Avaliação não encontrada", evalId));
        return;
      }
      const links = [
        ["Baixar JSON", `/api/eulerian-decoy/artifact?id=${encodeURIComponent(evalId)}&type=json`],
        ["Baixar Markdown", `/api/eulerian-decoy/artifact?id=${encodeURIComponent(evalId)}&type=md`],
        ["Baixar tabela (TSV)", `/api/eulerian-decoy/artifact?id=${encodeURIComponent(evalId)}&type=tsv`],
      ];
      resultHost.replaceChildren(renderEulerianReportSection(payload.report, { downloadLinks: links, mode: payload.metadata?.evaluation_mode }));
    } catch (err) {
      resultHost.replaceChildren(statusPanel("error", "Erro ao carregar relatório", err.message));
    }
  };

  const configPanel = panel("Configurar comparação avulsa", [
    h("p", { text: "Escolha uma execução anterior (ou um FASTA de consultas local) e o FASTA/banco de referência para embaralhamento euleriano local." }),
  ]);

  const runSelect = h("select", { id: "eulerian-tool-run" }, [
    h("option", { value: "", text: "Usar arquivo FASTA local abaixo" }),
    ...runs.map((r) => h("option", { value: r.run_id, text: `${r.sample || r.run_id} (${r.run_id})` })),
  ]);
  const queriesInput = h("input", { id: "eulerian-tool-queries", type: "text", "data-kind": "path", placeholder: "Opcional se escolheu execução acima: caminho Windows/WSL para queries.fa" });
  const dbSelect = h("select", { id: "eulerian-tool-db" }, [
    h("option", { value: "", text: "Usar FASTA de referência local ou da execução" }),
    ...databases.map((db) => {
      const val = db.id || db.name || db;
      const lbl = db.label ? `${db.label} (${val})` : (db.name || val);
      return h("option", { value: val, text: lbl });
    }),
  ]);
  const refInput = h("input", { id: "eulerian-tool-ref", type: "text", "data-kind": "path", placeholder: "Opcional: caminho Windows/WSL para reference.fa" });
  const repInput = h("input", { id: "eulerian-tool-replicates", type: "number", min: "1", max: "20", value: "1" });
  const seedInput = h("input", { id: "eulerian-tool-seed", type: "number", min: "0" });
  const jobArea = h("div", { role: "status", "aria-live": "polite" });

  const startBtn = button("Gerar controle e comparar", async () => {
    try {
      startBtn.disabled = true;
      const params = {
        replicates: Number(repInput.value || 1),
      };
      if (seedInput.value !== "") params.seed = Number(seedInput.value);
      if (runSelect.value) params.source_run_id = runSelect.value;
      if (queriesInput.value.trim()) params.queries_fasta = queriesInput.value.trim();
      if (dbSelect.value) params.db = dbSelect.value;
      if (refInput.value.trim()) params.reference_fasta = refInput.value.trim();

      const started = await postJSON("/api/run", { action: "eulerian_decoy", params });
      const jobId = started.job_id;
      jobArea.replaceChildren(statusPanel("running", "Comparação em execução", `Job ${jobId}. Aguardando resultados…`));

      const poll = async () => {
        if (!root.isConnected) return;
        try {
          const job = await getJSON(`/api/job/${encodeURIComponent(jobId)}`);
          if (!root.isConnected) return;
          if (["queued", "starting", "running", "cancelling"].includes(job.status)) {
            window.setTimeout(poll, 1200);
            return;
          }
          startBtn.disabled = false;
          if (job.status === "done") {
            toast("Controle euleriano concluído.", "success");
            jobArea.replaceChildren(statusPanel("done", "Comparação concluída", `Avaliação ${jobId} disponível abaixo.`));
            await loadEvalById(jobId);
          } else {
            const tail = Array.isArray(job.output) ? job.output.slice(-6).join("\n") : (job.output || "");
            jobArea.replaceChildren(statusPanel("error", "Falha na comparação", job.failure_message || tail || "Erro inesperado."));
          }
        } catch (err) {
          startBtn.disabled = false;
          jobArea.replaceChildren(statusPanel("error", "Erro ao consultar job", err.message));
        }
      };
      window.setTimeout(poll, 800);
    } catch (err) {
      startBtn.disabled = false;
      toast(err.payload?.error || err.message, "error");
      jobArea.replaceChildren(statusPanel("error", "Entrada inválida", err.payload?.error || err.message));
    }
  });

  configPanel.append(
    field("Consultas de execução anterior", runSelect),
    field("Ou arquivo FASTA de consultas local", queriesInput),
    field("Banco preparado de referência", dbSelect),
    field("Ou arquivo FASTA de referência local", refInput),
    field("Número de réplicas (1–20)", repInput),
    field("Semente base determinística", seedInput),
    h("div", { class: "gi-btnrow" }, [startBtn]),
    jobArea,
  );
  body.append(configPanel, resultHost);

  const evaluations = pastData.evaluations || [];
  if (evaluations.length) {
    const historyPanel = panel("Avaliações eulerianas anteriores", [
      dataTable(
        [
          { key: "eval_id", label: "ID" },
          { key: "source_run_id", label: "Execução de origem", render: (row) => row.source_run_id || "Avulsa" },
          { key: "replicates", label: "Réplicas", numeric: true },
          { key: "alert_candidates", label: "Alertas", render: (row) => `${row.alert_candidates ?? 0} de ${row.original_hit_candidates ?? 0}` },
          { key: "eval_id", label: "Ação", render: (row) => button("Abrir", () => loadEvalById(row.eval_id), "secondary") },
        ],
        evaluations,
        "Histórico de controles eulerianos",
      ),
    ]);
    body.append(historyPanel);
    await loadEvalById(evaluations[0].eval_id);
  }
  return root;
}
