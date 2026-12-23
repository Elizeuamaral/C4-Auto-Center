# C4 Auto Center — Relatório da Fase 3R2: Correções Finais de Proteção

Data: 23/12/2026. Base: `feature/c4-fase3r-correcao-seguranca`,
commit `b092a0b209b8e226eb729362c81202f1bc16d1b9`, confirmado no
GitHub e com a suíte cumulativa aprovada antes de alterar
(126 executados, 125 aprovados, 1 ignorado). Branch:
`feature/c4-fase3r2-protecao-final`. Fase 4 não iniciada; após a
publicação, aguarda-se nova auditoria independente.

## Correção 1 — DPAPI (`c4_auto_center/license.py`)

Problema: quando `protect()` (DPAPI no Windows) falhava, `_persist()`
gravava o estado em texto simples com checksum em arquivo, registro e
espelho no banco, rebaixando a proteção em silêncio; `sync_db_mirror()`
engolia qualquer erro.

Correção:

- Nova `LicenseProtectionError` (subclasse de `ValidationError`).
  `_encode_state_text()` a levanta quando há protetor habilitado e a
  proteção falha ou devolve vazio — nunca devolve texto simples para
  gravar nesse caso. Sem protetor (fora do Windows) o texto com
  checksum segue sendo o formato definido para o ambiente.
- `_persist()` codifica antes de tocar em qualquer espelho: falha de
  proteção não sobrescreve arquivo, registro nem banco; o estado
  anterior permanece íntegro. Falha de gravação do arquivo remove o
  temporário, levanta erro claro e não atualiza os demais espelhos.
- Na abertura, `_touch()` registra a falha em `persist_error`
  (exposto em `status()` e avisado no menu lateral) sem derrubar o
  sistema nem perder a licença; a próxima gravação bem-sucedida limpa
  o erro. Ações explícitas (`activate()`, `prepare_transfer()`,
  `sync_db_mirror()`) propagam o erro claro e desfazem a mutação em
  memória: ativação/transferência não gravada protegida não é dada
  como concluída.
- Compatibilidade: estados legados em texto continuam lidos; a
  migração para o estado protegido só acontece quando a proteção
  funciona, sem sobrescrever o legado em caso de falha.

## Correção 2 — Âncora da auditoria (`c4_auto_center/database.py`)

Problema: `verify_audit_log()` considerava `sem_ancora` compatível
com `ok=True` e a abertura recriava a âncora ausente, encobrindo
apagamento/adulteração.

Correção:

- Marcador persistente `settings.audit_anchor_initialized` registra
  que a âncora já foi criada para o banco; banco da Fase 3R (com
  tabela `sessions`, anterior ao marcador) também é reconhecido como
  "âncora deveria existir".
- Estados diferenciados em `verify_audit_log()`: `confere`,
  `diverge`, `ausente`, `invalida` e `erro_gravacao` — todos, exceto
  `confere`, com `ok=False`. `sem_ancora` só resta para banco em
  memória, onde âncora não se aplica.
- Migração legítima: banco novo/legado sem âncora ancora a ponta
  atual na primeira inicialização se a cadeia conferir e grava o
  marcador; banco 3R com âncora presente adota o marcador sem
  tocá-la. Âncora ausente ou ilegível nunca é recriada/sobrescrita
  automaticamente — nem na abertura, nem em commit comum, nem quando
  some durante o uso.
- Falha de gravação da âncora não é ignorada: em gravação explícita
  (migração/restauração/recuperação) levanta erro claro; após commit
  comum fica registrada como `erro_gravacao` com pendência mantida e
  nova tentativa no próximo commit.
- Recuperação legítima rastreável: `recover_audit_anchor(motivo)`,
  só administrador autenticado, motivo obrigatório, cadeia interna
  íntegra exigida; registra a recuperação na própria trilha antes de
  regravar a âncora, sem apagar registro algum. Restauração de backup
  pelo administrador continua regenerando a âncora como ação
  registrada. Procedimento operacional: confirmar que o apagamento
  foi legítimo (ex.: limpeza da pasta), entrar como administrador,
  chamar a recuperação com o motivo e conferir
  `verify_audit_log()` = `confere`; se a cadeia estiver quebrada,
  não recuperar — investigar ou restaurar backup.

## Migrações e compatibilidade

- Banco: apenas a chave de marcador em `settings`, criada na
  inicialização/primeira gravação da âncora; nenhum registro removido
  ou reescrito. Backups anteriores restauram normalmente.
- Licença: nenhum formato novo; estados v1/v2/v3 e protegido DPAPI
  continuam lidos como antes.

## Testes

Novo `tests/test_fase3r2_protecao.py` (16 testes): falha de proteção
sem gravar texto simples e com recuperação posterior, ativação e
transferência com proteção falhando (erro claro e desfazimento),
falha de gravação do arquivo, `sync_db_mirror` falhando sem tocar o
espelho antigo, funcionamento sem DPAPI, migração de estado legado;
e os sete cenários da âncora (legado na 1ª inicialização, válida,
apagada após inicialização sem recriação automática, modificada/
ilegível, falha de gravação com nova tentativa, reconstrução da
cadeia, recuperação legítima sem apagar registros), além de
recuperação recusada com cadeia quebrada e banco em memória.

Suíte cumulativa completa (Fases 1, 2, 3, 3R e 3R2) executada na
pasta: **142 executados, 141 aprovados, 0 falhos, 1 ignorado**
(cruzamento com o gerador, ausente do pacote do cliente por desenho).
Nenhum teste anterior removido ou enfraquecido. Não executado:
Windows real com DPAPI de verdade (proteção simulada por protetor
injetado equivalente, como nas fases anteriores) e clique manual na
interface.

## Limitações e riscos restantes

- Offline continua sem revogação/contagem global; quem edita o
  código-fonte remove a trava; mesmo usuário do Windows pode
  proteger estado forjado com DPAPI; datas do teste são dados locais
  não assinados. Não se afirma impossibilidade de adulteração.
- Âncora: quem escreve no banco **e** na âncora pode reconstruir os
  dois; ela detecta divergência, não é assinatura.
- Banco e backup sem criptografia própria.
- Pendências fora do escopo: cifrar o material do gerador com senha
  do proprietário e backup em dois lugares, autorizar tornar o
  repositório privado, A6 (build sem `assets`), certificado do
  instalador, contas a pagar e demais médios/baixos.

## Árvore de arquivos alterados

- `c4_auto_center/license.py` — erro de proteção, persistência tudo
  protegido ou nada novo, desfazimento em ativar/transferir.
- `c4_auto_center/database.py` — marcador, estados da âncora,
  verificação estrita e recuperação rastreável.
- `c4_auto_center/app.py` — aviso de `persist_error` no menu lateral.
- `tests/test_fase3r2_protecao.py` — novo, 16 testes.
- `docs/PLANO_FASE3R2_C4.md` — novo.
- `docs/RELATORIO_FASE3R2_C4.md` — novo (este relatório).

Fora do commit, preservados: `.bat` com diferença de CRLF, `assets/`
e `docs/AUDITORIA_PRE_COMERCIAL_C4.md` não rastreados.
