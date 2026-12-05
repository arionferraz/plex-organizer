param(
    [int]$IntervalMinutes = 15,
    [string]$TaskName = "PlexMediaTransfer",
    [string]$PythonPath = ""
)

$ErrorActionPreference = "Stop"

$ProjectDir = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$RunScript = Join-Path $ProjectDir "run.py"

if (-not (Test-Path $RunScript)) {
    throw "Script run.py não encontrado em: $RunScript"
}

function Find-PythonExecutable {
    param([string]$ExplicitPath)

    if ($ExplicitPath -and (Test-Path $ExplicitPath)) {
        return (Resolve-Path $ExplicitPath).Path
    }

    # Prefere pythonw.exe para rodar em segundo plano sem abrir janela preta do terminal
    $candidates = @()
    foreach ($cmdName in @("pythonw.exe", "python.exe")) {
        $cmd = Get-Command $cmdName -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source -notlike "*\WindowsApps\*") {
            $candidates += $cmd.Source
        }
    }

    # Busca nos diretórios padrão de instalação do Python no Windows
    $searchPatterns = @(
        "$env:LOCALAPPDATA\Programs\Python\Python*\pythonw.exe",
        "C:\Program Files\Python*\pythonw.exe",
        "C:\Python*\pythonw.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python*\python.exe",
        "C:\Program Files\Python*\python.exe",
        "C:\Python*\python.exe"
    )
    foreach ($pattern in $searchPatterns) {
        $found = Get-Item $pattern -ErrorAction SilentlyContinue | Sort-Object FullName -Descending
        foreach ($item in $found) {
            $candidates += $item.FullName
        }
    }

    foreach ($c in $candidates) {
        if ($c -and (Test-Path $c)) {
            return $c
        }
    }

    throw "Python não encontrado no sistema. Instale com: winget install Python.Python.3.12 (ou informe -PythonPath 'C:\caminho\para\pythonw.exe')."
}

$ResolvedPython = Find-PythonExecutable -ExplicitPath $PythonPath
Write-Host "Usando Python: $ResolvedPython" -ForegroundColor Cyan

$Action = New-ScheduledTaskAction `
    -Execute $ResolvedPython `
    -Argument "`"$RunScript`"" `
    -WorkingDirectory $ProjectDir

# Dispara no logon e repete a cada $IntervalMinutes minutos indefinidamente
$Trigger = New-ScheduledTaskTrigger `
    -Once `
    -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes) `
    -RepetitionDuration (New-TimeSpan -Days 3650)

$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours 4)

$Principal = New-ScheduledTaskPrincipal `
    -UserId "$env:USERDOMAIN\$env:USERNAME" `
    -LogonType Interactive `
    -RunLevel Limited

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Principal $Principal `
    -Description "Transfere e organiza automaticamente filmes e séries do qBittorrent para o Plex no NAS." `
    -Force | Out-Null

Write-Host "Tarefa agendada '$TaskName' instalada com sucesso (a cada $IntervalMinutes minutos)." -ForegroundColor Green
Write-Host "Para testar agora: Start-ScheduledTask -TaskName '$TaskName'" -ForegroundColor Yellow
Write-Host "Logs em: $(Join-Path $ProjectDir 'logs\plex_organizer.log')" -ForegroundColor Yellow
