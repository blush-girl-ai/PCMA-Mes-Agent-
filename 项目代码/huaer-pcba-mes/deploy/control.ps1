<#
    华耳 PCBA MES · 控制层脚本（Windows / Docker Desktop）

    用法：
        .\deploy\control.ps1 <命令> [选项]

    命令：
        up            启动全栈（基础设施 → Java → AI → 前端），按健康检查分阶段等待
        down          停止全栈（默认保留数据卷）
        restart       重启全部或指定服务
        status        查看容器状态
        health        逐个探活各对外端口
        logs          查看日志（-Follow 跟随，-Service 指定服务）
        build         构建镜像（-NoCache 不用缓存）
        init-env      生成 / 补全根目录 .env
        db-init       导入数据库（init.sql + V22 + V23，仅空库时执行）
        db-migrate    补跑增量迁移脚本 V2…V23
        doctor        环境体检（Docker / 镜像 / 端口 / .env）
        reset         清空数据卷重建（破坏性，需 -Confirm）

    选项：
        -Telemetry     同时启动设备遥测链路（MQTT + InfluxDB；Kafka 已属核心栈常驻）
        -Vision       同时启动视觉质检服务（mes-vision-service）
        -Follow       logs 跟随输出
        -Service      logs / restart 指定服务名
        -NoBuild      up 时跳过镜像构建
        -NoCache      build 时不用构建缓存
        -Confirm      reset 等破坏性操作二次确认
#>
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [string]$Command = 'status',

    [switch]$Telemetry,
    [switch]$Vision,
    [switch]$Follow,
    [string]$Service,
    [switch]$NoBuild,
    [switch]$NoCache,
    [switch]$Confirm
)

$ErrorActionPreference = 'Stop'
$OutputEncoding = [Console]::OutputEncoding = [Text.Encoding]::UTF8

# ---------- 路径 ----------
$DeployDir  = $PSScriptRoot
$ProjectDir = (Resolve-Path (Join-Path $DeployDir '..')).Path
$ComposeFile = Join-Path $DeployDir 'docker-compose.control.yml'
$EnvFile    = Join-Path $ProjectDir '.env'
$SqlDir     = Join-Path $ProjectDir 'sql'

# ---------- 颜色 ----------
function Write-Head($text) { Write-Host "`n=== $text ===" -ForegroundColor Cyan }
function Write-Ok($text)   { Write-Host "  [OK]   $text" -ForegroundColor Green }
function Write-Warn($text) { Write-Host "  [WARN] $text" -ForegroundColor Yellow }
function Write-Err($text)  { Write-Host "  [FAIL] $text" -ForegroundColor Red }
function Write-Info($text) { Write-Host "  $text" -ForegroundColor DarkGray }

# ---------- compose 调用封装 ----------
function Get-ComposeArgs {
    $argsList = @('compose', '--env-file', $EnvFile, '-f', $ComposeFile)
    # Kafka 已纳入核心栈（本地自建镜像），看板默认开启 Kafka 监听
    $env:KAFKA_LISTENER_AUTO_STARTUP = 'true'
    if ($Telemetry) {
        $argsList += '--profile'; $argsList += 'telemetry'
    }
    if ($Vision) { $argsList += '--profile'; $argsList += 'vision' }
    return $argsList
}

function Invoke-Compose {
    param([string[]]$Args, [switch]$AllowFail)
    $all = @(Get-ComposeArgs) + $Args
    & docker @all
    if ($LASTEXITCODE -ne 0 -and -not $AllowFail) {
        throw "docker compose $($Args -join ' ') 执行失败（退出码 $LASTEXITCODE）"
    }
}

function Test-DockerAvailable {
    & docker info *> $null
    if ($LASTEXITCODE -ne 0) {
        Write-Err "Docker Desktop 未运行或引擎不可用"
        exit 1
    }
}

function Assert-EnvFile {
    if (-not (Test-Path $EnvFile)) {
        Write-Err ".env 不存在：$EnvFile"
        Write-Info "先执行：.\deploy\control.ps1 init-env"
        exit 1
    }
}

# ---------- 端口等待 ----------
function Wait-Http {
    param([string]$Url, [int]$TimeoutSec = 180, [string]$Label = $Url)
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        try {
            $r = Invoke-WebRequest -Uri $Url -TimeoutSec 5 -UseBasicParsing -MaximumRedirection 0 -ErrorAction Stop
            if ($r.StatusCode -ge 200 -and $r.StatusCode -lt 500) { return $true }
        } catch {
            $code = $null
            if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
            # 401/403 说明服务已起来（鉴权拦截），同样算就绪
            if ($code -ge 400 -and $code -lt 500) { return $true }
        }
        Start-Sleep -Seconds 3
    }
    return $false
}

function Wait-ContainerHealthy {
    param([string]$Name, [int]$TimeoutSec = 180)
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        $state = & docker inspect -f '{{.State.Health.Status}}' $Name 2>$null
        if ($state -eq 'healthy') { return $true }
        if (-not $state) {
            $running = & docker inspect -f '{{.State.Running}}' $Name 2>$null
            if ($running -eq 'true') { return $true }   # 无 healthcheck 的服务
        }
        Start-Sleep -Seconds 3
    }
    return $false
}

# ============================================================
# 命令实现
# ============================================================

function Cmd-InitEnv {
    if (Test-Path $EnvFile) {
        Write-Warn ".env 已存在：$EnvFile"
        $content = Get-Content $EnvFile -Raw
        if ($content -notmatch '(?m)^JWT_SECRET=.+$') {
            $secret = New-Secret
            Add-Content -Path $EnvFile -Value "`nJWT_SECRET=$secret" -Encoding UTF8
            Write-Ok "已补写 JWT_SECRET"
        } else {
            Write-Ok ".env 完整，未改动"
        }
        return
    }

    $secret = New-Secret
    $mysqlPwd  = New-Password
    $influxPwd = New-Password
    $influxTok = New-Secret
    $emqxPwd   = New-Password
    $minioUser = "mes" + (New-Password -Length 10).ToLower()
    $minioPwd  = New-Password
    $lines = @(
        '# ============================================================',
        '# 华耳 PCBA MES 控制层环境变量（由 deploy/control.ps1 init-env 生成）',
        '# ============================================================',
        '',
        '# ---------- 部署必填 ----------',
        "# JWT 密钥（网关/Java/AI 共享，HS256，至少 32 字符）",
        "JWT_SECRET=$secret",
        '',
        '# DeepSeek API Key（不填则大模型对话降级为规则兜底，预测服务不受影响）',
        'DEEPSEEK_API_KEY=',
        '',
        '# ---------- 中间件 ----------',
        "MYSQL_ROOT_PASSWORD=$mysqlPwd",
        "INFLUXDB_ADMIN_PASSWORD=$influxPwd",
        "INFLUXDB_TOKEN=$influxTok",
        "EMQX_DEFAULT_PASSWORD=$emqxPwd",
        "MINIO_ROOT_USER=$minioUser",
        "MINIO_ROOT_PASSWORD=$minioPwd",
        '',
        '# ---------- 构建源（国内加速）----------',
        'PIP_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple',
        'NPM_REGISTRY=https://registry.npmmirror.com',
        'TORCH_INDEX=https://download.pytorch.org/whl/cpu',
        'HF_ENDPOINT=https://hf-mirror.com'
    )
    # 无 BOM 写入：compose 的 .env 解析器不认 BOM
    [System.IO.File]::WriteAllText($EnvFile, ($lines -join "`n"), (New-Object System.Text.UTF8Encoding($false)))
    Write-Ok "已生成 .env：$EnvFile"
    Write-Info "JWT_SECRET 已随机生成；需要 AI 对话能力请填入 DEEPSEEK_API_KEY"
}

function New-Secret {
    $bytes = New-Object byte[] 48
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    return [Convert]::ToBase64String($bytes).Replace('+', '-').Replace('/', '_').TrimEnd('=')
}

# 生成指定长度的随机口令（仅字母数字，避免 shell / .env 转义问题）
function New-Password {
    param([int]$Length = 24)
    $chars = 'abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    $bytes = New-Object byte[] $Length
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    return (-join ($bytes | ForEach-Object { $chars[$_ % $chars.Length] }))
}

function Cmd-Up {
    Assert-EnvFile
    Test-DockerAvailable

    Write-Head '阶段 0 · 宿主机构建产物'
    $jars = @('mes-auth', 'mes-workorder', 'mes-process', 'mes-quality', 'mes-dashboard', 'mes-gateway')
    $missing = @()
    foreach ($m in $jars) {
        $jar = Get-ChildItem -Path (Join-Path $ProjectDir $m) -Recurse -Filter "$m-1.0.0-SNAPSHOT.jar" -ErrorAction SilentlyContinue |
               Where-Object { $_.Name -notlike '*.original' } | Select-Object -First 1
        if ($jar) { Write-Ok "$m jar 就绪" } else { $missing += $m }
    }
    if ($missing.Count -gt 0) {
        Write-Warn "缺少 jar：$($missing -join ', ')，执行 mvn 打包"
        & mvn -s (Join-Path $DeployDir 'maven-settings.xml') -B clean package -DskipTests
        if ($LASTEXITCODE -ne 0) { throw 'Maven 打包失败' }
    }

    Write-Head '阶段 1 · 基础镜像'
    # openjdk:17-jdk-slim 当前解析到 Debian bullseye，其 security 源已归档、
    # apt 装不了 curl（构建期 exit 100）。控制层先构建一个修好的同标签基础镜像。
    $needBase = $true
    & docker run --rm openjdk:17-jdk-slim sh -c "command -v curl" *> $null
    if ($LASTEXITCODE -eq 0) { $needBase = $false }
    if ($needBase) {
        Write-Info '构建修复版 openjdk:17-jdk-slim（移除失效安全源 + 预装 curl）'
        & docker build -t openjdk:17-jdk-slim -f (Join-Path $DeployDir 'docker\java-base.Dockerfile') (Join-Path $DeployDir 'docker')
        if ($LASTEXITCODE -ne 0) { throw '基础镜像构建失败' }
        Write-Ok '基础镜像就绪'
    } else {
        Write-Info 'openjdk:17-jdk-slim 已含 curl，跳过'
    }

    Write-Head '阶段 2 · 构建应用镜像'
    if (-not $NoBuild) {
        $buildArgs = @('build')
        if ($NoCache) { $buildArgs += '--no-cache' }
        Invoke-Compose -Args $buildArgs
    } else {
        Write-Info '按要求跳过构建'
    }

    Write-Head '阶段 3 · 基础设施层'
    Invoke-Compose -Args @('up', '-d', 'mysql', 'redis', 'kafka')
    foreach ($c in @('mes-mysql', 'mes-redis', 'mes-kafka')) {
        if (Wait-ContainerHealthy -Name $c -TimeoutSec 180) { Write-Ok "$c 健康" }
        else { Write-Warn "$c 未在超时内变为 healthy，继续" }
    }

    Write-Head '阶段 4 · 向量库层'
    Invoke-Compose -Args @('up', '-d', 'etcd', 'minio', 'milvus')
    foreach ($c in @('mes-milvus-etcd', 'mes-milvus-minio', 'mes-milvus')) {
        if (Wait-ContainerHealthy -Name $c -TimeoutSec 180) { Write-Ok "$c 健康" }
        else { Write-Warn "$c 未在超时内变为 healthy，继续" }
    }

    Write-Head '阶段 5 · Java 应用层'
    Invoke-Compose -Args @('up', '-d', 'mes-auth', 'mes-workorder', 'mes-process', 'mes-quality', 'mes-dashboard')
    foreach ($c in @('mes-auth', 'mes-workorder', 'mes-process', 'mes-quality', 'mes-dashboard')) {
        if (Wait-ContainerHealthy -Name $c -TimeoutSec 240) { Write-Ok "$c 健康" }
        else { Write-Warn "$c 未在超时内变为 healthy" }
    }

    Write-Head '阶段 6 · 网关 / AI / 前端'
    Invoke-Compose -Args @('up', '-d', 'mes-gateway', 'mes-ai-service', 'mes-frontend')
    if ($Telemetry) {
        Invoke-Compose -Args @('up', '-d', 'emqx', 'influxdb')
        Write-Info '设备遥测链路（MQTT/InfluxDB）已加入启动序列'
    }
    if ($Vision) {
        Invoke-Compose -Args @('up', '-d', 'mes-vision-service')
        Write-Info '视觉质检服务已加入启动序列（首次构建镜像较大，耗时较长）'
    }

    Write-Head '阶段 7 · 探活'
    Start-Sleep -Seconds 10
    Cmd-Health
}

function Cmd-Health {
    $targets = @(
        @{ Name = '前端        '; Url = 'http://localhost:3000/health' },
        @{ Name = 'API 网关    '; Url = 'http://localhost:9090/actuator/health' },
        @{ Name = '认证服务    '; Url = 'http://localhost:8081/actuator/health' },
        @{ Name = '工单服务    '; Url = 'http://localhost:8082/actuator/health' },
        @{ Name = '工艺服务    '; Url = 'http://localhost:8083/actuator/health' },
        @{ Name = '质量服务    '; Url = 'http://localhost:8084/actuator/health' },
        @{ Name = '监控看板    '; Url = 'http://localhost:8085/actuator/health' },
        @{ Name = 'AI 服务     '; Url = 'http://localhost:8087/api/v1/health' }
    )
    foreach ($t in $targets) {
        $ok = Wait-Http -Url $t.Url -TimeoutSec 12
        if ($ok) { Write-Ok "$($t.Name) $($t.Url)" } else { Write-Err "$($t.Name) $($t.Url)" }
    }
    if ($Vision) {
        $ok = Wait-Http -Url 'http://localhost:8088/api/v1/health' -TimeoutSec 12
        if ($ok) { Write-Ok '视觉质检     http://localhost:8088/api/v1/health' }
        else { Write-Err '视觉质检     http://localhost:8088/api/v1/health' }
    }
}

function Cmd-Status {
    Assert-EnvFile
    Write-Head '容器状态'
    Invoke-Compose -Args @('ps') -AllowFail
    Write-Head '对外端口'
    Write-Info '前端        http://localhost:3000'
    Write-Info 'API 网关    http://localhost:9090   (Knife4j: :808x/doc.html)'
    Write-Info 'AI 服务     http://localhost:8087/docs'
    Write-Info 'EMQX 控制台 http://localhost:18083  (admin / 口令见 .env 的 EMQX_DEFAULT_PASSWORD)'
    Write-Info 'InfluxDB    http://localhost:8086'
    Write-Info 'Milvus      http://localhost:9091'
    Write-Info 'Kafka       localhost:9092（宿主机）  kafka:9092（容器内）'
}

function Cmd-Down {
    Assert-EnvFile
    $extra = @()
    if ($Confirm) { $extra += '--volumes' }
    Invoke-Compose -Args (@('down') + $extra) -AllowFail
    if ($Confirm) { Write-Warn '数据卷已删除（reset 语义）' } else { Write-Ok '已停止，数据卷保留' }
}

function Cmd-Restart {
    Assert-EnvFile
    if ($Service) {
        Invoke-Compose -Args @('restart', $Service)
    } else {
        Invoke-Compose -Args @('restart')
    }
    Start-Sleep -Seconds 5
    Cmd-Health
}

function Cmd-Logs {
    Assert-EnvFile
    $argsList = @('logs', '--tail=200')
    if ($Follow) { $argsList += '-f' }
    if ($Service) { $argsList += $Service }
    Invoke-Compose -Args $argsList -AllowFail
}

function Cmd-Build {
    Assert-EnvFile
    $buildArgs = @('build')
    if ($NoCache) { $buildArgs += '--no-cache' }
    Invoke-Compose -Args $buildArgs
}

function Cmd-DbInit {
    Assert-EnvFile
    Write-Head '数据库初始化（init.sql + V2→V23）'
    $tables = Get-MesTableCount
    if ($tables -gt 0) {
        Write-Warn "mes_db 已有 $tables 张表，跳过初始化。如需重建请先 down -Confirm"
        return
    }
    $pw = Get-MySqlPassword
    $OutputEncoding = New-Object System.Text.UTF8Encoding($false)
    "DROP DATABASE IF EXISTS mes_db; CREATE DATABASE mes_db DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;" |
        docker exec -i -e MYSQL_PWD=$pw mes-mysql mysql -uroot | Out-Null
    Write-Ok 'mes_db 已重建'
    & docker cp (Join-Path $SqlDir 'init.sql') 'mes-mysql:/tmp/init.sql' | Out-Null
    & docker exec -e MYSQL_PWD=$pw mes-mysql sh -c 'mysql -uroot mes_db < /tmp/init.sql'
    if ($LASTEXITCODE -ne 0) { throw '导入 init.sql 失败' }
    Write-Ok 'init.sql 已导入'
    & (Join-Path $PSScriptRoot 'run-migrations.ps1')
    Write-Ok "mes_db 当前 $(Get-MesTableCount) 张表"
}

function Get-MySqlPassword {
    return (Get-Content $EnvFile | Select-String '^MYSQL_ROOT_PASSWORD=').ToString().Split('=')[1]
}

function Get-MesTableCount {
    $pw = Get-MySqlPassword
    $OutputEncoding = New-Object System.Text.UTF8Encoding($false)
    $q = "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='mes_db';"
    $r = $q | docker exec -i -e MYSQL_PWD=$pw mes-mysql mysql -uroot -N -B 2>$null
    if ($r) { return [int]$r.Trim() }
    return 0
}

function Cmd-DbMigrate {
    Assert-EnvFile
    Write-Head '增量迁移（V2 → V23）'
    & (Join-Path $PSScriptRoot 'run-migrations.ps1')
}

function Cmd-Doctor {
    Write-Head '环境体检'
    & docker version --format 'Docker 客户端 {{.Client.Version}} / 服务端 {{.Server.Version}}' 2>$null | ForEach-Object { Write-Ok $_ }
    & docker compose version 2>$null | ForEach-Object { Write-Ok "Compose $_" }

    $java = (Get-Command java -ErrorAction SilentlyContinue)
    if ($java) {
        # java -version 输出到 stderr，需临时放宽 ErrorAction 否则 Strict 模式会中断
        $prev = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        $jv = (& cmd /c "java -version 2>&1") -join ' '
        $ErrorActionPreference = $prev
        if ($jv -match '"(\d+)') { Write-Ok "JDK $($Matches[1])" }
    } else { Write-Warn '未找到 java（仅影响 mvn 打包，不影响已构建镜像启动）' }

    $mvn = (Get-Command mvn -ErrorAction SilentlyContinue)
    if ($mvn) { Write-Ok "Maven $($mvn.Source)" } else { Write-Warn '未找到 mvn' }

    if (Test-Path $EnvFile) { Write-Ok ".env 存在" } else { Write-Warn ".env 缺失（执行 init-env）" }

    Write-Head '关键端口占用'
    foreach ($p in @(3306, 6379, 9092, 8081, 8082, 8083, 8084, 8085, 9090, 3000, 8086, 8087, 8088, 19530)) {
        $c = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue
        if ($c) { Write-Warn "$p 被占用（pid $($c[0].OwningProcess)）" } else { Write-Info "$p 空闲" }
    }
}

function Cmd-Test {
    Write-Head '业务接口冒烟测试'
    & (Join-Path $PSScriptRoot 'smoke-test.ps1')
}

function Cmd-Reset {
    Write-Warn 'reset 会删除数据卷并重建：数据库、Redis、Kafka、InfluxDB、Milvus 数据全部清空'
    if (-not $Confirm) {
        Write-Err '需加 -Confirm 才会执行'
        return
    }
    Invoke-Compose -Args @('down', '--volumes', '--remove-orphans') -AllowFail
    Write-Ok '已清空，开始重新拉起'
    Cmd-Up
}

# ============================================================
# 入口
# ============================================================
switch ($Command.ToLower()) {
    'up'          { Cmd-Up }
    'down'        { Cmd-Down }
    'restart'     { Cmd-Restart }
    'status'      { Cmd-Status }
    'health'      { Cmd-Health }
    'logs'        { Cmd-Logs }
    'build'       { Cmd-Build }
    'init-env'    { Cmd-InitEnv }
    'db-init'     { Cmd-DbInit }
    'db-migrate'  { Cmd-DbMigrate }
    'doctor'      { Cmd-Doctor }
    'test'        { Cmd-Test }
    'reset'       { Cmd-Reset }
    default {
        Write-Err "未知命令：$Command"
        Write-Host @"
可用命令：up / down / restart / status / health / logs / build / init-env / db-init / db-migrate / doctor / test / reset
"@
        exit 1
    }
}
