# Checklist de envio e publicação

Estado em 01/12/2026. Esta pasta não entra no pacote distribuído.

## Feito nesta revisão

- [x] Licença trocada para GPL-3.0-or-later; o GitHub passa a reconhecê-la.
- [x] README em inglês, com espelho em português, no formato do FALCON2: o que é, como funciona, instalação, demonstração, banco, execução, saídas, limitações, citação, problemas e licença.
- [x] `CITATION.cff` com licença, data e resumo.
- [x] Release `v2.0.2` criada como **rascunho** no GitHub (depois do merge na `main`).

## Ações que dependem de você

- [ ] **DOI (Zenodo).** Entre em zenodo.org com o GitHub e ative o repositório `GENE-IN-2.0.0` em *GitHub → Repositories*. Só depois publique o rascunho da release `v2.0.2`. O Zenodo cria o DOI na publicação. Depois acrescente o `doi:` no `CITATION.cff` e um badge no README.
- [ ] **Descrição e topics do repositório.** Na página do repositório, clique na engrenagem de *About*. Descrição sugerida: "Recovery and human review of candidate viral sequences from sequencing reads (QC, assembly, short-fragment rescue, BLAST, evidence report)". Topics: `bioinformatics`, `metagenomics`, `virus`, `virus-discovery`, `blast`, `ngs`, `sequence-assembly`.
- [ ] **ORCID e afiliação.** Se tiver, acrescente `orcid:` e `affiliation:` ao autor no `CITATION.cff`. Se a orientadora for coautora do software, acrescente-a também.
- [ ] **Nome do repositório (opcional).** `GENE-IN-2.0.0` tem a versão no nome. Renomear para `Gene-In` deixa a citação estável; o GitHub redireciona os links antigos. Se renomear, troque a URL no README, no `CITATION.cff`, no `pyproject.toml`, em `RELEASE.json`, em `docs/citacao.md` e em `scripts/tests/test_repository_links.py`.
- [ ] **Teste da demonstração numa instalação limpa.** O comando `db DB=ptv` baixa a referência do NCBI. Ele não pôde ser executado no ambiente desta revisão, que não tinha acesso ao NCBI.

## Pendências científicas (para a orientadora e para o artigo)

- Medir sensibilidade, especificidade e falsos candidatos em amostras reais ou realistas, por comprimento do fragmento, carga, divergência, erros de sequenciamento e fundo do hospedeiro.
- Quantificar a carga de revisão humana (quantos candidatos espúrios por amostra).
- Refazer, com a configuração atual, a campanha que reprovou no G0.8, ou definir um novo desenho de avaliação antes de rodar.
- Comparar com ferramentas de referência (por exemplo, Kraken2/Bracken, DIAMOND, FALCON2) no mesmo conjunto.

## Gene-In Desktop (repositório privado)

- Aceite do instalador num Windows limpo, ainda pendente.
- Decidir o PR #9 (coletor de leituras de qualquer tamanho) antes de gerar o próximo instalador.
- O Desktop tem motor mais novo que este repositório (Builder, evidência graduada). Para publicar essas funções, leve-as primeiro para cá.
