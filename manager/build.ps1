$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$base=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $PSScriptRoot
$Fx=Join-Path $env:SystemRoot 'Microsoft.NET\Framework64\v4.0.30319'
& (Join-Path $Fx 'MSBuild.exe') (Join-Path $PSScriptRoot 'views.proj') /nologo /verbosity:minimal /tv:4.0
if($LASTEXITCODE){throw 'Failed to compile the manager views.'}
$compiler=(Get-ChildItem 'C:/Program Files/dotnet/sdk' -Directory |Sort-Object Name -Descending|ForEach-Object {Join-Path $_.FullName 'Roslyn\bincore\csc.dll'}|Where-Object {Test-Path -LiteralPath $_}|Select-Object -First 1)
if(!$compiler){throw 'Cannot find the local .NET SDK'}
$refs=@('mscorlib.dll','System.dll','System.Core.dll','System.Web.Extensions.dll','System.IO.Compression.dll','System.IO.Compression.FileSystem.dll','System.Xaml.dll','System.Xml.dll','System.Windows.Forms.dll','System.Drawing.dll','WPF\WindowsBase.dll','WPF\PresentationCore.dll','WPF\PresentationFramework.dll')
$cmd=@($compiler,'/nologo','/noconfig','/nostdlib+','/target:winexe','/platform:x64','/optimize+','/deterministic+','/langversion:latest','/codepage:65001','/utf8output','/win32manifest:app.manifest',"/win32icon:$base\release\SuAutoFish.ico","/out:$base\plugin\SuAutoFish-0.1.7.exe")
foreach($item in $refs){
    $path=Join-Path $Fx $item
    if(!(Test-Path -LiteralPath $path)){throw "missing $path"}
    $cmd+="/reference:$path"
}
$cmd+=@('/resource:res\payload.zip,payload.zip','/resource:res\stars.png,stars.png','/resource:res\meadow.png,meadow.png','/resource:res\SuAutoFish-0.1.7.g.resources,SuAutoFish-0.1.7.g.resources','ConfirmExit.cs','WarningDialogs.cs',"/resource:$base\assets\elsasani-256.png,avatar.png",'/resource:..\upstream8\LICENSE,LICENSE','Catalog.cs','Engine.cs','Host.cs','InstallPath.cs','Program.cs')
& dotnet @cmd
if($LASTEXITCODE){exit $LASTEXITCODE}
Get-Item "$base\plugin\SuAutoFish-0.1.7.exe"|Format-List Name,Length,LastWriteTime
