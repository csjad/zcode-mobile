# 构建 ZCode 手机端 APK（无需 Gradle）
# 使用 Android SDK 自带 aapt2 / d8 / zipalign / apksigner
#
# 用法：
#   pwsh -File .\android\build_apk.ps1
#   pwsh -File .\android\build_apk.ps1 -Sdk "D:\Android\Sdk"
# SDK 查找顺序：-Sdk 参数 → $env:ANDROID_SDK_ROOT → $env:ANDROID_HOME → C:\Android\Sdk
param(
    [string]$Sdk = ""
)

$ErrorActionPreference = "Stop"

$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $Here
$Build = Join-Path $Here "build"

# ---------- 工具链 ----------
if (-not $Sdk) { $Sdk = $env:ANDROID_SDK_ROOT }
if (-not $Sdk) { $Sdk = $env:ANDROID_HOME }
if (-not $Sdk) { $Sdk = "C:\Android\Sdk" }
if (-not (Test-Path -LiteralPath $Sdk)) { throw "找不到 Android SDK：$Sdk（用 -Sdk 指定，或设 ANDROID_HOME）" }

$BuildToolsDir = Join-Path $Sdk "build-tools\35.0.0"
if (-not (Test-Path -LiteralPath $BuildToolsDir)) {
    $BuildToolsDir = Get-ChildItem -LiteralPath (Join-Path $Sdk "build-tools") -Directory |
        Sort-Object Name -Descending | Select-Object -First 1 -ExpandProperty FullName
}
$AndroidJar = Join-Path $Sdk "platforms\android-34\android.jar"
if (-not (Test-Path -LiteralPath $AndroidJar)) {
    $AndroidJar = Get-ChildItem -LiteralPath (Join-Path $Sdk "platforms") -Directory |
        Sort-Object Name -Descending | ForEach-Object { Join-Path $_.FullName "android.jar" } |
        Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
}

$JdkDir = "C:\Android\jdk-17"
if (-not (Test-Path -LiteralPath (Join-Path $JdkDir "bin\javac.exe"))) {
    $JdkDir = $env:JAVA_HOME
}
if (-not $JdkDir -or -not (Test-Path -LiteralPath (Join-Path $JdkDir "bin\javac.exe"))) {
    $javacCmd = Get-Command javac -ErrorAction SilentlyContinue
    if ($javacCmd) { $JdkDir = Split-Path -Parent (Split-Path -Parent $javacCmd.Source) }
}
if (-not $JdkDir -or -not (Test-Path -LiteralPath (Join-Path $JdkDir "bin\javac.exe"))) {
    throw "找不到 JDK（需要 javac.exe）"
}

Write-Host "SDK: $Sdk"
Write-Host "BuildTools: $BuildToolsDir"
Write-Host "android.jar: $AndroidJar"
Write-Host "JDK: $JdkDir"

# ---------- 清理 ----------
if (Test-Path -LiteralPath $Build) { Remove-Item -LiteralPath $Build -Recurse -Force }
New-Item -ItemType Directory -Path $Build | Out-Null
New-Item -ItemType Directory -Path (Join-Path $Build "gen") | Out-Null
New-Item -ItemType Directory -Path (Join-Path $Build "classes") | Out-Null
New-Item -ItemType Directory -Path (Join-Path $Build "dex") | Out-Null

# ---------- 资源 ----------
Write-Host "==> aapt2 compile"
& "$BuildToolsDir\aapt2.exe" compile --dir (Join-Path $Here "res") -o (Join-Path $Build "res.zip")
if ($LASTEXITCODE -ne 0) { throw "aapt2 compile 失败" }

Write-Host "==> aapt2 link"
& "$BuildToolsDir\aapt2.exe" link `
    -o (Join-Path $Build "base.apk") `
    -I $AndroidJar `
    --manifest (Join-Path $Here "AndroidManifest.xml") `
    --java (Join-Path $Build "gen") `
    --min-sdk-version 24 `
    --target-sdk-version 34 `
    --version-code 1 `
    --version-name 1.0.0 `
    (Join-Path $Build "res.zip")
if ($LASTEXITCODE -ne 0) { throw "aapt2 link 失败" }

# ---------- 编译 Java ----------
Write-Host "==> javac"
$RJava = Join-Path $Build "gen\com\zcode\mobile\R.java"
$Src = Join-Path $Here "src\com\zcode\mobile\MainActivity.java"

& "$JdkDir\bin\javac.exe" -source 8 -target 8 -bootclasspath $AndroidJar -encoding UTF-8 `
    -d (Join-Path $Build "classes") $RJava $Src 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "  -bootclasspath 方式失败，改用 --release 8"
    & "$JdkDir\bin\javac.exe" --release 8 -classpath $AndroidJar -encoding UTF-8 `
        -d (Join-Path $Build "classes") $RJava $Src
    if ($LASTEXITCODE -ne 0) { throw "javac 失败" }
}

# ---------- dex ----------
Write-Host "==> d8"
$Classes = Get-ChildItem -LiteralPath (Join-Path $Build "classes") -Recurse -Filter *.class |
    Select-Object -ExpandProperty FullName
& "$BuildToolsDir\d8.bat" --lib $AndroidJar --release --min-api 24 --output (Join-Path $Build "dex") $Classes
if ($LASTEXITCODE -ne 0) { throw "d8 失败" }

# ---------- 合并 ----------
Write-Host "==> 合并 classes.dex"
$Py = (Get-Command python).Source
$MergeScript = Join-Path $Build "merge.py"
@'
import sys, shutil, zipfile
base, dex, out = sys.argv[1], sys.argv[2], sys.argv[3]
shutil.copyfile(base, out)
with zipfile.ZipFile(out, "a", zipfile.ZIP_DEFLATED) as z:
    z.write(dex, "classes.dex")
print("merged", out)
'@ | Set-Content -LiteralPath $MergeScript -Encoding utf8
& $Py $MergeScript (Join-Path $Build "base.apk") (Join-Path $Build "dex\classes.dex") (Join-Path $Build "unsigned.apk")
if ($LASTEXITCODE -ne 0) { throw "合并 dex 失败" }

# ---------- 对齐 ----------
Write-Host "==> zipalign"
& "$BuildToolsDir\zipalign.exe" -f 4 (Join-Path $Build "unsigned.apk") (Join-Path $Build "aligned.apk")
if ($LASTEXITCODE -ne 0) { throw "zipalign 失败" }

# ---------- 签名 ----------
$Ks = Join-Path $Here "debug.keystore"
if (-not (Test-Path -LiteralPath $Ks)) {
    Write-Host "==> 生成调试签名"
    & "$JdkDir\bin\keytool.exe" -genkeypair -keystore $Ks -storepass android -keypass android `
        -alias androiddebugkey -keyalg RSA -keysize 2048 -validity 10000 `
        -dname "CN=ZCode Mobile,O=ZCode,C=CN"
    if ($LASTEXITCODE -ne 0) { throw "keytool 失败" }
}

Write-Host "==> apksigner"
$OutApk = Join-Path $Root "ZCode-Mobile.apk"
if (Test-Path -LiteralPath $OutApk) { Remove-Item -LiteralPath $OutApk -Force }
& "$BuildToolsDir\apksigner.bat" sign --ks $Ks --ks-pass pass:android --key-pass pass:android `
    --out $OutApk (Join-Path $Build "aligned.apk")
if ($LASTEXITCODE -ne 0) { throw "apksigner 失败" }

Write-Host "==> 校验"
& "$BuildToolsDir\apksigner.bat" verify --print-certs $OutApk | Select-Object -First 3

Write-Host ""
Write-Host ("APK 已生成：" + $OutApk)
Write-Host ("大小：" + [math]::Round((Get-Item -LiteralPath $OutApk).Length / 1MB, 2) + " MB")
