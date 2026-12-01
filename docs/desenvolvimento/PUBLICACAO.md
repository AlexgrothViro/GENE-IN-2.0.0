# Checklist de envio e publicação

Estado em 01/12/2026. Esta pasta não entra no pacote distribuído. A ordem importa: o Zenodo só arquiva uma release **publicada** (um rascunho não gera DOI) e não acompanha bem um repositório renomeado depois de ligado.

## Já feito nos PRs

- [x] Licença GPL-3.0-or-later (texto oficial), `pyproject.toml` com expressão SPDX e cabeçalhos SPDX nos fontes.
- [x] README em inglês e espelho em português; `CITATION.cff` com ORCID; `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` e `SECURITY.md`.
- [x] Correções da revisão de QA de 01/12/2026: injeção pelo nome do FASTQ, CSRF/DNS rebinding do painel, teto de memória do SPAdes, temporários, remapeamento, entradas inválidas, SIGHUP, banco interrompido, textos e links.
- [x] URLs já apontam para `https://github.com/AlexgrothViro/Gene-In`.

## Ordem para publicar (ações suas, no GitHub e no Zenodo)

1. **Liberar o nome `Gene-In`.** Já existe um repositório **privado antigo** chamado `AlexgrothViro/Gene-In` (de junho de 2026). Renomeie-o primeiro (por exemplo para `Gene-In-2026-06-historico`) em *Settings → General → Repository name*.
2. **Renomear `GENE-IN-2.0.0` para `Gene-In`** no mesmo lugar. O GitHub redireciona os links antigos.
3. **Dar merge no PR do motor** (de preferência *Squash and merge*, com a sua conta).
4. **Ligar o Zenodo:** entre em zenodo.org com o GitHub, *GitHub → Sync now*, e ative o repositório `Gene-In` (precisa ser público). Não crie `.zenodo.json`: se ele existir, o Zenodo ignora o `CITATION.cff`.
5. **Criar a tag e o rascunho da release.** Esta sessão não tem permissão para criar tags nem releases no GitHub. No seu computador:

   ```bash
   git clone https://github.com/AlexgrothViro/Gene-In.git && cd Gene-In
   git tag -a v2.0.2 -m "Gene-In 2.0.2" origin/main
   git push origin v2.0.2
   ```

   Depois, em *Releases → Draft a new release*, escolha `v2.0.2`, cole as notas de `docs/desenvolvimento/NOTAS_RELEASE_v2.0.2.md` e clique em *Save draft*.
6. **Publicar o rascunho** (*Publish release*). O Zenodo cria o DOI da versão e o DOI do conceito.
7. **Registrar os DOIs:** acrescente ao `CITATION.cff` um bloco `identifiers` com os dois DOIs e um badge no README, num commit novo. Nunca mova a tag `v2.0.2`; uma correção vira `v2.0.3`.
8. **Depois:** conferir na página do Zenodo o arquivamento no Software Heritage; ativar *Settings → Code security → Private vulnerability reporting* (usado pelo `SECURITY.md`); preencher *About* (descrição e topics: `bioinformatics`, `metagenomics`, `virus`, `virus-discovery`, `blast`, `ngs`, `sequence-assembly`); ativar *Settings → Actions → Workflow permissions: Read*.

## Builder

- Faça o merge do PR #56 do Builder com **Create a merge commit** (não squash): o Desktop fixa o commit `27f6e68` dessa branch.
- A tag `genein-builder-1.0.0` (commit `5b507f6`, a versão do Desktop 0.1.8) e, depois do merge do PR do Builder, `genein-builder-1.0.1` também precisam ser criadas por você:

  ```bash
  git -C genein-builder tag -a genein-builder-1.0.0 -m "Gene-In Builder 1.0.0" 5b507f6
  git -C genein-builder push origin genein-builder-1.0.0
  ```

## Privacidade (antes de tornar Desktop ou Builder públicos)

- O histórico do Builder tem caminhos com o nome de usuário pessoal (108 linhas), o usuário do Windows e o nome da máquina de trabalho; o do Desktop tem o usuário do Windows e o nome da VM de teste. A árvore atual dos dois já foi limpa nestes PRs, mas o histórico continua. Recomendado: publicar cada um como repositório novo com um único commit da árvore final (squash), mantendo o privado atual como arquivo.
- No motor (já público), o ramo remoto `trabalho/software-builder` tem caminhos com o nome de usuário pessoal e o nome da máquina de trabalho. Apague-o (*Branches → trabalho/software-builder → Delete*). Os commits seguem acessíveis por SHA até a coleta do GitHub; se isso importar, peça a remoção ao GitHub Support.
- Ative *Settings → Emails → Keep my email private*. Os commits destes PRs já usam o endereço `noreply` do GitHub.

## Pendências técnicas que ficaram registradas

- **Dependências com alertas (OSV):** `pillow 12.3.0`, `pip 26.1.1` e `setuptools 82.0.1` no ambiente fixado. Não foram atualizados aqui porque `environment.lock.yml` e `environment.yml` fazem parte da configuração científica congelada (teste `test_beta_scientific_contract.py`). Atualizar exige decisão sua e uma nova identidade do ambiente. O Gene-In não processa imagens de terceiros, por isso a exposição do Pillow é pequena.
- **Locks conda com MD5:** o arquivo explícito usa MD5 (o pip já usa SHA-256). Fica para a próxima atualização do ambiente.
- **Desktop:** aceite em Windows limpo, instalador sem assinatura Authenticode (o README explica como conferir o SHA-256), PR #9 (coletor) a decidir.

## Pendências científicas (para a orientadora e o artigo)

- Medir sensibilidade, especificidade e falsos candidatos em amostras reais ou realistas, por comprimento do fragmento, carga, divergência, erros de sequenciamento e fundo do hospedeiro.
- Quantificar a carga de revisão humana (candidatos espúrios por amostra).
- Refazer a avaliação que reprovou no G0.8 com a configuração atual, ou definir um novo desenho antes de rodar.
- Comparar com ferramentas de referência (Kraken2/Bracken, DIAMOND, FALCON2) no mesmo conjunto.
- A avaliação anterior foi feita num commit que ficou na cópia local (`dd1fadb`, não publicado). As notas da release dizem que o DOI aponta para o código publicado agora, não para aquele commit.
