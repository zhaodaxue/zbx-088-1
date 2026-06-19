param(
    [string]$BaseUrl = "http://127.0.0.1:5000",
    [switch]$StartApp
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

if ($StartApp) {
    Write-Host "[1/5] 启动 Docker Compose 应用..."
    docker-compose up -d --build
    Write-Host "等待服务就绪..."
    $maxWait = 60
    $waited = 0
    while ($waited -lt $maxWait) {
        try {
            $r = Invoke-WebRequest -Uri "$BaseUrl/api/docks" -UseBasicParsing -TimeoutSec 2
            if ($r.StatusCode -eq 200) { break }
        } catch {}
        Start-Sleep -Seconds 2
        $waited += 2
    }
    if ($waited -ge $maxWait) {
        Write-Host "WARN: 等待服务超时，继续尝试运行测试..."
    }
}

Write-Host "[2/5] 安装测试依赖..."
python -m pip install --disable-pip-version-check -q -r tests/requirements.txt

Write-Host "[3/5] 安装 Playwright Chromium 浏览器..."
python -m playwright install chromium

Write-Host "[4/5] 运行 E2E 测试 (BaseUrl=$BaseUrl)..."
$env:TEST_BASE_URL = $BaseUrl
python -m pytest tests -v --tb=short
$testExit = $LASTEXITCODE

Write-Host "[5/5] 完成，测试退出码: $testExit"
exit $testExit
