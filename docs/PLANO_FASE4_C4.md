# C4 Auto Center — Plano da Fase 4: Distribuição e Comercialização

Data: 23/12/2026. Base: `feature/c4-fase3r3-integridade-final`,
commit `09d4fafcacff4f6237476d81170e5eb62067bcdc`. Branch:
`feature/c4-fase4-distribuicao-comercial`. Versão da distribuição:
**0.7.0** (consolida Fases 1–3R3 sobre a 0.6.0).

> Esta fase prepara a distribuição. Ela **não** libera o programa para
> comercialização: a aprovação comercial depende da homologação real
> no Windows (instalação, atualização, licenciamento/DPAPI, segurança
> e preservação de dados), registrada como pendente no relatório.

## 1. Diagnóstico do estado atual

- Empacotamento existente: instalador NSIS por usuário
  (`installer/C4AutoCenter.nsi` + `installer/build_installer.py`) com
  runtime Python 3.12.10 oficial embutido e podado (Tkinter/sqlite3),
  ferramentas fixadas por versão e SHA-256. O instalador da v0.5.0 foi
  confirmado pelo vendedor no Windows dele.
- **A6 (build não reproduzível):** `assets/` (ícone .ico/.png) não está
  versionado; um clone limpo não compila o instalador. Além disso,
  `installer/make_icon.py` depende de Pillow e de fonte do sistema.
- Instalador atual já tem: atalhos área de trabalho/menu Iniciar,
  caminho configurável (página de diretório), versão registrada no
  Windows, desinstalador que pergunta antes de apagar dados (padrão:
  manter). Faltam: trava de arquitetura 64 bits, trava de downgrade
  (instalar versão antiga sobre nova), segunda confirmação para
  remoção definitiva e tamanho estimado registrado.
- Atualizador `.c4update` assinado já valida assinatura/hash, faz
  backup, reverte em falha e preserva banco/licença. Falta histórico
  acumulado de atualizações (hoje só a última) e uma consulta de
  disponibilidade reutilizável.
- Migrações do banco são aditivas/idempotentes, mas sem versão de
  schema (`PRAGMA user_version` sempre 0) e sem backup automático
  antes de alteração estrutural na abertura.
- Gerador/chave privada já separados fora do projeto e do pacote,
  com recusas por nome/conteúdo no instalador e no atualizador.
- Instalador **sem assinatura digital** (certificado é decisão
  pendente do vendedor): o Windows pode mostrar aviso de editor
  desconhecido/SmartScreen.
- Repositório público (decisão do proprietário, não alterada aqui).

### PyInstaller x NSIS + runtime embutido

Avaliação registrada: PyInstaller geraria um executável único, mas
exige build no próprio Windows para um binário confiável, adiciona
dependência de build e muda o modelo de atualização por arquivo
`.c4update` já validado. O modelo atual (NSIS + runtime oficial
embutido, compilável e inspecionável neste ambiente, já confirmado
pelo vendedor no Windows) atende ao objetivo sem substituir o que
funciona por algo simplificado. **Decisão: manter NSIS + runtime
embutido** e fechar as lacunas acima.

## 2. Arquivos envolvidos

- `c4_auto_center/__init__.py` — versão 0.7.0.
- `installer/make_icon.py` — geração do ícone só com biblioteca
  padrão, determinística, sem Pillow/fonte externa (fecha o A6 sem
  depender de binário versionado).
- `installer/build_installer.py` — gera os assets no staging a partir
  da fonte, inclui o guia do cliente, confere o staging e emite o
  SHA-256 do instalador.
- `installer/C4AutoCenter.nsi` — 64 bits, anti-downgrade, tamanho
  estimado, segunda confirmação na remoção definitiva.
- `c4_auto_center/updater.py` — histórico de atualizações e consulta
  de disponibilidade; guia do cliente permitido no pacote.
- `c4_auto_center/database.py` — versão de schema controlada e
  backup antes de migração estrutural.
- `docs/GUIA_DO_CLIENTE.md` — documentação do cliente final.
- `docs/HOMOLOGACAO_WINDOWS_FASE4.md` — roteiro de homologação real.
- `tests/test_fase4_distribuicao.py` — testes novos.
- `README.md` — versão e processo de build atualizados.

## 3. Riscos

- Sem Windows real aqui: instalador, DPAPI, Registro e reinicialização
  só são homologados pelo vendedor (roteiro próprio).
- Sem certificado: aviso de editor desconhecido na instalação.
- Ícone gerado por código difere em detalhe do anterior (mesma marca,
  cores e tamanhos); conferir visualmente na homologação.
- `user_version` novo: backups antigos (0) continuam aceitos e
  migrados; backup de versão futura é recusado com mensagem clara.

## 4. Critérios de aceitação (desta fase, neste ambiente)

1. Build do instalador a partir da árvore do projeto sem `assets/`
   prévio, com ferramentas fixadas e SHA-256 conferidos.
2. Staging/instalador sem chave privada, gerador, banco ou licença.
3. Suíte cumulativa completa aprovada, sem teste removido/enfraquecido.
4. Banco antigo abre e migra com backup prévio; dados preservados.
5. Atualização assinada aplica, falha reverte e histórico registra.
6. Documentação do cliente e roteiro de homologação entregues.
7. Branch publicada, `main` intacta, sem merge.

Critérios que **não** podem ser fechados aqui e ficam pendentes:
instalação em Windows limpo sem Python, DPAPI real, persistência após
reinicialização, permissão de pasta, Registro do Windows, restauração
com âncora no Windows real e recuperação administrativa no Windows.
