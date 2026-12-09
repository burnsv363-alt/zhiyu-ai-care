# 手机真机连不上时先跑这个（放行端口需管理员）
#   powershell -NoProfile -ExecutionPolicy Bypass -File D:\黑客松\scripts\phone-ready.ps1
$ErrorActionPreference = "Continue"

$ips = @(
  Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } |
    ForEach-Object { [pscustomobject]@{ IP = $_.IPAddress; Iface = $_.InterfaceAlias } } |
    Sort-Object { $_.Iface -like "*VM*" }
)

Write-Host "=== 1. 本机局域网地址 ===" -ForegroundColor Cyan
$ips | Format-Table -AutoSize | Out-String | Write-Host

$primary = ($ips | Where-Object { $_.Iface -notlike "*VM*" } | Select-Object -First 1).IP
if (-not $primary) { $primary = $ips[0].IP }

Write-Host ("手机先试（只看界面，不涉证书）：http://{0}:3000/m/staff" -f $primary) -ForegroundColor Yellow
Write-Host ("要测语音（必须 https）：      https://{0}:3001/m/staff" -f $primary) -ForegroundColor Yellow
Write-Host ""

Write-Host "=== 2. 放行 3000 / 3001 入站 ===" -ForegroundColor Cyan
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if ($isAdmin) {
  foreach ($port in 3000, 3001) {
    $name = "Zhiyu dev $port"
    netsh advfirewall firewall delete rule name="$name" | Out-Null
    netsh advfirewall firewall add rule name="$name" dir=in action=allow protocol=TCP localport=$port profile=any | Out-Null
    Write-Host ("  已放行 TCP {0}（Domain/Private/Public 三档）" -f $port)
  }
} else {
  Write-Host "  当前不是管理员，跳过放行（Node 自带的入站规则通常已够用）。" -ForegroundColor DarkYellow
  Write-Host "  要显式放行：右键 PowerShell → 以管理员身份运行，再跑本脚本一次。" -ForegroundColor DarkYellow
}
Write-Host ""

Write-Host "=== 3. 本机自测（手机是否通，取决于是不是同一 WiFi） ===" -ForegroundColor Cyan
foreach ($row in $ips) {
  $ip = $row.IP
  foreach ($u in @(("http://{0}:3000/login" -f $ip), ("https://{0}:3001/login" -f $ip))) {
    $code = curl.exe -sk -o NUL -m 6 -w "%{http_code}" $u 2>$null
    if ($code -in @("200", "301", "302", "307")) {
      Write-Host ("  OK   {0} -> {1}" -f $u, $code)
    } else {
      Write-Host ("  FAIL {0} -> {1}" -f $u, $code) -ForegroundColor Red
    }
  }
}

Write-Host ""
Write-Host "手机仍打不开，按这个顺序排：① 手机与电脑同一 WiFi（校园网常开 AP 隔离）② 手机开热点让电脑连 ③ 关掉手机上的代理/VPN" -ForegroundColor Gray
