# 控制层镜像拉取器
#
# 为什么需要它：本机 Docker Desktop 的 registry-mirrors 顺序是
#   docker.m.daocloud.io → docker.1panel.live → hub.rat.dev
# 其中 daocloud 对 openjdk 返回 403、对 tags/list 返回 401，守护进程回退时
# 会在坏源上长时间重试，导致大镜像（openjdk / cp-kafka / milvus）拉取停滞。
# 实测 docker.1panel.live 提供全部所需镜像（openjdk:17-jdk-slim 58 秒拉完），
# 故这里显式指定镜像源拉取，再 docker tag 回标准名，
# Dockerfile 与 compose 里的镜像名无需任何改动。
#
# 用法：powershell -File deploy/pull-images.ps1

$ErrorActionPreference = 'Continue'
$OutputEncoding = New-Object System.Text.UTF8Encoding($false)

$Mirror = 'docker.1panel.live'

# 目标标签 => 镜像源路径
$map = [ordered]@{
    'openjdk:17-jdk-slim'                   = "$Mirror/library/openjdk:17-jdk-slim"
    'node:18-alpine'                        = "$Mirror/library/node:18-alpine"
    'nginx:alpine'                          = "$Mirror/library/nginx:alpine"
    'emqx/emqx:5.8.3'                       = "$Mirror/emqx/emqx:5.8.3"
    'influxdb:2.7-alpine'                   = "$Mirror/library/influxdb:2.7-alpine"
    'milvusdb/milvus:v2.5.4'                = "$Mirror/milvusdb/milvus:v2.5.4"
}

# telemetry 组（MQTT/InfluxDB/Milvus）体积大、拉取慢，失败不阻断核心栈
$telemetry = @(
    'emqx/emqx:5.8.3',
    'influxdb:2.7-alpine',
    'milvusdb/milvus:v2.5.4'
)

$failed = @()
foreach ($tag in $map.Keys) {
    if (docker image inspect $tag *> $null) {
        Write-Host ("  [SKIP] {0,-32} 本地已存在" -f $tag) -ForegroundColor DarkGray
        continue
    }
    $src = $map[$tag]
    $sw = [Diagnostics.Stopwatch]::StartNew()
    Write-Host ("  [PULL] {0,-32} <- {1}" -f $tag, $src) -ForegroundColor Cyan
    docker pull -q $src *> $null
    if ($LASTEXITCODE -ne 0) {
        if ($telemetry -contains $tag) {
            Write-Host ("  [SKIP] {0,-32} 拉取失败（telemetry 组，不阻断核心栈）" -f $tag) -ForegroundColor DarkYellow
        } else {
            Write-Host ("  [FAIL] {0}" -f $tag) -ForegroundColor Red
            $failed += $tag
        }
        continue
    }
    docker tag $src $tag *> $null
    $sec = [int]$sw.Elapsed.TotalSeconds
    Write-Host ("  [OK]   {0,-32} {1}s" -f $tag, $sec) -ForegroundColor Green
}

if ($failed.Count -gt 0) {
    Write-Host ("FAILED: {0}" -f ($failed -join ', ')) -ForegroundColor Red
    exit 1
}

# ---------- 修复版 Java 基础镜像 ----------
# openjdk:17-jdk-slim 当前解析到 Debian bullseye，其 security 源已归档，
# apt 装不了 curl → 仓库 6 个 Java 镜像构建期报 exit 100。
# 这里构建一个修好的同标签基础镜像（移除失效安全源 + 预装 curl），
# 仓库 Dockerfile 无需改动即可正常构建。
Write-Host '构建修复版 openjdk:17-jdk-slim ...' -ForegroundColor Cyan
& docker run --rm openjdk:17-jdk-slim sh -c 'command -v curl' *> $null
if ($LASTEXITCODE -eq 0) {
    Write-Host '  [SKIP] 已含 curl，无需重建' -ForegroundColor DarkGray
} else {
    & docker build -t openjdk:17-jdk-slim -f (Join-Path $PSScriptRoot 'docker\java-base.Dockerfile') (Join-Path $PSScriptRoot 'docker')
    if ($LASTEXITCODE -ne 0) { Write-Host '基础镜像构建失败' -ForegroundColor Red; exit 1 }
    Write-Host '  [OK]   基础镜像就绪' -ForegroundColor Green
}

# ---------- 自建 Kafka 镜像 ----------
# confluentinc/cp-kafka 与 apache/kafka 在本机所有镜像站都拉不动（daocloud 403、
# 1panel / rat.dev 超时），改为「本地 openjdk + Apache 官方二进制包」自建 KRaft 镜像。
# 官方包已放在 deploy/docker/kafka/kafka_2.13-3.9.0.tgz（SHA512 与 Apache 官方一致）。
Write-Host '构建 Kafka 3.9.0（KRaft，自建镜像）...' -ForegroundColor Cyan
if (& docker image inspect virtual-path-mes/kafka:3.9.0 *> $null) {
    Write-Host '  [SKIP] virtual-path-mes/kafka:3.9.0 已存在' -ForegroundColor DarkGray
} else {
    & docker build -t virtual-path-mes/kafka:3.9.0 `
        -f (Join-Path $PSScriptRoot 'docker\kafka\Dockerfile') `
        (Join-Path $PSScriptRoot 'docker\kafka')
    if ($LASTEXITCODE -ne 0) { Write-Host 'Kafka 镜像构建失败' -ForegroundColor Red; exit 1 }
    Write-Host '  [OK]   Kafka 镜像就绪' -ForegroundColor Green
}

Write-Host 'ALL IMAGES READY' -ForegroundColor Green