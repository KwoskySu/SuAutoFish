$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$src=Join-Path (Split-Path -Parent $PSScriptRoot) 'manager'
$assembly=Join-Path $PSScriptRoot 'out\SuAutoFish-Strategy-0.1.4.exe'
New-Item -Path (Split-Path -Parent $assembly) -ItemType Directory -Force|Out-Null
$fx=Join-Path $env:SystemRoot 'Microsoft.NET\Framework64\v4.0.30319'
$compiler=Get-ChildItem 'C:/Program Files/dotnet/sdk' -Directory|Sort-Object Name -Descending|ForEach-Object {Join-Path $_.FullName 'Roslyn\bincore\csc.dll'}|Where-Object {Test-Path -LiteralPath $_}|Select-Object -First 1
if(!$compiler){throw 'Install a .NET SDK with the Roslyn compiler.'}
$cmd=@($compiler,'/nologo','/noconfig','/nostdlib+','/target:exe','/platform:x64','/optimize+','/deterministic+','/langversion:latest','/codepage:65001','/utf8output',"/win32manifest:$PSScriptRoot\src\app.manifest","/out:$assembly")
foreach($n in @('mscorlib.dll','System.dll','System.Core.dll','System.Web.Extensions.dll','System.IO.Compression.dll','System.IO.Compression.FileSystem.dll','System.Xml.dll')){$cmd+="/reference:$fx\$n"}
$cmd+=@("/resource:$PSScriptRoot\res\payload.zip,payload.zip","/resource:$PSScriptRoot\LICENSE,LICENSE","$PSScriptRoot\Catalog.cs","$PSScriptRoot\src\Install.cs","$src\Host.cs","$src\InstallPath.cs","$src\Engine.cs")
& dotnet @cmd
if($LASTEXITCODE){throw 'Failed to build the strategy installer.'}
Get-Item $assembly|Select-Object Name,Length
