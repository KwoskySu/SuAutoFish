#requires -Version 5.1
# Build the two standalone installers. No installation, game input or upload.
[CmdletBinding()]
param([switch]$UseBuiltDesktop,[switch]$FetchOriginals,[switch]$StrategyOnly, [string]$Python312)
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$root=$PSScriptRoot
function Assert-SuProcess([string]$description){
    if($LASTEXITCODE -ne 0){throw "$description failed ($LASTEXITCODE)"}
}
Push-Location -LiteralPath $root
try{
    $support=Join-Path $root 'support'
    New-Item -ItemType Directory -Path $support -Force|Out-Null
    New-Item -ItemType Directory -Path (Join-Path $root 'plugin') -Force|Out-Null
    $catalog=Get-Content -LiteralPath "$root\manager\compatibility.json" -Raw -Encoding UTF8|ConvertFrom-Json
    foreach($number in 8){
        $key='beta'+$number
        $version=$catalog.$key.version
        $name='MaaPetit-v'+$version+'-win-x86_64.zip'
        $file=Join-Path $support $name
        if(!(Test-Path -LiteralPath $file)){
            if(!$FetchOriginals){throw "Supply support\$name or enable -FetchOriginals"}
            $uri="https://github.com/architect9331/MaaPetit/releases/download/v$version/$name"
            & curl.exe -q -fLS --proto '=https' --proto-redir '=https' --retry 2 --output $file $uri
            Assert-SuProcess 'pinned original download'
        }
        if((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $catalog.$key.archive_sha256){throw "Invalid archive $name"}
        $source=if($number -eq 6){'upstream'}else{'upstream'+$number}
        $ui=Join-Path $root "$source\client"
        if(!$StrategyOnly -and !$UseBuiltDesktop){
            Push-Location -LiteralPath $ui
            try{
                & pnpm.cmd install --frozen-lockfile
                Assert-SuProcess 'locked frontend dependencies'
                & pnpm.cmd build:app
                Assert-SuProcess 'desktop host'
            }finally{Pop-Location}
        }
        if(!$StrategyOnly -and (Get-Item -LiteralPath "$ui\src-tauri\target\release\mxu.exe").VersionInfo.ProductVersion -ne $catalog.$key.product_version){throw "Unexpected desktop for $version"}
    }
    if(!$Python312){
        # Extract only the compiler runtime from the hash-verified beta.7 portable.
        # Use a fresh directory so that a stale executable cannot be picked up.
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $runtime=Join-Path $root ('.build\'+[guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $runtime -Force|Out-Null
        $zip=[IO.Compression.ZipFile]::OpenRead($file)
        try{
            foreach($member in 'python.exe','python3.dll','python312.dll','python312.zip','python312._pth','vcruntime140.dll','vcruntime140_1.dll'){
                $part=$zip.GetEntry("python/$member")
                if(!$part){throw "Missing embedded runtime member $member"}
                [IO.Compression.ZipFileExtensions]::ExtractToFile($part,(Join-Path $runtime $member))
            }
        }finally{$zip.Dispose()}
        $Python312=Join-Path $runtime 'python.exe'
    }
    $Python312=(Get-Item -LiteralPath $Python312).FullName
    & python.exe -B -X utf8 "$root\manager\bundle.py" --python312 $Python312 --pure
    Assert-SuProcess 'strategy payload'
    & "$root\strategy-only\build.ps1"
    Assert-SuProcess 'strategy build'
    if($StrategyOnly){
        Get-FileHash -LiteralPath "$root\strategy-only\out\SuAutoFish-Strategy-0.1.7.exe" -Algorithm SHA256
        return
    }
    & python.exe -B -X utf8 "$root\manager\bundle.py" --python312 $Python312
    Assert-SuProcess 'payload generation'
    & "$root\manager\build.ps1"
    Assert-SuProcess 'manager build'
    Get-FileHash -LiteralPath "$root\plugin\SuAutoFish-0.1.7.exe","$root\strategy-only\out\SuAutoFish-Strategy-0.1.7.exe" -Algorithm SHA256
}finally{Pop-Location}
