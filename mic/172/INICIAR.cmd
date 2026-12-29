@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "OUT=Resultado-WASAPI-MIC172-%RANDOM%-%RANDOM%.txt"
set "BUILD=local-%RANDOM%-%RANDOM%"
mkdir "%BUILD%" || goto fail
echo MIC WASAPI MIC172 Windows x64 >"%OUT%"
ver >>"%OUT%"
echo %PROCESSOR_IDENTIFIER% >>"%OUT%"
set "FINDER=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%FINDER%" goto compiler
"%FINDER%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath >"%BUILD%\vs.txt"
set "VSROOT="
set /p "VSROOT="<"%BUILD%\vs.txt"
if not defined VSROOT goto compiler
call "%VSROOT%\Common7\Tools\VsDevCmd.bat" -arch=x64 -host_arch=x64
:compiler
where cl >nul 2>nul || goto missing
set "CCMIC=cl /nologo /std:c++20 /EHsc /O2 /fp:precise /utf-8 /DNOMINMAX /D_WIN32_WINNT=0x0600"
echo Preparando os testes...
for %%I in (v5 candidate) do (
 call :build %%I verify || goto fail
 "%BUILD%\%%Iverify.exe" >>"%OUT%" 2>&1 || goto fail
 call :build %%I bytes || goto fail
 "%BUILD%\%%Ibytes.exe" "%BUILD%\%%I.bin" >>"%OUT%" 2>&1 || goto fail
 %CCMIC% /I%%I /DFACTORY=make_%%I /DAUDIO_NS=audio_%%I /DMIC_TYPE=Mic_%%I /DTIMER_TYPE=Timer_%%I /DMETRIC_TYPE=Metric_%%I /DBUDGET_TYPE=Budget_%%I /DMS_FUNCTION=ms_%%I /c bridge.cpp /Fo"%BUILD%\%%Ibridge.obj" >>"%OUT%" 2>&1 || goto fail
)
fc.exe /B "%BUILD%\v5.bin" "%BUILD%\candidate.bin" >nul
if errorlevel 2 goto fail
if errorlevel 1 goto diff
echo BYTES_OK 50724864 >>"%OUT%"
%CCMIC% check.cpp /Fo"%BUILD%\check.obj" /Fe"%BUILD%\check.exe" >>"%OUT%" 2>&1 || goto fail
"%BUILD%\check.exe" >>"%OUT%" 2>&1 || goto fail
%CCMIC% switchcheck.cpp "%BUILD%\v5bridge.obj" "%BUILD%\candidatebridge.obj" /Fo"%BUILD%\switchcheck.obj" /Fe"%BUILD%\switchcheck.exe" >>"%OUT%" 2>&1 || goto fail
"%BUILD%\switchcheck.exe" >>"%OUT%" 2>&1 || goto fail
%CCMIC% wasapi.cpp "%BUILD%\v5bridge.obj" "%BUILD%\candidatebridge.obj" /Fo"%BUILD%\wasapi.obj" /Fe"%BUILD%\wasapi.exe" >>"%OUT%" 2>&1 || goto fail
echo Conecte e confirme uma saida de audio ativa no Windows.
echo Teste silencioso de cerca de 5 minutos, alem da compilacao.
echo Feche programas que usam a saida de audio.
choice /C SN /N /M "Usar modo exclusivo silencioso a 48 kHz? [S/N] "
if errorlevel 3 goto fail
if errorlevel 2 goto cancel
if not errorlevel 1 goto fail
"%BUILD%\wasapi.exe" >>"%OUT%" 2>&1 || goto fail
echo FIM >>"%OUT%"
echo Teste concluido.
goto end
:build
%CCMIC% /I%1 %2.cpp /Fo"%BUILD%\%1%2.obj" /Fe"%BUILD%\%1%2.exe" >>"%OUT%" 2>&1
exit /b %errorlevel%
:cancel
echo Cancelado >>"%OUT%"
goto end
:missing
echo Instale Visual Studio Build Tools com Desenvolvimento para desktop com C++ e Windows SDK.
echo Compilador MSVC ausente >>"%OUT%"
goto fail
:diff
echo Saida diferente da base >>"%OUT%"
:fail
echo Teste incompleto. Envie o TXT para diagnostico.
echo INCOMPLETO >>"%OUT%"
:end
echo Arquivo para enviar: %OUT%
popd
pause
