"""Controle do aplicativo Spotify do computador, sem conta de desenvolvedor nem senha.
Os comandos vão direto para a janela do Spotify; o título dela diz o que está tocando."""
import ctypes
import os
import subprocess
import time
import urllib.parse
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [ENUM, wintypes.LPARAM]
user32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                                       wintypes.UINT, wintypes.UINT, ctypes.c_void_p]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

WM_APPCOMMAND = 0x0319
PROXIMA, ANTERIOR, TOCAR_PAUSAR = 11, 12, 14
PARADO = ("Spotify", "Spotify Free", "Spotify Premium")
_busca = None          # busca em andamento, para poder cancelar


def cancelar():
    if _busca and _busca.poll() is None:
        _busca.kill()


def _executavel(pid):
    h = kernel32.OpenProcess(0x1000, False, pid)      # consulta limitada
    if not h:
        return ""
    try:
        nome = ctypes.create_unicode_buffer(520)
        n = wintypes.DWORD(520)
        return nome.value if kernel32.QueryFullProcessImageNameW(h, 0, nome, ctypes.byref(n)) else ""
    finally:
        kernel32.CloseHandle(h)


def janela():
    """(identificador, título) da janela principal, ou None se o Spotify estiver fechado."""
    achadas = []

    def ver(h, _):
        classe = ctypes.create_unicode_buffer(100)
        user32.GetClassNameW(h, classe, 100)
        if classe.value.startswith("Chrome_WidgetWin"):
            titulo = ctypes.create_unicode_buffer(300)
            user32.GetWindowTextW(h, titulo, 300)
            if titulo.value:
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
                if os.path.basename(_executavel(pid.value)).lower() == "spotify.exe":
                    achadas.append((h, titulo.value))
        return True

    user32.EnumWindows(ENUM(ver), 0)
    return achadas[0] if achadas else None


def musica():
    """"Artista - Música" se estiver tocando, senão None."""
    j = janela()
    return j[1] if j and j[1] not in PARADO else None


def _comando(c):
    j = janela()
    if j:
        user32.SendMessageTimeoutW(j[0], WM_APPCOMMAND, j[0], c << 16, 2, 1000, None)


def _esperar(condicao, segundos):
    fim = time.time() + segundos
    while time.time() < fim:
        if condicao():
            return True
        time.sleep(0.1)
    return bool(condicao())


def pausar():
    if not musica():
        return True
    _comando(TOCAR_PAUSAR)
    return _esperar(lambda: not musica(), 2)


def tocar():
    if not janela():
        os.startfile("spotify:")
        if not _esperar(janela, 15):
            return False
        time.sleep(3)                                  # o aplicativo ainda está carregando
    if musica():
        return True
    _comando(TOCAR_PAUSAR)
    return _esperar(musica, 3)


def _falado(titulo):
    artista, _, nome = titulo.partition(" - ")
    return f"{nome}, com {artista}" if nome else titulo


def escolher(busca):
    """Procura no Spotify e toca. Devolve o nome do que foi acionado, ou None."""
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tocar.ps1")
    global _busca
    _busca = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script, "-Busca", busca],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                              errors="replace", creationflags=0x08000000)
    try:
        saida, _ = _busca.communicate(timeout=60)
    except subprocess.TimeoutExpired:
        _busca.kill()
        return None
    nome = saida.strip()
    return nome if _busca.returncode == 0 and nome and _esperar(musica, 6) else None


def executar(acao, busca=""):
    """Executa a ação e devolve o que a assistente deve dizer."""
    try:
        if acao == "abrir":
            os.startfile("spotify:")
            return "Abrindo o Spotify."
        if acao == "buscar":
            os.startfile("spotify:search:" + urllib.parse.quote(busca))
            return f"Abri a busca por {busca}. É só escolher e clicar para tocar."
        if acao == "escolher":
            nome = escolher(busca)
            if nome:
                return f"Tocando {nome}."
            return f"Não consegui tocar {busca}. Deixei a busca aberta no Spotify."
        if acao == "tocar":
            return "Música no ar." if tocar() else "Não consegui começar a tocar. Escolha uma música no Spotify."
        if not janela():
            return "O Spotify está fechado."
        if acao == "pausar":
            return "Pausado." if pausar() else "Não consegui pausar."
        if acao == "qual":
            atual = musica()
            return f"Está tocando {_falado(atual)}." if atual else "Não há nada tocando agora."
        antes = musica()
        _comando(PROXIMA if acao == "proxima" else ANTERIOR)
        _esperar(lambda: musica() not in (None, antes), 3)
        atual = musica()
        return f"Agora: {_falado(atual)}." if atual else "Pronto."
    except OSError:
        return "Não consegui falar com o Spotify."


def volume(subir, passos=5):
    """Volume geral do Windows (cada passo vale 2%)."""
    tecla = 0xAF if subir else 0xAE
    for _ in range(passos):
        user32.keybd_event(tecla, 0, 0, 0)
        user32.keybd_event(tecla, 0, 2, 0)
