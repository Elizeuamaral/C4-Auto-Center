# C4 Auto Center — Relatório da Fase 3: Segurança e Licenciamento

Data: 23/12/2026. Base: `feature/c4-fase2-integridade-operacional`
(`ea659dc4f028e8b8288a4e9319c92bf09418129c`), Fases 1 e 2 preservadas
e confirmadas pela suíte antes de qualquer alteração. Branch:
`feature/c4-fase3-seguranca-licenciamento`. Sem merge, sem PR e sem
alteração da `main`. A visibilidade do repositório **não** foi alterada.

## Resumo

- **A4 corrigido**: a licença é vinculada ao dispositivo por impressões
  (hashes) de componentes da máquina. Copiar o arquivo de licença para
  outro computador trava no estado "outro dispositivo", sem apagar
  dados, e o código antigo não revincula a cópia. Troca comum de
  hardware não bloqueia. Transferência legítima gera novo código de
  instalação e exige novo código do vendedor.
- **A5 analisado, sem alteração de visibilidade**: nenhum segredo,
  credencial ou chave privada no repositório ou no histórico; o risco
  é a exposição gratuita do código-fonte inteiro e do mapa de
  fraquezas. Recomendação: tornar privado antes da primeira venda
  (detalhes abaixo). Decisão do proprietário.
- **A7 corrigido no que é código e processo documentado**: separação
  cliente × gerador × chave confirmada em todos os pacotes; instalador
  e atualizador agora recusam gerador/chave/licença por nome **e por
  conteúdo**; teste automatizado varre o distribuível. O risco
  restante é operacional: o zip do gerador, sem senha e com a chave em
  texto puro, continua na mesma pasta das entregas do cliente —
  procedimento seguro abaixo, para o proprietário executar.
- **Login/sessão**: bloqueio temporário após 5 falhas, fim da
  enumeração por tempo, senha nova com mínimo de 10 caracteres sem
  senhas comuns (antigas continuam entrando), sessão revalidada
  contra o banco, logout/troca limpando o ator.
- **LGPD/auditoria**: trilha encadeada por hashes com verificação de
  integridade, operações administrativas e exclusões registradas com
  usuário responsável, detalhes sanitizados, exportação e
  anonimização de dados de cliente na interface (só administrador).

## A4 — Licenciamento vinculado ao dispositivo

### Causa

A verificação conferia o código de ativação contra o código de
instalação gravado dentro do próprio estado. Copiar `licenca.json`
(ou os espelhos) para outra pasta/computador levava junto código,
ativação e selo válidos: o outro computador abria ativado para sempre.

### Solução (`c4_auto_center/license.py`, tela em `app.py`)

- O estado (versão 2) guarda `device_components`: hashes SHA-256 de
  identificador da máquina (GUID do Windows / `machine-id`), serial do
  volume do sistema, nome do computador, perfil do usuário e endereço
  de rede, conforme disponíveis. Valores brutos nunca são gravados.
- Pesos 3/2/1/1/1 e aceitação com 3+ pontos: copiar para outro
  computador fica abaixo do mínimo mesmo se o nome de usuário
  coincidir; trocar nome, usuário e rede, ou um componente forte
  (placa-mãe), continua aceito e os componentes são atualizados
  gradualmente. Reinstalação completa do Windows pode exigir
  transferência — caminho legítimo abaixo, sem perda de dados.
- Divergência trava no estado `dispositivo` (tela "Licença de outro
  computador"), não atualiza os espelhos no computador novo e recusa
  recolocar o código antigo. Teste copiado também trava.
- **Transferência legítima**: botão na tela de trava gera novo código
  de instalação vinculado ao dispositivo atual, preservando o banco e
  o início do teste original (não concede teste novo nem reaproveita
  a ativação). O cliente envia o novo código ao vendedor, que gera um
  novo código de ativação no gerador. Troca planejada: instalar no
  computador novo, enviar o código da instalação nova, ativar com o
  código novo e restaurar o backup dos dados — backup não transfere
  licença.
- **Migração**: estado antigo sem vínculo vincula o dispositivo da
  primeira abertura da Fase 3, sem travar quem já ativou ou está em
  teste. Limite assumido: cópia antiga ainda não migrada, aberta pela
  primeira vez em outro computador já atualizado, vincula aquele
  computador; a proteção vale para estados já vinculados, que é o caso
  de toda instalação atualizada no computador do cliente.
- Assinatura Ed25519 inalterada: chave pública no cliente, privada só
  no gerador. Código de outra instalação, adulterado, teste vencido,
  relógio voltado e estado editado continuam recusados/travados;
  início de teste no futuro também é tratado como adulteração.

### Limitações do offline (honestas)

Sem servidor não há revogação, contagem global de ativações nem
detecção de uso simultâneo. Quem inspeciona e altera o código-fonte
remove a trava; o selo do estado é ofuscação contra edição casual, não
criptografia; apagar todos os espelhos recria um teste novo (mas não
uma ativação: sem código do vendedor, trava em 7 dias). A defesa
comercial real é a combinação de assinatura do vendedor, vínculo ao
dispositivo, repositório privado (A5), gerador protegido (A7) e preço/
suporte que tornem comprar mais fácil que piratear.

## A5 — Repositório público: análise e recomendação

Varredura somente leitura da árvore e do histórico acessível (14
commits, 98 blobs, 30 caminhos):

- **Nenhum segredo encontrado**: 0 cabeçalhos PEM, 0 tokens, 0 `.env`,
  0 arquivos de chave/gerador/licença/banco em qualquer commit. O
  cliente contém só a chave **pública** Ed25519, como deve ser. O
  código de ativação de exemplo dos testes é amarrado a uma instalação
  fictícia documentada e não gera códigos para outras instalações.
- **Dados pessoais/comerciais**: só fictícios de demonstração/teste
  (e-mails de exemplo, preços de serviço de exemplo). Nenhum preço de
  venda, contato real ou estratégia nos arquivos versionados. Há um
  CNPJ em formato válido numa fixture de teste de PDF, sem evidência de
  ser real; trocar por número obviamente fictício é higiene
  recomendada. O documento da auditoria pré-comercial continua **não
  rastreado** e deve continuar fora do repositório público, pois
  expõe achados e valores.
- **O risco real é o produto**: código-fonte completo e legível,
  incluindo a trava de 7 dias, os espelhos da licença, o formato do
  pacote de atualização e testes que mapeiam o comportamento da
  trava, além dos relatórios das fases nas branches públicas.
  Qualquer pessoa clona de graça, remove a trava editando o Python e
  redistribui. Ressalva: o pacote do cliente também entrega fonte
  legível, então repo privado não torna o produto secreto para quem
  compra — elimina a cópia gratuita, indexável e sem compra, e tira
  do ar o mapa de fraquezas.

**Recomendação: tornar o repositório privado antes da primeira
venda.** Efeitos a conferir na hora da mudança: o acesso do Muse/
GitHub App continua se o App tiver permissão sobre o repositório
privado — verificar com uma leitura de teste logo após mudar e, se
necessário, reselecionar o repositório na instalação do App. Tornar
privado não apaga clones/forks já feitos; como não há segredo no
histórico, não é necessária rotação de chave por causa do repositório.
Vitrine, se desejada: repositório público separado só com apresentação
e capturas, sem código. **Nenhuma visibilidade foi alterada nesta
fase, conforme a regra do proprietário.**

## A7 — Chave privada, gerador e pacotes

### Verificação (sem ler o conteúdo da chave)

- Gerador e chave estão fora do projeto, em pasta separada do
  vendedor; a chave é um arquivo de texto puro com permissão restrita,
  **sem senha nem criptografia em repouso** no gerador atual.
- Zips do cliente (v0.1.0 a v0.6.0-fonte) e pacotes `.c4update`:
  nenhum contém gerador, chave, licença ou banco. Instaladores
  `.exe`: nenhum marcador de gerador/chave/licença nos bytes; o
  payload NSIS comprimido não foi inventariado sem extração, e a prova
  forte é o staging por lista permitida conferido antes de compilar.
- **Risco operacional restante**: o zip do gerador, sem senha e
  contendo a chave, está na mesma pasta dos instaladores e zips do
  cliente, com nome parecido. Anexar o arquivo errado entrega a
  capacidade de assinar ativações e atualizações para sempre; trocar
  a chave exigiria nova versão do aplicativo em todos os clientes.

### Proteções implementadas

- `installer/build_installer.py`: staging por lista permitida (já
  existia) e varredura final por nome **e conteúdo** — arquivo
  disfarçado dentro de pasta permitida com marcador de chave privada
  ou função do gerador aborta o build.
- `c4_auto_center/updater.py`: pacote de atualização recusa caminhos
  de gerador/chave/licença/registro/`.env` mesmo dentro das pastas
  permitidas e conteúdo com marcadores de chave privada/gerador,
  além da assinatura, hashes, versão e lista de caminhos já existentes.
- `.gitignore` ampliado: `.env*`, `*.pem`, `*.key`, `gerador.py`,
  chaves privadas e registro de ativações fora do versionamento.
- Teste automatizado varre a árvore distribuível do projeto e falha
  se encontrar nome ou marcador de chave/gerador/licença.
- Não há PyInstaller no projeto: o instalador é NSIS com runtime
  Python embutido e lista permitida de arquivos do programa.

### Procedimento seguro de geração e assinatura (para o proprietário)

1. **Separar fisicamente**: tirar o zip/pasta do gerador da pasta de
   entregas e guardar em local que nunca é anexado nem sincronizado
   automaticamente. Pacote do cliente sai de uma pasta que nunca
   contém o gerador; conferir a lista de anexos antes de enviar — o
   nome do arquivo não é controle.
2. **Proteger em repouso**: guardar a chave cifrada com senha forte
   (arquivo compactado com AES ou cofre de senhas) e só decifrar no
   momento de gerar; nunca enviar a chave por WhatsApp/e-mail.
3. **Backup em dois lugares**, um offline (pendrive guardado), e
   testar a restauração: sem a chave não há ativação nem atualização
   assinada para nenhum cliente; com a chave vazada, qualquer um
   assina como o vendedor.
4. **Gerar**: conferir o código da instalação enviado pelo cliente,
   gerar a ativação só para aquela instalação e oficina, registrar a
   ativação no controle do vendedor e enviar só o código de ativação.
   Para atualização, gerar o `.c4update` a partir da fonte da versão,
   conferir versão e novidades e enviar só o pacote assinado.
5. **Transferência**: novo código de instalação do computador novo,
   novo código de ativação, registro da transferência no controle do
   vendedor; a ativação antiga não é reaproveitada.
6. **Suspeita de vazamento**: gerar novo par de chaves, publicar nova
   versão do aplicativo com a nova chave pública, reativar os clientes
   legítimos e aposentar a chave antiga. Planejar antes, não improvisar.

## Login, sessão e senha

- PBKDF2-HMAC-SHA256 com salt por usuário, 600 mil iterações e
  comparação em tempo constante (já existia); verificação recusa
  iterações/salt/hash fora de faixa sã, para hash adulterado não travar
  o login.
- **Bloqueio temporário**: 5 falhas consecutivas bloqueiam o usuário
  por 15 minutos, persistido no banco e válido mesmo com a senha
  certa; sucesso ou redefinição pelo administrador zera o contador.
  Redefinir a senha também desbloqueia.
- **Sem enumeração**: usuário inexistente passa pela verificação
  contra hash fictício de mesmo custo; mensagem de erro continua
  genérica.
- **Política de senha nova**: mínimo de 10 caracteres, máximo de 128,
  sem senhas comuns/sequenciais, repetidas ou iguais ao usuário/nome.
  Senhas já cadastradas continuam entrando; a regra vale para criação
  e redefinição. Fixtures de teste foram atualizadas para senhas que
  cumprem a política, mantendo as mesmas asserções.
- **Sessão revalidada**: navegar e executar ações conferem o usuário
  no banco; desativação, exclusão, troca de senha ou de perfil por
  outro administrador encerram a sessão aberta na hora. Logout/troca
  de usuário limpa o ator da camada de dados. Usuário desativado não
  entra, mesmo com a senha certa.
- Sem usuário/senha de fábrica, último administrador protegido e
  permissões na camada de dados (Fase 2) preservados.

## LGPD e auditoria

- `audit_log` com **cadeia de hashes**: cada registro amarra o
  anterior; `verify_audit_log()` detecta adulteração ou remoção no
  meio. Migração aditiva encadeia registros existentes; backup antigo
  sem as colunas novas continua restaurável.
- Registrados com usuário responsável: login, falha e bloqueio de
  login, criação/alteração/ativação/desativação/exclusão de usuário,
  redefinição de senha, configurações (só nomes dos campos), backup,
  restauração, Começar do zero, exclusões de cliente/veículo/serviço/
  peça/orçamento, exportação e anonimização, além dos já existentes
  (cancelar/reabrir OS e orçamento, estornar pagamento).
- Detalhes sanitizados e truncados: senhas, tokens, códigos de
  ativação, e-mails, telefones e documentos são mascarados antes de
  gravar. Não há telemetria nem log com dados pessoais por desenho.
- **Exportação** (Clientes → Exportar dados, só administrador):
  arquivo JSON com cadastro, veículos, agenda, orçamentos, ordens e
  financeiro do cliente, sem senhas nem licença, com aviso de guarda.
- **Anonimização** (Clientes → Anonimizar, só administrador, com
  confirmação): apaga nome, contato, documento, endereço, observações
  e placas, preservando datas, itens e valores do histórico
  financeiro. Irreversível; exportar antes se houver necessidade.
- **Backup**: continua sendo cópia do banco, incluindo dados pessoais
  e hashes de senha. A tela agora orienta guardar fora do computador
  em mídia/pasta protegida por senha e tratar o arquivo como documento
  da oficina. Backup criptografado com senha dentro do sistema fica
  como evolução futura documentada, não implementada nesta fase.

## Migrações

Aditivas e idempotentes, sem apagar dados: colunas de bloqueio/sessão
em `users`, colunas da cadeia em `audit_log` com encadeamento dos
registros existentes e estado de licença versão 2 com vínculo ao
dispositivo. Backup anterior à Fase 3 restaura normalmente (colunas
novas são opcionais na validação e ganham padrões na preparação).
Transações atômicas da Fase 1 e integridade da Fase 2 preservadas.

## Arquivos alterados

- `c4_auto_center/license.py` — vínculo ao dispositivo, transferência,
  migração do estado antigo, estados de trava.
- `c4_auto_center/database.py` — bloqueio de login, política de senha,
  sessão, trilha encadeada e sanitizada, exportação/anonimização,
  auditoria das operações administrativas, migrações.
- `c4_auto_center/app.py` — tela de transferência, revalidação de
  sessão, botões Exportar dados/Anonimizar, orientações de backup e
  licença, rótulo da senha mínima. Layout e identidade preservados.
- `c4_auto_center/updater.py` — recusa de gerador/chave por caminho e
  conteúdo em pacote de atualização.
- `installer/build_installer.py` — varredura do staging por nome e
  conteúdo antes de compilar o instalador.
- `.gitignore` — segredos e gerador fora do versionamento.
- `README.md` — transferência de licença, backup protegido, senha e
  bloqueio de login, exportação/anonimização.
- `tests/test_fase3_seguranca.py` — 16 testes novos.
- `tests/test_users.py`, `tests/test_fase2_integridade.py` — fixtures
  de senha adequadas à política nova, mesmas asserções.
- `docs/PLANO_FASE3_C4.md`, `docs/RELATORIO_FASE3_C4.md` — plano e
  este relatório.

## Testes executados e resultados

Suíte completa na pasta do projeto, incluindo Fases 1 e 2:
**105 testes executados, 104 aprovados, 1 pulado** (cruzamento com o
gerador do vendedor, ausente do pacote do cliente por desenho),
nenhuma falha. Nenhum teste removido ou enfraquecido.

Novos cenários cobertos: licença ativada e em teste copiadas para
outro dispositivo travam e o código antigo não revincula; troca comum
de hardware não bloqueia; transferência legítima com novo código de
instalação ativa no computador novo e não volta ao antigo; estado
antigo migra sem travar e depois vincula; licença adulterada e teste
vencido travam; login inválido repetido bloqueia por 15 minutos de
forma persistida e libera depois; usuário inexistente usa hash
fictício; política de senha nova recusa fracas/comuns e senha antiga
continua entrando; usuário desativado não entra; sessão invalidada
por troca de senha e desativação; ator limpo não executa operação
administrativa; cadeia de auditoria íntegra, sanitizada e detecta
adulteração; exportação sem senhas/licença e anonimização preservando
histórico; usuário comum não exporta, anonimiza nem lê a trilha;
árvore distribuível sem chave/gerador; staging com chave disfarçada é
recusado; atualizador recusa caminhos de gerador/chave.

Smoke da interface em Xvfb: login, abertura das 10 páginas, logout e
tela de trava por dispositivo, sem erro. Não executado: Windows real
(identificadores de dispositivo e registro), clique manual, instalador
compilado nesta fase e o gerador real do vendedor gerando código para
a transferência (o teste usa o código de exemplo assinado já existente
nos testes, amarrado à instalação fictícia).

## Problemas não resolvidos e riscos remanescentes

- **A5**: repositório continua público até o proprietário autorizar
  tornar privado. Recomendação registrada acima.
- **A7 operacional**: zip do gerador sem senha, chave em texto puro e
  co-localização com as entregas dependem da ação do proprietário
  seguindo o procedimento seguro. O código não pode corrigir onde o
  arquivo está guardado.
- **A6**: build de clone limpo sem `assets/` segue pendente, fora do
  escopo. Certificado do instalador, contas a pagar e demais
  médios/baixos também seguem pendentes.
- Licenciamento offline continua sem revogação nem contagem global;
  fonte legível no cliente e no repositório público limita a trava a
  cópia simples e uso casual, como documentado.
- Backup sem criptografia dentro do sistema; banco local sem
  criptografia em repouso. A proteção é o computador e a guarda do
  arquivo de backup, orientados na tela e neste relatório.
- Bloqueio de login é por usuário: quem tem acesso ao arquivo do banco
  pode atacar os hashes offline; senha forte e guarda do backup são a
  defesa, junto com o PBKDF2.
