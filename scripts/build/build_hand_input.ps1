# Builds the two test libraries of tools/world200_play into a folder outside the repository.
#
#   dinput.dll  hands the game relative mouse steps, buttons and one key from the test program
#   ddraw.dll   the memory-only display of src/ddraw_surfdump_proxy with film_display.patch,
#               which lets the game play its short films
param([Parameter(Mandatory = $true)][string]$Out)
$ErrorActionPreference = 'Stop'
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$Out = [IO.Path]::GetFullPath($Out)
if ($Out.StartsWith($repo, [StringComparison]::OrdinalIgnoreCase)) { throw 'Choose a folder outside the repository' }
$vcvars = foreach ($root in ${env:ProgramFiles(x86)}, $env:ProgramFiles) {
    foreach ($edition in 'BuildTools', 'Community') {
        Join-Path $root "Microsoft Visual Studio\2022\$edition\VC\Auxiliary\Build\vcvars32.bat"
    }
}
$vcvars = $vcvars | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $vcvars) { throw 'No 32-bit Visual C++ tools found' }
New-Item -ItemType Directory -Path "$Out\obj" -Force | Out-Null

# The tracked display source keeps CRLF line endings; the patch has LF.
$utf8 = [Text.UTF8Encoding]::new($false)
$display = [IO.File]::ReadAllText("$repo\src\ddraw_surfdump_proxy\ddraw_surfdump_proxy.cpp") -replace "`r`n", "`n"
[IO.File]::WriteAllText("$Out\obj\ddraw_surfdump_proxy.cpp", $display, $utf8)
$patch = [IO.File]::ReadAllText("$repo\src\hand_input\film_display.patch") -replace "`r`n", "`n"
[IO.File]::WriteAllText("$Out\obj\film_display.patch", $patch, $utf8)
Push-Location -LiteralPath "$Out\obj"
try {
    & git apply --whitespace=nowarn film_display.patch
    if ($LASTEXITCODE) { throw 'film_display.patch does not fit the display source' }
    Set-Content -LiteralPath build.cmd -Encoding ASCII -Value @"
@echo off
setlocal
set NoDefaultCurrentDirectoryInExePath=
if exist "%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" set "PATH=%PATH%;%ProgramFiles(x86)%\Microsoft Visual Studio\Installer"
call "$vcvars" >nul
cl /nologo /EHsc /LD /MT /W3 /D_CRT_SECURE_NO_WARNINGS /Fe"$Out\dinput.dll" "$repo\src\hand_input\hand_input.cpp" /link /DEF:"$repo\src\hand_input\hand_input.def" user32.lib || exit /b 1
cl /nologo /EHsc /LD /W3 /DWIN32 /D_WINDOWS /Fe"$Out\ddraw.dll" ddraw_surfdump_proxy.cpp /link /DEF:"$repo\src\ddraw_surfdump_proxy\ddraw_surfdump_proxy.def" user32.lib gdi32.lib || exit /b 1
"@
    & "$Out\obj\build.cmd"
    if ($LASTEXITCODE) { throw "The build failed with exit code $LASTEXITCODE" }
}
finally { Pop-Location }
foreach ($name in 'dinput.dll', 'ddraw.dll') { "$name $((Get-FileHash -LiteralPath "$Out\$name" -Algorithm SHA256).Hash.ToLower())" }
