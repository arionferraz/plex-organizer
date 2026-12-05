param(
    [string]$TaskName = "PlexMediaTransfer"
)

$ErrorActionPreference = "Stop"

$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if (-not $existing) {
    Write-Host "Tarefa agendada '$TaskName' não encontrada." -ForegroundColor Yellow
    exit 0
}

Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
Write-Host "Tarefa agendada '$TaskName' removida com sucesso." -ForegroundColor Green
