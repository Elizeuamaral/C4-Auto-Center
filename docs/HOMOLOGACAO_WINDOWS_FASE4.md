# C4 Auto Center — Homologação no Windows real (Fase 4)

Roteiro para o vendedor executar no Windows dele antes de liberar a
v0.7.0 para comercialização. Nada aqui foi executado no ambiente de
desenvolvimento (Linux): cada item só é aprovado com a evidência
anotada (print ou descrição do resultado).

Pré-requisitos: instalador `C4-Auto-Center-Instalador-v0.7.0.exe` e o
arquivo `.sha256` correspondente; conferir o SHA-256 do instalador
antes de instalar (PowerShell: `Get-FileHash <arquivo>`).

## Instalação e primeiro acesso

1. [ ] Instalar em Windows 10/11 64 bits **sem Python instalado**:
   instalação guiada conclui, ícone na área de trabalho e no menu
   Iniciar, sistema abre pelo ícone sem janela preta.
2. [ ] Anotar o aviso do Windows na instalação (editor desconhecido /
   SmartScreen / Controle de Aplicativo Inteligente) e o passo usado,
   sem desativar proteção.
3. [ ] Primeiro acesso: criar administrador, entrar, cadastrar dados
   da oficina, um cliente, um veículo e uma ordem de serviço.
4. [ ] Fechar, **reinicializar o computador** e reabrir: dados,
   login e estado da licença/teste persistem.
5. [ ] Conferir a versão 0.7.0 no rodapé do menu e em
   Configurações → Atualização do sistema.

## Licenciamento e DPAPI (ressalvas da Fase 3)

6. [ ] Ativar com código gerado no gerador do vendedor; fechar e
   reabrir: continua ativado.
7. [ ] Copiar a pasta de dados para outro usuário/computador e abrir:
   a licença protegida (DPAPI) não abre no outro ambiente e os dados
   originais não são sobrescritos.
8. [ ] Transferência legítima: gerar novo código da instalação na
   tela de trava, ativar com novo código e conferir os dados.
9. [ ] Falha de permissão na pasta de dados: remover permissão de
   escrita, abrir o sistema e conferir erro claro sem perda da
   licença; restaurar a permissão e conferir a recuperação.
10. [ ] Falha de gravação no Registro do Windows (ambiente de teste):
    erro exposto no status da licença, sem sucesso silencioso.

## Backup, restauração e âncora

11. [ ] Gerar backup, cadastrar um cliente novo, restaurar o backup:
    o cliente novo some, o restante volta, login é pedido de novo.
12. [ ] Restaurar com âncora válida: verificação da trilha íntegra.
13. [ ] Simular falha de gravação da âncora na restauração (pasta da
    âncora sem escrita): pendência sinalizada, dados restaurados
    preservados, próxima abertura mostra a pendência e a recuperação
    administrativa resolve sem apagar registros.

## Atualização e desinstalação

14. [ ] Aplicar `.c4update` assinado de versão maior gerado pelo
    vendedor: versão muda, dados/configurações/ativação preservados,
    histórico de atualizações registrado.
15. [ ] Tentar aplicar pacote adulterado e pacote de versão menor:
    recusados sem alterar o sistema.
16. [ ] Instalar o instalador v0.7.0 sobre instalação mais nova
    (quando houver): anti-downgrade recusa sem alterar nada.
17. [ ] Desinstalar escolhendo **manter os dados**: programa some,
    dados/backups/ativação permanecem; reinstalar e conferir tudo.
18. [ ] Desinstalar escolhendo apagar com as duas confirmações
    (só em ambiente de teste): dados removidos.

## Registro do resultado

Para cada item: aprovado/reprovado, data, versão do Windows e
evidência. A liberação comercial só acontece com todos os itens
aprovados ou com ressalva aceita expressamente pelo vendedor.
