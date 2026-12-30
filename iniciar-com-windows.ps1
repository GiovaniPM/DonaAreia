# Cria o atalho da Dona Areia na pasta Inicializar do usuário. Com -Remover, apaga.
param([switch]$Remover)
$atalho = Join-Path ([Environment]::GetFolderPath('Startup')) 'Dona Areia.lnk'
if ($Remover) {
    if (Test-Path $atalho) { Remove-Item $atalho }
    "Removido: $atalho"
    return
}
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($atalho)
$s.TargetPath = Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe'
$s.Arguments = '"' + (Join-Path $PSScriptRoot 'assistente.py') + '"'
$s.WorkingDirectory = $PSScriptRoot
$s.Description = 'Assistente de voz Dona Areia'
$s.Save()
$c = (New-Object -ComObject WScript.Shell).CreateShortcut($atalho)
"Atalho: $atalho"
"Abre: $($c.TargetPath) $($c.Arguments)"
"Alvo existe: $(Test-Path $c.TargetPath)"
