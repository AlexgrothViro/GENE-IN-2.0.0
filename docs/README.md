# Documentação do Gene-In

**Versão de software 2.1.0.** Comece pelo README ([English](../README.md) · [português](../README.pt-BR.md)): ele explica o que o programa faz, como funciona e seus limites. Os documentos abaixo detalham cada parte. O [histórico](../CHANGELOG.md) preserva as versões anteriores.

## Usar o programa

| Necessidade | Documento |
|---|---|
| Conhecer o programa e começar | [README](../README.pt-BR.md) |
| Instalar e abrir no Windows/WSL ou Linux | [Instalação e reprodução](installation-reproducibility.md) |
| Preparar bancos, executar e interpretar arquivos | [Uso e bancos](uso-e-bancos.md) |
| Selecionar decoy e remapeamento na análise individual | [Manual das opções](decoy-e-remapeamento.md) |
| Conhecer as ferramentas reunidas no painel | [Painel e opções](painel-e-opcoes.md) |
| Preparar e informar índice do hospedeiro | [Hospedeiro](hospedeiro.md) |
| Resolver erros | [Solução de problemas](solucao-de-problemas.md) |
| Entender portas e servidor local | [Portas do painel](dashboard-portas.md) |
| Citar software, bancos e execução | [Citação e atribuição](citacao.md) |
| Conferir permissões e componentes | [Licença](../LICENSE) e [avisos de terceiros](../THIRD_PARTY_NOTICES.md) |

## Conferir e desenvolver

| Necessidade | Documento |
|---|---|
| Identidade, escopo e verificações da distribuição | [Citação](citacao.md), [validação](validacao.md) e [CHANGELOG](../CHANGELOG.md) |
| Entender o alcance científico demonstrado | [Estado da validação](validacao.md) |
| Entender componentes e diretórios | [Arquitetura](arquitetura.md) |
| Instalar a fonte editável e executar testes | [Desenvolvimento e testes](guia-de-desenvolvimento.md) |
| Processamento em disco, resumo e limites da 2.0.2 | [Integração de memória](memoria-e-disco.md) |
| Consultar mudanças | [CHANGELOG](../CHANGELOG.md) |
| Localizar repositórios e contribuições anteriores | [Repositórios e histórico](repositorios-e-historico.md) |

O formato do contrato Evidence continua `2.0.0-alpha.2` (a 2.1.0 acrescentou campos e o nível `REVIEW` sem invalidar execuções antigas), a recuperação é `fragment_recovery_20_100_v1` e a revisão científica é `scientific_review_20261202_v1`, com o perfil `open-analysis` 3.1. Execuções anteriores mantêm a revisão e o perfil com que foram feitas.

## Registros de desenvolvimento

Os registros de desenvolvimento e `problemas.md` estão em `docs/desenvolvimento/` no repositório Git. Essa pasta não entra no pacote distribuído. Esses registros documentam suas próprias versões e ambientes. Não substituem a verificação identificada do pacote nem a referência oficial das análises mantida pelo autor.

| Entrega ainda neste pacote | Registro |
|---|---|
| rc1, 20/10 | [Histórico de mudanças](../CHANGELOG.md) |
