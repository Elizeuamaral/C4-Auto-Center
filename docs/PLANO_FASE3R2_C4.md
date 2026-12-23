# C4 Auto Center — Plano da Fase 3R2: Correções Finais de Proteção

Data: 23/12/2026. Base: branch `feature/c4-fase3r-correcao-seguranca`,
commit `b092a0b209b8e226eb729362c81202f1bc16d1b9` (Fase 3R), suíte
cumulativa confirmada antes de alterar (126 executados, 125 aprovados,
1 pulado). Branch de trabalho: `feature/c4-fase3r2-protecao-final`.
Escopo fechado nos dois achados da auditoria independente da Fase 3R;
Fase 4 não é iniciada nesta execução.

## Correção 1 — DPAPI não pode falhar em silêncio (`license.py`)

Problema: em `_persist()`, se `state_protector.protect()` (DPAPI no
Windows) falhava, o estado era gravado em texto simples com checksum,
sobrescrevendo arquivo, registro e espelho no banco — rebaixando a
proteção sem avisar. `sync_db_mirror()` também engolia qualquer erro.

Desenho:

- `_encode_state_text()` levanta `LicenseProtectionError` (subclasse de
  `ValidationError`, mensagem pronta para a tela) quando há protetor
  habilitado e a proteção falha ou devolve vazio. Sem protetor (fora do
  Windows, arquitetura atual) o texto com checksum continua sendo o
  formato normal — não é fallback, é o desenho fora do DPAPI.
- `_persist()` codifica **antes** de tocar em qualquer espelho: falha
  de proteção não sobrescreve arquivo, registro nem banco, e o estado
  anterior permanece íntegro e legível.
- Falha de gravação do arquivo (disco/permissão) também levanta erro
  claro, remove o temporário e não atualiza registro/banco.
- `_touch()` (abertura do sistema) não derruba o programa nem perde a
  licença: registra o erro em `persist_error` (exposto em `status()`) e
  o estado em memória continua válido; a próxima gravação bem-sucedida
  limpa o erro (recuperação posterior).
- Ações explícitas — `activate()`, `prepare_transfer()` e
  `sync_db_mirror()` — propagam o erro claro para a tela e desfazem a
  mutação em memória: ativação que não pôde ser gravada protegida não é
  dada como concluída, e nada é gravado desprotegido.
- Compatibilidade: estados antigos (v1/v2, texto com checksum) continuam
  lidos e migrados; a migração só regrava se a proteção funcionar.

## Correção 2 — Âncora da auditoria ausente é falha (`database.py`)

Problema: `verify_audit_log()` tratava `sem_ancora` como compatível
com `ok=True` e `_init_schema()` recriava a âncora ausente na abertura,
então apagar a âncora não era detectado e ainda era encoberto.

Desenho:

- Marcador persistente no banco (`settings.audit_anchor_initialized`)
  registra que a âncora já foi criada para este banco. Banco da Fase 3R
  (com tabela `sessions`, anterior ao marcador) também é reconhecido
  como "âncora deveria existir".
- Estados da âncora diferenciados: `confere`, `diverge`, `ausente`
  (deveria existir e sumiu — `ok=False`), `invalida` (arquivo existe
  mas não lê — `ok=False`, não sobrescreve), `erro_gravacao` (gravação
  falhou e está pendente — `ok=False`) e `sem_ancora` só para banco em
  memória, onde âncora não se aplica.
- Migração legítima: banco novo ou legado anterior à âncora (sem
  `sessions`, sem marcador, sem arquivo) ancora a ponta atual na
  primeira inicialização, se a cadeia conferir, e grava o marcador.
  Banco 3R com âncora presente adota o marcador sem tocar na âncora.
- Âncora ausente/inválida **nunca** é reconstruída automaticamente na
  abertura nem em commits comuns.
- Falha de gravação da âncora não é ignorada: em gravação explícita
  (migração, restauração, recuperação) levanta erro claro; após commit
  comum fica registrada (`erro_gravacao`, pendência mantida) e é
  tentada de novo no próximo commit, sem fingir sucesso.
- Recuperação legítima rastreável: `recover_audit_anchor(motivo)`,
  somente administrador autenticado, exige cadeia interna íntegra,
  registra a recuperação na própria trilha com o motivo e só então
  regrava a âncora — sem apagar registro algum. Restauração de backup
  pelo administrador continua regenerando a âncora como ação registrada.
- Limitação mantida e documentada: quem escreve no banco **e** na
  âncora pode reconstruir os dois; a âncora não é assinatura.

## Testes

Novo `tests/test_fase3r2_protecao.py`: falha de proteção simulada
(nada gravado desprotegido, espelhos intactos, erro claro, recuperação
posterior), falha de gravação do arquivo, ativação/transferência com
proteção falhando (desfaz e avisa), funcionamento sem DPAPI; e os sete
cenários da âncora (legado na 1ª inicialização, válida, apagada,
modificada, falha de gravação, reconstrução da cadeia, recuperação
legítima sem apagar registros). Suíte cumulativa completa ao final,
sem remover nem enfraquecer testes anteriores.
