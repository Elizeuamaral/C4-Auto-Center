# C4 Auto Center — Relatório da Fase 3R3: Correções Finais de Integridade

Data: 23/12/2026. Origem: `feature/c4-fase3r2-protecao-final`,
commit-base `021dcfd7bcd6de2d0c157b1e9fe280f68f0abaf7`, confirmado no
GitHub e com a suíte cumulativa aprovada antes de alterar
(142 executados, 141 aprovados, 1 ignorado). Branch:
`feature/c4-fase3r3-integridade-final`. Fase 4 não iniciada e a
Fase 3 **não** é declarada aprovada: a aprovação depende de nova
auditoria independente após esta rodada.

## Problemas encontrados

1. **Restauração e âncora** (`database.py`): o bloco final de
   `restore_from()` — apagar sessões, registrar `restaurar_backup`,
   confirmar e regravar a âncora externa — estava sob
   `except Exception: pass`. Falha em qualquer etapa era engolida e a
   restauração voltava como concluída, mesmo com trilha/âncora
   inválidas.
2. **Espelhos da licença** (`license.py`): a gravação no Registro do
   Windows engolia qualquer falha (em `_persist()` e no próprio
   `_WindowsRegistryStore.write()`); a falha do espelho no banco
   subia sem registrar `persist_error` nem indicar a divergência
   parcial entre arquivo, Registro e SQLite.

## Correções implementadas

### 1. Restauração e âncora de auditoria

- Nenhuma exceção do bloco final é engolida. Apagar sessões,
  registrar a ação e marcar a pendência acontecem numa transação; a
  âncora é regravada com `raise_on_error=True` e
  `verify_audit_log()["ok"]` é exigido antes de devolver sucesso.
- Pendência persistente `settings.audit_anchor_pending`:
  - `restauracao`: gravada na mesma transação do registro e limpa
    só após âncora gravada e verificação conferida. Enquanto
    existir, `verify_audit_log()` reporta
    `anchor_status="pendente"`, `ok=False` — inclusive na próxima
    abertura — e commit comum não regrava a âncora por cima. Só o
    procedimento administrativo autorizado
    (`recover_audit_anchor(motivo)`: administrador autenticado,
    motivo obrigatório, cadeia íntegra, registro na própria trilha)
    ou nova restauração completa resolvem. Âncora ausente/inválida
    continua sem reconstrução automática (3R2 preservada).
  - `gravacao`: falha de gravação da âncora após commit comum também
    persiste (`anchor_status="erro_gravacao"`, `ok=False`), para a
    próxima abertura não apresentar a trilha como íntegra; a nova
    tentativa no próximo commit segue permitida e o sucesso limpa.
- Banco já restaurado com registro/âncora falhando: dados restaurados,
  cópia de segurança anterior e registros de auditoria preservados;
  sessões do backup não ressuscitam; sobe
  `RestoreAuditPendingError` com o caminho da cópia de segurança,
  sem declarar restauração concluída nem integridade confirmada. A
  interface atualiza a tela, volta ao login e mostra o aviso de
  pendência em vez da mensagem de sucesso.

### 2. Consistência dos espelhos da licença

- `_WindowsRegistryStore.write()` propaga a falha.
- `_persist()` tenta arquivo, Registro e banco (arquivo primeiro; se
  ele falhar, os demais não são tocados e o estado anterior fica
  preservado), coleta falhas por espelho em `mirror_errors`,
  expõe `persist_error`/`mirror_errors` em `status()` e levanta
  `LicenseMirrorError` com espelhos atualizados e com falha. A
  interface não informa operação concluída quando a persistência
  obrigatória falha.
- `sync_db_mirror()` registra/limpa o erro do espelho do banco sem
  esconder falhas dos outros espelhos. Leituras de espelho com erro
  também ficam registradas.
- Recuperação de divergência: o estado em memória (assinado pelo
  vendedor quando ativado) é a referência; a próxima gravação
  bem-sucedida regrava todos os espelhos e realinha. Na abertura vale
  a fusão conservadora existente (ativado verificado primeiro, teste
  mais antigo, arquivo > registro > banco). Ativação/transferência
  com atualização parcial mantém o estado em memória com o erro
  exposto; sem nenhum espelho atualizado, a mutação é desfeita.
- Nunca substituir estado protegido por desprotegido (3R2 mantida);
  estados legados continuam lidos; sem DPAPI, texto com checksum
  segue o formato definido.

## Arquivos modificados

- `c4_auto_center/database.py`
- `c4_auto_center/license.py`
- `c4_auto_center/app.py` (aviso de pendência na restauração)
- `tests/test_fase3r3_integridade.py` (novo, 8 testes)
- `docs/PLANO_FASE3R3_C4.md` (novo)
- `docs/RELATORIO_FASE3R3_C4.md` (novo)

Fora do commit e preservados: `.bat` com diferença de CRLF,
`assets/` e `docs/AUDITORIA_PRE_COMERCIAL_C4.md` não rastreados.

## Testes executados e resultados

Suíte cumulativa completa (Fases 1, 2, 3, 3R, 3R2 e 3R3), executada
na pasta antes e depois das alterações:

- Antes: 142 executados, 141 aprovados, 0 falhos, 1 ignorado.
- Depois: **150 executados, 149 aprovados, 0 falhos, 1 ignorado**.
- Ignorado: cruzamento gerador→app, que exige a ferramenta do
  vendedor (chave privada) fora do pacote do cliente por desenho;
  não foi executado e não é apresentado como executado.
- Nenhum teste anterior removido, enfraquecido ou substituído.

Testes novos cobrem: restauração normal; falha ao registrar a ação
(gatilho no banco restaurado); falha na gravação da âncora;
preservação da cópia de segurança e dos dados restaurados; reabertura
após falha com pendência visível e âncora não regravada; commit comum
sem encobrir a pendência; verificação íntegra após recuperação
administrativa; falha nos espelhos arquivo, Registro e SQLite; falha
após atualização parcial; recuperação após restabelecimento;
preservação do estado anterior; ausência de fallback para texto
simples com DPAPI habilitado.

## Limitações restantes

- Offline sem revogação/contagem global; quem edita o código-fonte
  remove a trava; mesmo usuário do Windows pode proteger estado
  forjado com DPAPI; quem escreve no banco **e** na âncora pode
  reconstruir os dois (a âncora detecta divergência, não é
  assinatura); banco/backup sem criptografia própria.
- Se o registro da restauração e a própria marcação da pendência
  falharem por indisponibilidade total de escrita no banco
  restaurado, a pendência pode não persistir; o erro ainda sobe
  claro na hora e a âncora antiga diverge do banco restaurado na
  verificação.
- Pendências fora do escopo: cifrar o material do gerador com senha
  do proprietário + backup em dois lugares, autorizar tornar o
  repositório privado, A6 (build sem `assets`), certificado do
  instalador, contas a pagar e demais médios/baixos.

## Procedimentos de recuperação

- **Âncora pendente após restauração:** entrar como administrador,
  investigar a causa (espaço/permissões da pasta de dados) e executar
  a recuperação administrativa da âncora informando o motivo; ela
  exige cadeia íntegra, registra a recuperação na trilha e só então
  regrava a âncora. Se a cadeia estiver quebrada, não forçar:
  investigar ou restaurar a cópia de segurança indicada no aviso.
- **Espelho da licença com falha:** corrigir a causa (permissão da
  pasta/Registro, banco ocupado) e reabrir o sistema ou repetir a
  operação; a gravação seguinte regrava todos os espelhos e limpa o
  erro no status. Persistindo, falar com o vendedor sem apagar
  `licenca.json`.

## Testes ainda pendentes em Windows real (homologação)

Não executados neste ambiente e **não** substituídos pelos simulados:

- DPAPI real (proteger/desproteger, outro usuário/computador).
- Persistência e leitura da licença após reinicialização do Windows.
- Falha de permissão na pasta de dados.
- Falha de gravação no Registro do Windows.
- Recuperação após falha de gravação (arquivo, Registro e banco).
- Restauração de backup com âncora válida no Windows.
- Restauração com falha simulada de gravação da âncora no Windows e
  recuperação administrativa em seguida.
