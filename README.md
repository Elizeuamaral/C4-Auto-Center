# C4 Auto Center

Sistema desktop para oficinas mecânicas e auto centers, pensado para venda e
uso apenas em computador. Funciona 100% offline, sem mensalidade de servidor.

- **Linguagem:** Python 3 (somente biblioteca padrão — sem `pip install`)
- **Interface:** Tkinter
- **Banco de dados:** SQLite local, criado automaticamente na primeira execução
- **Versão:** 0.1.0 (Etapa 2)

## Como rodar

Pré-requisito: Python 3.10 ou superior instalado
(https://www.python.org/downloads/ — no Windows, marque
"Add python.exe to PATH" durante a instalação).

### Windows

1. Baixe e descompacte o arquivo `C4-Auto-Center-v0.1.0.zip`
   (ou clone este repositório).
2. Abra a pasta do projeto, clique na barra de endereço do Explorer,
   digite `cmd` e pressione Enter.
3. Rode:

```bat
python main.py
```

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

## Funcionalidades (v0.1.0)

1. **Painel do dia** — agendamentos de hoje, veículos na oficina (OS abertas),
   orçamentos aguardando aprovação, faturamento recebido no mês e alerta de
   estoque baixo.
2. **Agenda** — painel em formato de calendário com visualização por
   **semana ou mês**, navegação entre períodos, botão Hoje e horários do dia
   selecionado. Novo agendamento com cliente, veículo, serviço, data, hora,
   duração e responsável, com **bloqueio de conflito** de horário do mesmo
   responsável/veículo. **Check-in gera a ordem de serviço.**
3. **Ordens de serviço** — **kanban** com as colunas Aguardando → Em execução
   → Aguardando peças → Pronto p/ retirada; arraste o cartão ou use os botões
   Avançar/Voltar. Detalhe da OS com itens de serviços e peças, desconto e
   total. Entregar gera a conta a receber no Financeiro.
4. **Orçamentos** — itens do catálogo, validade, status
   (rascunho/enviado/aprovado/recusado/vencido), desconto e total;
   **aprovar converte em OS** automaticamente.
5. **Serviços e preços** — tabela (sem tags) com CRUD: nome, categoria,
   preço, tempo estimado e descrição. Já vem com catálogo padrão de serviços.
6. **Clientes e veículos** — tabelas com CRUD e busca por nome/placa; ao
   selecionar o cliente, o **histórico de atendimentos aparece em tabela**
   (data, OS, placa, serviços, KM, mecânico, status e valor) com totais.
7. **Peças e estoque** — tabela com custo, preço de venda, quantidade e
   estoque mínimo; usar peça na OS baixa o estoque (remover devolve).
8. **Financeiro básico** — contas a receber das OS entregues, registro de
   pagamento (Pix, cartão, dinheiro, boleto) e resumo do mês com vencidos.
9. **Relatórios** — faturamento recebido por período, serviços mais vendidos
   e clientes que mais retornam.
10. **Configurações** — dados da oficina, backup e restauração do SQLite.
11. **Busca global** por cliente, placa ou número da OS.
12. **Exportar/imprimir** OS e orçamento como arquivo HTML local (abre no
    navegador e imprime com Ctrl+P).

Valores em reais (R$) e datas no padrão brasileiro em toda a interface.

## Estrutura do projeto

```
main.py                     # ponto de entrada (--demo, --db)
c4_auto_center/
    database.py             # camada de dados e regras de negócio (SQLite)
    app.py                  # interface Tkinter
    exporter.py             # exportação de OS/orçamento em HTML
    utils.py                # moeda BRL, datas, placas, validações
tests/
    test_core.py            # testes automatizados (unittest)
```

## Testes

```bash
python -m unittest discover -s tests -v
```

Os testes cobrem: cliente/veículo e histórico, catálogo de serviços,
agendamento com conflito, check-in virando OS, avanço no kanban, orçamento
aprovado virando OS, entrega gerando conta a receber e pagamento, baixa de
estoque, painel/relatórios/busca, backup/restauração, dados de demonstração
e exportação HTML.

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

### Etapa 2 — Desenvolvimento ✅ v0.1.0

Sistema em Python + SQLite, apenas para computador, publicado no repositório
`C4-Auto-Center` do GitHub.

## Status

- [x] Etapa 1 aprovada
- [x] Repositório `C4-Auto-Center` criado no GitHub
- [x] Etapa 2 iniciada — v0.1.0 funcional
- [ ] Validação no computador do Elizeu (Windows)
- [ ] Empacotamento .exe para venda
