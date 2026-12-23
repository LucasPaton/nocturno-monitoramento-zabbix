# Versao PowerShell de teste_ponta_a_ponta.sh: provisiona os hosts e confere a coleta e o Grafana.
# Uso: docker compose up -d --build --wait; .\scripts\teste_ponta_a_ponta.ps1
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$ZBX = if ($env:ZABBIX_URL) { $env:ZABBIX_URL } else { 'http://localhost:8080/api_jsonrpc.php' }
$GRAFANA = if ($env:GRAFANA_URL) { $env:GRAFANA_URL } else { 'http://localhost:3000' }

Write-Host "1) provisionando hosts pelo inventario"
# O provisionamento e idempotente: se uma chamada a API travar, rodar de novo e seguro.
for ($tentativa = 1; $tentativa -le 3; $tentativa++) {
  python provisionar.py --esperar 300
  if ($LASTEXITCODE -eq 0) { break }
  if ($tentativa -eq 3) { throw "provisionamento falhou 3 vezes" }
  Write-Host "   tentativa $tentativa falhou, repetindo"
}
python provisionar.py --coletar-agora   # segunda execucao: so atualiza (idempotente)
if ($LASTEXITCODE -ne 0) { throw "segunda execucao do provisionamento falhou" }

$script:token = $null
function Invoke-Zabbix([string]$Metodo, $Params) {
  $cab = @{}
  if ($script:token) { $cab.Authorization = "Bearer $script:token" }
  $corpo = @{ jsonrpc = '2.0'; method = $Metodo; params = $Params; id = 1 } | ConvertTo-Json -Depth 5 -Compress
  (Invoke-RestMethod -Method Post $ZBX -Headers $cab -Body $corpo -ContentType 'application/json-rpc').result
}
$script:token = Invoke-Zabbix 'user.login' @{ username = 'Admin'; password = 'zabbix' }

function Wait-Valor([string]$HostZbx, [string]$Chave, [string]$Descricao) {
  for ($i = 0; $i -lt 60; $i++) {
    $r = @(Invoke-Zabbix 'item.get' @{ host = $HostZbx; filter = @{ key_ = $Chave }; output = @('lastvalue', 'lastclock') })
    if ($r.Count -gt 0 -and $r[0].lastclock -ne '0') { Write-Host "   ${Descricao}: $($r[0].lastvalue)"; return }
    Start-Sleep 5
  }
  throw "$Descricao sem dados apos 5 min"
}

Write-Host "2) aguardando as primeiras coletas"
Wait-Valor 'servidor-linux' 'agent.ping' 'agente respondendo (agent.ping)'
Wait-Valor 'switch-snmp' 'system.name' 'nome do equipamento via SNMP'

Write-Host "3) Grafana: plugin, fonte de dados e painel"
for ($i = 0; $i -lt 30; $i++) {
  try { Invoke-RestMethod "$GRAFANA/api/health" | Out-Null; break } catch { Start-Sleep 5 }
}
$cabGrafana = @{ Authorization = 'Basic ' + [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes('admin:admin')) }
$saude = Invoke-RestMethod "$GRAFANA/api/datasources/uid/zabbix/health" -Headers $cabGrafana
Write-Host "   fonte de dados: $($saude.status)"
if ($saude.status -ne 'OK') { throw "fonte de dados do Zabbix com problema: $($saude.message)" }
$painel = Invoke-RestMethod "$GRAFANA/api/dashboards/uid/visao-geral" -Headers $cabGrafana
if ($painel.dashboard.title -notmatch '^Vis.+o geral da rede$') { throw "painel 'Visao geral da rede' nao encontrado" }

Write-Host "OK: Zabbix coletando e Grafana conectado"
