# C4 Auto Center — Plano da Fase 3: Segurança e Licenciamento

Data: 23/12/2026. Base: `feature/c4-fase2-integridade-operacional`
(`ea659dc4f028e8b8288a4e9319c92bf09418129c`), com as Fases 1 e 2
preservadas integralmente. Branch de trabalho:
`feature/c4-fase3-seguranca-licenciamento`. Sem merge e sem alteração
da `main`. A visibilidade do repositório **não** será alterada nesta
fase: A5 é análise e recomendação ao proprietário.

## Escopo

- **A4 — licenciamento**: impedir o transplante da licença por cópia
  simples do arquivo, reutilização da mesma ativação em outro
  computador, alteração manual do estado e manipulação da validade,
  mantendo a validação offline com assinatura Ed25519 (chave pública no
  cliente; chave privada nunca no cliente) e um procedimento de
  transferência legítima de computador.
- **A5 — repositório público**: analisar a exposição (código, histórico,
  configurações, credenciais, chaves, dados de exemplo) e recomendar,
  sem alterar a visibilidade.
- **A7 — chave privada e gerador**: verificar onde estão gerador e
  chave, o conteúdo dos pacotes do cliente e os scripts de
  instalação/atualização; garantir a separação cliente × ferramenta
  administrativa × chave, com proteções que recusem incluir chave ou
  gerador em pacote do cliente e um procedimento seguro documentado.
- **Login e sessão**: limite de tentativas com bloqueio temporário,
  fim da enumeração por tempo, política de senha mais forte sem
  inviabilizar o uso, compatibilidade com usuários existentes,
  revalidação da sessão, logout/troca de usuário e desativados.
- **LGPD e auditoria**: trilha de operações administrativas e
  exclusões/alterações relevantes com usuário responsável e integridade
  verificável, logs sem senhas/tokens/dados sensíveis desnecessários,
  exportação e anonimização de dados pessoais e orientações de backup.

Fora do escopo: A6 (build sem `assets`), certificado do instalador,
contas a pagar e demais médios/baixos não listados acima. Eles ficam
registrados como pendências no relatório.

## Decisões de desenho

### A4 — vínculo tolerante ao dispositivo

O estado da licença passa a guardar, além do código da instalação e da
ativação assinada, um conjunto de **impressões (hashes) de componentes
do dispositivo**, nunca os valores brutos: identificador da máquina
(GUID do Windows / `machine-id`), serial do volume do sistema, nome do
computador, perfil do usuário e endereço de rede, conforme disponíveis.
Cada componente tem peso; a licença é aceita quando os componentes que
continuam iguais somam pontuação suficiente. Trocar nome do computador,
usuário do Windows ou placa de rede não bloqueia o cliente legítimo, e
os componentes aceitos são atualizados gradualmente. Copiar
`licenca.json` (e os espelhos) para outro computador faz a pontuação
cair abaixo do mínimo: o sistema trava no estado "outro dispositivo",
sem apagar dados, e a ativação antiga não pode ser simplesmente
recolada para revincular.

**Transferência legítima**: na tela de trava, "Transferir para este
computador" gera um **novo código de instalação** vinculado ao
dispositivo atual, preservando dados e o início do teste original (não
concede teste novo). O cliente envia o novo código ao vendedor, que
gera um novo código de ativação no gerador; a ativação antiga continua
válida apenas no computador original. Troca planejada segue o mesmo
caminho: instalar no computador novo, enviar o código da instalação
nova e ativar com o código novo; restaurar o backup dos dados não
transfere a licença.

**Compatibilidade**: estado antigo (versão 1, sem vínculo) é migrado na
primeira abertura da Fase 3 vinculando o dispositivo atual, sem travar
quem já ativou nem quem está em teste. Consequência assumida e
documentada: uma cópia antiga ainda não migrada, aberta pela primeira
vez em outro computador já com a Fase 3, vincula aquele computador —
a proteção vale para estados já vinculados, que é o caso de toda
instalação atualizada no computador do cliente.

**Limites do offline** (documentados no relatório): sem servidor, não
há revogação nem contagem global de ativações; quem inspeciona e altera
o código-fonte pode remover a trava; o selo do estado é ofuscação
contra edição casual, não criptografia. A defesa real é a combinação
de assinatura do vendedor, vínculo ao dispositivo, repositório privado
(A5) e processo comercial.

### Login e sessão

- Bloqueio temporário persistido: 5 falhas consecutivas bloqueiam o
  usuário por 15 minutos, mesmo com a senha certa; sucesso zera o
  contador. Tentativas são registradas na trilha sem a senha.
- Usuário inexistente passa pela mesma verificação de hash (hash
  fictício), eliminando a enumeração por tempo de resposta.
- Senha nova: mínimo de 10 caracteres, sem senhas comuns/sequenciais
  nem igual ao usuário. Senhas já cadastradas continuam entrando; a
  regra nova vale para criação e redefinição.
- Hash continua PBKDF2-HMAC-SHA256 com salt por usuário e comparação
  em tempo constante; iterações fora de uma faixa sã são recusadas.
- A sessão é revalidada contra o banco ao navegar e antes de ações
  administrativas: usuário desativado, excluído ou rebaixado perde o
  acesso na hora, sem depender de fechar o programa. Logout e troca de
  usuário limpam o ator da camada de dados.

### LGPD e auditoria

- `audit_log` ganha cadeia de hashes (cada registro amarra o anterior),
  com verificação de integridade; adulterar ou apagar registro do meio
  quebra a cadeia. Migração aditiva encadeia os registros existentes.
- Operações administrativas e exclusões relevantes registram ação,
  entidade, id e usuário responsável; detalhes são sanitizados
  (senhas, tokens, códigos e dados de contato são mascarados) e
  truncados.
- Exportação dos dados de um cliente (cadastro, veículos, agenda,
  orçamentos, ordens e financeiro) em arquivo, só administrador, sem
  senhas nem licença. Anonimização de cliente com histórico: apaga os
  dados pessoais e placas, preserva valores e datas para o histórico
  financeiro, com registro na trilha.
- Backup continua sendo cópia do banco (inclui dados pessoais e hashes
  de senha): a orientação na tela e no relatório é guardar com a mesma
  proteção de um documento da oficina, fora do computador e, se
  possível, em mídia/pasta criptografada.

### A7 — separação e proteções de pacote

- Gerador e chave privada ficam fora do projeto, do instalador, do
  pacote de atualização e do repositório. O instalador e o atualizador
  passam a recusar arquivos do gerador/chave/licença por nome e por
  marcadores de conteúdo, mesmo disfarçados dentro das pastas
  permitidas.
- Teste automatizado varre o que é distribuível a partir do projeto e
  falha se encontrar chave privada, gerador ou estado de licença.
- Procedimento seguro de geração/assinatura documentado no relatório:
  onde guardar, backup, como gerar ativação e atualização, o que nunca
  anexar e o que fazer se houver suspeita de vazamento (trocar a chave
  exige atualizar todos os clientes; por isso a prevenção é a defesa).

## Testes planejados

Licença copiada para outro dispositivo; troca comum de hardware sem
bloqueio; licença adulterada, expirada e válida; transferência
legítima com novo código; migração de estado antigo ativado e em
teste; ausência da chave privada no distribuível; login inválido
repetido e bloqueio temporário; usuário inexistente sem atalho de
tempo; política de senha nova com senha antiga ainda entrando; logout
e troca de usuário; usuário desativado e sessão revalidada; operação
administrativa protegida; exportação e anonimização; integridade da
cadeia de auditoria e sanitização de detalhes. Suíte completa das
Fases 1, 2 e 3, sem remover nem enfraquecer testes existentes
(fixtures de senha são atualizadas para a política nova, mantendo as
mesmas asserções).
