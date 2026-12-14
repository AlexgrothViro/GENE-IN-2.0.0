// SPDX-License-Identifier: GPL-3.0-or-later
import { getJSON, postJSON } from "./api.js";
import { badge, button, dataTable, field, h, linkButton, pageHeader, panel, statusPanel, toast } from "./components.js";
import { advancedShell } from "./advanced.js";

export function remappingPathsForMode(mode, { viralDb = null, panelItem = null, manual = {} } = {}) {
  if (mode === "viral_db") {
    return {
      remappingReference: viralDb?.reference || "",
      remappingIndex: viralDb?.index || "",
    };
  }
  if (mode === "panel") {
    return {
      remappingReference: panelItem?.remapping_reference || "",
      remappingIndex: panelItem?.remapping_index || "",
    };
  }
  return {
    remappingReference: manual.remappingReference || "",
    remappingIndex: manual.remappingIndex || "",
  };
}

export function formatHostGateBlock(gate = {}) {
  const hostBases = Number(gate.host_bases || 0);
  const limitBases = Number(gate.host_limit_bases || 0);
  const hostMb = (hostBases / 1_000_000).toFixed(1);
  const limitMb = (limitBases / 1_000_000).toFixed(1);
  return {
    title: "Limite de sequências HOST no painel competitivo excedido",
    detail:
      gate.message ||
      `Selecionado em HOST: ${hostBases} bases (${hostMb} Mb) — Limite do painel competitivo: ${limitBases} bases (${limitMb} Mb). Use o Builder para depleção do hospedeiro completo e mantenha apenas regiões curadas no painel.`,
    actions: ["Revisar sequências HOST", "Abrir Builder para depleção"],
  };
}

const CATEGORY_LABELS = [
  ["TARGET_VIRUS", "Alvo viral (TARGET_VIRUS) — obrigatório", "Um caminho FASTA (.fa/.fasta/.fa.gz) por linha"],
  ["NEAR_NON_TARGET_VIRUS", "Vírus próximos não-alvo (NEAR_NON_TARGET_VIRUS)", "Opcional: vírus irmãos para testar especificidade"],
  ["HOST", "Regiões/sequências de hospedeiro (HOST)", "Opcional: apenas regiões curadas (para genoma inteiro, use o Builder)"],
  ["VECTOR_ADAPTER", "Vetores e adaptadores (VECTOR_ADAPTER)", "Opcional: adaptadores/vetores conhecidos"],
  ["KNOWN_CONTAMINANT", "Contaminantes conhecidos (KNOWN_CONTAMINANT)", "Opcional: PhiX174 ou reagentes/contaminantes"],
  ["SYNTHETIC_SEQUENCE", "Sequências sintéticas (SYNTHETIC_SEQUENCE)", "Opcional: controles sintéticos"],
];

export async function renderPanelsTool(store) {
  const { root, body } = advancedShell(
    pageHeader(
      "Ferramentas",
      "Painéis competitivos",
      "Crie painéis competitivos pelo nome sem editar TSVs, confira bases reais antes de indexar e exporte ou importe pacotes offline (.tar.gz).",
    ),
    "panels",
  );

  const overviewArea = h("div");
  const loadOverview = async () => {
    const data = await getJSON("/api/panels");
    if (store?.set) {
      store.set({ wizard: { readyPanels: (data?.panels || []).filter((item) => item.ready !== false) } });
    }
    renderOverview(data);
    return data;
  };

  const renderOverview = (data) => {
    const panels = data?.panels || [];
    const recipes = data?.recipes?.recipes || [];
    const hostLimit = Number(data?.default_host_max_bases || 50_000_000);
    const listPanel = panel("Painéis prontos (BLAST + Bowtie2 concluídos)", [
      h("p", { text: `Limite atual para categoria HOST: ${(hostLimit / 1_000_000).toFixed(0)} Mb (após descompressão). Painéis só aparecem como Prontos quando ambos os índices e o manifesto SHA-256 estão íntegros.` }),
    ]);
    if (!panels.length) {
      listPanel.append(statusPanel("empty", "Nenhum painel competitivo pronto ainda", "Crie um painel abaixo ou importe um pacote .tar.gz offline."));
    } else {
      listPanel.append(dataTable(
        [
          { key: "panel_id", label: "Painel" },
          { key: "ready", label: "Estado", render: () => badge("Pronto", "done") },
          { key: "sequence_count", label: "Sequências", numeric: true },
          { key: "total_bases", label: "Bases", numeric: true },
          { key: "categories", label: "Categorias", render: (row) => (row.categories || []).join(", ") },
          { key: "panel_id", label: "Exportar", render: (row) => linkButton("Exportar (.tar.gz)", `/api/panels/export?id=${encodeURIComponent(row.panel_id)}`, "secondary") },
        ],
        panels,
        "Painéis competitivos prontos",
      ));
    }

    const recipePanel = panel("Receitas declarativas versionadas", [
      h("p", { text: "Acessos RefSeq e sequências técnicas documentadas para montar painéis reproduzíveis sem acoplar bancos grandes no instalador." }),
    ]);
    if (recipes.length) {
      recipePanel.append(dataTable(
        [
          { key: "recipe_id", label: "Receita" },
          { key: "version", label: "Versão" },
          { key: "title", label: "Descrição" },
          {
            key: "categories",
            label: "Itens registrados",
            render: (row) => Object.entries(row.categories || {}).map(([cat, list]) => `${cat}: ${list.map((x) => x.accession || x.id || x.label).join(", ")}`).join(" | "),
          },
        ],
        recipes,
        "Catálogo de receitas de painéis",
      ));
    }
    overviewArea.replaceChildren(listPanel, recipePanel);
  };

  const createPanel = panel("Criar painel competitivo (um painel, um nome)", [
    h("p", { text: "Informe um nome único e selecione os arquivos FASTA (.fa ou .fa.gz) por categoria. O sistema gera panel.fa, labels.tsv, índice BLAST e índice Bowtie2 atomicamente." }),
  ]);
  const idInput = h("input", { id: "panel-create-id", type: "text", "data-kind": "id", placeholder: "Ex.: painel_suino_picorna_v1" });
  const textareas = {};
  const gateArea = h("div", { role: "status", "aria-live": "polite" });
  const buildStatus = h("div", { role: "status", "aria-live": "polite" });

  createPanel.append(field("Nome único do painel", idInput, "Use 3–128 caracteres (letras, números, '.', '_' ou '-')."));
  for (const [cat, label, hint] of CATEGORY_LABELS) {
    const area = h("textarea", { id: `panel-cat-${cat}`, rows: "2", placeholder: "Caminho Windows ou WSL (ex.: /dados/referencias/arquivo.fa)" });
    textareas[cat] = area;
    createPanel.append(field(label, area, hint));
  }

  const collectSources = () => {
    const sources = {};
    for (const [cat] of CATEGORY_LABELS) {
      const lines = textareas[cat].value.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
      if (lines.length) sources[cat] = lines;
    }
    return sources;
  };

  const renderGateResult = (gate) => {
    if (gate.ok) {
      const warnText = Array.isArray(gate.warnings) && gate.warnings.length ? ` Aviso: ${gate.warnings.join(" ")}` : "";
      const stateKind = warnText ? "warning" : "success";
      gateArea.replaceChildren(statusPanel(stateKind, "Bases e espaço conferidos", (gate.message || "Pronto para criar o painel.") + warnText));
      return;
    }
    if (gate.code === "HOST_LIMIT_EXCEEDED") {
      const info = formatHostGateBlock(gate);
      const reviewBtn = button("Revisar sequências HOST", () => {
        textareas.HOST?.scrollIntoView?.({ behavior: "smooth", block: "center" });
        textareas.HOST?.focus?.();
      }, "secondary");
      const builderLink = linkButton("Configurar filtro de hospedeiro", "#/settings", "secondary");
      gateArea.replaceChildren(
        statusPanel("blocked", info.title, info.detail),
        h("div", { class: "gi-btnrow" }, [reviewBtn, builderLink]),
      );
      return;
    }
    gateArea.replaceChildren(statusPanel("blocked", "Não foi possível validar as entradas", gate.message || gate.error || "Revise os arquivos informados."));
  };

  const checkBtn = button("Conferir bases e espaço", async () => {
    checkBtn.disabled = true;
    try {
      const gate = await postJSON("/api/panels/preflight", { sources: collectSources() });
      renderGateResult(gate);
    } catch (error) {
      renderGateResult(error.payload || { ok: false, message: error.message });
    } finally {
      checkBtn.disabled = false;
    }
  }, "secondary");

  const createBtn = button("Criar painel", async () => {
    createBtn.disabled = true;
    try {
      const started = await postJSON("/api/run", {
        action: "build_competitive_panel",
        params: { panel_id: idInput.value.trim(), sources: collectSources() },
      });
      const jobId = started.job_id;
      buildStatus.replaceChildren(statusPanel("running", "Construindo índices BLAST e Bowtie2", `Job ${jobId} em andamento…`));
      const poll = async () => {
        if (!root.isConnected) return;
        try {
          const job = await getJSON(`/api/job/${encodeURIComponent(jobId)}`);
          if (!root.isConnected) return;
          if (["queued", "starting", "running", "cancelling"].includes(job.status)) {
            window.setTimeout(poll, 1200);
            return;
          }
          createBtn.disabled = false;
          if (job.status === "done") {
            toast("Painel competitivo criado e marcado como Pronto.", "success");
            buildStatus.replaceChildren(statusPanel("done", "Painel pronto", `Painel '${idInput.value.trim()}' concluído com BLAST e Bowtie2.`));
            await loadOverview();
          } else {
            const tail = Array.isArray(job.output) ? job.output.slice(-6).join("\n") : (job.output || "");
            buildStatus.replaceChildren(statusPanel("error", "Falha ao criar painel", job.failure_message || tail || "Erro durante a indexação."));
          }
        } catch (err) {
          createBtn.disabled = false;
          buildStatus.replaceChildren(statusPanel("error", "Erro ao acompanhar criação", err.message));
        }
      };
      window.setTimeout(poll, 800);
    } catch (error) {
      createBtn.disabled = false;
      const payload = error.payload || {};
      if (payload.code === "HOST_LIMIT_EXCEEDED" || payload.code === "INSUFFICIENT_DISK_SPACE" || payload.code === "MISSING_REQUIRED_ROLES") {
        renderGateResult(payload);
      } else {
        buildStatus.replaceChildren(statusPanel("error", "Não foi possível iniciar", payload.error || error.message));
      }
    }
  });

  createPanel.append(h("div", { class: "gi-btnrow" }, [checkBtn, createBtn]), gateArea, buildStatus);

  const importPanel = panel("Importar pacote de painel offline (.tar.gz)", [
    h("p", { text: "Importe um pacote .tar.gz exportado por outro laboratório. Todos os hashes SHA-256, tamanhos e manifestos BLAST/Bowtie2 são conferidos antes da ativação." }),
  ]);
  const importPath = h("input", { id: "panel-import-path", type: "text", "data-kind": "path", placeholder: "Caminho Windows ou WSL para painel.tar.gz" });
  const importStatus = h("div", { role: "status", "aria-live": "polite" });
  const importBtn = button("Importar pacote .tar.gz", async () => {
    importBtn.disabled = true;
    try {
      const response = await postJSON("/api/panels/import", { archive_path: importPath.value.trim() });
      const warnings = response.imported?.version_warnings || [];
      const extra = warnings.length ? ` Avisos de versão: ${warnings.join(" ")}` : "";
      importStatus.replaceChildren(statusPanel("done", "Painel importado e pronto", `Painel '${response.imported?.panel_id}' validado com sucesso.${extra}`));
      toast("Painel importado com sucesso.", "success");
      await loadOverview();
    } catch (error) {
      importStatus.replaceChildren(statusPanel("error", "Falha na importação", error.payload?.error || error.message));
    } finally {
      importBtn.disabled = false;
    }
  }, "secondary");
  importPanel.append(field("Caminho local do arquivo .tar.gz", importPath), h("div", { class: "gi-btnrow" }, [importBtn]), importStatus);

  body.append(overviewArea, createPanel, importPanel);
  try {
    await loadOverview();
  } catch (err) {
    overviewArea.replaceChildren(statusPanel("warning", "Não foi possível carregar os painéis", err.message));
  }
  return root;
}
