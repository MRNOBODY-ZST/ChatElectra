param(
    [Parameter(Mandatory = $true)][string]$Storyboard,
    [Parameter(Mandatory = $true)][string]$OutputDirectory,
    [int]$Rate = 1
)
$ErrorActionPreference = 'Stop'
$voice = New-Object -ComObject SAPI.SpVoice
$chinese = $voice.GetVoices() | Where-Object { $_.GetAttribute('Language') -match '^(804|0804)(;|$)' } | Select-Object -First 1
if (-not $chinese) { throw 'Install a Simplified Chinese Windows Desktop SAPI voice, or use --silent.' }
$voice.Voice = $chinese
$voice.Rate = $Rate
$scenes = Get-Content -Raw -Encoding UTF8 -LiteralPath $Storyboard | ConvertFrom-Json
$index = 0
foreach ($scene in $scenes) {
    foreach ($sentence in $scene.speech) {
        $stream = New-Object -ComObject SAPI.SpFileStream
        $stream.Format.Type = 22 # SAFT22kHz16BitMono
        $stream.Open((Join-Path $OutputDirectory ('speech-{0:D2}.wav' -f $index)), 3, $false)
        try {
            $voice.AudioOutputStream = $stream
            [void]$voice.Speak($sentence, 0)
        } finally {
            $stream.Close()
        }
        $index++
    }
}
Write-Output ("Generated {0} narration clips with {1}" -f $index, $chinese.GetDescription())
