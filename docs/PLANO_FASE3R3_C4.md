# C4 Auto Center — Plano da Fase 3R3: Correções Finais de Integridade

Data: 23/12/2026. Origem: `feature/c4-fase3r2-protecao-final`,
commit-base obrigatório
`021dcfd7bcd6de2d0c157b1e9fe280f68f0abaf7`, confirmado no GitHub e
com a suíte cumulativa aprovada antes de alterar (142 executados,
141 aprovados, 1 ignorado — cruzamento gerador→app, que exige a
ferramenta do vendedor fora do pacote do cliente).
Branch de trabalho: `feature/c4-fase3r3-integridade-final`, criada na
pasta atual, sem clone/cópia, sem tocar na `main`, sem merge e sem
iniciar a Fase 4. Não se declara a Fase 3 aprovada: a aprovação
depende de nova auditoria independente após esta rodada.

## Problemas identificados

1. **Restauração e âncora** (`database.py`, `restore_from()`): o bloco
   final que apaga sessões, registra `restaurar_backup` na trilha,
   confirma a transação e regrava a âncora externa estava dentro de
   `except Exception: pass`. Falha em qualquer dessas etapas era
   engolida e a restauração era devolvida como concluída, mesmo com
   trilha/âncora inválidas.
2. **Espelhos da licença** (`license.py`, `_persist()` /
   `sync_db_mirror()`): a falha de gravação no Registro do Windows era
   engolida (`except Exception: pass` em `_persist()` e no próprio
   `_WindowsRegistryStore.write()`); a falha do espelho no banco
   subia, mas sem registrar `persist_error` nem indicar quais
   espelhos já tinham sido atualizados (divergência parcial sem
   estratégia de recuperação declarada).

## Correção 1 — Restauração e âncora de auditoria

- O bloco final da restauração deixa de engolir exceções: apagar
  sessões, registrar a ação e marcar a pendência acontecem numa
  transação; a âncora é regravada com `raise_on_error=True` e a
  trilha é verificada (`verify_audit_log()["ok"]`) antes de a
  restauração ser apresentada como concluída.
- Pendência persistente `settings.audit_anchor_pending`:
  - `restauracao`: gravada na mesma transação do registro da
    restauração e limpa somente depois que a âncora é regravada e a
    verificação confere. Enquanto existir, `verify_audit_log()`
    reporta `anchor_status="pendente"` com `ok=False` — inclusive na
    próxima abertura — e commit comum não regrava a âncora por cima
    (não encobre a pendência). Só o procedimento administrativo
    autorizado (`recover_audit_anchor(motivo)`, administrador
    autenticado, motivo obrigatório, cadeia íntegra) ou uma nova
    restauração completa a resolvem.
  - `gravacao`: falha de gravação da âncora após commit comum também
    passa a persistir, para a próxima abertura não apresentar a
    trilha como íntegra; a nova tentativa no próximo commit continua
    permitida e o sucesso limpa a pendência.
- Se o banco já foi restaurado e o registro/âncora falhar: os dados
  restaurados e a cópia de segurança anterior são preservados, os
  registros de auditoria não são apagados, a pendência fica sinalizada
  e sobe `RestoreAuditPendingError` (subclasse de `ValidationError`,
  com o caminho da cópia de segurança) — nunca "restaurado com
  sucesso" nem "integridade confirmada". A interface, nesse caso,
  atualiza a tela, volta ao login e mostra o aviso de pendência.
- Âncora ausente/inválida continua sem reconstrução automática fora
  do procedimento administrativo (Fase 3R2 preservada).

## Correção 2 — Consistência dos espelhos da licença

- Nenhuma falha de espelho é silenciosa: `_persist()` tenta arquivo,
  Registro e banco (arquivo primeiro; se ele falhar, os demais não são
  tocados, preservando o estado anterior — comportamento da 3R2),
  coleta as falhas por espelho, registra em `mirror_errors` /
  `persist_error` (expostos em `status()`) e levanta
  `LicenseMirrorError` indicando espelhos atualizados e com falha.
- `_WindowsRegistryStore.write()` propaga a falha em vez de engoli-la.
- `sync_db_mirror()` registra/limpa o erro do espelho do banco em
  `mirror_errors`/`persist_error` sem esconder falhas dos outros
  espelhos.
- Divergência parcial: o estado em memória (assinado pelo vendedor
  quando ativado) é a referência; a próxima gravação bem-sucedida
  regrava todos os espelhos e realinha. Na abertura, a fusão
  conservadora existente (ativado verificado primeiro, teste mais
  antigo, arquivo > registro > banco) continua valendo. Ativação/
  transferência com atualização parcial não é dada como concluída
  (erro sobe para a tela) e não desfaz em memória um estado que já
  chegou a algum espelho; sem nenhum espelho atualizado, a mutação é
  desfeita como na 3R2.
- Nunca substituir estado protegido por desprotegido (3R2 mantida);
  estados legados continuam lidos; sem DPAPI o texto com checksum
  segue o formato definido.

## Testes

Novo `tests/test_fase3r3_integridade.py`:

- Restauração normal; falha ao registrar a ação; falha na gravação da
  âncora; preservação da cópia de segurança; reabertura após falha
  (pendência visível, trilha não íntegra); verificação após
  recuperação administrativa.
- Falha no arquivo, no Registro e no espelho SQLite da licença;
  falha após atualização parcial; recuperação após restabelecimento;
  preservação do estado anterior; sem fallback para texto simples com
  DPAPI habilitado.

Suíte cumulativa completa (Fases 1, 2, 3, 3R, 3R2 e 3R3) executada na
pasta, sem remover/enfraquecer testes. Homologação em Windows real
documentada separadamente no relatório, sem apresentar simulado como
substituto.

## Publicação

Commit `C4-FASE3R3-INTEGRIDADE-FINAL` somente na branch
`feature/c4-fase3r3-integridade-final`, com leitura de volta no
GitHub (topo, pai `021dcfd…`, arquivos exatos) e `main` intacta.
