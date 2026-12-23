# C4 Auto Center — Plano da Fase 3R: Correções de Segurança e Licenciamento

Data: 23/12/2026. Base: `feature/c4-fase3-seguranca-licenciamento`
(commit remoto `b88600b841142772f1d6cb27c82cdc066c04eddc`).
Branch de trabalho: `feature/c4-fase3r-correcao-seguranca`.
Origem: auditoria independente da Fase 3. A Fase 4 não é iniciada aqui.

## Princípio geral

Num aplicativo offline, quem controla o computador e o código pode, no
limite, alterar o próprio programa. A Fase 3R não promete o impossível:
ela separa o que é **prova criptográfica** (assinatura do vendedor),
o que é **detecção de alteração acidental/casual** (checksum, espelhos,
âncora externa) e o que é **limitação conhecida** (documentada, sem
maquiagem). Nenhum mecanismo publicamente reproduzível será chamado de
proteção criptográfica.

## 1. Integridade do estado da licença (`license.py`)

Problema: `_state_mac()` derivava a chave de informação pública
(chave pública do aplicativo), permitindo recalcular o "selo" após
editar o estado.

Desenho:

- Remover o MAC público. O estado passa a ter `checksum` SHA-256
  simples, nomeado honestamente: detecta corrupção e edição casual sem
  recálculo; **não** autentica nada.
- A única verdade de ativação é o código assinado pelo vendedor
  (Ed25519, chave privada só no gerador): código da instalação e nome
  da oficina vêm do payload assinado e são reverificados a cada
  abertura. Editar `activated_workshop`, `install_code` ou o código
  quebra a verificação.
- Campos não assinados (datas do teste, componentes do dispositivo)
  são tratados como dados locais não confiáveis: validação de formato
  e de coerência (datas parseáveis, início do teste não futuro,
  `last_seen` coerente, hashes de dispositivo bem formados), fusão
  conservadora dos espelhos (início de teste mais antigo, último uso
  mais recente) e espelho com checksum inválido é descartado se houver
  outro íntegro; se todos estiverem inválidos, trava como adulterado
  até ativar (ativar continua possível).
- No Windows, o estado persistido (arquivo, registro e espelho no
  banco) passa a ser protegido com DPAPI do usuário do Windows
  (`CryptProtectData`): copiar o arquivo para outro computador/usuário
  não abre o estado, e editar o texto protegido invalida a abertura.
  Quem opera logado como o mesmo usuário do Windows ainda pode gerar
  um estado novo protegido — limitação documentada.
- Migração: estado v1/v2 em texto puro (com `mac` antigo) é aceito na
  leitura, migrado para v3 e regravado protegido onde houver DPAPI.
  Ativado continua ativado; teste em curso continua com o mesmo início.
- Transferência legítima e tolerância de hardware da Fase 3 são
  preservadas.

Limitação honesta: sem servidor, não há revogação, contagem global de
ativações nem prova de data. Quem edita o código-fonte remove a trava.
A proteção é contra cópia simples, adulteração casual e reutilização
indevida — não contra o dono da máquina determinado.

## 2. Trilha de auditoria (`audit_log`)

Problema: hashes encadeados não autenticados detectam edição pontual,
mas quem tem escrita no banco pode reconstruir a cadeia inteira.

Desenho:

- Manter a cadeia de hashes (detecção de alteração acidental e de
  edição pontual sem reconstrução).
- Acrescentar **âncora externa ao banco**: arquivo ao lado do banco
  (`<banco>.audit-anchor.json`) com último `id`, hash da ponta e
  quantidade de registros, atualizado após cada commit que grava na
  trilha. Reconstruir a cadeia só no banco faz a ponta divergir da
  âncora e `verify_audit_log()` acusa.
- `verify_audit_log()` diferencia: `chain_ok` (cadeia interna),
  `anchor_status` (`confere`, `diverge`, `sem_ancora`) e `ok` geral.
- Registros existentes são preservados; banco antigo sem âncora ganha
  âncora na primeira abertura se a cadeia conferir. Restauração de
  backup (ação administrativa) regenera a âncora a partir do banco
  restaurado e registra o fato.
- Limitação honesta: quem escreve no banco **e** no arquivo da âncora
  (acesso total à pasta) pode reconstruir os dois. A âncora eleva o
  custo e detecta adulteração só no banco; não é assinatura.

## 3. Permissões administrativas e sessão autenticada

Problema: `set_actor(id)` tratava um identificador informado como
prova de autenticação.

Desenho:

- Nova tabela `sessions`: no login, a camada de dados emite token
  aleatório, guarda só o hash (SHA-256), usuário, versão de sessão,
  criação, último uso e expiração. O token vive só na memória da
  interface; nunca é gravado em texto puro.
- Operações administrativas conferem a **sessão** (token válido, não
  expirado, usuário ativo e administrador no banco). `set_actor(id)`
  vira compatibilidade sem poder: informar um id não autentica ninguém
  (só `None` limpa a sessão). Métodos de CRUD de usuários exigem que o
  `actor_id` seja o usuário da sessão autenticada.
- Expiração: inatividade de 60 minutos e duração máxima de 12 horas
  (valores de oficina: um turno de trabalho; documentados). Uso normal
  renova o último uso. Logout revoga a sessão no banco. Troca de
  usuário emite sessão nova. Desativação, troca de senha e troca de
  perfil invalidam sessões abertas (versão de sessão + revogação).
- Compatibilidade: bancos antigos ganham a tabela vazia; ninguém é
  deslogado de forma destrutiva além de precisar entrar de novo após
  atualizar. Backup restaurado não ressuscita sessões (são limpas na
  restauração). Demonstração e primeira abertura sem usuários seguem
  como antes.

## 4. Chave privada e gerador

- Separação física executada fora do repositório: zip e pasta do
  gerador saíram da pasta das entregas do cliente para pasta exclusiva
  do vendedor, com hashes conferidos antes/depois e sem cópia restante
  nas entregas.
- Chave continua fora de aplicativo, instalador, atualização e
  repositório; recusas de empacotamento da Fase 3 são mantidas e
  testadas.
- Pendência operacional do proprietário: cifrar o material do gerador
  com senha forte própria e guardar backup em dois lugares. Nenhuma
  senha foi inventada ou registrada.
- Visibilidade do repositório não é alterada nesta fase.

## 5. Testes

Novo `tests/test_fase3r_correcao.py`: adulteração do estado da licença
(datas, identificadores, oficina, checksum recalculado não vira
assinatura), cópia para outro dispositivo, ativação válida/inválida,
transferência legítima, migração de estado antigo, integridade e
tentativa de reconstrução da trilha, falsificação de ator, expiração
por inatividade e duração máxima, logout/troca/desativação/senha/
perfil invalidando sessão e ausência de chave privada nos
distribuíveis. Suíte cumulativa das Fases 1, 2, 3 e 3R completa, sem
remover nem enfraquecer testes; ajustes apenas onde o modelo novo de
sessão exige login real do administrador (mesmas asserções).
