# C4 Auto Center — Relatório da Fase 2: Integridade Operacional

Data: 23/12/2026. Base: branch `feature/c4-fase1-protecao-dados`,
commit `019725beb862a94a23297fe598110d2ec2297062`. Branch de
trabalho e publicação: `feature/c4-fase2-integridade-operacional`,
commit `C4-FASE2-INTEGRIDADE-OPERACIONAL`, sem merge e sem alterar
a `main` (`f885813a9cede4676b4e03d646f69aa2b72c6cf3`). Plano em
`docs/PLANO_FASE2_C4.md`. Escopo executado: A2, A3, A8, integridade
financeira e agenda/exclusões. A4, A5, A6 e A7 não foram corrigidos
nesta fase e seguem pendentes (ver Riscos remanescentes).

## Problemas, causas e soluções

### A2 — Estoque fracionado vazava

Causa: estoque inteiro, quantidade do item fracionada e baixa/
devolução com `int(qty)` truncando; dava para vender 0,5 infinitamente
sem baixar saldo. Solução: estoque fracionado com precisão de 3
casas decimais; quantidade normalizada e validada (finita, maior que
zero, teto de sanidade) na camada de dados e nos parsers (`inf`/
`nan` recusados); baixa, devolução, entrada, ajuste e cancelamento
de OS usam exatamente a mesma quantidade, sem truncamento e sem
saldo negativo; livro de movimentações `stock_movements` registra
delta e saldo resultante dentro da mesma transação; exibição e
relatório de estoque formatam a fração (1,5 / 2 / 0,25) e valorizam
pela quantidade real. Formulário de peça aceita estoque fracionado.

### A3 — OS entregue e orçamento aprovado editáveis

Causa: remover item e mudar desconto não conferiam status; orçamento
aprovado aceitava item novo, voltava a rascunho e aprovação aceitava
recusado/vencido. Solução: máquina de estados na camada de dados. OS
entregue/cancelada é imutável (itens, desconto e campos); correção
só por reabertura administrativa com motivo registrado em
`audit_log`, que cancela a conta a receber em aberto e é recusada
se já houve pagamento (estornar antes). Cancelamento de OS aberta
(administrador) devolve as peças ao estoque. Orçamento aprovado/
recusado/vencido é imutável; aprovação só de rascunho/enviado dentro
da validade e somente pelo fluxo de aprovação; reabertura de
recusado/vencido para rascunho só por administrador com motivo.
Desconto maior que o subtotal e valor unitário negativo são
recusados.

### A8 — Permissão só no menu

Causa: backup, configurações, exclusões e Começar do zero não
conferiam quem chamava; demonstração entrava como administrador e
montava restauração/atualização. Solução: a sessão é declarada à
camada de dados no login (`set_actor`, também na criação do primeiro
administrador) e cada operação restrita confere ator ativo e
administrador no banco. Havendo usuários, chamada sem ator ou de
usuário comum é recusada mesmo chamando os métodos diretamente.
Matriz no plano: comum opera clientes/veículos (criar/editar),
agenda, OS, orçamentos e registro de pagamento; catálogo/preços/
estoque, exclusões, estorno, reabertura/cancelamento de OS,
configurações, usuários, backup/restauração e Começar do zero são
só do administrador. Demonstração não restaura backup nem aplica
atualização. Enquanto não há usuários (primeira abertura, demo,
banco anterior ao login), as operações seguem permitidas para não
travar a implantação.

### Integridade financeira

Causa: pagamento só integral, sem estorno, data futura aceita, conta
de R$ 0,00 gerada, resumos somando valor cheio. Solução: tabela
`payments` com lançamentos (valor, data, forma, estorno sem apagar);
saldo derivado e status `aberto`/`parcial`/`pago`/`cancelado`;
pagamento parcial e quitação do saldo; valor acima do saldo e data
futura recusados; estorno só de administrador, com registro em
`audit_log` e recálculo de saldo/status; entrega de OS com total
zero não gera conta; entrega repetida não duplica cobrança
(idempotência + índice único por OS quando a base legada permite;
conta cancelada de reabertura é reaproveitada, nunca duplicada);
resumos do financeiro, painel, relatórios e total gasto do cliente
somam pagamentos ativos e saldos em aberto. Tela do financeiro
mostra saldo, status Parcial, campo de valor do pagamento e botão
de estorno do último pagamento. Contas a pagar não existem no
sistema atual — registrado como pendência, sem módulo novo nesta
fase.

### Agenda e exclusões

Conflito de agenda considera agendamento com check-in e compara
responsável sem acento/caixa; cancelamento só de agendamento
agendado (check-in não cancela, repetir é idempotente) e horário
cancelado é liberado; check-in repetido devolve a mesma OS.
Exclusão de veículo considera orçamentos (erro claro, sem erro cru
de chave estrangeira); peça usada em OS é desativada preservando o
histórico e a devolução de estoque; exclusões só de administrador;
vínculos agendamento/orçamento/OS e serviço do agendamento são
validados na criação. Nenhuma exclusão deixa registro órfão
(`foreign_key_check` limpo nos testes).

## Arquivos alterados

- `c4_auto_center/database.py` — regras A2/A3/A8, financeiro,
  agenda/exclusões, migrações aditivas, livro de movimentações,
  pagamentos e `audit_log`.
- `c4_auto_center/utils.py` — parsers recusam infinito/não-número;
  `parse_stock` fracionado.
- `c4_auto_center/app.py` — sessão declarada à camada de dados,
  demo sem restauração/atualização, estoque fracionado nas telas,
  financeiro com saldo/parcial/valor/estorno. Sem reformulação
  visual.
- `c4_auto_center/reports.py` — faturamento por pagamentos ativos,
  contas a receber por saldo, estoque fracionado valorizado.
- `tests/test_fase2_integridade.py` — 15 testes novos.
- `docs/PLANO_FASE2_C4.md` e `docs/RELATORIO_FASE2_C4.md` — plano e
  este relatório.

## Migrações realizadas

Aditivas e idempotentes na abertura do banco, sem apagar dados:
tabelas novas `payments`, `stock_movements` e `audit_log`; coluna
`parts.active`; estoque passa a aceitar fração (valores inteiros
legados preservados); backfill de lançamento de pagamento para
contas legadas já pagas; índice único parcial de cobrança por OS
quando não há duplicidade legada. Backup anterior à Fase 2 (sem as
tabelas novas) continua restaurável: a validação da Fase 1 aceita
as tabelas novas ausentes e a preparação as cria — coberto por
teste. Transações atômicas da Fase 1 preservadas em todas as
operações compostas novas.

## Testes executados e resultados

- Suíte completa na pasta do projeto: **89 testes executados, 88
  aprovados, 1 pulado** (cruzamento com o gerador, ausente do pacote
  do cliente), nenhuma falha — incluindo os 15 testes da Fase 1 e
  os 15 novos da Fase 2 (estoque inteiro/fracionado, baixa e
  devolução fracionadas, sondagem original do A2, bloqueio de OS
  entregue, reabertura com/sem pagamento, cancelamento devolvendo
  estoque, orçamento aprovado imutável, aprovação recusada/vencida
  e reabertura, pagamento parcial/quitação/estorno/duplicidade,
  total zero sem conta, backfill legado, usuário comum e chamada
  sem ator recusados na camada de dados, conflito com check-in,
  cancelamento de agendamento, exclusões com dependentes,
  integridade do histórico e restauração de backup pré-Fase 2).
- Nenhum teste anterior removido ou enfraquecido.
- Smoke da GUI em display virtual (Xvfb) com banco de demonstração:
  as 10 páginas abrem e atualizam sem erro. Não executado: Windows
  real e clique manual nas telas alteradas.

## Problemas não resolvidos e riscos remanescentes

- **A4** ativação transplantável, **A5** repositório público, **A6**
  build de clone limpo sem `assets` e **A7** gerador/chave em zip
  sem senha seguem pendentes, fora do escopo desta fase.
- Médios/baixos fora do escopo seguem abertos (login sem limite de
  tentativas, senha mínima, LGPD/backup sem criptografia,
  instalador sem assinatura, sem instalador da versão atual etc.).
- Contas a pagar não existem no sistema; se o produto passar a
  prometer isso, é funcionalidade nova a planejar.
- A permissão da camada de dados confia no ator declarado pela
  sessão após o login; quem tem acesso ao arquivo do banco ou ao
  código-fonte continua fora do modelo de proteção (como já
  registrado para login/licença).
- Quantidades têm precisão de 0,001; frações menores são recusadas
  com mensagem clara em vez de arredondadas em silêncio.
