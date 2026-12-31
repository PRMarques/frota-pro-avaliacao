# Reabre a demo existente. Nao recria banco, usuarios ou paineis.
[CmdletBinding()]
param([switch]$Tunel)
$ErrorActionPreference = 'Stop'

function Start-DemoContainer([string]$Nome) {
    $estado = docker inspect -f '{{.State.Running}}' $Nome
    if ($LASTEXITCODE -ne 0) { throw "Container ausente ou Docker indisponivel: $Nome" }
    if ($estado -ne 'true') {
        docker start $Nome
        if ($LASTEXITCODE -ne 0) { throw "Falha ao iniciar $Nome" }
    }
}

function Test-DemoHealth {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8092/health' -TimeoutSec 3
        return ($r.StatusCode -eq 200 -and $r.Content.Trim() -eq 'OK')
    } catch { return $false }
}

Start-DemoContainer 'frota_pro_demo_validado'
for ($i=0; $i -lt 30; $i++) {
    docker exec frota_pro_demo_validado pg_isready -U demo -d frota_demo -q
    if ($LASTEXITCODE -eq 0) { break }
    Start-Sleep -Seconds 2
}
if ($i -eq 30) { throw 'PostgreSQL indisponivel.' }

Start-DemoContainer 'frota_pro_demo_bi'
# O container original permanece ativo com sleep infinity.
if (-not (Test-DemoHealth)) {
    $processos = docker top frota_pro_demo_bi
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao consultar processos do BI.' }
    if (-not ($processos -match 'superset run|gunicorn')) {
        docker exec -d frota_pro_demo_bi superset run -h 0.0.0.0 -p 8088
        if ($LASTEXITCODE -ne 0) { throw 'Falha ao iniciar Superset.' }
    }
}
for ($i=0; $i -lt 30; $i++) {
    if (Test-DemoHealth) { break }
    Start-Sleep -Seconds 2
}
if ($i -eq 30) { throw 'Sem resposta OK em /health. Tunel nao iniciado.' }
Write-Host 'Superset local: http://localhost:8092/login/'
if (-not $Tunel) { return }

# Exposicao externa somente quando solicitada explicitamente.
$existe = docker ps -a --format '{{.Names}}' --filter 'name=^/explodata_tunnel$'
if ($LASTEXITCODE -ne 0) { throw 'Falha ao consultar o Docker.' }
if (-not $existe) {
    docker run -d --rm --name explodata_tunnel --network container:frota_pro_demo_bi cloudflare/cloudflared:latest tunnel --no-autoupdate --url http://127.0.0.1:8088
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao criar tunel.' }
} else {
    $rede = docker inspect -f '{{.HostConfig.NetworkMode}}' explodata_tunnel
    $bi = docker inspect -f '{{.Id}}' frota_pro_demo_bi
    if ($rede -notin @("container:$bi",'container:frota_pro_demo_bi')) {
        throw 'Ja existe outro tunel com esse nome. Confira antes de reutilizar.'
    }
}
for ($i=0; $i -lt 20; $i++) {
    $log = cmd.exe /d /c "docker logs explodata_tunnel 2>&1" | Out-String
    if ($log -match 'https://[a-z0-9-]+\.trycloudflare\.com') {
        $url = $Matches[0]
        try {
            $r = Invoke-WebRequest -UseBasicParsing -Uri "$url/health" -TimeoutSec 5
            if ($r.StatusCode -eq 200 -and $r.Content.Trim() -eq 'OK') {
                Write-Host "Saude externa OK. Teste o login pelo celular: $url/login/"
                return
            }
        } catch { Write-Verbose $_.Exception.Message }
    }
    Start-Sleep -Seconds 3
}
throw 'Acesso externo nao confirmado. Verifique docker logs explodata_tunnel. Para fechar: docker stop explodata_tunnel'
