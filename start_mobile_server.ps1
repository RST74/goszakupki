[CmdletBinding(DefaultParameterSetName='Start')]
param(
    [Parameter(Mandatory, ParameterSetName='Setup')][switch]$Setup,
    [Parameter(Mandatory, ParameterSetName='Setup')][string]$ServerName,
    [Parameter(Mandatory, ParameterSetName='Setup')][ipaddress]$BindAddress,
    [Parameter(Mandatory, ParameterSetName='Setup')][string]$Certificate,
    [Parameter(Mandatory, ParameterSetName='Setup')][string]$PrivateKey,
    [Parameter(ParameterSetName='Setup')][ValidateRange(1,65535)][int]$Port = 8766,
    [Parameter(Mandatory, ParameterSetName='Show')][switch]$ShowConnection
)

$ErrorActionPreference = 'Stop'
$directory = Join-Path $env:LOCALAPPDATA 'Goszakupki'
$file = Join-Path $directory 'mobile-server.json'
$python = Join-Path $PSScriptRoot 'venv\Scripts\python.exe'

if ($Setup) {
    if ([Uri]::CheckHostName($ServerName) -notin @('Dns','IPv4','IPv6')) {
        throw 'ServerName must be the DNS name or IP address on the certificate.'
    }
    if ($BindAddress.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) {
        throw 'BindAddress must be an IPv4 address on this PC.'
    }
    $certPath = (Resolve-Path -LiteralPath $Certificate).ProviderPath
    $keyPath = (Resolve-Path -LiteralPath $PrivateKey).ProviderPath
    # Validate that the PEM files match before replacing an existing configuration.
    & $python -c 'import ssl,sys; ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(*sys.argv[1:])' $certPath $keyPath
    if ($LASTEXITCODE -ne 0) { throw 'Cannot load the certificate and key.' }
    if (Test-Path -LiteralPath $file) {
        $sealed = (Get-Content -Raw -LiteralPath $file | ConvertFrom-Json).token
        $null = ConvertTo-SecureString $sealed
    } else {
        $random = [byte[]]::new(32)
        $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
        try { $rng.GetBytes($random) } finally { $rng.Dispose() }
        $value = [Convert]::ToBase64String($random).TrimEnd('=').Replace('+','-').Replace('/','_')
        $sealed = ConvertTo-SecureString $value -AsPlainText -Force | ConvertFrom-SecureString
    }
    $config = [ordered]@{
        url = ([UriBuilder]::new('https', $ServerName, $Port)).Uri.GetLeftPart([UriPartial]::Authority)
        bind = $BindAddress.ToString()
        port = $Port
        cert = $certPath
        key = $keyPath
        token = $sealed
    }
    [IO.Directory]::CreateDirectory($directory) | Out-Null
    $temp = Join-Path $directory ([guid]::NewGuid().ToString())
    try {
        [IO.File]::WriteAllText($temp, ($config | ConvertTo-Json))
        if ([IO.File]::Exists($file)) {
            # PowerShell can marshal a null string as an empty backup path.
            $backup = $temp + '.bak'
            [IO.File]::Replace($temp, $file, $backup)
            [IO.File]::Delete($backup)
        } else { [IO.File]::Move($temp, $file) }
    } finally { [IO.File]::Delete($temp) }
    Write-Output "Saved $($config.url). Run .\start_mobile_server.ps1 to start."
    return
}

if (!(Test-Path -LiteralPath $file)) { throw 'Run start_mobile_server.ps1 -Setup first (see README).' }
$config = Get-Content -Raw -Encoding UTF8 -LiteralPath $file | ConvertFrom-Json
$secret = ConvertTo-SecureString $config.token
$value = [Net.NetworkCredential]::new('', $secret).Password
if ($ShowConnection) {
    Write-Output "URL: $($config.url)"
    Write-Output "Token: $value"
    return
}
$previous = $env:MOBILE_API_TOKEN
try {
    $env:MOBILE_API_TOKEN = $value
    Write-Host "Starting $($config.url) (Ctrl+C to stop)"
    & $python -X utf8 (Join-Path $PSScriptRoot 'mobile_api.py') --bind $config.bind --port $config.port --cert $config.cert --key $config.key
    if ($LASTEXITCODE -ne 0) { throw "Server exited with code $LASTEXITCODE." }
} finally { $env:MOBILE_API_TOKEN = $previous }
