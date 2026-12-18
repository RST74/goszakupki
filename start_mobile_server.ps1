[CmdletBinding(DefaultParameterSetName='Start')]
param(
    [Parameter(Mandatory, ParameterSetName='Setup')][switch]$Setup,
    [Parameter(Mandatory, ParameterSetName='Setup')][string]$ServerName,
    [Parameter(Mandatory, ParameterSetName='Setup')][ipaddress]$BindAddress,
    [Parameter(ParameterSetName='Setup')][string]$Certificate,
    [Parameter(ParameterSetName='Setup')][string]$PrivateKey,
    [Parameter(ParameterSetName='Setup')][ValidateRange(1,65535)][int]$Port = 8766,
    [Parameter(Mandatory, ParameterSetName='Show')][switch]$ShowConnection,
    [Parameter(Mandatory, ParameterSetName='Qr')][switch]$ShowQr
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
    if ([bool]$Certificate -ne [bool]$PrivateKey) { throw 'Supply both Certificate and PrivateKey, or omit both.' }
    $old = if (Test-Path -LiteralPath $file) { Get-Content -Raw -Encoding UTF8 -LiteralPath $file | ConvertFrom-Json }
    $auto = !$Certificate -and (!$old -or $old.autoCertificate)
    if ($auto) {
        $openssl = (Get-Command openssl.exe -ErrorAction SilentlyContinue | Select-Object -First 1).Source
        if (!$openssl) { $openssl = Join-Path $env:ProgramFiles 'Git\usr\bin\openssl.exe' }
        if (!(Test-Path -LiteralPath $openssl)) { throw 'Install Git for Windows with OpenSSL, or supply Certificate and PrivateKey.' }
        $reuse = $old -and $old.autoCertificate -and ([uri]$old.url).Host -eq $ServerName -and
            (Test-Path -LiteralPath $old.cert) -and (Test-Path -LiteralPath $old.key)
        if ($reuse) {
            & $openssl x509 -in $old.cert -noout -checkend 0 | Out-Null
            $reuse = $LASTEXITCODE -eq 0
        }
        if ($reuse) {
            $certPath = $old.cert
            $keyPath = $old.key
        } else {
            $identity = Join-Path $directory ([guid]::NewGuid().ToString())
            [IO.Directory]::CreateDirectory($identity) | Out-Null
            $certPath = Join-Path $identity 'server.pem'
            $keyPath = Join-Path $identity 'server-key.pem'
            $san = if ([Uri]::CheckHostName($ServerName) -eq 'Dns') { "DNS:$ServerName" } else { "IP:$ServerName" }
            & $openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -sha256 -nodes -days 365 -subj '/CN=Goszakupki' -addext "subjectAltName=$san" -addext 'basicConstraints=critical,CA:FALSE' -addext 'extendedKeyUsage=serverAuth' -keyout $keyPath -out $certPath
            if ($LASTEXITCODE -ne 0) { throw 'Certificate generation failed.' }
        }
    } elseif ($Certificate) {
        $certPath = (Resolve-Path -LiteralPath $Certificate).ProviderPath
        $keyPath = (Resolve-Path -LiteralPath $PrivateKey).ProviderPath
    } else {
        $certPath = $old.cert
        $keyPath = $old.key
    }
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
        autoCertificate = [bool]$auto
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
if ($ShowConnection -or $ShowQr) {
    if ($config.autoCertificate -or $ShowQr) {
        $leaf = [Security.Cryptography.X509Certificates.X509Certificate2]::new([string]$config.cert)
        $hash = [Security.Cryptography.SHA256]::Create()
        try { $fingerprint = [BitConverter]::ToString($hash.ComputeHash($leaf.RawData)).Replace('-','') }
        finally { $hash.Dispose(); $leaf.Dispose() }
        if ($ShowConnection) { Write-Output "SHA256: $fingerprint" }
    }
    if ($ShowQr) {
        $fields = @{url=$config.url; token=$value; fingerprint=$fingerprint} | ConvertTo-Json -Compress
        $png = $fields | & $python -X utf8 (Join-Path $PSScriptRoot 'pairing_qr.py')
        if ($LASTEXITCODE -ne 0) { throw 'Cannot generate QR. Install requirements.txt in the project venv.' }
        Add-Type -AssemblyName System.Windows.Forms
        Add-Type -AssemblyName System.Drawing
        $stream = [IO.MemoryStream]::new([Convert]::FromBase64String($png))
        $image = [Drawing.Image]::FromStream($stream)
        $window = [Windows.Forms.Form]::new()
        try {
            $window.Text = "Goszakupki - $($config.url)"
            $window.StartPosition = 'CenterScreen'
            $window.ClientSize = $image.Size
            $window.BackgroundImage = $image
            $window.BackgroundImageLayout = 'Zoom'
            [void]$window.ShowDialog()
        } finally { $window.Dispose(); $image.Dispose(); $stream.Dispose() }
        return
    }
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
