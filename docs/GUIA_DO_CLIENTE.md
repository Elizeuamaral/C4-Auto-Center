# C4 Auto Center — Guia do Cliente

Versão 0.7.0 · Sistema de gestão para oficinas · Funciona 100% offline

Este guia foi escrito para quem usa o computador no dia a dia da
oficina, sem linguagem técnica. Guarde-o: ele também fica dentro do
programa instalado, na pasta `docs`.

## 1. Instalação

1. Dê duplo clique no arquivo `C4-Auto-Center-Instalador-v0.7.0.exe`
   enviado pelo vendedor.
2. Se o Windows mostrar um aviso de "editor desconhecido", clique em
   **Mais informações** e depois em **Executar assim mesmo**. Não
   desative nenhuma proteção do Windows.
3. Confira a pasta de instalação (o padrão já vem preenchido e pode
   ser mantido) e clique em **Instalar**. Não é preciso senha de
   administrador e não é preciso instalar Python nem outro programa.
4. Ao terminar, o ícone **C4 Auto Center** aparece na área de
   trabalho e no menu Iniciar. É por ele que você abre o sistema.

Requisitos: Windows 10 ou 11 de 64 bits.

## 2. Primeiro acesso

Na primeira abertura o sistema pede para criar o **usuário
administrador**: nome, usuário e senha (mínimo de 10 caracteres).
Guarde essa senha em lugar seguro: sem outro administrador, não há
recuperação pelo sistema. Se possível, crie um segundo administrador
de confiança em **Configurações → Usuários e acesso**.

Depois do login, cadastre os dados da oficina em **Configurações**
(nome, telefone, endereço e documento): eles aparecem nos orçamentos
e ordens de serviço em PDF.

## 3. Ativação da licença

O sistema funciona em teste por **7 dias** a partir da primeira
abertura, com aviso dos dias restantes. Para ativar:

1. Clique em **Ativar agora** (ou abra Configurações → Licença).
2. Copie o **código da instalação** mostrado na tela e envie ao
   vendedor.
3. Cole o **código de ativação** que o vendedor devolver e confirme.

A ativação é permanente naquele computador e os dados cadastrados no
teste continuam lá. Se trocar de computador, o sistema mostra a tela
de transferência: envie o novo código da instalação ao vendedor e
cole o novo código de ativação — seus dados são preservados.

## 4. Utilização básica

- **Painel:** resumo do dia, agenda e ordens abertas.
- **Agenda:** agendamentos por semana ou mês; o check-in gera a ordem
  de serviço.
- **Ordens de serviço:** quadro com as etapas do serviço; arraste ou
  use os botões para avançar. Ao finalizar, o sistema gera a cobrança
  no Financeiro e o PDF da OS para o cliente.
- **Orçamentos:** monte com serviços e peças, gere o PDF para o
  cliente e, ao aprovar, ele vira ordem de serviço.
- **Clientes e veículos:** cadastro e histórico de cada cliente.
- **Serviços e preços / Peças:** catálogo e estoque da oficina.
- **Financeiro:** contas a receber, pagamento parcial ou total e
  estorno (somente administrador).
- **Relatórios:** faturamento, serviços mais vendidos e outros, em
  PDF ou planilha.

Usuário comum trabalha nos módulos do dia a dia; configurações,
usuários, backup, atualização e exclusões são só do administrador.

## 5. Backup e restauração

Em **Configurações → Backup**, gere uma cópia do banco de dados e
guarde-a fora do computador (pendrive ou nuvem), de preferência toda
semana. O backup contém os dados da oficina: trate-o como documento
importante e não o envie a terceiros.

Para restaurar, use **Configurações → Restaurar backup** e escolha o
arquivo. O sistema confere o arquivo antes de substituir qualquer
coisa e guarda uma cópia de segurança automática da base atual: um
arquivo errado ou danificado **não** apaga seus dados.

## 6. Atualização do programa

Quando comprar uma atualização, o vendedor envia um arquivo
`.c4update`. Em **Configurações → Atualização do sistema**, clique em
**Aplicar atualização...**, selecione o arquivo e confirme. O sistema
confere a assinatura antes de alterar qualquer coisa, faz backup
automático e preserva banco, configurações e ativação. Se algo
falhar no meio, ele volta sozinho para a versão anterior. Ao final,
feche e abra pelo ícone para usar a versão nova.

Nunca aplique arquivo de atualização vindo de outra pessoa: se a
assinatura não conferir, o sistema recusa e nada é alterado.

## 7. Desinstalação e preservação dos dados

Desinstale pelo menu Iniciar (**Desinstalar o C4 Auto Center**) ou
pelas configurações do Windows. O desinstalador pergunta se quer
apagar também os dados: escolha **Não** para manter clientes, ordens,
financeiro, backups e ativação (recomendado se for reinstalar). A
remoção definitiva pede uma segunda confirmação e não pode ser
desfeita.

## 8. Recuperação de problemas

- **O Windows bloqueou o instalador:** use "Mais informações →
  Executar assim mesmo". Não desative o SmartScreen nem o Controle de
  Aplicativo Inteligente.
- **Esqueci a senha:** outro administrador redefine em Configurações
  → Usuários e acesso. Sem outro administrador, fale com o vendedor.
- **O sistema travou após 7 dias:** seus dados estão guardados;
  ative com o código do vendedor para continuar de onde parou.
- **Mensagem sobre âncora/trilha de auditoria:** não apague arquivos;
  um administrador deve seguir a recuperação indicada na tela ou
  falar com o vendedor.
- **Computador novo:** instale, restaure o backup mais recente e faça
  a transferência de licença com o vendedor.

Em qualquer dúvida, fale com o vendedor informando a versão mostrada
no rodapé do menu do sistema.
