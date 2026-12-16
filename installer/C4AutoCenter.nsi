; C4 Auto Center - instalador Windows (NSIS)
; Gera C4-Auto-Center-Instalador-v<VERSION>.exe
;
; - Instalacao por usuario, SEM pedir administrador:
;   %LOCALAPPDATA%\Programs\C4AutoCenter
; - Icone "C4 Auto Center" na AREA DE TRABALHO e no menu Iniciar,
;   com o icone da marca C4; abre sem janela preta de console
;   (runtime Python embutido, pythonw.exe).
; - Desinstalador registrado no Windows; pergunta antes de apagar
;   os dados (%APPDATA%\C4AutoCenter). Instalar por cima preserva
;   dados, configuracoes e ativacao (ficam fora da pasta do programa).
; - Ainda NAO assinado digitalmente: o Windows pode avisar sobre
;   editor desconhecido ("Mais informacoes" > "Executar assim mesmo").
;
; Compilar com installer/build_installer.py (baixa NSIS e o runtime
; oficiais, monta a pasta de staging e chama o makensis com:
;   -DVERSION=0.5.1 -DSTAGING=<pasta> -DOUTFILE=<arquivo.exe>)

Unicode True
RequestExecutionLevel user
SetCompressor /SOLID lzma

!ifndef VERSION
  !define VERSION "0.5.1"
!endif
!ifndef STAGING
  !define STAGING "staging"
!endif
!ifndef OUTFILE
  !define OUTFILE "C4-Auto-Center-Instalador-v${VERSION}.exe"
!endif

!define APPNAME "C4 Auto Center"
!define PUBLISHER "C4 Auto Center"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\C4AutoCenter"

Name "${APPNAME}"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\C4AutoCenter"
InstallDirRegKey HKCU "Software\C4AutoCenter" "InstallDir"
Icon "${STAGING}\assets\c4-auto-center.ico"
UninstallIcon "${STAGING}\assets\c4-auto-center.ico"
BrandingText "${APPNAME} v${VERSION}"
ShowInstDetails show
ShowUninstDetails show

VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${APPNAME}"
VIAddVersionKey "FileDescription" "Instalador do ${APPNAME} - gestao para oficinas"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "CompanyName" "${PUBLISHER}"

Page directory
Page instfiles

Section "Instalar"
  SetOutPath "$INSTDIR"

  ; Programa (dados e licenca ficam em %APPDATA%\C4AutoCenter,
  ; fora daqui: atualizar por cima nao apaga nada do cliente)
  File /r "${STAGING}\c4_auto_center"
  File /r "${STAGING}\assets"
  File "${STAGING}\main.py"
  File "${STAGING}\README.md"
  File "${STAGING}\LEIA-ME-TESTE.txt"
  File "${STAGING}\1 - TESTAR com dados de exemplo.bat"
  File "${STAGING}\2 - ABRIR C4 Auto Center.bat"

  ; Runtime Python embutido (com Tkinter): o cliente nao instala nada
  SetOutPath "$INSTDIR\runtime"
  File /r "${STAGING}\runtime\*.*"
  SetOutPath "$INSTDIR"

  ; Atalhos com o icone da marca, sem janela de console (pythonw)
  CreateShortcut "$DESKTOP\C4 Auto Center.lnk" \
    "$INSTDIR\runtime\pythonw.exe" '"$INSTDIR\main.py"' \
    "$INSTDIR\assets\c4-auto-center.ico" 0
  CreateDirectory "$SMPROGRAMS\C4 Auto Center"
  CreateShortcut "$SMPROGRAMS\C4 Auto Center\C4 Auto Center.lnk" \
    "$INSTDIR\runtime\pythonw.exe" '"$INSTDIR\main.py"' \
    "$INSTDIR\assets\c4-auto-center.ico" 0
  CreateShortcut "$SMPROGRAMS\C4 Auto Center\C4 Auto Center (demonstracao).lnk" \
    "$INSTDIR\runtime\pythonw.exe" '"$INSTDIR\main.py" --demo' \
    "$INSTDIR\assets\c4-auto-center.ico" 0
  CreateShortcut "$SMPROGRAMS\C4 Auto Center\Desinstalar o C4 Auto Center.lnk" \
    "$INSTDIR\Desinstalar.exe" "" "$INSTDIR\assets\c4-auto-center.ico" 0

  ; Desinstalador registrado no Windows
  WriteUninstaller "$INSTDIR\Desinstalar.exe"
  WriteRegStr HKCU "Software\C4AutoCenter" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "${PUBLISHER}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" \
    "$INSTDIR\assets\c4-auto-center.ico"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" \
    '"$INSTDIR\Desinstalar.exe"'
  WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1

  DetailPrint "Instalado em $INSTDIR"
  DetailPrint "Icone criado na area de trabalho e no menu Iniciar."
SectionEnd

Section "Uninstall"
  ; Atalhos
  Delete "$DESKTOP\C4 Auto Center.lnk"
  Delete "$SMPROGRAMS\C4 Auto Center\C4 Auto Center.lnk"
  Delete "$SMPROGRAMS\C4 Auto Center\C4 Auto Center (demonstracao).lnk"
  Delete "$SMPROGRAMS\C4 Auto Center\Desinstalar o C4 Auto Center.lnk"
  RMDir "$SMPROGRAMS\C4 Auto Center"

  ; Programa
  RMDir /r "$INSTDIR\runtime"
  RMDir /r "$INSTDIR\c4_auto_center"
  RMDir /r "$INSTDIR\assets"
  Delete "$INSTDIR\main.py"
  Delete "$INSTDIR\README.md"
  Delete "$INSTDIR\LEIA-ME-TESTE.txt"
  Delete "$INSTDIR\1 - TESTAR com dados de exemplo.bat"
  Delete "$INSTDIR\2 - ABRIR C4 Auto Center.bat"
  Delete "$INSTDIR\Desinstalar.exe"
  RMDir "$INSTDIR"

  DeleteRegKey HKCU "${UNINSTALL_KEY}"
  ; So o caminho de instalacao: a chave tambem guarda o espelho da
  ; licenca, que so sai se o usuario mandar apagar os dados abaixo.
  DeleteRegValue HKCU "Software\C4AutoCenter" "InstallDir"

  ; Dados: pergunta antes de apagar (padrao: manter)
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 \
    "Apagar tambem os dados do sistema (clientes, ordens, financeiro e ativacao) guardados em %APPDATA%\C4AutoCenter?$\n$\nEscolha NAO para manter os dados (recomendado se for reinstalar)." \
    IDNO manter_dados
  RMDir /r "$APPDATA\C4AutoCenter"
  DeleteRegKey HKCU "Software\C4AutoCenter"
  DetailPrint "Dados apagados."
  Goto fim
  manter_dados:
  DetailPrint "Dados mantidos em %APPDATA%\C4AutoCenter."
  fim:
SectionEnd
