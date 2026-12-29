<#
.SYNOPSIS
  Relie l'API MeetingMind hébergée sur Azure au n8n local, le temps d'une démonstration.

.DESCRIPTION
  Option B du projet : n8n reste sur cette machine. Le script :
    1. vérifie que N8N_SHARED_SECRET est défini sur l'App Service (sinon l'API
       refuserait de démarrer avec une URL de webhook) ;
    2. lance n8n avec MEETINGMIND_API_URL = l'API Azure (retour des identifiants
       d'événements) et l'accès aux variables d'environnement autorisé ;
    3. ouvre un tunnel Cloudflare rapide (https://<aléatoire>.trycloudflare.com,
       sans compte) vers http://localhost:5678 ;
    4. écrit N8N_WEBHOOK_URL sur l'App Service (l'API redémarre, environ 1 min) ;
    5. à l'arrêt (Ctrl+C), remet la valeur précédente de N8N_WEBHOOK_URL
       (en général le n8n hébergé sur Azure ; si elle était absente, le
       paramètre est retiré) et arrête n8n et le tunnel.

  Solution de secours : en temps normal, l'API Azure utilise le n8n hébergé
  (https://meetingmind-n8n-clkjv.azurewebsites.net).

  L'adresse du tunnel change à chaque lancement : relancer ce script avant
  chaque démonstration. Aucun secret n'est lu ni affiché par ce script.

.EXAMPLE
  .\scripts\demo-n8n-tunnel.ps1
#>
param(
    [string]$ApiName = "meetingmind-api-clkjv",
    [string]$ResourceGroup = "rg-meetingmind",
    [string]$ApiUrl = "https://meetingmind-api-clkjv.azurewebsites.net",
    [int]$N8nPort = 5678
)

$ErrorActionPreference = "Stop"

function Find-Tool([string]$Name, [string[]]$Candidates) {
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($path in $Candidates) { if (Test-Path $path) { return $path } }
    throw "$Name introuvable. Installez-le (voir n8n/README.md, section « Secours : tunnel Cloudflare »)."
}

$az = Find-Tool "az" @("C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd")
$cloudflared = Find-Tool "cloudflared" @("C:\Program Files (x86)\cloudflared\cloudflared.exe", "C:\Program Files\cloudflared\cloudflared.exe")

# 1. Le secret partagé doit déjà être sur Azure (seul son nom est vérifié).
$noms = & $az webapp config appsettings list --name $ApiName --resource-group $ResourceGroup --query "[].name" -o tsv --only-show-errors
if ($LASTEXITCODE -ne 0) { throw "Lecture des paramètres Azure impossible : lancez « az login »." }
if (-not ($noms -contains "N8N_SHARED_SECRET")) {
    throw ("N8N_SHARED_SECRET absent de l'App Service $ApiName. Ajoutez-le dans le portail Azure " +
           "(Variables d'environnement), avec la même valeur que le credential n8n « MeetingMind - Secret ».")
}

if (Get-NetTCPConnection -LocalPort $N8nPort -State Listen -ErrorAction SilentlyContinue) {
    throw ("Le port $N8nPort est déjà utilisé : arrêtez le n8n en cours, ce script le relance " +
           "avec MEETINGMIND_API_URL pointant vers Azure.")
}

$journal = Join-Path $env:TEMP "meetingmind-tunnel.log"
Remove-Item $journal -ErrorAction SilentlyContinue
$n8n = $null
$tunnel = $null
# Valeur actuelle de l'URL du webhook (pas un secret), remise en place à l'arrêt.
$webhookPrecedent = & $az webapp config appsettings list --name $ApiName --resource-group $ResourceGroup --query "[?name=='N8N_WEBHOOK_URL'].value" -o tsv --only-show-errors

try {
    # 2. n8n local, qui rappelle l'API Azure.
    $env:MEETINGMIND_API_URL = $ApiUrl
    $env:N8N_BLOCK_ENV_ACCESS_IN_NODE = "false"
    $env:GENERIC_TIMEZONE = "Africa/Casablanca"
    Write-Host "Démarrage de n8n (MEETINGMIND_API_URL = $ApiUrl)..."
    $n8n = Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "npx n8n" -PassThru -WindowStyle Minimized
    $limite = (Get-Date).AddMinutes(3)
    while (-not (Get-NetTCPConnection -LocalPort $N8nPort -State Listen -ErrorAction SilentlyContinue)) {
        if ((Get-Date) -gt $limite) { throw "n8n n'a pas démarré en 3 minutes." }
        Start-Sleep -Seconds 2
    }

    # 3. Tunnel Cloudflare rapide (aucun compte, adresse aléatoire).
    Write-Host "Ouverture du tunnel Cloudflare..."
    $tunnel = Start-Process -FilePath $cloudflared -ArgumentList "tunnel", "--no-autoupdate", "--url", "http://localhost:$N8nPort", "--logfile", $journal -PassThru -WindowStyle Hidden
    $publique = $null
    $limite = (Get-Date).AddMinutes(2)
    while (-not $publique) {
        if ((Get-Date) -gt $limite) { throw "Adresse du tunnel introuvable (voir $journal)." }
        Start-Sleep -Seconds 2
        if (Test-Path $journal) {
            $m = Select-String -Path $journal -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" | Select-Object -First 1
            if ($m) { $publique = $m.Matches[0].Value }
        }
    }

    # 4. L'API Azure envoie désormais les tâches validées à ce n8n.
    $webhook = "$publique/webhook/meetingmind"
    & $az webapp config appsettings set --name $ApiName --resource-group $ResourceGroup --settings "N8N_WEBHOOK_URL=$webhook" --output none --only-show-errors
    Write-Host ""
    Write-Host "Prêt. Webhook n8n : $webhook"
    Write-Host "L'API Azure redémarre (environ 1 minute) avant de pouvoir l'appeler."
    Write-Host "Ctrl+C pour terminer : le webhook précédent sera remis en place."
    while (-not $n8n.HasExited -and -not $tunnel.HasExited) { Start-Sleep -Seconds 5 }
    Write-Warning "n8n ou le tunnel s'est arrêté."
}
finally {
    # 5. Retour à l'état d'avant la démonstration.
    if ($webhookPrecedent) {
        Write-Host "Retour au webhook précédent : $webhookPrecedent"
        & $az webapp config appsettings set --name $ApiName --resource-group $ResourceGroup --settings "N8N_WEBHOOK_URL=$webhookPrecedent" --output none --only-show-errors
    } else {
        Write-Host "Désactivation de l'intégration n8n sur Azure..."
        & $az webapp config appsettings delete --name $ApiName --resource-group $ResourceGroup --setting-names N8N_WEBHOOK_URL --output none --only-show-errors
    }
    if ($tunnel -and -not $tunnel.HasExited) { Stop-Process -Id $tunnel.Id -Force }
    if ($n8n -and -not $n8n.HasExited) { & taskkill.exe /PID $n8n.Id /T /F | Out-Null }
    Write-Host "Terminé."
}
