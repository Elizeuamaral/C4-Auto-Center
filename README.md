# C4 Auto Center

Sistema desktop para oficinas mecânicas e auto centers, pensado para venda e
uso apenas em computador. Funciona 100% offline, sem mensalidade de servidor.

- **Linguagem:** Python 3 (somente biblioteca padrão — sem `pip install`)
- **Interface:** Tkinter
- **Banco de dados:** SQLite local, criado automaticamente na primeira execução
- **Versão:** 0.4.1 (veículo filtrado pelo cliente na agenda/OS/orçamento e campo "Problema relatado")

## Como rodar

Pré-requisito: Python 3.10 ou superior instalado
(https://www.python.org/downloads/ — no Windows, marque
"Add python.exe to PATH" durante a instalação).

### Windows

1. Baixe e descompacte o arquivo `C4-Auto-Center-v0.4.1-Windows.zip`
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
sem reiniciar o prazo do teste).

Quem atualiza de uma versão anterior começa o teste de 7 dias na primeira
abertura da v0.4.0, com aviso na tela — ninguém fica trancado de surpresa.
Apagar o banco de dados não reinicia o teste nem desfaz a ativação, e
voltar o relógio do computador também trava o sistema até corrigir a data
ou ativar. Como todo sistema offline, a trava detém o uso casual; ela não
é inquebrável por quem inspeciona o código-fonte.

**Backup:** na aba **Configurações**, use "Fazer backup..." e guarde a cópia
fora do computador (pendrive ou nuvem). "Restaurar backup..." substitui os
dados atuais pelos do arquivo escolhido.

## Funcionalidades (v0.4.1)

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
   OS com itens de serviços e peças, desconto e total.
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
10. **Configurações** — dados da oficina, **licença e ativação** (status do
    teste/ativado e código da instalação), backup e restauração do SQLite e
    **começar do zero** com confirmação e oferta de backup.
11. **Busca global** por cliente, placa ou número da OS.
12. **Exportar/imprimir** OS e orçamento como arquivo HTML local (abre no
    navegador e imprime com Ctrl+P).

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
    exporter.py             # exportação de OS/orçamento em HTML e PDF
    pdf.py                  # escritor de PDF A4 (só biblioteca padrão)
    reports.py              # relatórios geráveis (PDF/CSV)
    license.py              # teste de 7 dias e ativação (só chave pública)
    utils.py                # moeda BRL, datas, placas, validações
tests/
    test_core.py            # testes automatizados (unittest)
    test_pdf_reports.py     # testes do PDF do orçamento e dos relatórios
    test_license.py         # testes da trava de venda e da ativação
```

## Testes

```bash
python -m unittest discover -s tests -v
```

Os testes cobrem: cliente/veículo e histórico, catálogo de serviços,
agendamento com conflito, check-in virando OS, avanço no kanban, orçamento
aprovado virando OS, entrega gerando conta a receber e pagamento, baixa de
estoque, painel/relatórios/busca, backup/restauração, dados de demonstração,
exportação HTML, PDF do orçamento (arquivo %PDF, textos, total e quebra de
página), os sete relatórios (totais, período vazio, PDF e CSV) e a trava
de venda (início/dias restantes/vencimento do teste, ativação válida e
recusa de código de outra instalação ou adulterado, relógio voltado para
trás, apagar o banco não reinicia o teste, começar do zero mantendo a
licença e demonstração isolada do banco real).

## Gerar um executável .exe (opcional, para vender)

Com o PyInstaller instalado na máquina de desenvolvimento (não é necessário
para quem só usa o sistema):

```bat
pip install pyinstaller
pyinstaller --onefile --windowed --name C4AutoCenter main.py
```

O executável sai em `dist\C4AutoCenter.exe` e pode ser entregue ao cliente
sem exigir Python instalado. O banco continua sendo criado na pasta de dados
do usuário, como descrito acima.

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
para "Problema relatado".

## Changelog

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
- [ ] Empacotamento .exe para venda
