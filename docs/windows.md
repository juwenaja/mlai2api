# Native Windows setup

[English](windows.md) | [Bahasa Indonesia](windows.id.md)

The launcher runs on Windows 10 or 11 for x64 and ARM64, without WSL. The current launcher changes have received a static review; maintainers have not verified them on a native Windows machine.

## Start the bridge

Double-click `setup-windows.bat`, or run it from Command Prompt or PowerShell in the extracted project directory:

```powershell
.\setup-windows.bat
```

With no arguments, the launcher starts Direct mode. It opens the system default browser during the first login and waits for you to approve the ML AI request. Later runs reuse the saved session. Press `Ctrl+C` to stop the foreground bridge.

Use `--router` only when your own 9Router instance is already running. For example:

```powershell
.\setup-windows.bat --router
```

The launcher never installs, starts, stops, or restarts 9Router. If the dashboard is unavailable, router mode stops with an error; it does not fall back to Direct.

If port `18021` is occupied, stop a process you own or start the connector with another port after Python and Node.js are available:

```powershell
py -3 scripts/connect.py --mode direct --port 18022
```

To inspect prerequisites without installing runtimes, opening a browser, or writing state:

```powershell
.\setup-windows.bat --check
```

`--check --router` also checks the local router dashboard. Add `--opencode` or `--t3code` to prepare the global OpenCode provider config. For example, `setup-windows.bat --router --t3code`. The check flag can be combined with these options and does not write client config.

## Runtime installation

The project has no pip or npm package dependencies, but it requires Python 3.8 or later and Node.js 18 or later. If a runtime is missing, the launcher offers to install it through `winget` and waits for your confirmation. `winget` is used only for Python and Node.js. If it is unavailable or the runtime is not detected after installation, install it from [python.org](https://www.python.org/downloads/windows/) or [nodejs.org](https://nodejs.org/), open a new terminal, and rerun the launcher. The project does not use WSL or change Windows services.

## Verify the local API

Keep the bridge running in its original window. In a second PowerShell window, load the local key, list available models, then choose one of the returned IDs before sending a chat request:

```powershell
$env:MLAI_BRIDGE_API_KEY = (Get-Content -Raw (Join-Path $HOME '.mlai\bridge-api-key')).Trim()
$headers = @{ Authorization = "Bearer $env:MLAI_BRIDGE_API_KEY" }
$models = (Invoke-RestMethod 'http://127.0.0.1:18021/v1/models' -Headers $headers).data
$models | Select-Object -ExpandProperty id
$modelId = Read-Host 'Enter a model ID from the list above'
$body = @{ model = $modelId; messages = @(@{ role = 'user'; content = 'Reply with OK.' }) } | ConvertTo-Json -Depth 8
(Invoke-RestMethod 'http://127.0.0.1:18021/v1/chat/completions' -Method Post -Headers $headers -ContentType 'application/json' -Body $body).choices[0].message.content
```

The chat request may consume account credits or usage allowance. A successful startup or model listing does not prove that inference works.

## State and Windows permissions

- Auth state and the bridge key are stored under `%USERPROFILE%\.mlai`. The connector requires the resolved state path to be inside the user profile and rejects reparse points or symlinks for the state directory, auth file, bridge key, and lock file.
- The connector does not inspect or change Windows ACLs. These path checks do not guarantee that files are private. Protect the user profile with appropriate Windows permissions, and avoid shared or network locations. Redirected or synchronized profiles are not detected.
- The connector uses a file lock to prevent two instances from using the same state concurrently.
- The bridge binds to `127.0.0.1` by default. When stopped with `Ctrl+C`, the connector signals its bridge child process to exit.
- The launcher does not use PowerShell internally, change execution policy, or install global npm packages.
