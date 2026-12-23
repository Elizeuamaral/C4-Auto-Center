# C4 Auto Center — Relatório da Fase 1: Proteção dos Dados

Data: 22/12/2026. Atualização documental: 23/12/2026 (publicação no GitHub e resultado da auditoria independente; nenhum código alterado). Versão do sistema: 0.6.0 (sem alteração de número de versão).
Identificação do conjunto de alterações: **C4-FASE1-PROTECAO-DADOS**.
Escopo executado: somente C1 (restauração de backup) e A1 (transações atômicas) da auditoria pré-comercial. Nenhum outro achado foi corrigido nesta fase e a Fase 2 não foi iniciada.

## Resultado

- Nenhum backup inválido substitui o banco atual: o arquivo é validado inteiro numa cópia temporária antes de qualquer troca, e a base anterior ganha cópia de segurança automática preservada.
- Nenhuma operação composta deixa gravações parciais: aprovar orçamento, check-in, entregar OS, baixar/devolver peça, excluir cliente e Começar do zero concluem integralmente ou revertem integralmente, e repetir depois da falha não duplica OS, cobrança nem movimentação de estoque.

## Arquivos modificados e criados

- Modificado: `c4_auto_center/database.py` (único arquivo de código alterado).
- Criado: `tests/test_fase1_protecao_dados.py` (15 testes novos; nenhum teste existente foi removido ou alterado).
- Criado: `docs/RELATORIO_FASE1_C4.md` (este relatório).
- Gerado fora do projeto: `C4-Auto-Center-RELATORIO-FASE1.pdf` (versão em PDF deste relatório).
- Nenhuma tela foi alterada. Nenhum instalador, zip de cliente ou pacote de atualização foi gerado. A Fase 1 foi publicada no GitHub na branch `feature/c4-fase1-protecao-dados` (ver "Situação do Git").

## C1 — Restauração de backup

### Causa do defeito

`restore_from` conferia apenas a existência de 4 tabelas e copiava o arquivo selecionado por cima do banco real com `shutil.copyfile`, sem guardar a base anterior. Um backup falso ou corrompido que passasse nessa checagem destruía a base da oficina antes de qualquer erro aparecer.

### Solução implementada

Métodos: `restore_from` (reescrito), `_validate_backup_file`, `_reopen`, `_safety_backup_path` e `_move_sidecars_aside`, todos em `c4_auto_center/database.py`.

1. O arquivo selecionado é copiado para um arquivo temporário na mesma pasta do banco, usando a API de backup do SQLite (`Connection.backup`), em modo somente leitura: o arquivo do usuário não é alterado e conteúdo em WAL é lido corretamente.
2. A cópia temporária é validada inteira, sem tocar na base atual: assinatura de arquivo SQLite, `PRAGMA integrity_check`, `PRAGMA foreign_key_check`, versão do banco (`user_version`), codificação UTF-8, todas as tabelas obrigatórias, todas as colunas com tipos compatíveis, chaves primárias, chaves estrangeiras declaradas, índices únicos de placa e de usuário, e leitura real de cada tabela.
3. A cópia é preparada (tabelas novas criadas, como `users` em backup antigo) e validada de novo, ainda sem tocar na base atual.
4. É criada uma cópia de segurança automática do banco atual ao lado dele, com nome datado no formato `c4_auto_center-antes-da-restauracao-AAAAMMDD-HHMMSS.db`, nunca sobrescrevendo cópias anteriores. Se essa cópia não puder ser criada e validada, a restauração é cancelada com a base intacta.
5. A troca do arquivo é feita com `os.replace`, atômica na mesma pasta. Arquivos auxiliares `-wal`, `-shm` e `-journal`, se existirem, são preservados ao lado da cópia de segurança em vez de serem interpretados junto do arquivo novo.
6. O sistema reabre o banco restaurado e confere integridade, chaves estrangeiras e estrutura. Se qualquer etapa depois da troca falhar, a base anterior é recuperada automaticamente a partir da cópia de segurança e o erro é mostrado com o caminho dela. Se até a recuperação falhar, a mensagem informa onde a cópia de segurança está preservada.
7. Todas as conexões são fechadas em qualquer caminho, inclusive em erro. Restaurar o próprio banco atual é recusado com mensagem clara. O método devolve o caminho da cópia de segurança criada.

### Regra de versão aceita

- Backup com todas as tabelas atuais: aceito.
- Backup anterior à v0.6.0, sem a tabela `users`: continua aceito, como antes. A tabela é criada na preparação da cópia e o sistema pede a criação do usuário administrador, mantendo os dados restaurados.
- Se a tabela `users` existir, ela precisa estar completa; tabela parcial é rejeitada.
- O sistema nunca gravou `PRAGMA user_version`, portanto todo backup legítimo tem valor 0. Arquivo com valor diferente é tratado como banco de versão mais nova ou incompatível e rejeitado sem tocar na base atual.
- Tabelas e colunas extras não são motivo de rejeição; o que falta ou está com tipo incompatível é.

## A1 — Transações atômicas

### Causa do defeito

Cada método fazia seu próprio `commit`, inclusive métodos chamados por outros: `create_service_order` e `add_os_item` confirmavam gravações dentro de `approve_quote` e `checkin_appointment`. Falha entre gravações deixava estado parcial confirmado, e a nova tentativa duplicava OS e cobrança. No Começar do zero, o `PRAGMA foreign_keys = ON` do `finally` era executado com transação aberta, onde o SQLite o ignora, e a sessão seguia com as chaves estrangeiras desligadas.

### Solução implementada

Métodos novos: `_atomic` (contexto de transação) e `_commit` (confirmação condicionada), em `c4_auto_center/database.py`.

- `_atomic` abre `BEGIN IMMEDIATE` na operação de fora e só confirma no fim; qualquer exceção desfaz tudo com rollback. Operação composta chamada por dentro de outra usa `SAVEPOINT`: se a de dentro falhar, só ela é desfeita e a de fora decide.
- Todos os `commit` internos passaram a usar `_commit`, que não confirma nada enquanto uma operação composta está em andamento. Quem confirma é a operação de fora, uma única vez.
- Transação esquecida por gravação simples que falhou no meio é descartada antes de abrir a operação composta, para não ser confirmada junto com ela.
- Operações envolvidas: `approve_quote`, `checkin_appointment`, `deliver_service_order`, `add_os_item`, `remove_os_item`, `delete_client`, `create_service_order` e `reset_data` (Começar do zero). As implementações originais foram mantidas como métodos internos chamados pelos públicos transacionais, sem mudança de comportamento visível além de atomicidade e idempotência.
- No Começar do zero, `PRAGMA foreign_keys` é desligado antes de abrir a transação e religado depois que ela termina, confirmada ou revertida. Falha no meio não apaga nada pela metade e a sessão não segue com FK desligadas.
- Idempotência preservada e reforçada: como a falha reverte tudo, repetir aprovar, check-in ou entregar depois do erro executa uma única vez; repetir depois do sucesso continua devolvendo o registro já criado, sem duplicar.

## Testes executados

Testes novos em `tests/test_fase1_protecao_dados.py`: 15 testes, todos aprovados. A falha no meio de cada operação é simulada com gatilho do próprio SQLite (`RAISE(ABORT)`) na última gravação, reproduzindo o erro que o banco devolveria numa falha real entre gravações. Em cada cenário foi conferido que a base anterior permaneceu íntegra (dados, contagens, `integrity_check`, `foreign_key_check`, FK ligadas, nenhuma transação aberta) e que repetir a operação não duplicou nada.

- Backup válido restaura e preserva a cópia de segurança com a base anterior.
- Backup corrompido (lixo, arquivo vazio e backup truncado) não toca na base atual.
- Backup com tabelas ausentes é rejeitado.
- Backup com estrutura incompatível (as 4 tabelas antigas com schema errado, sondagem da auditoria) é rejeitado sem destruir a base.
- Backup com registro órfão (violação de chave estrangeira) é rejeitado.
- Backup antigo sem tabela `users` continua restaurável e pede o administrador.
- Falha simulada na troca do arquivo mantém a base atual utilizável.
- Falha simulada depois da troca recupera automaticamente a base anterior.
- Restaurar o próprio banco atual é recusado.
- Falha na aprovação do orçamento não deixa OS parcial e reaprovando gera uma única OS.
- Falha no check-in não deixa OS parcial e o novo check-in gera uma única OS.
- Falha na entrega da OS não deixa cobrança órfã e a nova entrega gera uma única conta.
- Falha na baixa de peça não vaza estoque; falha ao remover item não devolve estoque sem o item sair.
- Falha na exclusão de cliente mantém cliente e veículo.
- Falha no Começar do zero mantém a base inteira e as chaves estrangeiras ligadas.

Suíte completa: **74 testes executados, 73 aprovados, 1 pulado, nenhuma falha**. O teste pulado é o cruzamento com a ferramenta do gerador, ausente do pacote do cliente. Antes da fase eram 59 testes; nenhum foi removido. Compilação de todos os módulos conferida. Sondagem adicional manual: restauração de backup em pasta com espaço e acento e com conteúdo em WAL funcionou, com cópia de segurança criada.

Não executado: queda de energia real, Windows real e duas instâncias simultâneas escrevendo — o ambiente desta fase é Linux e essas provas dependem da máquina de teste. As assinaturas da camada de dados não mudaram (`restore_from` apenas passou a devolver o caminho da cópia de segurança, que a tela ignora), portanto não houve alteração de tela a conferir.

## Riscos remanescentes

- Os demais achados altos da auditoria pré-comercial continuam **pendentes**, fora do escopo desta fase e aguardando autorização para as próximas fases:

  - **A2 — Estoque fracionado vaza: cobra a fração, baixa o inteiro truncado.** Pendente.
  - **A3 — OS entregue e orçamento aprovado continuam editáveis; financeiro diverge.** Pendente.
  - **A4 — Ativação é transplantável: copiar o arquivo de licença ativa outro computador.** Pendente.
  - **A5 — Repositório público expõe o produto inteiro.** Pendente.
  - **A6 — Build a partir de clone limpo quebra: falta a pasta `assets` no repositório.** Pendente.
  - **A7 — Gerador e chave privada em zip sem senha, junto dos pacotes do cliente.** Pendente.
  - **A8 — Permissão de administrador existe só no menu e no CRUD de usuários.** Pendente.

  Também seguem abertos os achados médios e baixos da auditoria.
- A cópia de segurança automática fica na mesma pasta do banco: protege contra restauração errada e falha na troca, mas não contra perda do disco. Backup externo continua necessário, como já orientado.
- Cópias de segurança antigas são preservadas e se acumulam na pasta de dados; não há limpeza automática nesta fase, por decisão de não apagar nada sem regra aprovada.
- Backup continua sem senha/criptografia (achado médio da auditoria, fora do escopo).
- Uma segunda instância do sistema escrevendo ao mesmo tempo pode receber erro de banco ocupado; a transação com `BEGIN IMMEDIATE` reduz a janela, mas trava de instância única é outro achado, fora do escopo.

## Situação do Git

A Fase 1 foi **publicada no GitHub** para auditoria independente, na branch **`feature/c4-fase1-protecao-dados`**, no commit **`dab018f367158aa26ffffdeb113236dab9578a16`** (mensagem `C4-FASE1-PROTECAO-DADOS`), tendo como pai a `main` da v0.6.0 (`f885813a9cede4676b4e03d646f69aa2b72c6cf3`). O commit contém somente três arquivos: `c4_auto_center/database.py`, `tests/test_fase1_protecao_dados.py` e este relatório. A `main` não foi modificada; não houve merge nem pull request. O Git foi inicializado na própria pasta do projeto, sem clone ou cópia, e os arquivos não rastreados (`docs/AUDITORIA_PRE_COMERCIAL_C4.md` e `assets/`) foram preservados fora do commit.

**Auditoria independente:** a implementação da Fase 1 foi **aprovada com ressalvas** pela auditoria independente, conforme informado por Elizeu em 23/12/2026. As ressalvas não alteram o escopo já executado (somente C1 e A1); os achados A2, A3, A4, A5, A6, A7 e A8 permanecem pendentes, listados em "Riscos remanescentes", assim como os médios e baixos. A Fase 2 não foi iniciada e aguarda autorização.
