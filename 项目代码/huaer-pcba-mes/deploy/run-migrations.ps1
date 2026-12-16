# 控制层数据库迁移执行器：按版本号顺序执行 sql/V*.sql
# 用法：powershell -File deploy/run-migrations.ps1
$ErrorActionPreference = 'Continue'
$OutputEncoding = New-Object System.Text.UTF8Encoding($false)

$ProjectDir = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$SqlDir     = Join-Path $ProjectDir 'sql'
$EnvFile    = Join-Path $ProjectDir '.env'

$pw = (Get-Content $EnvFile | Select-String '^MYSQL_ROOT_PASSWORD=').ToString().Split('=')[1]

# 版本号排序：主版本号 * 1000 + 子版本号（数值排序，避免 V2 排到 V19 后面）
$files = Get-ChildItem -Path $SqlDir -Filter 'V*.sql' | Sort-Object @{
    Expression = {
        if ($_.Name -match '^V(\d+)(?:_(\d+))?') {
            [int]$Matches[1] * 1000 + $(if ($Matches[2]) { [int]$Matches[2] } else { 0 })
        } else { 999999 }
    }
}, @{ Expression = { $_.Name } }

# 跳过清单：仓库自身的版本冲突脚本
#   V3__init_quality.sql —— 它会 DROP 并用旧结构重建 qms_traceability
#   （process_name/process_no/device_id/result/parameters），
#   而 init.sql 与 Java 实体 Traceability（processStep/materialBatchNo/
#   equipmentId/operatorId/paramSnapshot/qualityResult）用的是新结构，
#   全仓库也没有任何脚本给旧表补这些列 —— 跑 V3 会直接让质量追溯模块查不到字段。
#   init.sql 已经提供了这两张表的正确结构，因此全新安装时跳过 V3。
$skip = @('V3__init_quality.sql')

foreach ($f in $files) {
    if ($skip -contains $f.Name) {
        Write-Host ("  [SKIP] {0,-42} 旧结构脚本，与 init.sql/实体定义冲突" -f $f.Name) -ForegroundColor DarkYellow
        continue
    }
    docker cp $f.FullName "mes-mysql:/tmp/$($f.Name)" *> $null
    $out = docker exec -e MYSQL_PWD=$pw mes-mysql sh -c "mysql --force -uroot mes_db < /tmp/$($f.Name)" 2>&1 | Out-String
    $err = ($out -split "`n" | Where-Object { $_ -match 'ERROR' }) -join ' | '
    if ($err) {
        Write-Host ("  [WARN] {0,-42} {1}" -f $f.Name, $err.Trim()) -ForegroundColor Yellow
    } else {
        Write-Host ("  [OK]   {0}" -f $f.Name) -ForegroundColor Green
    }
}
Write-Host 'MIGRATION DONE'
