# C4 Auto Center — Relatório da Fase 4: Distribuição e Comercialização

Data: 23/12/2026. Branch: `feature/c4-fase4-distribuicao-comercial`,
a partir de `feature/c4-fase3r3-integridade-final`
(`09d4fafcacff4f6237476d81170e5eb62067bcdc`). Versão da distribuição:
**0.7.0**. Plano: `docs/PLANO_FASE4_C4.md`.

> **Não é liberação comercial.** A aprovação comercial depende da
> homologação real no Windows (`docs/HOMOLOGACAO_WINDOWS_FASE4.md`),
> ainda pendente. Nenhum teste de Windows real foi executado neste
> ambiente Linux, e nenhum é apresentado como aprovado.

## O que foi feito

### Build reproduzível (fecha o A6)
- `installer/make_icon.py` reescrito só com biblioteca padrão:
  o ícone (.ico multi-tamanho + .png) é gerado deterministicamente
  da fonte versionada, sem Pillow, sem fonte do sistema e sem
  binário versionado. Um clone limpo compila sem `assets/` prévio.
- `installer/build_installer.py` gera os assets no staging, inclui
  `docs/GUIA_DO_CLIENTE.md`, confere arquivos obrigatórios, varre o
  staging por material do vendedor (nome e conteúdo; o runtime
  oficial é conferido pelo SHA-256 do zip) e emite o `.sha256` do
  instalador. Ferramentas fixadas: NSIS 3.09 e Python 3.12.10
  oficiais, com SHA-256 conferidos.
- PyInstaller avaliado e não adotado (justificativa no plano):
  manter NSIS + runtime embutido, já confirmado pelo vendedor.
- Instalador gerado: `C4-Auto-Center-Instalador-v0.7.0.exe`
  (9.901.151 bytes), SHA-256
  `46ee831c4b8f56a679a1563967aa4fb83f5bad66beb8fe3919497f21f813560a`,
  inspecionado (versão 0.7.0 presente; nenhum marcador de
  chave/gerador/licença). **Sem assinatura digital** — certificado
  segue decisão pendente do vendedor; aviso de editor desconhecido
  esperado ("Mais informações → Executar assim mesmo").

### Instalador e desinstalador
- Guiado, por usuário, sem administrador; caminho configurável;
  atalhos na área de trabalho e menu Iniciar; versão registrada
  (DisplayVersion/EstimatedSize) no Windows.
- Travas novas: recusa Windows 32 bits (runtime é 64 bits) e recusa
  downgrade sobre versão mais nova instalada, sem alterar nada.
- Desinstalação preserva banco, backups e ativação por padrão;
  remoção definitiva exige duas confirmações explícitas.

### Separação administrativa
- Chave privada e gerador continuam fora do projeto, do pacote e do
  repositório (pasta exclusiva do vendedor). Staging e pacote de
  atualização recusam esse material por nome e conteúdo, com teste.

### Atualizador
- Modelo `.c4update` assinado mantido e evoluído: consulta de
  disponibilidade (`check_update_available`) sem aplicar nada,
  validação de assinatura/integridade antes de executar, backup
  prévio, preservação de banco/configurações/licença, reversão em
  falha e **histórico acumulado** de atualizações
  (`historico-atualizacoes.json`), além do registro da última.

### Banco e migrações
- Versão de schema controlada (`PRAGMA user_version`, atual 1):
  banco legado (0) migra na abertura **com backup automático prévio**
  em `backups/`; banco de versão futura é recusado sem ser tocado.
  Backup antigo continua restaurável; dados nunca sobrescritos.

### Documentação
- `docs/GUIA_DO_CLIENTE.md`: instalação, primeiro acesso, ativação,
  configuração, uso básico, backup/restauração, atualização,
  desinstalação/preservação e recuperação, em linguagem acessível.
  Vai dentro do instalador e pode ir em pacote de atualização.
- `docs/HOMOLOGACAO_WINDOWS_FASE4.md`: roteiro passo a passo da
  homologação real, incluindo as ressalvas da Fase 3 (DPAPI,
  persistência após reinicialização, permissão de pasta, Registro,
  restauração com âncora e recuperação administrativa).

## Arquivos criados/alterados/removidos

- Criados: `docs/PLANO_FASE4_C4.md`, `docs/GUIA_DO_CLIENTE.md`,
  `docs/HOMOLOGACAO_WINDOWS_FASE4.md`, `docs/RELATORIO_FASE4_C4.md`,
  `tests/test_fase4_distribuicao.py`.
- Alterados: `c4_auto_center/__init__.py` (0.7.0),
  `c4_auto_center/database.py`, `c4_auto_center/updater.py`,
  `installer/make_icon.py`, `installer/build_installer.py`,
  `installer/C4AutoCenter.nsi`, `README.md`.
- Removidos: nenhum. Não rastreados preservados fora dos commits:
  `docs/AUDITORIA_PRE_COMERCIAL_C4.md`, `assets/` local e os `.bat`
  com diferença de CRLF.

## Testes executados e resultados

- Base antes de alterar: 150 executados, 149 aprovados, 1 ignorado.
- Suíte cumulativa final: **158 executados, 157 aprovados, 0 falhos,
  1 ignorado** — o ignorado é o cruzamento gerador→app, que exige a
  ferramenta do vendedor com a chave privada fora do pacote do
  cliente por desenho; não executado e não apresentado como tal.
- Novos (8): ícone determinístico da fonte e sem dependência externa,
  staging de build limpo sem assets prévio e sem segredos (incl.
  material disfarçado recusado), versão coerente, travas/preservação
  do instalador, migração legada com backup prévio, banco futuro
  recusado sem tocar, consulta/histórico do atualizador com pacote
  assinado e preservação do banco.
- Build real do instalador executado neste ambiente e inspecionado.

## Testes não executados (homologação Windows real pendente)

Instalação em Windows limpo sem Python, primeiro acesso e
persistência após reinicialização no Windows, DPAPI real, licença
após reinicialização, permissão de pasta de dados, falha no Registro,
restauração com âncora válida/com falha no Windows, recuperação
administrativa no Windows, atualização e desinstalação reais.
Roteiro em `docs/HOMOLOGACAO_WINDOWS_FASE4.md`.

## Procedimentos

**Gerar o instalador:** `python3 installer/build_installer.py
--saida <pasta>` (requer Python 3, `ar` e `tar` com zstd; baixa ou
reutiliza do cache as ferramentas oficiais com SHA-256 conferido).
Entregar o `.exe` junto do `.sha256`.

**Atualizar o cliente:** gerar o `.c4update` assinado no gerador do
vendedor e enviar ao cliente; ele aplica em Configurações →
Atualização do sistema, com backup e reversão automáticos.

## Riscos e pendências para homologação comercial

1. Homologação Windows real completa (roteiro próprio) — bloqueante
   para liberar comercialmente.
2. Certificado de assinatura do instalador (decisão/custo do
   vendedor) ou Microsoft Store; hoje sem assinatura.
3. Cifrar o material do gerador com senha do proprietário e backup
   em dois lugares; autorizar tornar o repositório privado.
4. Contas a pagar inexistentes e demais médios/baixos da auditoria
   fora do escopo das fases.
5. Banco/backup sem criptografia própria (orientação no guia).

## Fase 4R — correções, evidências e homologação (25/12/2026)

Rodada corretiva sobre a auditoria independente da Fase 4, na mesma
branch `feature/c4-fase4-distribuicao-comercial` (topo auditado
`efb732ef1b0a0e0d8980fd0492f9d81a79fb3ea7`), incorporando também o
commit local antes não publicado com `tests/test_fase4_distribuicao.py`
e este relatório. **A Fase 4 não é declarada aprovada** e não há
liberação comercial: a homologação no Windows real segue pendente.

### Achados e correções

1. **Reversão do atualizador escondia falha** (`OSError`/`pass` em
   `c4_auto_center/updater.py`). Agora cada arquivo substituído é
   revertido individualmente (temporário + substituição) e conferido
   por SHA-256 contra a cópia de segurança; arquivo novo é removido
   e a remoção conferida. Reversão completa é reportada como
   verificada arquivo a arquivo; reversão incompleta levanta
   `UpdateRollbackError` nomeando recuperados e não recuperados,
   sem afirmar restauração, com cópias de segurança preservadas.
2. **Histórico de atualizações ignorava falha de gravação.**
   `historico-atualizacoes.json` e `ultima-atualizacao.json` são
   gravados atomicamente (temporário na mesma pasta, fsync,
   substituição); histórico anterior ilegível é preservado, nunca
   sobrescrito. Falha de registro não reverte a atualização já
   aplicada, mas volta em `history_error` com `complete=False` e a
   interface avisa a pendência sem declarar sucesso integral.
3. **`tests/test_fase4_distribuicao.py` ausente da branch auditada.**
   Publicado e ampliado: assets sem arquivos prévios, build/staging,
   bloqueio de privados (staging e pacote), pacote assinado válido,
   adulterado e downgrade recusados, atualização bem-sucedida,
   reversão verificada, falha na própria reversão, histórico,
   falha de gravação do histórico, gravação atômica, migração
   antiga, backup pré-migração, banco futuro recusado e preservação
   de dados/licença.
4. **Migrações reforçadas** (`c4_auto_center/database.py`): backup
   pré-migração com nome único (nunca sobrescreve cópia anterior) e
   integridade verificada antes de migrar; sem backup íntegro,
   nenhuma migração começa e o banco fica intacto; falha durante a
   migração fecha a abertura com erro claro e preserva a cópia;
   `user_version` negativa recusada.

### Arquivos da Fase 4R

- Alterados: `c4_auto_center/updater.py`, `c4_auto_center/app.py`
  (aviso de pendência de registro), `c4_auto_center/database.py`,
  `tests/test_fase4_distribuicao.py`, `docs/RELATORIO_FASE4_C4.md`.
- Mantidos: `docs/PLANO_FASE4_C4.md`, `docs/GUIA_DO_CLIENTE.md`,
  `docs/HOMOLOGACAO_WINDOWS_FASE4.md`, instalador revisado
  (`installer/build_installer.py`, `installer/C4AutoCenter.nsi`,
  `installer/make_icon.py`) sem alteração nesta rodada.
- Removidos: nenhum.

### Testes reais (25/12/2026, neste ambiente Linux)

- Suíte completa `python -m unittest discover -s tests -v`:
  **166 executados, 165 aprovados, 0 falhos, 1 ignorado** (o
  cruzamento gerador→app, que exige a chave privada fora do pacote
  do cliente por desenho; não executado).
- Suíte específica da Fase 4/4R: 16 testes, todos aprovados.
- Nenhum teste anterior removido ou enfraquecido.

### Build e instalador regenerados

- `python3 installer/build_installer.py --saida ~/workspace`
  executado com sucesso: runtime Python 3.12.10 oficial conferido
  por SHA-256, 1.942 arquivos podados com Tkinter/Tcl/Tk e sqlite3
  presentes no staging, staging sem gerador/chave/licença.
- Instalador: `~/workspace/C4-Auto-Center-Instalador-v0.7.0.exe`
  (9.903.772 bytes), SHA-256
  `4ac55eabb011854a61c101539951b4724dabaaef167e5eee2b0c9f6b5403321b`
  (arquivo `.sha256` ao lado, conferido com `sha256sum -c`).
  **Sem assinatura digital** (certificado pendente de decisão do
  vendedor).

### Pendências de homologação Windows real

Não executados aqui e não apresentados como aprovados: Windows
10/11 64 bits sem Python, primeiro acesso, reinicialização, DPAPI
real, Registro, backup/restauração, atualização e reversão reais,
desinstalação preservando dados. Roteiro:
`docs/HOMOLOGACAO_WINDOWS_FASE4.md`.
