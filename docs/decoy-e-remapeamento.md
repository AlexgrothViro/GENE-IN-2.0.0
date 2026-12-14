# Comparação competitiva e remapeamento no painel

[Documentação](README.md) / [Uso e bancos](uso-e-bancos.md)

Este guia explica a seleção e a conferência de arquivos previamente preparados
nas opções de **Nova análise**. Ele não é um protocolo de construção de painéis
biológicos nem uma validação dos resultados produzidos por esses métodos.

## Para que serve cada opção

| Opção | Pergunta científica | Dependência | Informação que acrescenta |
|---|---|---|---|
| **Decoy euleriano (controle nulo local)** | Quanto alinhamento ainda aparece ao embaralhar as referências preservando dinucleotídeos? | Nenhuma (100% local direto do FASTA) | Compara buscas pareadas separadas (original vs. réplicas embaralhadas) com os mesmos parâmetros de BLAST e cobertura |
| Comparação competitiva (decoy biológico) | O candidato alinha igual ou melhor em vírus próximos, hospedeiro ou contaminantes? | Painel competitivo com rótulos | Permite examinar correspondências com referências que representam explicações alternativas para o resultado |
| Remapeamento de reads | Há suporte de leituras pareadas sobre a referência selecionada? | Referência + índice Bowtie2 + FASTQ | Acrescenta informações sobre o suporte das leituras originais à referência selecionada |

## Decoy euleriano (controle nulo local)

O módulo `scripts/evidence/eulerian_decoy.py` implementa o embaralhamento euleriano preservando dinucleotídeos (**Altschul–Erickson, 1985**). Bases fora de `ACGT` (como blocos `N` e ambiguidades IUPAC) permanecem em suas posições originais enquanto cada segmento `ACGT` contíguo é embaralhado com semente determinística; eventuais bases de RNA (`U`) são normalizadas para `T` e gaps (`-`) são recusados antes da indexação.

- **Buscas pareadas separadas:** o mesmo conjunto de consultas (`candidate_sequences.fa` quando em execução do pipeline, ou FASTA informado no uso avulso; agrupamento por cluster com extensão mínima padrão de `>= 20 pb`) roda contra a referência original (apenas `TARGET_VIRUS` no modo painel competitivo) e contra cada réplica embaralhada separada (padrão: `1` réplica; configurável até `20` réplicas), mantendo `e-value` e espaço de busca idênticos.
- **Controle analítico paralelo:** o decoy euleriano **não altera** o veredito principal da amostra (`DETECTED`, `REVIEW` ou `NO_SIGNAL`).
- **Interpretação e alertas:** para cada consulta e faixa de comprimento, o relatório compara o bitscore original contra o **maior escore observado no decoy** e registra quantas réplicas atingiram ou superaram o escore original (*"Em X de N réplicas, o decoy igualou ou superou o escore original."*), além do filtro visual **"Mostrar apenas candidatos com alerta"** na interface (consultas sem hit original aparecem como `Sem hit original`).
- **Onde acionar no painel:** em **Nova análise → Configuração** (checkbox opcional), diretamente na tela de **Resultados** de uma execução concluída (botão **Gerar controle e comparar**), ou de forma avulsa em **Ferramentas → Decoy euleriano** (`#/eulerian`).

Em **Resultados**, a reavaliação do controle integrado reutiliza os FASTA preservados, verifica o SHA-256 de cada insumo e usa a configuração de roteamento e de cobertura registrada. Manter a semente em branco preserva a semente original. A versão do BLAST também é conferida quando há consultas. Controles integrados antigos podem ser consultados e baixados. A reprodução exata exige os insumos e parâmetros preservados. Para escolher outra referência, use **Ferramentas → Decoy euleriano**.

A cobertura soma posições por referência para a coorte de consultas com hit original elegível. Empates entre posições ficam fora da cobertura da busca correspondente. O alerta continua usando o melhor escore de cada lado. Os números de cobertura dos ensaios anteriores a essa regra precisam de recálculo.

### Escopo dos ensaios preliminares

- **B1.** O limite inicial de 50 Mb foi dimensionado em uma máquina WSL2 com fundo Markoviano. Os tempos, a RAM e o disco medidos descrevem esse ensaio. O pico de espaço temporário e o desempenho em máquinas com 8 GiB ficaram fora da medição.
- **B2.** Com cinco réplicas, o controle sinalizou 9 dos 27 negativos com hit original elegível, de 250 negativos no total. Entre as 650 consultas virais, 562 tiveram hit original elegível e nenhuma delas gerou alerta. O ensaio não calibra um limiar de bitscore para escolher o número de réplicas.
- **B3.** `00 → 10` isola a competição. `10 → 11` liga remapeamento e decoy juntos. O efeito da competição foi observado em controles que incluíam sequências já representadas no painel. A cobertura de alinhamento de 7.109/7.117 pb no controle S4 continua pendente de rastreio pelos loci e intervalos originais. O veredito da amostra, a cobertura por alinhamento e o suporte de reads devem ser reportados com suas próprias métricas.

Na comparação competitiva e no remapeamento abaixo, as opções podem ser selecionadas pelo nome no assistente (**Ferramentas → Painéis competitivos** / `#/panels`) ou preenchidas em **1 clique** na etapa **Configuração**, sem editar tabelas TSV manualmente.

## Assistente de Painel Competitivo, pacotes offline e remapeamento em 1 clique (2.2.0)

- **Um painel, um nome (`#/panels`):** selecione os arquivos FASTA (`.fa` ou `.fa.gz`) por categoria (`TARGET_VIRUS`, `NEAR_NON_TARGET_VIRUS`, `HOST`, `VECTOR_ADAPTER`, `KNOWN_CONTAMINANT`, `SYNTHETIC_SEQUENCE`) e clique em **Criar painel**. O Gene-In gera `panel.fa` (IDs compactos `<= 50` caracteres compatíveis com `makeblastdb -parse_seqids`, normalização `U -> T` e recusa a `-`), `labels.tsv`, `blast/panel`, `blast/panel.db-manifest.json`, `bowtie2/panel` e `panel_manifest.json` atomicamente. O painel só fica **Pronto** com ambos os índices e os hashes SHA-256 íntegros. Painéis parciais precisam de `TARGET_VIRUS` e ao menos uma categoria de fundo aceita (controles apenas com `SYNTHETIC_SEQUENCE` são recusados; painéis sem `HOST` ou `NEAR_NON_TARGET_VIRUS` emitem aviso de escopo técnico).
- **Portão real de bases e disco antes de indexar (calibrado empiricamente):** o assistente soma as bases descomprimidas de todos os arquivos `HOST` (mesmo que divididos) e confere o espaço livre para o painel inteiro. Calibração empírica em WSL2 (`bowtie2-build --threads 2` + `makeblastdb` sobre sequências biológicas não repetitivas + `NC_003985.1`):
  - `10 Mb`: `6,96 s`, pico de `123,8 MiB` RAM, `33,7 MiB` em disco (`3,53 B/pb`);
  - `50 Mb` (`GENEIN_PANEL_HOST_MAX_BASES`, padrão): `36,00 s`, pico de `215,2 MiB` RAM, `136,1 MiB` em disco (`2,85 B/pb`);
  - `100 Mb`: `71,34 s`, pico de `297,4 MiB` RAM, `264,1 MiB` em disco (`2,77 B/pb`).
  Ao exceder o limite de `HOST`, o assistente bloqueia a criação e oferece **Revisar sequências HOST** ou **Configurar filtro de hospedeiro** (use o **Builder** / pré-filtragem em `#/settings` para genoma completo do hospedeiro e mantenha apenas regiões curadas no painel).
- **Pacotes offline (`.tar.gz`) e receitas versionadas (`config/panel_recipes.json`):** exporte um painel pronto como `.tar.gz` (com manifesto em caminhos POSIX, versões dos indexadores e SHA-256) e importe em outra máquina sem internet, com verificação completa contra arquivos não declarados, links simbólicos, bombas de descompressão, duplicatas e escape de caminho.
- **Remapeamento em 3 modos claros na Nova Análise:** (1) **Usar o banco viral desta análise (1 clique)** — pareia com a busca padrão em banco viral sem competição; (2) **Usar um painel competitivo pronto (1 clique)** — exige que o **mesmo painel** também esteja ativo em **Comparação competitiva** (para que os identificadores `GI2_*` coincidam entre BLAST e Bowtie2); (3) **Avançado: caminhos manuais** (recolhido).

Para compatibilidade com arquivos avulsos, as opções continuam independentes e começam em **Usar configuração**. Cada escolha
explícita vale para a execução atual. O programa não seleciona automaticamente referências,
contaminantes, tipo de biblioteca ou identificadores moleculares.

## Volume esperado

As duas opções podem ocupar bem mais disco e tempo do que a análise básica:

- **Painel competitivo:** a busca pede até um alinhamento por referência do painel para cada consulta, com e-value permissivo no modo curto. A tabela BLAST cresce com *consultas × referências do painel*: 10.000 consultas contra um painel de 2.000 referências podem chegar a 20 milhões de linhas, se cada consulta alinhar com todas as referências. Prefira painéis curados e pequenos e deixe espaço livre proporcional; os temporários ficam na pasta da análise.
- **Remapeamento:** o alinhamento passa direto para BAM (sem um SAM de todas as leituras), mas as cópias ordenadas e o SAM das leituras alinhadas ainda podem ocupar algumas vezes o tamanho dos FASTQ. A etapa confere antes se há espaço livre de cerca de 6 vezes o tamanho dos FASTQ comprimidos e para com mensagem de disco insuficiente quando não há.

## Arquivos que precisam estar disponíveis

Receba os conjuntos preparados, com sua identificação e origem registradas.
Guarde todos os componentes juntos e preserve os arquivos originais.

Para a comparação competitiva, são necessários o prefixo de um banco local,
seu manifesto de integridade e a tabela de rótulos correspondente. Os
identificadores da tabela precisam corresponder ao banco escolhido. A presença
de categorias na tabela não demonstra que o painel represente todas as
explicações alternativas pertinentes.

Para o remapeamento, são necessários o FASTA de referência, seu índice
correspondente e as leituras pareadas da análise. A referência e o índice
precisam representar as mesmas sequências. Declare o tipo de biblioteca de
acordo com os metadados disponíveis; **Não informado** mantém essa limitação
explícita. A escolha não cria UMI nem substitui controles de lote.

## Onde preencher

Abra **Nova análise** e vá à etapa **Configuração**. A seção
**Verificações adicionais (opcionais)** oferece três estados para cada opção:

| Estado | Efeito |
|---|---|
| Usar configuração | Não envia um seletor de presença; herda o arquivo e o ambiente na mesma prioridade da CLI. O painel mostra o valor efetivo e os caminhos herdados |
| Ligado nesta execução | Envia `true`; permite editar os caminhos da execução. Caminhos ainda não editados usam os valores exibidos da configuração |
| Desligado nesta execução | Envia `false` e desliga explicitamente a opção, mesmo quando o arquivo a habilita |

Ao voltar para **Usar configuração**, alterações locais dos campos deixam de
ser overrides. Os campos herdados ficam somente para leitura. A revisão mostra
o valor efetivo e a origem da escolha. Configuração sem seletores continua
usando a presença dos caminhos como nas chamadas anteriores.

Se `SEARCH_PROFILES` pedir B e a competição estiver explicitamente desligada,
a execução é rejeitada com `perfil B pedido, mas a competição está desligada`.
O pedido B não é retirado em silêncio.

| Campo | O que informar |
|---|---|
| Prefixo do banco competitivo | O prefixo indicado na identificação do banco, sem acrescentar a extensão de um dos componentes |
| Tabela de rótulos (TSV) | O caminho da tabela que acompanha esse banco |
| Referência do remapeamento (FASTA) | O caminho do arquivo de referência declarado para a análise |
| Prefixo do índice de remapeamento | O prefixo comum dos componentes do índice, sem a extensão de um componente individual |
| Tipo de biblioteca | A descrição correspondente aos dados, ou **Não informado** quando esse dado não estiver disponível |

O painel aceita caminhos locais Windows e WSL. Em WSL, arquivos de uma unidade
Windows costumam aparecer sob `/mnt/`. Isso não garante que todas as
ferramentas externas aceitem qualquer caminho: suas restrições precisam ser
conferidas na instalação utilizada, inclusive quanto a espaços.

## Conferir antes de continuar

Use **Conferir arquivos opcionais** depois de preencher os campos selecionados.
Se houver desligamento explícito, os caminhos não são enviados como seleção
ativa. Se a opção não for alterada, a conferência usa os caminhos herdados.

A conferência examina:

- Presença do manifesto e integridade dos componentes registrados do banco.
- Estrutura dos rótulos, identificadores duplicados e categorias aceitas pelo contrato.
- Igualdade dos conjuntos de IDs do banco e dos rótulos. IDs do banco sem rótulo
  ou rótulos sem ID no banco interrompem a execução; a mensagem informa o total
  e até 20 exemplos por categoria. A inspeção usa os IDs de acesso retornados
  pela interface pública do banco, sem executar busca.
- Correspondência entre as sequências da referência e as do índice de remapeamento.
- Tipo de biblioteca informado entre as opções aceitas.

**Arquivos opcionais conferidos** significa que essas verificações de arquivos
passaram. Não significa que uma análise terminou, que os rótulos cobrem todo o
banco, que o painel é taxonomicamente completo ou que houve confirmação
biológica. Os arquivos são conferidos novamente na construção do comando.

Na etapa **Revisão**, confira quais opções estão selecionadas e os caminhos
mostrados. Alterações nos arquivos ou nas seleções exigem nova conferência.
O restante do assistente segue os [guia de uso](uso-e-bancos.md).

## Como entender mensagens comuns

| Mensagem ou situação | O que conferir |
|---|---|
| Complete as opções | Campos necessários da opção selecionada ainda estão vazios |
| Manifesto ou rótulos não encontrado | O caminho e a presença dos arquivos que acompanham o conjunto preparado |
| Banco alterado ou incompleto | Se todos os componentes ainda correspondem ao manifesto original; não edite os hashes para contornar o alerta |
| Rótulos inválidos ou duplicados | A tabela recebida e sua correspondência com a identificação do banco |
| Referência e índice incompatíveis | Se os dois pertencem ao mesmo conjunto de referência; não misture arquivos de preparações diferentes |
| Ferramenta de inspeção indisponível | O ambiente de ferramentas da instalação utilizada |
| Nenhuma opção adicional selecionada | A análise está configurada para seguir sem competição e sem remapeamento |

Uma falha externa deve ser examinada no log, com a versão da ferramenta e os
caminhos registrados. A validação do formulário não substitui um ensaio
completo do processamento naquele ambiente.

## Resultados e repetição

Use **Acompanhar**, **Resultados** e **Histórico** para distinguir execução em
andamento, falha, saída parcial e resultado final. A existência de um arquivo
de competição ou suporte, isoladamente, não comprova uso completo do método:
ele pode estar vazio ou registrar indisponibilidade.

**Revisar antes de repetir** recupera as escolhas da execução. Confira os
caminhos novamente, pois os arquivos podem ter mudado. Na revisão de uma
execução antiga sem os novos seletores, as opções começam em **Usar configuração**.

Preserve parâmetros, versões, manifestos, rótulos, referências e logs junto dos
resultados. A interpretação continua condicionada às entradas e às referências;
consulte [guia de resultados e interpretação](uso-e-bancos.md).
