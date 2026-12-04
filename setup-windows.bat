@echo off
setlocal DisableDelayedExpansion
rem Penyiapan pertama di Windows (native, bukan lewat subsistem Linux). Python dan Node dipasang lewat winget hanya dengan persetujuanmu.
rem Tanpa argumen, launcher langsung menjalankan mode direct. Gunakan --router untuk 9Router yang sudah berjalan.

set "ACTION=run"
set "MODE=direct"
set "INTERACTIVE=0"
set "MODE_SET=0"
set "CHECK_SET=0"
set "OPENCODE=0"
set "T3CODE=0"
if "%~1"=="" (
  set "INTERACTIVE=1"
  goto :args_ok
)
:parse_args
if "%~1"=="" goto :args_ok
if /i "%~1"=="--help" goto :help
if /i "%~1"=="-h" goto :help
if /i "%~1"=="--direct" goto :set_direct
if /i "%~1"=="--router" goto :set_router
if /i "%~1"=="--check" goto :set_check
if /i "%~1"=="--opencode" goto :set_opencode
if /i "%~1"=="--t3code" goto :set_t3code
goto :bad_args

:set_direct
if "%MODE_SET%"=="1" goto :bad_args
set "MODE=direct"
set "MODE_SET=1"
shift
goto :parse_args

:set_router
if "%MODE_SET%"=="1" goto :bad_args
set "MODE=router"
set "MODE_SET=1"
shift
goto :parse_args

:set_check
if "%CHECK_SET%"=="1" goto :bad_args
set "ACTION=check"
set "CHECK_SET=1"
shift
goto :parse_args

:set_opencode
set "OPENCODE=1"
shift
goto :parse_args

:set_t3code
set "OPENCODE=1"
set "T3CODE=1"
shift
goto :parse_args

:args_ok
set "CLIENT_ARGS="
if "%OPENCODE%"=="1" set "CLIENT_ARGS=%CLIENT_ARGS% --opencode"
if "%T3CODE%"=="1" set "CLIENT_ARGS=%CLIENT_ARGS% --t3code"
goto :validate_environment

:validate_environment
set "ARCH_OK=0"
if /i "%PROCESSOR_ARCHITECTURE%"=="AMD64" set "ARCH_OK=1"
if /i "%PROCESSOR_ARCHITECTURE%"=="ARM64" set "ARCH_OK=1"
if /i "%PROCESSOR_ARCHITEW6432%"=="AMD64" set "ARCH_OK=1"
if /i "%PROCESSOR_ARCHITEW6432%"=="ARM64" set "ARCH_OK=1"
if "%ARCH_OK%"=="0" (
  echo Arsitektur %PROCESSOR_ARCHITECTURE% / %PROCESSOR_ARCHITEW6432% tidak didukung. Gunakan Windows 10/11 x64 atau ARM64.
  exit /b 1
)

set "PYEXE="
set "PYARG="
set "NODEOK=0"
call :find_python
call :find_node
if "%ACTION%"=="check" goto :do_check

if not defined PYEXE goto :install_python
:after_python
if "%NODEOK%"=="1" goto :launch
goto :install_node
:after_node
if "%NODEOK%"=="1" goto :launch
echo Node.js 18+ belum terdeteksi di sesi ini. Tutup jendela ini, buka terminal baru, lalu jalankan setup-windows.bat lagi.
goto :fail

:launch
if /i "%MODE%"=="direct" goto :launch_direct
"%PYEXE%" %PYARG% -B "%~dp0scripts\first_run.py" --mode router %CLIENT_ARGS%
goto :launched
:launch_direct
"%PYEXE%" %PYARG% -B "%~dp0scripts\first_run.py" --mode direct %CLIENT_ARGS%
:launched
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" (
  if "%INTERACTIVE%"=="1" pause
  exit /b 0
)
echo.
echo Penyiapan berhenti dengan kode %RC%.
if "%INTERACTIVE%"=="1" pause
exit /b %RC%

:do_check
if not defined PYEXE goto :check_no_python
if /i "%MODE%"=="direct" goto :check_direct
"%PYEXE%" %PYARG% -B "%~dp0scripts\first_run.py" --check --mode router %CLIENT_ARGS%
goto :check_done
:check_direct
"%PYEXE%" %PYARG% -B "%~dp0scripts\first_run.py" --check --mode direct %CLIENT_ARGS%
:check_done
set "RC=%ERRORLEVEL%"
if "%NODEOK%"=="0" echo Node.js 18+ belum ditemukan; jalankan tanpa --check untuk menawarkan pemasangan lewat winget.
if "%INTERACTIVE%"=="1" pause
exit /b %RC%

:check_no_python
echo Python 3.8+ belum ditemukan. Rencana ^(tidak dijalankan pada --check^): winget install --id Python.Python.3.13 --exact --source winget
if "%NODEOK%"=="0" echo Node.js 18+ belum ditemukan. Rencana ^(tidak dijalankan pada --check^): winget install --id OpenJS.NodeJS.LTS --exact --source winget
if "%INTERACTIVE%"=="1" pause
exit /b 1

:install_python
where winget >nul 2>nul
if errorlevel 1 goto :no_winget
echo Python 3.8+ belum ditemukan. Rencana: winget install --id Python.Python.3.13 --exact --source winget
choice /C YT /N /M "Pasang Python sekarang? [Y=ya, T=tidak] "
if not "%ERRORLEVEL%"=="1" goto :declined
winget install --id Python.Python.3.13 --exact --source winget
call :find_python
if not defined PYEXE (
  echo Python belum terdeteksi setelah upaya pemasangan. Tutup jendela ini, buka terminal baru, lalu jalankan lagi.
  goto :fail
)
goto :after_python

:install_node
where winget >nul 2>nul
if errorlevel 1 goto :no_winget
echo Node.js 18+ belum ditemukan. Rencana: winget install --id OpenJS.NodeJS.LTS --exact --source winget
choice /C YT /N /M "Pasang Node.js sekarang? [Y=ya, T=tidak] "
if not "%ERRORLEVEL%"=="1" goto :declined
winget install --id OpenJS.NodeJS.LTS --exact --source winget
call :find_node
goto :after_node

:declined
echo Dibatalkan. Tidak ada yang diubah.
exit /b 1

:no_winget
echo winget tidak tersedia. Pasang manual lalu jalankan lagi:
echo   Python: https://www.python.org/downloads/windows/
echo   Node.js: https://nodejs.org/
goto :fail

:fail
if "%INTERACTIVE%"=="1" pause
exit /b 1

:bad_args
echo Opsi tidak dikenal atau bertentangan. Didukung: --direct, --router, --opencode, --t3code, --check, --help.
echo Opsi lanjutan: py -3 scripts\connect.py --mode router atau --mode direct dengan flag lain.
exit /b 2

:help
echo Penggunaan: setup-windows.bat [--direct ^| --router] [--opencode ^| --t3code] [--check] [--help]
echo.
echo   tanpa argumen  mulai API lokal Direct; tidak menghubungi 9Router
echo   --router       daftarkan ke 9Router yang sudah berjalan
echo   --direct       API OpenAI-compatible lokal saja, tanpa 9Router
echo   --opencode     tulis konfigurasi provider global OpenCode
echo   --t3code       siapkan konfigurasi OpenCode untuk T3 Code
echo   --check        periksa saja; tidak memasang, menulis, atau membuka browser
echo Python dan Node dipasang lewat winget hanya setelah kamu setuju. 9Router tidak pernah dipasang oleh skrip ini.
exit /b 0

:find_python
set "PYEXE="
set "PYARG="
where py >nul 2>nul
if not errorlevel 1 (
  py -3 -I -B -c "import sys; sys.exit(sys.version_info < (3,8))" >nul 2>nul
  if not errorlevel 1 (
    set "PYEXE=py"
    set "PYARG=-3"
    exit /b 0
  )
)
for %%N in (python python3) do (
  for /f "delims=" %%P in ('where %%N 2^>nul') do call :try_python "%%P"
)
call :try_python "%LocalAppData%\Programs\Python\Python313\python.exe"
call :try_python "%ProgramFiles%\Python313\python.exe"
exit /b 0

:try_python
if defined PYEXE exit /b 0
set "CAND=%~1"
if not exist "%CAND%" exit /b 0
echo "%CAND%" | find /i "\WindowsApps\" >nul
if not errorlevel 1 exit /b 0
"%CAND%" -I -B -c "import sys; sys.exit(sys.version_info < (3,8))" >nul 2>nul
if not errorlevel 1 set "PYEXE=%CAND%"
exit /b 0

:find_node
set "NODEOK=0"
for /f "delims=" %%P in ('where node 2^>nul') do call :try_node "%%P"
call :try_node "%ProgramFiles%\nodejs\node.exe"
exit /b 0

:try_node
if "%NODEOK%"=="1" exit /b 0
set "CAND=%~1"
if not exist "%CAND%" exit /b 0
echo "%CAND%" | find /i "\WindowsApps\" >nul
if not errorlevel 1 exit /b 0
"%CAND%" -e "process.exit(Number(process.versions.node.split('.')[0]) >= 18 ? 0 : 1)" >nul 2>nul
if errorlevel 1 exit /b 0
set "NODEOK=1"
for %%D in ("%CAND%") do set "PATH=%%~dpD;%PATH%"
exit /b 0
