# C4 Auto Center — Plano da Fase 2: Integridade Operacional

Data: 23/12/2026. Base: branch `feature/c4-fase1-protecao-dados`,
commit `019725beb862a94a23297fe598110d2ec2297062` (Fase 1 publicada e
aprovada pela auditoria independente com ressalvas). Branch de
trabalho: `feature/c4-fase2-integridade-operacional`, criada a partir
dessa base, com a suíte completa (74 testes, incluindo os da Fase 1)
executada e aprovada antes de qualquer alteração.

Escopo: A2 (estoque fracionado), A3 (OS entregue/orçamento aprovado
editáveis), A8 (permissões só no menu), integridade financeira
(pagamento parcial/estorno/conciliação) e agenda/exclusões. Fora do
escopo, registrados como pendentes: A4 (ativação transplantável), A5
(repositório público), A6 (build sem `assets`), A7 (gerador sem senha).

## Princípios

- Correções pontuais na camada de dados (`database.py`), sem
  reformulação visual e sem reescrever módulos.
- Transações atômicas da Fase 1 preservadas: toda operação composta
  nova usa o mesmo mecanismo (tudo ou nada, idempotente).
- Compatibilidade com bancos existentes: migrações aditivas e
  idempotentes na abertura (novas tabelas/colunas, backfill), sem
  apagar dados. Backup antigo continua restaurável (validação da
  Fase 1 aceita tabelas novas ausentes e as cria na preparação).

## A2 — Estoque fracionado

Modelo escolhido: fração é caso real (óleo a granel), então o estoque
é quantidade fracionada com precisão de 3 casas decimais
(mili-unidades). Toda quantidade é normalizada com arredondamento
para 3 casas e validada (finita, maior que zero, teto de sanidade);
baixa e devolução usam exatamente a mesma quantidade registrada no
item, sem `int(qty)`. Saldo nunca fica negativo. Cada movimentação
(entrada, ajuste, baixa em OS, devolução, cancelamento de OS) é
registrada em `stock_movements` (livro de movimentações), dentro da
mesma transação da operação. Exibição usa formatação sem zeros
desnecessários (1,5 / 2 / 0,25).

## A3 — Documentos concluídos imutáveis

- OS `entregue` ou `cancelada`: itens, desconto e campos não podem
  ser alterados nem removidos. Correção só por reabertura
  administrativa justificada (administrador, motivo registrado em
  `audit_log`): a OS volta para "Pronto p/ retirada", a conta a
  receber em aberto é cancelada; se já houve pagamento, a reabertura
  é recusada até o estorno. Cancelamento de OS aberta devolve as
  peças ao estoque e registra o motivo.
- Orçamento `aprovado`, `recusado` ou `vencido`: itens, desconto,
  validade e notas imutáveis; status não volta atrás pela edição
  comum. Aprovação só a partir de `rascunho`/`enviado` dentro da
  validade. Reabertura de orçamento recusado/vencido para rascunho
  só por administrador, com motivo em `audit_log`; orçamento
  aprovado/convertido nunca é reaberto nem excluído.
- Desconto não pode superar o subtotal; valor unitário negativo e
  quantidade infinita/não-numérica são recusados nos parsers e na
  camada de dados.

## A8 — Permissões efetivas na camada de dados

A sessão é declarada à camada de dados (`set_actor`); cada operação
restrita confere o ator no banco (ativo e administrador), não só o
menu. Enquanto não há usuários cadastrados (primeira abertura,
demonstração, banco anterior ao login), as operações seguem
permitidas para não travar a implantação; havendo usuários, chamada
sem ator ou de usuário comum em operação restrita é recusada.
Demonstração não restaura backup nem aplica atualização.

Matriz de permissões:

| Operação | Usuário comum | Administrador |
|---|---|---|
| Clientes/veículos: criar e editar | sim | sim |
| Agenda: criar, cancelar, check-in | sim | sim |
| OS: criar, mover, itens, entregar | sim | sim |
| Orçamentos: criar, itens, aprovar | sim | sim |
| Registrar pagamento | sim | sim |
| Serviços/peças: criar e editar catálogo/preços/estoque | não | sim |
| Exclusões (cliente, veículo, peça, serviço, orçamento) | não | sim |
| Estorno de pagamento | não | sim |
| Reabrir OS/orçamento, cancelar OS | não | sim |
| Configurações da oficina | não | sim |
| Usuários e acesso | não | sim |
| Backup, restauração, Começar do zero | não | sim |

Justificativa: o usuário comum opera o dia a dia da oficina
(atendimento, agenda, OS, orçamento, recebimento); preço, estoque,
exclusão, estorno e administração ficam com o dono/administrador,
que é quem responde pelo dinheiro e pela base.

## Integridade financeira

- Nova tabela `payments`: cada recebimento é um lançamento com valor,
  data e forma; a conta a receber tem saldo derivado (valor − pagos
  ativos), status `aberto`/`parcial`/`pago`/`cancelado`.
- Pagamento parcial e quitação; valor maior que o saldo recusado;
  data futura recusada. Estorno marca o lançamento como estornado
  (não apaga), recalcula saldo/status, só administrador.
- Entregar OS de total zero não gera conta; entrega repetida não
  duplica cobrança (idempotência da Fase 1 + índice único por OS
  quando a base legada permite).
- Resumos (financeiro, painel, relatórios, total gasto do cliente)
  somam pagamentos ativos e saldos em aberto, não o valor cheio da
  conta. Contas a pagar não existem no sistema atual: registrado
  como pendência, sem inventar módulo nesta fase.
- Migração: contas legadas já pagas ganham lançamento de pagamento
  equivalente (backfill), preservando valores e datas.

## Agenda e exclusões

- Conflito de agenda considera agendamentos `agendado` e com
  check-in, com responsável comparado sem acento/caixa.
- Cancelamento só de agendamento `agendado` (check-in feito não
  cancela; cancelar de novo é idempotente). Check-in repetido
  devolve a mesma OS.
- Exclusão de veículo considera orçamentos; peça usada em OS é
  desativada (histórico preservado), não excluída; exclusões são
  só de administrador e nenhuma deixa registro órfão.
- Vínculos agendamento/orçamento/OS validados na criação.

## Testes e publicação

Testes novos em `tests/test_fase2_integridade.py` cobrindo os
cenários obrigatórios, sem remover nem enfraquecer testes
anteriores. Suíte completa executada na pasta. Publicação somente
da branch `feature/c4-fase2-integridade-operacional`, commit
`C4-FASE2-INTEGRIDADE-OPERACIONAL`, sem merge e sem tocar na
`main`.
