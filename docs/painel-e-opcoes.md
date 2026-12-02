# Painel e opções

[Documentação](README.md)

**Nova análise** conduz a execução individual. Na etapa **Configuração**,
as verificações adicionais são opcionais e começam em **Usar configuração**.
O painel mostra o valor efetivo herdado. **Ligado nesta execução** e
**Desligado nesta execução** são escolhas explícitas; só elas enviam os seletores.
Voltar a **Usar configuração** remove esses overrides. O
[manual de decoy e remapeamento](decoy-e-remapeamento.md) descreve os campos,
os arquivos necessários e o alcance da conferência.

O menu **Ferramentas** reúne o explorador de evidências, a comparação entre
execuções, a montagem individual, a consulta de mapeamentos existentes e
a configuração de lotes. Substitui os nomes anteriores V2/área avançada na
navegação; não representa uma nova versão do contrato científico.

A comparação distingue cobertura não medida de cobertura medida igual a zero.
As inspeções pendentes são atualizadas automaticamente e continuam distintas
de uma inspeção inválida. Sair da página interrompe as consultas pendentes.

A montagem individual usa a amostra, o montador, o k-mer e as threads indicados
no formulário. Seu histórico conserva o relatório próprio. A consulta de
mapeamentos apresenta somente arquivos já existentes e explica incompatibilidades;
não há um gerador integrado nesse formulário.

Para análise individual completa, use **Nova análise**. O disparador complementar
antigo exigia entradas que o formulário não fornecia e foi retirado dessa tela.
Filogenia e interpretação científica continuam condicionadas aos insumos e à
validação próprios. O painel não aciona o Gene-In Builder; a saída dele entra pela
linha de comando (`genein run --builder-dir`).
