<#
  Abre no Firewall do Windows SÓ a porta do proxy HTTPS (443). O portal (8080) e o MySQL (3306) NÃO são abertos.
  Execute em um PowerShell COMO ADMINISTRADOR.
    .\firewall_central_rh.ps1                                  # abre 443 para a sub-rede local, só no perfil de domínio
    .\firewall_central_rh.ps1 -Origem 10.44.0.0/16             # restringe a quem pode conectar (faixa da VPN, por exemplo)
    .\firewall_central_rh.ps1 -Remover                         # remove a regra
  Confirme depois com:  Get-NetFirewallRule -DisplayName 'Central RH*' | Format-Table DisplayName, Enabled, Direction, Action
#>
param(
    [int]$Porta = 443,
    [string]$Origem = 'LocalSubnet',
    [switch]$Remover
)
$ErrorActionPreference = 'Stop'
$nome = "Central RH - HTTPS $Porta"
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Execute este script em um PowerShell como Administrador.'
}
if ($Remover) {
    Remove-NetFirewallRule -DisplayName $nome -ErrorAction SilentlyContinue
    Write-Host "Regra '$nome' removida (se existia)."
    return
}
if (Get-NetFirewallRule -DisplayName $nome -ErrorAction SilentlyContinue) {
    Remove-NetFirewallRule -DisplayName $nome
}
New-NetFirewallRule -DisplayName $nome -Direction Inbound -Protocol TCP -LocalPort $Porta -Action Allow -Profile Domain -RemoteAddress $Origem | Out-Null
Write-Host "Regra criada: $nome (origem: $Origem, perfil: Domínio)."
Write-Host 'Verifique que 8080 e 3306 NÃO estão abertos:'
Write-Host '  netstat -ano | findstr ":8080 :3306"   (devem aparecer só em 127.0.0.1)'
