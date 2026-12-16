@echo off
setlocal
title C4 Auto Center - Teste com dados de exemplo
cd /d "%~dp0"

rem C4 Auto Center v0.4.1 - atalho de abertura para Windows.
rem Testa de verdade se existe um Python 3.10+ funcionando antes de
rem abrir o sistema. Se o computador tiver so o gerenciador "py"
rem (pymanager) sem nenhum Python instalado, oferece instalar na
rem hora com "py install default", com a confirmacao do usuario.

set "ARGS=--demo"
set "PYCMD="
set "TEM_PY=0"
set "INSTALOU=0"
set "ORIGEM="

rem Nao instalar nada sem perguntar: desliga a instalacao automatica
rem do gerenciador py enquanto este arquivo so esta testando.
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=0"

rem --- Teste 1: comando py (gerenciador novo ou lancador classico) ---
where py >nul 2>nul
if errorlevel 1 goto testa_python
set "TEM_PY=1"
set "PYVER=nenhum"
for /f "delims=" %%V in ('py -3 --version 2^>nul') do set "PYVER=%%V"
if not "%PYVER:~0,9%"=="Python 3." goto testa_python
set "PYCMD=py -3"
set "ORIGEM=py"
goto confere_versao

rem --- Teste 2: comando python ---
:testa_python
where python >nul 2>nul
if errorlevel 1 goto sem_python
set "PYPATH=nenhum"
for /f "delims=" %%P in ('where python 2^>nul') do (
    set "PYPATH=%%P"
    goto checa_caminho
)
:checa_caminho
rem O atalho da Microsoft Store fica em WindowsApps e nao e um Python
rem de verdade (ele so abre a loja). Se o gerenciador py existe, ele
rem ja foi testado acima, entao aqui esse caminho nao serve.
if not "%PYPATH:WindowsApps=%"=="%PYPATH%" goto sem_python
set "PYVER=nenhum"
for /f "delims=" %%V in ('python --version 2^>nul') do set "PYVER=%%V"
if not "%PYVER:~0,9%"=="Python 3." goto sem_python
set "PYCMD=python"
set "ORIGEM=python"
goto confere_versao

rem --- Confere se a versao encontrada serve (3.10 ou superior) ---
:confere_versao
%PYCMD% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if not errorlevel 1 goto executar
if "%INSTALOU%"=="1" goto falhou
if "%ORIGEM%"=="py" goto testa_python
goto sem_python

rem --- Nenhum Python funcionando foi encontrado ---
:sem_python
echo.
echo ============================================================
echo   Falta instalar o Python neste computador
echo ============================================================
echo.
echo O C4 Auto Center precisa do Python 3 para abrir, e ele ainda
echo nao esta instalado (ou nao esta funcionando) neste computador.
echo.
if "%TEM_PY%"=="1" goto oferece_instalar
echo Para instalar:
echo   1. Baixe o Python em https://www.python.org/downloads/
echo   2. Na instalacao, marque a opcao: Add python.exe to PATH
echo   3. Depois, clique neste arquivo de novo.
echo.
pause
exit /b 1

:oferece_instalar
echo Este computador ja tem o gerenciador "py", entao da para
echo instalar o Python agora, sem sair desta janela. Precisa de
echo internet e pode demorar alguns minutos.
echo.
choice /C SN /N /M "Quer instalar o Python agora? Aperte S para sim ou N para nao: "
if errorlevel 2 goto manual
if not errorlevel 1 goto manual
echo.
echo Instalando o Python, aguarde e nao feche esta janela...
echo.
py install default
if errorlevel 1 goto falhou
set "INSTALOU=1"
set "PYVER=nenhum"
for /f "delims=" %%V in ('py -3 --version 2^>nul') do set "PYVER=%%V"
if not "%PYVER:~0,9%"=="Python 3." goto falhou
set "PYCMD=py -3"
set "ORIGEM=py"
echo.
echo Python instalado. Abrindo o C4 Auto Center...
goto confere_versao

:manual
echo.
echo Sem problema. Para instalar depois, faca um destes caminhos:
echo.
echo   Opcao 1: abra o Prompt de Comando e rode:  py install default
echo   Opcao 2: baixe em https://www.python.org/downloads/ e marque
echo            a opcao "Add python.exe to PATH" na instalacao.
echo.
echo Depois de instalar, clique neste arquivo de novo.
echo.
pause
exit /b 1

:falhou
echo.
echo A instalacao automatica nao deu certo.
echo Tente o caminho manual:
echo.
echo   Opcao 1: abra o Prompt de Comando e rode:  py install default
echo   Opcao 2: baixe em https://www.python.org/downloads/ e marque
echo            a opcao "Add python.exe to PATH" na instalacao.
echo.
echo Se continuar falhando, tire um print desta janela e envie
echo para o C4.
echo.
pause
exit /b 1

rem --- Abre o sistema com o interpretador que passou nos testes ---
:executar
%PYCMD% main.py %ARGS%
if errorlevel 1 (
    echo.
    echo O C4 Auto Center fechou com erro. Tire um print desta
    echo janela e envie para o C4.
    echo.
    pause
    exit /b 1
)
exit /b 0
