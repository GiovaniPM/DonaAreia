# Abre a busca do Spotify e aciona o botão "Tocar" do resultado que mais combina com o pedido.
# Usa a acessibilidade do Windows (a mesma dos leitores de tela). Escreve o nome do que tocou.
param([Parameter(Mandatory)][string]$Busca)
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes

function Limpar([string]$t) {
    $d = $t.ToLowerInvariant().Normalize([Text.NormalizationForm]::FormD)
    (($d -replace '\p{Mn}', '') -replace '[^\p{L}\p{Nd}]+', ' ').Trim()
}
$q = (Limpar $Busca) -replace '^(the|os|as|o|a) ', ''
# "Yesterday dos Beatles" não exige o "dos" no nome do resultado
$palavras = @($q -split ' ' | Where-Object { $_ -notin 'de','do','da','dos','das','the','os','as' })
# "música do artista": o título é o que vem antes
$titulo = if ($q -match '^(.+) (do|da|dos|das|de) .+$') { $Matches[1] } else { $null }

Start-Process ('spotify:search:' + [uri]::EscapeDataString($Busca))
$tipo = New-Object Windows.Automation.PropertyCondition([Windows.Automation.AutomationElement]::ControlTypeProperty, [Windows.Automation.ControlType]::Button)

$escolhido = $null
$relogio = [Diagnostics.Stopwatch]::StartNew()
while (-not $escolhido -and $relogio.Elapsed.TotalSeconds -lt 15) {
    Start-Sleep -Milliseconds 250
    $p = Get-Process Spotify -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
    if (-not $p) { continue }
    $raiz = [Windows.Automation.AutomationElement]::FromHandle($p.MainWindowHandle)
    $botoes = foreach ($b in $raiz.FindAll([Windows.Automation.TreeScope]::Descendants, $tipo)) {
        if ($b.Current.Name -match '^(Tocar|Play) (.+)$') {
            [pscustomobject]@{ Botao = $b; Nome = $Matches[2]; Limpo = (Limpar $Matches[2]); X = [int]$b.Current.BoundingRectangle.X }
        }
    }
    if (-not $botoes) { continue }
    $combinam = @($botoes | Where-Object { $n = $_.Limpo; -not ($palavras | Where-Object { $n -notlike "*$_*" }) })
    # preferência: a coletânea oficial do artista, o nome exato, o primeiro que contém o pedido
    $escolhido = $combinam | Where-Object { $_.Limpo -in "this is $q", "this is the $q" } | Select-Object -First 1
    if (-not $escolhido) { $escolhido = $combinam | Where-Object { $_.Limpo -in $q, "the $q" } | Select-Object -First 1 }
    # a faixa com o título pedido, de preferência a remasterizada (costuma ser a do próprio artista)
    if (-not $escolhido -and $titulo -and $relogio.Elapsed.TotalSeconds -ge 2) {
        $escolhido = @($botoes | Where-Object { $_.Limpo -like "$titulo remaster*" }) + @($botoes | Where-Object { $_.Limpo -eq $titulo }) | Select-Object -First 1
    }
    if (-not $escolhido -and $relogio.Elapsed.TotalSeconds -ge 2) { $escolhido = $combinam | Select-Object -First 1 }
    # sem nenhum nome parecido: o primeiro da coluna de resultados
    if (-not $escolhido -and $relogio.Elapsed.TotalSeconds -ge 6) {
        $coluna = $botoes | Group-Object X | Sort-Object Count -Descending | Select-Object -First 1
        $escolhido = $coluna.Group | Select-Object -First 1
    }
}
if (-not $escolhido) { exit 1 }
$escolhido.Botao.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
$escolhido.Nome
