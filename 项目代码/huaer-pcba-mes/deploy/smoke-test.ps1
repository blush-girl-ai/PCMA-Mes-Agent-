$root = 'D:\desk\quzhou-penghui-mes\项目代码\virtual-path-mes'
$OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$base = 'http://localhost:9090'
$ok = 0; $fail = 0

function Probe($name, $uri, $h) {
    try {
        $r = Invoke-RestMethod -Uri $uri -Headers $h -TimeoutSec 25
        $cnt = ''
        if ($r.data -is [array]) { $cnt = " 条数=$($r.data.Count)" }
        elseif ($r.data -is [hashtable]) { $cnt = " 字段=$((($r.data.PSObject.Properties.Name | Select-Object -First 7) -join ','))" }
        Write-Host ("  [OK]   {0,-20} code={1}{2}" -f $name, $r.code, $cnt) -ForegroundColor Green
        $script:ok++
    } catch {
        $c = $null
        if ($_.Exception.Response) { $c = [int]$_.Exception.Response.StatusCode }
        Write-Host ("  [FAIL] {0,-20} {1}" -f $name, $(if ($c) { "HTTP $c" } else { $_.Exception.Message })) -ForegroundColor Red
        $script:fail++
    }
}

Write-Host '=== 网关鉴权 ===' -ForegroundColor Cyan
$login = Invoke-RestMethod -Uri "$base/api/auth/login" -Method Post -ContentType 'application/json' `
    -Body '{"username":"admin","password":"admin123"}' -TimeoutSec 20
Write-Host ("  [OK]   登录 admin          code={0} token={1}字符" -f $login.code, $login.data.token.Length) -ForegroundColor Green
$h = @{ Authorization = "Bearer $($login.data.token)" }

Write-Host '=== 认证 / 权限 ===' -ForegroundColor Cyan
Probe '当前用户'      "$base/api/auth/info"            $h
Probe '用户列表'      "$base/api/auth/user/list"       $h
Probe '菜单权限'      "$base/api/auth/menu/user"       $h
Probe '角色列表'      "$base/api/auth/role/list"       $h
Probe '权限码'        "$base/api/auth/permission/list" $h

Write-Host '=== 生产 / 工单 ===' -ForegroundColor Cyan
Probe '排产看板'      "$base/api/workorder/planning/board" $h
Probe '今日生产'      "$base/api/dashboard/production/today" $h
Probe '生产统计'      "$base/api/dashboard/report/production" $h

Write-Host '=== 工艺 / 质量 ===' -ForegroundColor Cyan
Probe '工艺模板分页'  "$base/api/process/template/page?pageNum=1&pageSize=5" $h
Probe '质检记录分页'  "$base/api/quality/record/page?pageNum=1&pageSize=5" $h

Write-Host '=== 看板 / 基础数据 ===' -ForegroundColor Cyan
Probe '看板总览'      "$base/api/dashboard/overview"        $h
Probe '设备状态'      "$base/api/dashboard/devices"         $h
Probe 'OEE 计算'      "$base/api/dashboard/oee/calculate"    $h
Probe '生产趋势'      "$base/api/dashboard/trend"            $h
Probe '告警统计'      "$base/api/alarm/count/active"        $h
Probe '物料列表'      "$base/api/dashboard/material/list"   $h
Probe 'BOM 列表'      "$base/api/dashboard/bom/list"        $h
Probe '库存列表'      "$base/api/dashboard/inventory/list"  $h
Probe '产线列表'      "$base/api/dashboard/production-line/list" $h
Probe '工位列表'      "$base/api/dashboard/workstation/list" $h

Write-Host '=== AI 服务 ===' -ForegroundColor Cyan
Probe 'AI 健康'       "$base/api/ai/api/v1/health"  $h

Write-Host '=== 前端页面 ===' -ForegroundColor Cyan
try {
    $r = Invoke-WebRequest -Uri 'http://localhost:3000/' -TimeoutSec 15 -UseBasicParsing
    Write-Host ("  [OK]   首页 HTTP {0}  体积={1}KB" -f $r.StatusCode, [int]($r.RawContentLength / 1024)) -ForegroundColor Green
    $ok++
} catch {
    Write-Host ("  [FAIL] 首页 {0}" -f $_.Exception.Message) -ForegroundColor Red
    $fail++
}

Write-Host ''
Write-Host ("结果：成功 {0} 项，失败 {1} 项" -f $ok, $fail) -ForegroundColor $(if ($fail -eq 0) { 'Green' } else { 'Yellow' })
if ($fail -gt 0) { exit 1 }
