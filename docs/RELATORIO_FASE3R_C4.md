# C4 Auto Center — Relatório da Fase 3R: Correções de Segurança e Licenciamento

Data: 23/12/2026. Base: `feature/c4-fase3-seguranca-licenciamento`
(commit remoto `b88600b841142772f1d6cb27c82cdc066c04eddc`).
Branch: `feature/c4-fase3r-correcao-seguranca`.
Origem: auditoria independente da Fase 3. A Fase 4 não foi iniciada.
A visibilidade do repositório não foi alterada e a `main` não foi tocada.

## Problemas encontrados e correções

### 1. Integridade do estado da licença (prioridade máxima)

Problema: `_state_mac()` derivava a chave de informação pública do
aplicativo. Qualquer pessoa podia editar o estado e recalcular o selo,
mas o desenho o apresentava como proteção de integridade.

Correção em `c4_auto_center/license.py`:

- MAC público removido. O estado v3 tem `checksum` SHA-256 simples,
  documentado como detecção de corrupção/edição casual, **sem valor
  criptográfico**. Recalcular o checksum não forja ativação (testado).
- A prova de ativação é só a assinatura Ed25519 do vendedor sobre
  código da instalação + nome da oficina, reverificada a cada abertura.
  Editar oficina, código da instalação ou código de ativação quebra a
  verificação (testado).
- Campos não assinados (datas, dispositivo) são validados em formato e
  coerência; espelho com checksum inválido é descartado se houver outro
  íntegro; todos inválidos trava como adulterado até ativar, e ativar
  continua possível. Fusão dos espelhos continua conservadora (início
  de teste mais antigo, último uso mais recente).
- No Windows, o estado persistido (arquivo, registro e espelho no
  banco) é protegido com DPAPI do usuário (`CryptProtectData`): cópia
  para outro computador/usuário não abre o estado e não sobrescreve os
  espelhos originais. Fora do Windows, grava com checksum.
- Migração: estado v1/v2 com o selo antigo é aceito na leitura e
  regravado como v3; ativado continua ativado e teste em curso mantém
  o início. Transferência legítima e tolerância de hardware da Fase 3
  preservadas e testadas.
- Chave privada continua fora do cliente; o aplicativo só tem a chave
  pública.

Limitação honesta: offline não há revogação, contagem global nem prova
de data. Quem controla a máquina e edita o código-fonte remove a trava;
quem opera como o mesmo usuário do Windows pode proteger um estado
forjado com DPAPI; datas do teste são dados locais não assinados. A
proteção é contra cópia simples, adulteração casual e reutilização
indevida — não é impossível adulterar o sistema.

### 2. Trilha de auditoria

Problema: hashes encadeados não autenticados detectam edição pontual,
mas quem escreve no banco pode reconstruir a cadeia.

Correção em `c4_auto_center/database.py`:

- Cadeia de hashes mantida para alteração acidental/pontual.
- Nova **âncora externa ao banco** (`<banco>.audit-anchor.json`, ao lado
  do banco) com quantidade, último id e hash da ponta, atualizada após
  commits que gravam na trilha. É um checkpoint: registros posteriores
  encadeiam a partir dele.
- `verify_audit_log()` diferencia `chain_ok`, `anchor_status`
  (`confere`/`diverge`/`sem_ancora`) e `ok`. Reconstruir a cadeia só no
  banco e truncar registros são detectados pela âncora (testado).
- Registros existentes preservados; banco antigo sem âncora ganha uma
  na primeira abertura se a cadeia conferir. Restauração administrativa
  regenera a âncora para o banco restaurado e registra a restauração.

Limitação honesta: quem escreve no banco **e** no arquivo da âncora
pode reconstruir os dois. A âncora não é assinatura; ela detecta
adulteração restrita ao banco e eleva o custo da fraude.

### 3. Permissões administrativas e sessão autenticada

Problema: `set_actor(id)` tratava identificador informado como prova
de autenticação, inclusive nos métodos de CRUD de usuários.

Correção em `c4_auto_center/database.py` e `c4_auto_center/app.py`:

- Nova tabela `sessions`: login emite token aleatório e grava só o
  hash SHA-256, com usuário, versão de sessão, criação, último uso e
  expiração. Token em texto puro não aparece no banco (testado).
- Operações administrativas exigem sessão válida de administrador
  ativo conferida no banco. `set_actor(id)` não autentica ninguém
  (compatibilidade sem poder); `set_actor(None)` encerra a sessão.
  CRUD de usuários exige que o ator seja o usuário da sessão.
  Falsificação de ator e token forjado são recusados (testado).
- Sessão expira por inatividade de 60 minutos e duração máxima de
  12 horas; uso normal renova o último uso e a interface revalida a
  cada navegação/ação e a cada minuto com a tela aberta. Logout revoga
  no banco; troca de usuário emite sessão nova; desativação, troca de
  senha e troca de perfil revogam sessões abertas (testado).
- Compatibilidade: banco antigo ganha `sessions` vazia; backup antigo
  continua restaurável e restaurar não ressuscita sessões (todos
  entram de novo). Demonstração e primeira abertura sem usuários
  seguem como antes.

### 4. Chave privada e gerador

- Separação física executada: zip e pasta do gerador saíram da pasta
  das entregas do cliente (`~/workspace/`) para pasta exclusiva do
  vendedor (`~/workspace/vendedor-somente-elizeu/`, permissão 700),
  com tamanho/hash conferidos antes e depois e nenhuma cópia restante
  nas entregas. O conteúdo da chave nunca foi aberto nem reproduzido.
- Chave fora de aplicativo, instalador, atualização e repositório;
  recusas de empacotamento da Fase 3 mantidas e testadas, incluindo
  varredura dos distribuíveis.
- Procedimento seguro: gerar códigos/assinaturas só na ferramenta do
  vendedor, nunca enviar a pasta/zip a cliente, nunca publicar no
  repositório, manter a pasta fora das entregas e fazer backup cifrado
  em dois lugares separados.

Pendência operacional do proprietário: cifrar o material do gerador
com senha forte própria (nenhuma senha foi inventada ou registrada) e
guardar backup em dois lugares. Sem a chave, não há novas ativações;
se ela vazar, qualquer um gera códigos.

### 5. Sessões

Expiração por inatividade, duração máxima, logout, troca de usuário,
desativação, alteração de senha e de perfil implementados e testados
(item 3). Valores documentados: 60 minutos de inatividade e 12 horas
de duração máxima, pensados para um turno de oficina.

## Arquivos alterados

- `README.md` — sessão autenticada e expiração documentadas.
- `c4_auto_center/app.py` — login/logout/revalidação por token,
  vigilância periódica de expiração, restauração volta ao login.
- `c4_auto_center/database.py` — sessões, permissões por sessão,
  âncora externa da trilha, backup/restauração compatíveis.
- `c4_auto_center/license.py` — checksum honesto, DPAPI, validação de
  campos, migração v1/v2 → v3.
- `docs/PLANO_FASE3R_C4.md` — plano da fase.
- `docs/RELATORIO_FASE3R_C4.md` — este relatório.
- `tests/test_fase3r_correcao.py` — testes novos da fase.
- `tests/test_fase3_seguranca.py`, `tests/test_users.py` — ajustes de
  fixture: gerenciar usuários agora exige o administrador logado de
  verdade (mesmas asserções, modelo mais estrito).
- `tests/test_v050.py` — caminho do gerador atualizado para a pasta
  exclusiva do vendedor, mantendo o teste cruzado executável.

Fora do commit, preservados: `.bat` com diferença de CRLF, `assets/` e
`docs/AUDITORIA_PRE_COMERCIAL_C4.md` não rastreados.

## Testes executados e resultados

- Suíte cumulativa completa (Fases 1, 2, 3 e 3R) na pasta do projeto:
  **126 testes executados, 125 aprovados, 1 pulado** (cruzamento que
  exige ambiente específico), nenhuma falha. Nenhum teste anterior foi
  removido ou enfraquecido.
- Novos testes da Fase 3R cobrem: adulteração de datas/identificadores
  da licença, checksum recalculado não forjando ativação, cópia para
  outro dispositivo (inclusive estado protegido), ativação
  válida/inválida, transferência legítima, migração de estado antigo,
  integridade e reconstrução/truncamento da trilha, falsificação de
  ator administrativo, token só como hash, expiração por inatividade e
  duração máxima, logout/troca/desativação/senha/perfil, restauração
  sem ressuscitar sessões e ausência de chave privada nos
  distribuíveis.
- Smoke da interface em Xvfb: demonstração abre as 10 páginas; login
  real, revalidação e logout funcionam.
- Não executado: Windows real (DPAPI é exercitado por protetor
  injetado equivalente em teste; a chamada Win32 em si não rodou),
  clique manual e gerador real emitindo código.

## Riscos ainda existentes

- Limitações offline do item 1 e da âncora do item 2, documentadas sem
  maquiagem.
- Material do gerador separado, mas ainda sem cifra até o proprietário
  cifrar com senha própria e fazer backup em dois lugares.
- Repositório segue público até autorização expressa para tornar
  privado (recomendação da Fase 3 mantida).
- A6 (build de clone limpo sem `assets`), certificado do instalador,
  contas a pagar e demais médios/baixos seguem pendentes, fora do
  escopo desta fase.
- Banco e backup sem criptografia própria; guarda protegida continua
  sendo orientação operacional.

A Fase 3R está pronta para nova auditoria independente. A Fase 4 não
foi iniciada.
