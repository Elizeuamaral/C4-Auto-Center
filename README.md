# C4 Auto Center

Sistema desktop para oficinas mecânicas e auto centers, pensado para venda e
uso apenas em computador. Funciona 100% offline, sem mensalidade de servidor.

- **Linguagem:** Python 3 (somente biblioteca padrão — sem `pip install`)
- **Interface:** Tkinter
- **Banco de dados:** SQLite local, criado automaticamente na primeira execução
- **Versão:** 0.7.0 (consolida proteção de dados, integridade operacional e segurança/licenciamento das Fases 1–3R3, com instalador Windows reproduzível e atualização assinada sem desinstalar; homologação no Windows real pendente)

## Como rodar

Pré-requisito: Python 3.10 ou superior instalado
(https://www.python.org/downloads/ — no Windows, marque
"Add python.exe to PATH" durante a instalação).

### Windows (instalador — recomendado)

1. Baixe o instalador mais recente (`C4-Auto-Center-Instalador-v0.7.0.exe`), confira o SHA-256 do arquivo `.sha256` correspondente e dê duplo clique. Versões seguintes podem chegar como atualização assinada `.c4update`, aplicada sem desinstalar. Requer Windows 10 ou 11 de 64 bits.
2. O instalador **não pede senha de administrador**: instala em
   `%LOCALAPPDATA%\Programs\C4AutoCenter`, cria o ícone **"C4 Auto
   Center" na área de trabalho** e no menu Iniciar (com o ícone da marca),
   registra o desinstalador no Windows e já traz o Python necessário —
   o cliente não precisa instalar nada na mão. O atalho abre o sistema
   sem janela preta de console.
3. Instalar por cima de uma versão anterior **preserva dados e ativação**
   (eles ficam em `%APPDATA%\C4AutoCenter`, fora da pasta do programa).
   Ao desinstalar, ele pergunta antes se também deve apagar os dados.

> **Aviso do Windows:** o instalador ainda **não é assinado**
> digitalmente (certificado pendente de decisão do vendedor), então o
> Windows pode mostrar "O Windows protegeu o computador" / editor
> desconhecido. Para continuar: clique em **Mais informações** →
> **Executar assim mesmo**. Não desative a proteção do Windows para isso.

### Windows (zip — alternativa)

1. Baixe e descompacte o zip da versão (ex.: `C4-Auto-Center-v0.6.0-fonte-para-gerador.zip`, a pasta-fonte usada pelo vendedor para gerar a atualização)
   (ou clone este repositório). Não abra os arquivos de dentro do zip,
   sem extrair.
2. Dê duplo clique em **"2 - ABRIR C4 Auto Center.bat"** para o uso normal,
   ou em **"1 - TESTAR com dados de exemplo.bat"** para conhecer o sistema.
   Os atalhos testam se existe um Python 3.10+ funcionando antes de abrir;
   se o computador tiver só o gerenciador `py` sem nenhum Python instalado,
   eles explicam e oferecem instalar na hora (veja "Problemas ao abrir").

### Problemas ao abrir (Windows)

- **Controle de Aplicativo Inteligente bloqueou o arquivo `.bat`** — ele
  bloqueia arquivos desse tipo vindos da internet. Clique com o botão
  direito no `.bat` → **Propriedades** → aba **Geral** → marque
  **Desbloquear** → **Aplicar** → **OK**, e clique no arquivo de novo.
  Faça isso nos dois atalhos, se precisar. Não desative o Controle de
  Aplicativo Inteligente para isso.
- **"Falta instalar o Python neste computador"** — o computador ainda não
  tem o Python instalado, ou tem só o gerenciador `py` (pymanager) sem
  nenhum runtime dentro dele; nas versões anteriores isso aparecia como o
  erro `NoInstallsError: No runtimes are installed`. Se a janela perguntar
  "Quer instalar o Python agora?", aperte **S** e aguarde (precisa de
  internet); o sistema abre sozinho em seguida. Para instalar manualmente:
  abra o Prompt de Comando e rode `py install default`, ou baixe em
  https://www.python.org/downloads/ marcando "Add python.exe to PATH".
  Depois de instalar, clique no atalho de novo.

Também é possível abrir pela linha de comando: na pasta do projeto, clique na
barra de endereço do Explorer, digite `cmd`, pressione Enter e rode:

```bat
python main.py
```

Se o Windows não reconhecer `python`, use `py main.py`.

Para conhecer o sistema com dados de exemplo (clientes, agenda, OS e
orçamento fictícios), rode uma vez com:

```bat
python main.py --demo
```

A demonstração usa um **banco separado** (`c4_auto_center_demo.db`), com
aviso "DEMONSTRAÇÃO" na tela: ela nunca mistura dados fictícios com o
sistema real, sempre abre (não gasta o período de teste) e os exemplos só
são criados se o banco de demonstração estiver vazio.

### Linux / macOS

```bash
python3 main.py          # uso normal
python3 main.py --demo   # com dados de demonstração
```

## Onde ficam os dados

O banco SQLite é criado automaticamente:

- **Windows:** `%APPDATA%\C4AutoCenter\c4_auto_center.db`
- **Linux/macOS:** `~/.c4-auto-center/c4_auto_center.db`
- **Demonstração:** `c4_auto_center_demo.db` na mesma pasta (separado)
- **Licença:** `licenca.json` na mesma pasta (não apague nem edite: é o
  registro do teste/ativação desta instalação)

Para usar outro caminho de banco: `python main.py --db caminho\do\banco.db`.

## Teste de 7 dias e ativação

Na primeira abertura do **sistema real** (atalho "2 - ABRIR"), começa um
**teste gratuito de 7 dias**, com aviso dos dias restantes no menu lateral
e botão **"Ativar agora"**. Cada instalação tem um **código da instalação**
único (formato `C4-XXXX-XXXX`, mostrado no menu de ativação e nas
Configurações, com botão de copiar).

Para ativar: envie o código da instalação ao vendedor; ele gera um
**código de ativação** só para esta instalação e oficina (assinado
criptograficamente, conferido offline — código de outra instalação ou
adulterado é recusado). Cole o código em **Ativar agora** e o sistema fica
liberado **permanentemente** neste computador, mantendo tudo que foi
cadastrado durante o teste. Quem já comprou pode ativar no primeiro dia e
nunca vê trava.

Vencidos os 7 dias sem ativação, o sistema abre numa tela de trava pedindo
o código, **sem apagar nada**: ao ativar, os dados do teste voltam. Se
preferir começar com a base limpa, use **Configurações → Começar do
zero...** (pede confirmação digitando ZERAR e oferece backup antes; apaga
os cadastros e movimentos, mantém dados da oficina e a licença/ativação,
sem reiniciar o prazo do teste). Marcando **"Também excluir serviços e
preços cadastrados"**, o catálogo fica vazio e não volta sozinho ao
reabrir; sem marcar, o catálogo padrão é restaurado.

Quem atualiza de uma versão anterior começa o teste de 7 dias na primeira
abertura da v0.4.0, com aviso na tela — ninguém fica trancado de surpresa.
Apagar o banco de dados não reinicia o teste nem desfaz a ativação, e
voltar o relógio do computador também trava o sistema até corrigir a data
ou ativar. A licença é vinculada a este computador: copiar o arquivo de
licença para outro computador não ativa o sistema lá. Se trocar de
computador, instale o sistema no novo e peça a **transferência** ao
vendedor (novo código da instalação, novo código de ativação; os dados
podem vir pelo backup, mas a licença não vem junto). Troca comum de
hardware não bloqueia. Como todo sistema offline, a trava detém a cópia
simples e o uso casual; ela não é inquebrável por quem inspeciona e
altera o código-fonte.

**Backup:** na aba **Configurações**, use "Fazer backup..." e guarde a cópia
fora do computador, em pendrive ou pasta/nuvem protegida por senha: o
arquivo contém dados pessoais dos clientes e os usuários do sistema.
"Restaurar backup..." substitui os dados atuais pelos do arquivo
escolhido, com validação e cópia de segurança automática antes.

## Login e usuários (v0.6.0)

Ao abrir o **sistema real**, aparece a tela de **login** (usuário e senha).
Na primeira abertura sem nenhum usuário — instalação nova ou atualização de
quem já usava — o sistema pede para **criar o usuário administrador** (nome,
usuário, senha e confirmação) antes de entrar; **não existe usuário nem
senha de fábrica** e os dados já cadastrados são mantidos. Guarde a senha do
administrador: sem outro administrador ativo, esquecê-la só se resolve com
acesso ao banco/backup (restaurar um backup anterior ou suporte do vendedor).

O administrador gerencia os acessos em **Configurações → Usuários e acesso**:
tabela com nome, usuário, perfil, status e último acesso; **Novo usuário**,
**Editar**, **Redefinir senha**, **Ativar/Desativar** e **Excluir** (com
confirmação). Usuário é único sem diferenciar maiúsculas, senha nova com
mínimo de 10 caracteres (senhas já cadastradas continuam valendo) e
confirmação, e erro de campo não fecha o formulário nem perde
o digitado. Proteções: ninguém exclui/desativa a si mesmo, muda o próprio
perfil ou exclui/desativa/rebaixa o **último administrador ativo**.

Perfis: **Usuário** acessa os módulos operacionais (painel, agenda, OS,
orçamentos, serviços, clientes, peças, financeiro e relatórios), **sem
Configurações**; **Administrador** vê tudo (usuários, licença, atualização,
backup e começar do zero). O menu lateral mostra quem está logado e o botão
**Sair / trocar usuário** volta ao login sem fechar o programa. Senhas são
guardadas só como hash forte com salt por usuário (PBKDF2-HMAC-SHA256),
nunca em texto puro. Cinco tentativas de login erradas seguidas bloqueiam
o usuário por 15 minutos. A sessão é autenticada por token emitido no
login (só o hash fica no banco), expira após 60 minutos sem uso ou
12 horas no total, e declarar um id de administrador não libera
operação administrativa na camada de dados. Em **Clientes**, o administrador pode
**Exportar dados** de um cliente (arquivo com cadastro e histórico, para
entregar ao titular) e **Anonimizar** um cliente com histórico, apagando
os dados pessoais e mantendo datas e valores. Ordem das travas: licença/teste vencido mostra a tela
de ativação **antes** do login; a **demonstração continua sem login**
(vitrine identificada). **Começar do zero mantém usuários e senhas** (apaga
só a base da oficina). O **backup inclui os usuários**; restaurar um backup
antigo sem usuários faz o sistema pedir a criação do administrador de novo,
com os dados do backup preservados.

## Funcionalidades (v0.6.0)

1. **Painel do dia** — agendamentos de hoje, veículos na oficina (OS abertas),
   orçamentos aguardando aprovação, faturamento recebido no mês e alerta de
   estoque baixo.
2. **Agenda** — painel em formato de calendário com visualização por
   **semana ou mês**, navegação entre períodos e botão Hoje. Nas células
   dos dias aparece **somente a quantidade de clientes agendados**; os
   dados dos clientes ficam na tabela de horários do dia selecionado,
   abaixo do calendário. No novo agendamento, ao selecionar o serviço, a
   **duração é preenchida com o tempo estimado do serviço** (editável
   manualmente), com **bloqueio de conflito** de horário do mesmo
   responsável/veículo. O campo **Veículo só lista os carros do cliente
   selecionado** (com um carro só, já vem selecionado; sem carro, aparece
   "(nenhum veículo cadastrado para este cliente)" e o agendamento pode ser
   salvo sem veículo) e o campo de observações se chama **Problema
   relatado**, que vai para a OS no check-in. **Check-in gera a ordem de
   serviço.**
3. **Ordens de serviço** — **kanban** com as colunas Aguardando → Em execução
   → Aguardando peças → Pronto p/ retirada; arraste o cartão ou use os botões
   Avançar/Voltar. Na coluna **Pronto p/ retirada**, o botão vira
   **"Finalizar e gerar cobrança"**: confirma, entrega a OS (o cartão sai do
   kanban) e gera a conta a receber no Financeiro, sem duplicar. Detalhe da
   OS com itens de serviços e peças, desconto e total; o botão inferior
   **"Gerar PDF"** salva as edições pendentes e gera um PDF A4 da OS
   (cliente/veículo, problema relatado, diagnóstico, itens de serviços e
   peças, desconto, total, observações e assinaturas), com nome sugerido
   `OS-0001-NomeCliente.pdf`. Não há mais exportação em HTML.
4. **Orçamentos** — itens do catálogo, validade, status
   (rascunho/enviado/aprovado/recusado/vencido), desconto e total;
   **aprovar converte em OS** automaticamente. O botão **"Gerar PDF"**
   (na tela de Orçamentos e dentro do detalhe do orçamento) gera um PDF A4
   apresentável para **entregar ao cliente**: dados da oficina, cliente e
   veículo, itens, subtotal, desconto, total em destaque, condições e linha
   de assinatura/aprovação. O nome sugerido é
   `Orcamento-0001-NomeCliente.pdf`; depois de gerar, o sistema oferece
   abrir o arquivo.
5. **Serviços e preços** — tabela (sem tags) com CRUD: nome, categoria,
   preço, tempo estimado e descrição. Já vem com catálogo padrão de serviços.
6. **Clientes e veículos** — tabelas com CRUD e busca por nome/placa; ao
   selecionar o cliente, o **histórico de atendimentos aparece em tabela**
   (data, OS, placa, serviços, KM, mecânico, status e valor) com totais.
7. **Peças e estoque** — tabela com custo, preço de venda, quantidade e
   estoque mínimo; usar peça na OS baixa o estoque (remover devolve).
8. **Financeiro básico** — contas a receber das OS entregues, registro de
   pagamento (Pix, cartão, dinheiro, boleto) e resumo do mês com vencidos.
9. **Relatórios** — prévia do período na aba e botão **"Gerar relatório"**,
   que abre a escolha do tipo de relatório, do período (padrão: mês atual)
   e do formato (**PDF** para imprimir/entregar ou **CSV** para planilha).
   Relatórios disponíveis: faturamento do período (recebido, em aberto,
   vencido e por forma de pagamento), serviços mais vendidos, clientes que
   mais retornam, ordens de serviço do período, contas a receber e vencidas
   (situação atual), peças em estoque e estoque baixo (situação atual) e
   agendamentos do período. Período sem registros gera documento informando
   que não há registros.
10. **Configurações** (somente administrador) — dados da oficina,
    **usuários e acesso** (CRUD de login com perfis Administrador/Usuário),
    **licença e ativação** (status do
    teste/ativado e código da instalação), **atualização do sistema** por
    pacote assinado `.c4update` (sem desinstalar, preservando dados e
    ativação, com backup automático e reversão em caso de falha), backup
    e restauração do SQLite e **começar do zero** com confirmação, oferta
    de backup e opção de excluir também serviços e preços.
11. **Formulários que não perdem dados** — em todos os cadastros
    (agendamento, cliente, veículo, serviço, peça, OS, orçamento,
    pagamento, relatórios, configurações e ativação), um erro de campo
    mostra aviso dizendo o campo, o problema e o que pode ser lançado
    (ex.: data `dd/mm/aaaa`, hora `HH:MM`, valor em reais, duração em
    minutos); ao apertar OK, o usuário volta ao **mesmo formulário, com
    tudo digitado**, focando o campo para corrigir. O **novo agendamento
    abre sem nada preenchido** (a duração preenche ao selecionar o
    serviço).
12. **Busca global** por cliente, placa ou número da OS.
13. **Login e usuários** — tela de entrada com usuário/senha, criação do
    administrador na primeira abertura, CRUD em Configurações → Usuários e
    acesso, perfis com permissões, sair/trocar usuário e senhas só em hash.
14. **Documentos em PDF** — ordem de serviço e orçamento são gerados
    somente em PDF A4 apresentável, para entregar ao cliente ou imprimir;
    a opção antiga de exportar/imprimir em HTML foi removida dos detalhes
    da OS e do orçamento.

Valores em reais (R$) e datas no padrão brasileiro em toda a interface.

## Estrutura do projeto

```
main.py                     # ponto de entrada (--demo, --db)
1 - TESTAR com dados de exemplo.bat   # atalho Windows (dados fictícios)
2 - ABRIR C4 Auto Center.bat         # atalho Windows (uso normal)
LEIA-ME-TESTE.txt           # passo a passo de abertura no Windows
c4_auto_center/
    database.py             # camada de dados e regras de negócio (SQLite)
    app.py                  # interface Tkinter
    exporter.py             # documentos de OS/orçamento somente em PDF
    pdf.py                  # escritor de PDF A4 (só biblioteca padrão)
    reports.py              # relatórios geráveis (PDF/CSV)
    license.py              # teste de 7 dias e ativação (só chave pública)
    updater.py              # atualização por pacote assinado (.c4update)
    utils.py                # moeda BRL, datas, placas, validações
assets/
    c4-auto-center.ico      # ícone da marca (atalhos/instalador)
    c4-auto-center.png      # ícone da janela do sistema
installer/
    C4AutoCenter.nsi        # script do instalador Windows (NSIS)
    build_installer.py      # gera o instalador (baixa NSIS/Python oficiais)
    make_icon.py            # gera o ícone da marca
tests/
    test_core.py            # testes automatizados (unittest)
    test_pdf_reports.py     # testes dos PDFs de OS/orçamento e relatórios
    test_license.py         # testes da trava de venda e da ativação
    test_v050.py            # validação, zerar serviços e atualização
    test_users.py           # login, CRUD de usuários e proteções
```

## Testes

```bash
python -m unittest discover -s tests -v
```

Os testes cobrem: cliente/veículo e histórico, catálogo de serviços,
agendamento com conflito, check-in virando OS, avanço no kanban, orçamento
aprovado virando OS, entrega gerando conta a receber e pagamento, baixa de
estoque, painel/relatórios/busca, backup/restauração, dados de demonstração,
PDF da ordem de serviço e do orçamento (arquivo %PDF, cliente/placa,
problema relatado, itens, total e quebra de página), os sete relatórios (totais, período vazio, PDF e CSV) e a trava
de venda (início/dias restantes/vencimento do teste, ativação válida e
recusa de código de outra instalação ou adulterado, relógio voltado para
trás, apagar o banco não reinicia o teste, começar do zero mantendo a
licença e demonstração isolada do banco real) e a v0.5.0 (mensagens de
validação com campo e exemplo, Começar do zero excluindo ou restaurando
serviços e preços com catálogo vazio persistente, e atualização assinada:
aplicação preservando banco/licença, recusa de pacote adulterado, de
outro assinante ou de versão igual/menor, e reversão em falha) e a v0.6.0
(hash/salt sem senha em texto puro no banco, login certo/errado/inativo,
unicidade de usuário sem diferenciar maiúsculas, CRUD completo, somente
administrador gerencia, proteções de último administrador e de si mesmo,
migração de banco da v0.5.1 com dados, começar do zero mantendo usuários e
backup/restauração levando os usuários).

## Instalador Windows e atualização vendida

O instalador é gerado com NSIS a partir de `installer/C4AutoCenter.nsi`
(script versionado; o binário `.exe` é entregue como arquivo, fora do
repositório). `installer/build_installer.py` baixa as ferramentas oficiais
(NSIS e Python do python.org, com conferência de hash), monta a pasta do
programa com o runtime e compila
`C4-Auto-Center-Instalador-v<versão>.exe` e o `.sha256` correspondente.
O ícone é gerado deterministicamente da fonte versionada
(`installer/make_icon.py`, só biblioteca padrão), então um clone limpo
compila sem `assets/` prévio e sem Pillow. Requisitos do build: Python 3,
`ar` e `tar` com zstd; as ferramentas oficiais são baixadas com
conferência de SHA-256 (ou reutilizadas do cache). O instalador ainda **não é
assinado** — o Windows pode avisar sobre editor desconhecido
("Mais informações" → "Executar assim mesmo") até o vendedor decidir o
certificado (OV) ou a Microsoft Store.

**Atualização sem desinstalar:** o vendedor gera um pacote `.c4update`
assinado com a mesma chave da ativação (ferramenta no gerador dele, fora
deste repositório) e envia ao cliente pelo WhatsApp ou acesso remoto. O
cliente aplica em **Configurações → Atualização do sistema → Aplicar
atualização...**: o sistema confere a assinatura e a versão, faz backup
automático do banco, guarda a versão anterior para reversão, substitui só
os arquivos do programa e pede para fechar e reabrir — dados,
configurações e ativação são preservados. Pacote adulterado, de outro
assinante ou de versão igual/menor é recusado sem tocar na instalação.

## Etapas do projeto

### Etapa 1 — Funcionalidades e layout ✅ aprovada

Protótipo navegável aprovado por Elizeu em 2026-12-12, incluindo os ajustes:
histórico de clientes/veículos e serviços/preços em tabela (sem tags), OS em
kanban e agenda em calendário semana/mês.

### Etapa 2 — Desenvolvimento ✅ v0.4.0

Sistema em Python + SQLite, apenas para computador, publicado no repositório
`C4-Auto-Center` do GitHub. A v0.1.0 foi validada funcional no Windows;
a v0.2.0 reformulou o layout para apresentação comercial (menu lateral,
cartões de indicadores, tabelas e kanban estilizados), sem alterar o banco
de dados nem as funcionalidades. A v0.2.1 corrigiu a abertura em
computadores com o gerenciador `py` mas sem Python instalado. A v0.2.2
aplicou três ajustes pedidos no teste: botão "Finalizar e gerar cobrança"
na última coluna do kanban, células da agenda só com a quantidade de
agendados e duração do novo agendamento vinda do serviço selecionado.
A v0.3.0 adicionou o orçamento em PDF para entregar ao cliente e o botão
"Gerar relatório" com escolha do tipo de relatório em PDF ou CSV.
A v0.4.0 adicionou a trava de venda (teste de 7 dias + código de ativação
único por instalação), a demonstração em banco separado e o botão
"Começar do zero". A v0.4.1 filtrou o veículo pelo cliente selecionado
(agenda, OS e orçamento) e renomeou o campo de observações do agendamento
para "Problema relatado". A v0.5.0 trouxe o instalador Windows com ícone
na área de trabalho, a atualização por pacote assinado sem desinstalar,
formulários que não fecham nem perdem dados em erro de campo, novo
agendamento abrindo vazio e a opção de excluir também serviços e preços
no Começar do zero. A v0.5.1 trocou o botão "Exportar/imprimir (HTML)" do
detalhe da OS por **"Gerar PDF"** (e removeu o HTML também do detalhe do
orçamento), como primeira atualização de teste sobre a v0.5.0 instalada.
A v0.6.0 adicionou login com CRUD de usuários pelo administrador e foi
preparada como pasta-fonte para o vendedor gerar ele mesmo o pacote
`.c4update` no gerador dele (sem instalador novo).

## Changelog

### v0.7.0 — Distribuição (Fase 4, homologação Windows pendente)
- Consolida as Fases 1–3R3: proteção de dados/transações, integridade
  operacional, licenciamento vinculado ao dispositivo, sessões e
  trilha de auditoria com âncora
- Build reproduzível: ícone gerado da fonte, instalador com trava de
  64 bits e anti-downgrade, desinstalação preservando dados por padrão
- Migração de banco controlada por versão de schema, com backup prévio
- Histórico de atualizações aplicadas e guia do cliente final


### v0.6.0 — Login e CRUD de usuários
- **Tela de login** ao abrir o sistema real: marca C4, usuário e senha
  mascarada (mostrar/ocultar), Enter entra, erro claro sem fechar
  ("Usuário ou senha incorretos") e usuário inativo não entra
- **Primeira abertura sem usuários** (instalação nova ou atualização):
  tela "Criar usuário administrador" antes de entrar, sem usuário/senha
  de fábrica e mantendo os dados existentes
- **Configurações → Usuários e acesso** (somente administrador): tabela
  (nome, usuário, perfil, status, último acesso), Novo usuário, Editar,
  Redefinir senha, Ativar/Desativar e Excluir com confirmação; validações
  sem fechar o formulário nem perder o digitado
- **Senhas só em hash** PBKDF2-HMAC-SHA256 com salt por usuário e
  comparação em tempo constante; usuário único sem diferenciar maiúsculas
- **Proteções**: não excluir/desativar a si mesmo, não mudar o próprio
  perfil e não excluir/desativar/rebaixar o último administrador ativo;
  somente administrador gerencia usuários (também na camada de dados)
- **Perfis**: Usuário usa os módulos operacionais sem Configurações;
  Administrador vê tudo. Menu lateral mostra quem está logado, com
  **Sair / trocar usuário** voltando ao login sem fechar o programa
- Licença vencida continua antes do login; demonstração sem login;
  **Começar do zero mantém usuários/senhas**; backup inclui usuários e
  restaurar backup antigo sem usuários pede criar o administrador
- Entrega sem instalador novo: pasta-fonte limpa para o vendedor gerar o
  `.c4update` no gerador dele, que passou a reconhecer a pasta extraída
  (ou a pasta-mãe), ler a versão do código e conferir antes de gerar

### v0.5.1 — Ordem de serviço em PDF (atualização de teste)
- No detalhe da ordem de serviço, o botão inferior
  **"Exportar/imprimir (HTML)"** foi substituído por **"Gerar PDF"**:
  salva as edições pendentes (erro de campo não fecha o detalhe nem perde
  o digitado) e gera PDF A4 com marca/dados da oficina, status e datas,
  cliente/veículo, problema relatado, diagnóstico, itens de serviços e
  peças, subtotal, desconto, total em destaque, observações e assinaturas,
  com quebra de página e nome sugerido `OS-0001-NomeCliente.pdf`
- O detalhe do orçamento também ficou **somente com "Gerar PDF"** — a
  opção de exportar/imprimir em HTML foi removida dos dois detalhes
- Versão preparada como pacote de atualização assinado `.c4update`
  aplicável sobre a v0.5.0 instalada (Configurações → Atualização do
  sistema), além de instalador e zip atualizados para instalações novas

### v0.5.0 — Instalador, atualização assinada e formulários sem perda
- **Instalador Windows de verdade** (`C4-Auto-Center-Instalador-v0.5.0.exe`,
  NSIS): instala por usuário sem administrador em
  `%LOCALAPPDATA%\Programs\C4AutoCenter`, cria ícone **"C4 Auto Center"
  na área de trabalho** e no menu Iniciar com o ícone da marca, registra
  desinstalador (pergunta antes de apagar os dados), preserva
  dados/ativação ao instalar por cima e traz o Python necessário — o
  cliente não instala nada na mão e o atalho abre sem janela preta.
  Ainda **sem assinatura digital**: o Windows pode avisar sobre editor
  desconhecido ("Mais informações" → "Executar assim mesmo")
- **Atualização sem desinstalar**: Configurações → "Atualização do
  sistema" mostra a versão atual e o botão **"Aplicar atualização..."**
  recebe o arquivo `.c4update` assinado enviado pelo vendedor
  (WhatsApp/acesso remoto); confere assinatura/versão, faz backup do
  banco, guarda a versão anterior, substitui só o programa e reverte em
  caso de falha — dados e ativação preservados
- **Erro de campo não fecha a tela nem perde dados**: todos os
  formulários mostram aviso com o campo, o problema e o que pode ser
  lançado (formato/exemplo); OK volta ao mesmo formulário com tudo
  digitado, focando o campo
- **Começar do zero** ganhou a opção **"Também excluir serviços e preços
  cadastrados"**: marcada, o catálogo fica vazio e não volta ao reabrir;
  desmarcada, restaura o catálogo padrão
- **Novo agendamento abre sem nada preenchido**; a duração continua
  preenchendo ao selecionar o serviço

### v0.4.1 — Veículo do cliente selecionado e "Problema relatado"
- Novo agendamento, nova ordem de serviço e novo orçamento: o campo
  **Veículo só mostra os carros cadastrados para o cliente selecionado**;
  trocar o cliente recarrega a lista e limpa seleção inválida, cliente com
  um carro só já vem com ele selecionado e cliente sem carro mostra
  "(nenhum veículo cadastrado para este cliente)" (veículo continua
  opcional)
- A camada de dados também recusa gravar veículo de outro cliente em
  agendamento/OS/orçamento (registros antigos não são afetados)
- Campo "Observações" do agendamento renomeado para **"Problema
  relatado"**, sem mudar o dado salvo; no check-in ele já alimentava o
  problema relatado da OS

### v0.4.0 — Trava de venda: teste de 7 dias e ativação
- Sistema real com **teste gratuito de 7 dias** a partir da primeira
  abertura, aviso de dias restantes no menu lateral e botão **"Ativar
  agora"**; vencido o prazo, tela de trava sem acesso aos dados até ativar
  (nada é apagado)
- **Código de ativação único por instalação**, assinado com Ed25519 pelo
  gerador do vendedor (que fica fora deste repositório); o sistema só tem a
  chave pública e confere offline — código de outra instalação/oficina ou
  adulterado é recusado. Ativação permanente, com nome da oficina e data
  nas Configurações
- Estado da licença fora do banco principal (arquivo próprio + espelho no
  banco + registro do Windows), com selo de integridade: apagar o banco
  não reinicia o teste, editar o estado é detectado e relógio voltado para
  trás trava até corrigir ou ativar
- **Demonstração em banco separado** (`c4_auto_center_demo.db`), sempre
  aberta e identificada na tela, sem contaminar a base real nem gastar o
  teste
- **Começar do zero** nas Configurações: confirmação digitando ZERAR,
  oferta de backup antes, apaga cadastros/movimentos e restaura o catálogo
  padrão, mantendo dados da oficina e licença/ativação

### v0.3.0 — Orçamento em PDF e relatórios geráveis
- Orçamentos: botão **"Gerar PDF"** na tela de Orçamentos (orçamento
  selecionado) e dentro do detalhe do orçamento; PDF A4 com marca e dados
  da oficina, cliente/veículo, itens, desconto, total em destaque,
  condições e assinaturas, com quebra de página para muitos itens
- Relatórios: botão **"Gerar relatório"** funcionando, com diálogo para
  escolher o tipo (faturamento, serviços mais vendidos, clientes que mais
  retornam, ordens de serviço, contas a receber/vencidas, estoque/estoque
  baixo e agendamentos), o período e o formato **PDF ou CSV**; a prévia da
  aba continua como "Atualizar prévia"
- Escritor de PDF próprio (`pdf.py`), só com a biblioteca padrão

### v0.2.2 — Ajustes de kanban, agenda e agendamento
- Kanban: em **Pronto p/ retirada**, "Avançar" vira
  **"Finalizar e gerar cobrança"** (largura total do cartão), com
  confirmação mostrando OS/cliente/total; finaliza, sai do kanban e gera
  a conta a receber no Financeiro uma única vez
- Agenda: células dos dias (semana e mês) mostram **somente a quantidade
  de clientes agendados** ("3 agendados"); nomes e horários ficam na
  tabela do dia selecionado abaixo do calendário
- Novo agendamento: selecionar/trocar o serviço preenche a **duração com
  o tempo estimado do catálogo**, continua editável manualmente e o
  conflito de horário usa a duração exibida

### v0.2.1 — Correção de abertura no Windows
- Atalhos `.bat` versionados no repositório, com quebras de linha CRLF
- Os atalhos testam de verdade o interpretador (`py -3 --version`, depois
  `python --version`, ignorando o atalho da Microsoft Store) e a versão
  mínima 3.10 antes de abrir o sistema
- Computador com o gerenciador `py` mas sem Python instalado (erro
  `NoInstallsError`) agora recebe explicação em português e a oferta de
  instalar na hora com `py install default`, com confirmação; sem `py`,
  orienta a instalação manual pelo python.org
- README e LEIA-ME com a seção "Problemas ao abrir" (bloqueio do Controle
  de Aplicativo Inteligente e falta do Python)

### v0.2.0 — Layout comercial
- Menu lateral escuro com identidade C4 Auto Center e navegação vertical
- Painel do dia com indicadores em cartões e alerta de estoque baixo
- Agenda em calendário semana/mês com eventos nas células e hoje destacado
- Kanban com colunas coloridas, contagem e cartões de OS completos
- Tabelas estilizadas (cabeçalho, linhas alternadas, status coloridos)
- Busca ao digitar em serviços/clientes/peças e duplo clique para detalhes

### v0.1.0 — Primeira versão funcional
- Todas as funcionalidades: agenda, OS em kanban, orçamentos, serviços,
  clientes/veículos com histórico, estoque, financeiro, relatórios e backup

## Status

- [x] Etapa 1 aprovada
- [x] Repositório `C4-Auto-Center` criado no GitHub
- [x] Etapa 2 — v0.1.0 funcional, validada no Windows
- [x] Layout comercial — v0.2.0
- [x] Correção de abertura no Windows — v0.2.1
- [x] Ajustes de kanban/agenda/agendamento — v0.2.2
- [x] Orçamento em PDF e relatórios geráveis — v0.3.0
- [x] Trava de venda (teste de 7 dias + ativação) — v0.4.0
- [x] Veículo filtrado pelo cliente e "Problema relatado" — v0.4.1
- [ ] Validação do novo layout no computador do Elizeu (Windows)
- [x] Instalador Windows com ícone na área de trabalho — v0.5.0 (sem assinatura digital ainda)
- [x] Atualização por pacote assinado sem desinstalar — v0.5.0
- [x] OS e orçamento somente em PDF (sem HTML) — v0.5.1
- [x] Login e CRUD de usuários pelo administrador — v0.6.0
- [ ] Assinatura do instalador (certificado OV ou Microsoft Store)
