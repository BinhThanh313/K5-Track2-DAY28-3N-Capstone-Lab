param([ValidateSet('up','down','status','test','logs')][string]$Action='test')
$ErrorActionPreference='Stop'
Set-Location "$PSScriptRoot/../.."
$keys='JWT_SECRET','A2A_TOKEN','AGENT_LITELLM_KEY','RESEARCH_LITELLM_KEY','AGENT_DB_PASSWORD','ANALYST_PASSWORD','VIEWER_PASSWORD','SANDBOX_TOKEN','METRICS_TOKEN'
$cfg='.work/agent-smoke.env'
if (!(Test-Path $cfg)) {
    New-Item -ItemType Directory -Force .work | Out-Null
    $keys | ForEach-Object { "$_=$([guid]::NewGuid().ToString('N'))$([guid]::NewGuid().ToString('N'))" } | Set-Content -Encoding ascii $cfg
}
foreach ($key in $keys) { Remove-Item -ErrorAction SilentlyContinue "Env:$key" }
$env:AGENT_DB_URI=''
$env:LANGFUSE_PUBLIC_KEY=''
$env:LANGFUSE_SECRET_KEY=''
$dc=@('compose','-p','day28-c-smoke','--env-file',$cfg,'-f','compose/agent.yml','-f','mocks/agent/mock.yml','-f','mocks/agent/smoke.yml','--profile','mock')
switch ($Action) {
    'up' { docker pull python:3.12-slim
           if ($LASTEXITCODE) { exit $LASTEXITCODE }
           docker @dc up -d --build --wait --wait-timeout 120 }
    'down' { docker @dc down }
    'status' { docker @dc ps }
    'logs' { docker @dc logs --tail 25 agent-api research-agent mcp-stub sandbox-runner }
    'test' {
        Get-Content $cfg | ForEach-Object {
            $name,$value=$_ -split '=',2
            Set-Item "Env:$name" $value
        }
        & D:\miniconda3\python.exe tests/acceptance/smoke.py
    }
}
exit $LASTEXITCODE
