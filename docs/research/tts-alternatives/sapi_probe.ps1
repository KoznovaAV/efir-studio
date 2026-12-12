param([Parameter(Mandatory)][string]$Request)

$ErrorActionPreference = 'Stop'
$timer = [Diagnostics.Stopwatch]::StartNew()
Add-Type -AssemblyName System.Speech
$synth = [System.Speech.Synthesis.SpeechSynthesizer]::new()
try {
    $synth.SelectVoice('Microsoft Irina Desktop')
    $loadSeconds = $timer.Elapsed.TotalSeconds
    $cases = ConvertFrom-Json ([IO.File]::ReadAllText($Request, [Text.Encoding]::UTF8))
    $timings = foreach ($case in $cases) {
        $t = [Diagnostics.Stopwatch]::StartNew()
        try {
            $synth.SetOutputToWaveFile($case.output)
            $synth.Speak($case.text)
            $synth.SetOutputToNull()
            [pscustomobject]@{ seconds = $t.Elapsed.TotalSeconds; error = $null }
        } catch {
            [pscustomobject]@{ seconds = $t.Elapsed.TotalSeconds; error = $_.Exception.Message }
        }
    }
    $proc = [Diagnostics.Process]::GetCurrentProcess()
    [pscustomobject]@{
        load_s = $loadSeconds
        peak_ram_bytes = $proc.PeakWorkingSet64
        cpu_s = $proc.TotalProcessorTime.TotalSeconds
        voice_id = $synth.Voice.Id
        system_build = [Environment]::OSVersion.Version.ToString()
        timings = @($timings)
    } | ConvertTo-Json -Depth 4 -Compress
} finally {
    $synth.Dispose()
}
