# Fala as frases recebidas na entrada (uma por linha, em base64) com a voz pt-BR do Windows.
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
try { $s.SelectVoice('Microsoft Maria Desktop') } catch { }
$s.Rate = 1
while ($null -ne ($linha = [Console]::In.ReadLine())) {
    try { $s.Speak([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($linha))) } catch { }
    [Console]::Out.WriteLine('fim')
    [Console]::Out.Flush()
}
