# C4 Auto Center

Sistema desktop para oficinas mecânicas e auto centers, pensado para venda e
uso apenas em computador. Funciona 100% offline, sem mensalidade de servidor.

- **Linguagem:** Python 3 (somente biblioteca padrão — sem `pip install`)
- **Interface:** Tkinter
- **Banco de dados:** SQLite local, criado automaticamente na primeira execução
- **Versão:** 0.3.0 (orçamento em PDF e relatórios geráveis em PDF/CSV)

## Como rodar

Pré-requisito: Python 3.10 ou superior instalado
(https://www.python.org/downloads/ — no Windows, marque
"Add python.exe to PATH" durante a instalação).

### Windows

1. Baixe e descompacte o arquivo `C4-Auto-Center-v0.3.0-Windows.zip`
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

Os dados de demonstração só são criados se o banco estiver vazio; o uso
normal (`python main.py`) não é poluído por eles.

### Linux / macOS

```bash
python3 main.py          # uso normal
python3 main.py --demo   # com dados de demonstração
```

## Onde ficam os dados

O banco SQLite é criado automaticamente:

- **Windows:** `%APPDATA%\C4AutoCenter\c4_auto_center.db`
- **Linux/macOS:** `~/.c4-auto-center/c4_auto_center.db`

Para usar outro caminho: `python main.py --db caminho\do\banco.db`.

**Backup:** na aba **Configurações**, use "Fazer backup..." e guarde a cópia
fora do computador (pendrive ou nuvem). "Restaurar backup..." substitui os
dados atuais pelos do arquivo escolhido.

## Funcionalidades (v0.3.0)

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
   responsável/veículo. **Check-in gera a ordem de serviço.**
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
10. **Configurações** — dados da oficina, backup e restauração do SQLite.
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
    utils.py                # moeda BRL, datas, placas, validações
tests/
    test_core.py            # testes automatizados (unittest)
    test_pdf_reports.py     # testes do PDF do orçamento e dos relatórios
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
página) e os sete relatórios (totais, período vazio, PDF e CSV).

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

### Etapa 2 — Desenvolvimento ✅ v0.3.0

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

## Changelog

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
- [ ] Validação do novo layout no computador do Elizeu (Windows)
- [ ] Empacotamento .exe para venda
