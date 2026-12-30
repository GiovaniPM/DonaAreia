"""Abre por voz os aplicativos do Menu Iniciar. A lista fica só neste computador."""
import difflib
import json
import os
import re
import subprocess

from comandos import normalizar

# nunca abertos por voz: desinstalam, reparam ou mexem na energia do computador
PROIBIDOS = re.compile(r"\b(desinstal\w*|uninstall\w*|remove\w*|repar\w*|repair|reset|redefin\w*|format\w*|"
                       r"economizar energia|desligar|reiniciar|hibernar|suspender|encerrar sessao|shutdown|restart)\b")
# nomes falados -> nome no Menu Iniciar
APELIDOS = {"vs code": "visual studio code"}

_lista = []


def carregar():
    """Lê os aplicativos do Menu Iniciar: [(nome, nome normalizado, identificador)]."""
    global _lista
    comando = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
               "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", comando], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=40, creationflags=0x08000000)
    dados = json.loads(r.stdout or "[]")
    dados = [dados] if isinstance(dados, dict) else dados
    _lista = [(d["Name"], normalizar(d["Name"]), d["AppID"]) for d in dados
              if not PROIBIDOS.search(normalizar(d["Name"]))]
    return len(_lista)


def procurar(falado, lista=None):
    """(nome, identificador) do aplicativo que melhor combina, ou None."""
    lista = _lista if lista is None else lista
    pedido = normalizar(falado)
    pedido = APELIDOS.get(pedido, pedido)
    if not pedido:
        return None
    palavras = pedido.split()

    def nota(n):
        partes = n.split()
        if n == pedido or n.replace(" ", "") == pedido.replace(" ", ""):
            return 4
        if partes[:len(palavras)] == palavras:          # "delphi" -> "Delphi 12"
            return 3
        if all(p in partes for p in palavras):          # "word" -> "Microsoft Word"
            return 2
        semelhanca = difflib.SequenceMatcher(None, pedido, n).ratio()
        return semelhanca if semelhanca >= 0.8 else 0   # pequeno erro de escuta

    candidatos = [(nota(n), -len(n), nome, ident) for nome, n, ident in lista]
    melhor = max(candidatos, default=None)
    return (melhor[2], melhor[3]) if melhor and melhor[0] else None


def abrir(falado):
    """Abre o aplicativo e devolve o que a assistente deve dizer."""
    if normalizar(falado) in ("navegador", "internet"):
        os.startfile("https://www.google.com.br")       # no navegador padrão
        return "Abrindo o navegador."
    achado = procurar(falado)
    if not achado:
        try:
            carregar()                  # pode ter sido instalado depois que ela abriu
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        achado = procurar(falado)
    if not achado:
        return f"Não achei nenhum aplicativo chamado {falado}."
    try:
        os.startfile("shell:AppsFolder\\" + achado[1])
    except OSError:
        return f"Não consegui abrir {achado[0]}."
    return f"Abrindo {achado[0]}."
