"""Janela holográfica: transparência por ponto (UpdateLayeredWindow) e desenho com Pillow e numpy."""
import ctypes
import math
import time
import tkinter as tk
from ctypes import wintypes

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

LARGURA, ALTURA = 340, 470
SS = 2                                    # desenha no dobro do tamanho e reduz: linhas lisas
ESCALA = 0.5                              # tamanho do avatar na tela (a legenda não encolhe)
FIGURA = 396                              # altura do desenho da figura, sem a legenda
FIG_L, FIG_A = round(LARGURA * ESCALA), round(FIGURA * ESCALA)
JAN_L, JAN_A = max(FIG_L, 240), FIG_A + 92       # janela: figura em cima, legenda embaixo
CORES = {"carregando": (130, 150, 175), "esperando": (45, 225, 255), "ouvindo": (255, 200, 80),
         "pensando": (180, 130, 255), "falando": (90, 255, 210), "dormindo": (80, 105, 160),
         "digitando": (255, 110, 170)}
AREIA = np.array((255, 185, 70), np.float32)

user32, gdi32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32", use_last_error=True)


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("op", ctypes.c_byte), ("flags", ctypes.c_byte), ("alpha", ctypes.c_ubyte), ("format", ctypes.c_byte)]


user32.GetDC.restype = gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.SelectObject.restype = wintypes.HGDIOBJ
user32.GetDC.argtypes = [wintypes.HWND]
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p),
                                   wintypes.HANDLE, wintypes.DWORD]
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
user32.UpdateLayeredWindow.argtypes = [wintypes.HWND, wintypes.HDC, ctypes.c_void_p, ctypes.c_void_p, wintypes.HDC,
                                       ctypes.c_void_p, wintypes.COLORREF, ctypes.c_void_p, wintypes.DWORD]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]


def perfil(v):
    """Raio da ampulheta na altura v (-1 topo, 1 base)."""
    a = abs(v)
    return 9 + 55 * math.sin(min(1.0, a / 0.86) * math.pi / 2) ** 1.5 * (1 - 0.14 * max(0, a - 0.86) / 0.14)


class Desenho:
    """Gera cada quadro como imagem BGRA pré-multiplicada."""

    CX, CY, H = 170, 178, 112             # centro e meia altura da ampulheta

    def __init__(self):
        rng = np.random.default_rng(5)
        self.areia = rng.random((420, 3))          # altura, raio, ângulo de cada grão
        self.queda = rng.random(46)
        self.poeira = rng.random((34, 3))
        self.cor = np.array(CORES["carregando"], np.float32)
        self.chave = self.camada = None
        self.fundo = np.array((4, 14, 30), np.float32)
        y, x = np.mgrid[0:ALTURA, 0:LARGURA].astype(np.float32)
        # halo escuro: dá contraste sobre fundos claros e área para clicar
        d = np.sqrt(((x - self.CX) / 150) ** 2 + ((y - 200) / 215) ** 2)
        self.halo = np.clip(1 - d, 0, 1) ** 0.9 * 0.55
        # feixe do projetor
        alto = np.clip((y - 40) / 320, 0, 1)
        meia = 118 - 62 * alto
        lado = np.clip(1 - np.abs(x - self.CX) / meia, 0, 1)
        self.feixe = (lado ** 0.6) * (alto ** 1.7) * ((y < 362) & (y > 40)) * 0.34
        self.linhas = (0.80 + 0.20 * (np.sin(y * math.pi / 1.5) > 0)).astype(np.float32)
        try:
            self.fonte = ImageFont.truetype("segoeuib.ttf", 13)
        except OSError:
            self.fonte = ImageFont.load_default()

    def ponto(self, v, ang, r, t, dy):
        """Projeta um ponto da superfície (altura v, ângulo ang) na tela; devolve x, y e profundidade."""
        z = math.cos(ang) * r
        return self.CX + math.sin(ang) * r, self.CY + dy + v * self.H + z * 0.20, z

    def quadro(self, t, estado, legenda, nivel):
        alvo = np.array(CORES[estado], np.float32)
        self.cor += (alvo - self.cor) * 0.18
        dorme = estado == "dormindo"
        giro = t * {"pensando": 2.6, "dormindo": 0.12}.get(estado, 0.55)
        dy = math.sin(t * 1.4) * (2 if dorme else 5)

        luz = Image.new("L", (LARGURA * SS, ALTURA * SS), 0)      # linhas na cor do estado
        ouro = Image.new("L", luz.size, 0)                        # areia
        d, o = ImageDraw.Draw(luz), ImageDraw.Draw(ouro)

        def linha(pts, forca, larg=1.0, onde=d):
            onde.line([(x * SS, y * SS) for x, y in pts], fill=int(forca), width=max(1, round(larg * SS)),
                      joint="curve")

        def disco(x, y, r, forca, onde=d):
            onde.ellipse(((x - r) * SS, (y - r) * SS, (x + r) * SS, (y + r) * SS), fill=int(forca))

        def elipse(x, y, rx, ry, forca, larg=1.0, ini=0, fim=360):
            d.arc(((x - rx) * SS, (y - ry) * SS, (x + rx) * SS, (y + ry) * SS), ini, fim, fill=int(forca),
                  width=max(1, round(larg * SS)))

        cx = self.CX
        # projetor na base
        for i, (rx, ry, f) in enumerate(((104, 20, 90), (84, 16, 180), (52, 10, 120))):
            elipse(cx, 372 - i * 3, rx, ry, f, 2 if i == 1 else 1)
        for k in range(36):
            a = k / 36 * 2 * math.pi + t * 0.5
            linha([(cx + math.cos(a) * 88, 369 + math.sin(a) * 17), (cx + math.cos(a) * 100, 369 + math.sin(a) * 20)],
                  70 + 60 * (k % 3 == 0))
        disco(cx, 366, 5, 255)

        # vidro: anéis e meridianos girando
        alturas = [i / 8 for i in range(-8, 9)]
        for v in alturas:
            r = perfil(v)
            forte = 150 if abs(v) == 1 else 42
            elipse(cx, self.CY + dy + v * self.H, r, r * 0.20, forte, 1.6 if abs(v) == 1 else 0.7, 0, 180)
            elipse(cx, self.CY + dy + v * self.H, r, r * 0.20, forte * 0.45, 0.6, 180, 360)
        for k in range(10):
            ang = giro + k / 10 * 2 * math.pi
            pts = [self.ponto(v / 24, ang, perfil(v / 24), t, dy) for v in range(-24, 25)]
            frente = math.cos(ang)
            linha([(p[0], p[1]) for p in pts], 40 + 65 * max(0, frente), 0.8)
        for lado in (-1, 1):                       # contorno brilhante
            linha([(cx + lado * perfil(v / 30), self.CY + dy + v / 30 * self.H) for v in range(-30, 31)], 215, 1.5)
        # tampas e colunas
        for v in (-1.09, 1.09):
            elipse(cx, self.CY + dy + v * self.H, 76, 14, 235, 2.2)
            elipse(cx, self.CY + dy + v * self.H + (5 if v > 0 else -5), 70, 12, 100, 1)
        for k in range(3):
            a = giro * 0.6 + k / 3 * 2 * math.pi
            x = cx + math.sin(a) * 72
            z = math.cos(a) * 13
            linha([(x, self.CY + dy - 1.09 * self.H + z), (x, self.CY + dy + 1.09 * self.H + z)],
                  70 + 70 * (math.cos(a) > 0), 1.6)

        # areia: nuvem de grãos que desce e reaparece em cima
        nivel_areia = (t / 45) % 1
        for i, (a, b, c) in enumerate(self.areia):
            if i % 2 == 0:                          # monte de baixo
                alt = a * (0.22 + 0.42 * nivel_areia)
                v = 0.97 - alt * (1 - b * 0.55)
                r = math.sqrt(b) * perfil(v) * 0.92
            else:                                   # reserva de cima
                v = -(0.04 + a * 0.36 * (1 - nivel_areia * 0.75))
                r = math.sqrt(b) * perfil(v) * 0.90
            x, y, z = self.ponto(v, c * 2 * math.pi + giro, r, t, dy)
            disco(x, y, 0.9, 110 + 100 * max(0, z) / 60, o)
        if not dorme:
            for i, fase in enumerate(self.queda):
                q = (fase + t * 0.85) % 1
                disco(cx + math.sin(i * 7 + t * 3) * 1.6, self.CY + dy + q * self.H * 0.72, 1.1, 250, o)

        # rosto no bojo de cima: óculos, olhos e boca que acompanha a voz
        fy = self.CY + dy - self.H * 0.60
        pisca = dorme or (t % 4.3) < 0.14
        olha = math.sin(t * 2.6) * 3.5 if estado == "pensando" else math.sin(t * 0.7) * 1.2
        for lado in (-1, 1):
            x = cx + lado * 18
            elipse(x, fy, 13.5, 13, 255, 1.8)
            elipse(x, fy, 16.5, 16, 60, 0.7, 200, 340)
            if pisca:
                elipse(x, fy - 3, 7, 6, 255, 2, 25, 155)
            else:
                raio = 5.6 if estado == "ouvindo" else 4.8
                disco(x + olha, fy + 0.5, raio, 255)
                disco(x + olha - 1.6, fy - 1.4, 1.5, 0)
            linha([(x - 9, fy - 19 - (2 if estado == "ouvindo" else 0)), (x + 2 * lado, fy - 21),
                   (x + 9, fy - 19 + (2 if estado == "pensando" and lado > 0 else 0))], 170, 1.6)
        linha([(cx - 5, fy - 1), (cx, fy - 4), (cx + 5, fy - 1)], 230, 1.5)
        by = fy + 25
        if estado == "falando":
            abre = 1.2 + nivel * 10
            larg = 11 - nivel * 2.5
            d.ellipse(((cx - larg) * SS, (by - abre / 2) * SS, (cx + larg) * SS, (by + abre / 2 + 1) * SS),
                      outline=255, width=round(1.8 * SS), fill=70)
        else:
            elipse(cx, by - 8, 12, 9, 245, 2, 45, 135)

        # onda de som sob a ampulheta (voz dela ou a sua)
        if estado in ("falando", "ouvindo", "digitando"):
            base = 340
            for k in range(-20, 21):
                alt = 1.5 + nivel * 24 * (1 - abs(k) / 22) * (0.45 + 0.55 * abs(math.sin(k * 1.7 + t * 11)))
                linha([(cx + k * 4.6, base - alt / 2), (cx + k * 4.6, base + alt / 2)], 215, 2)
        # anéis orbitais
        for i, (rx, inc, vel) in enumerate(((112, 0.24, 0.8), (130, -0.13, -0.55))):
            if dorme:
                break
            fase = t * vel
            def orb(a):
                x, y = math.cos(a) * rx, math.sin(a) * rx * 0.26
                return cx + x * math.cos(inc) - y * math.sin(inc), self.CY + dy + 8 + x * math.sin(inc) + y * math.cos(inc)
            for k in range(3):
                a0 = fase + k * 2.1
                linha([orb(a0 + j * 0.05) for j in range(22)], 95 if math.sin(a0) < 0 else 180, 1.1)
            disco(*orb(fase * 1.7 + i), 2.6, 255)
        # poeira de luz subindo
        for i, (a, b, c) in enumerate(self.poeira):
            q = (b + t * (0.05 + c * 0.07)) % 1
            x = cx + (a - 0.5) * (130 + 90 * q)
            disco(x + math.sin(t + i) * 4, 362 - q * 300, 0.7 + c, 220 * math.sin(q * math.pi))
        if dorme:
            for i in range(3):
                q = (t * 0.25 + i / 3) % 1
                s = 4 + 6 * q
                x, y = cx + 72 + q * 30, fy - 8 - q * 55
                linha([(x, y), (x + s, y), (x, y + s), (x + s, y + s)], 230 * math.sin(q * math.pi), 1.5)

        return self.compor(luz, ouro, t, estado, legenda)

    def compor(self, luz, ouro, t, estado, legenda):
        luz = luz.resize((LARGURA, ALTURA), Image.BOX)
        ouro = ouro.resize((LARGURA, ALTURA), Image.BOX)

        def brilho(img):
            meio = img.resize((LARGURA // 2, ALTURA // 2), Image.BOX)
            quarto = meio.resize((LARGURA // 4, ALTURA // 4), Image.BOX)
            perto = meio.filter(ImageFilter.BoxBlur(2))
            longe = quarto.filter(ImageFilter.GaussianBlur(4)).resize(meio.size, Image.BILINEAR)
            halo = Image.blend(perto, longe, 0.55).resize(img.size, Image.BILINEAR)
            soma = np.array(halo, np.float32)
            soma *= 2.0 / 255.0
            soma += np.asarray(img, np.float32) * (1 / 255.0)
            return soma

        l, o = brilho(luz), brilho(ouro)
        treme = 1.0 - 0.05 * (math.sin(t * 37) > 0.93) - 0.04 * math.sin(t * 7.3)
        if estado == "dormindo":
            treme *= 0.6
        l = l * self.linhas * treme
        rgb = (l[..., None] * self.cor + o[..., None] * AREIA * treme
               + (self.feixe * self.linhas * treme)[..., None] * self.cor)
        rgb += (np.clip(l - 0.85, 0, 1) * 190)[..., None]           # núcleo quase branco
        # falha de projeção de vez em quando: uma faixa desloca e separa as cores
        if (t % 6.5) < 0.12:
            y0 = int((t * 397) % 250) + 60
            rgb[y0:y0 + 14] = np.roll(rgb[y0:y0 + 14], 7, axis=1)
            rgb[y0:y0 + 14, :, 0] = np.roll(rgb[y0:y0 + 14, :, 0], 5, axis=1)
        y = int((t * 70) % 330) + 40                                 # varredura
        rgb[y:y + 3] *= 1.45
        rgb = np.clip(rgb, 0, 255)

        pico = np.maximum(np.maximum(rgb[..., 0], rgb[..., 1]), rgb[..., 2])
        forte = np.minimum(pico * (1.15 / 255.0), 1)
        alfa = (self.halo + forte * (1 - self.halo)) * 255
        sombra = self.halo * (1 - pico * (1 / 255.0))
        quadro = np.empty((ALTURA, LARGURA, 4), np.uint8)
        for i, canal in enumerate((2, 1, 0)):
            quadro[..., i] = np.minimum(rgb[..., canal] + sombra * self.fundo[canal], 255)
        maximo = np.maximum(np.maximum(quadro[..., 0], quadro[..., 1]), quadro[..., 2])
        quadro[..., 3] = np.maximum(alfa, maximo)
        # reduz só a figura (cores já pré-multiplicadas) e põe no meio da janela
        figura = Image.fromarray(quadro[:FIGURA], "RGBA").resize((FIG_L, FIG_A), Image.LANCZOS)
        janela = np.zeros((JAN_A, JAN_L, 4), np.uint8)
        x0 = (JAN_L - FIG_L) // 2
        janela[:FIG_A, x0:x0 + FIG_L] = np.asarray(figura)
        janela[..., :3] = np.minimum(janela[..., :3], janela[..., 3:4])    # o filtro pode passar da transparência
        return self.painel(janela, legenda)

    def painel(self, quadro, legenda):
        """Legenda em um painel de vidro na parte de baixo."""
        chave = (legenda, tuple(int(v) // 12 for v in self.cor))
        if chave != self.chave:
            self.chave, self.camada = chave, self.desenhar_painel(legenda)
        pre, resto, y0, y1 = self.camada
        quadro[y0:y1] = (pre + quadro[y0:y1] * resto).clip(0, 255)
        return quadro

    def desenhar_painel(self, legenda):
        texto = legenda if len(legenda) <= 150 else legenda[:147] + "..."
        linhas, atual = [], ""
        for p in texto.split():
            if self.fonte.getlength((atual + " " + p).strip()) > JAN_L - 40 and atual:
                linhas.append(atual)
                atual = p
            else:
                atual = (atual + " " + p).strip()
        linhas.append(atual)
        linhas = linhas[:4]
        larg = int(max(self.fonte.getlength(s) for s in linhas)) + 34
        alt = 18 * len(linhas) + 16
        x0, y0 = (JAN_L - larg) // 2, FIG_A + 4
        cor = tuple(int(v) for v in self.cor)
        img = Image.new("RGBA", (JAN_L, JAN_A), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((x0, y0, x0 + larg, y0 + alt), 9, fill=(6, 20, 40, 218), outline=cor + (150,))
        for x, y, sx, sy in ((x0, y0, 1, 1), (x0 + larg, y0, -1, 1), (x0, y0 + alt, 1, -1), (x0 + larg, y0 + alt, -1, -1)):
            d.line([(x, y + 14 * sy), (x, y), (x + 14 * sx, y)], fill=cor + (255,), width=2)
        for i, s in enumerate(linhas):
            d.text((JAN_L // 2, y0 + 17 + i * 18), s, font=self.fonte, fill=(232, 250, 255, 255), anchor="mm")
        p = np.asarray(img, np.float32)
        a = p[..., 3:4] / 255.0
        pre = np.dstack((p[..., 2:3] * a, p[..., 1:2] * a, p[..., 0:1] * a, p[..., 3:4]))
        fim = y0 + alt + 2
        return pre[y0 - 2:fim], 1 - a[y0 - 2:fim], y0 - 2, fim


class Janela:
    def __init__(self, app):
        self.app = app
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except OSError:
            pass
        self.r = tk.Tk()
        self.r.title("Dona Areia")
        self.r.overrideredirect(True)
        self.r.attributes("-topmost", True)
        self.r.geometry(f"{JAN_L}x{JAN_A}+{self.r.winfo_screenwidth() - JAN_L - 20}"
                        f"+{self.r.winfo_screenheight() - JAN_A - 50}")
        self.r.update_idletasks()
        self.hwnd = int(self.r.wm_frame(), 16)
        estilo = user32.GetWindowLongW(self.hwnd, -20)
        user32.SetWindowLongW(self.hwnd, -20, estilo | 0x00080000 | 0x00000080)   # LAYERED, TOOLWINDOW
        cab = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), JAN_L, -JAN_A, 1, 32, 0, 0, 0, 0, 0, 0)
        self.bits = ctypes.c_void_p()
        self.dc = gdi32.CreateCompatibleDC(None)
        bmp = gdi32.CreateDIBSection(self.dc, ctypes.byref(cab), 0, ctypes.byref(self.bits), None, 0)
        gdi32.SelectObject(self.dc, bmp)

        self.r.bind("<ButtonPress-1>", self.apertar)
        self.r.bind("<B1-Motion>", self.arrastar)
        self.r.bind("<ButtonRelease-1>", self.soltar)
        self.r.bind("<Button-3>", self.menu)
        self.desenho = Desenho()
        self.estado, self.legenda, self.t = "carregando", "Acordando...", 0.0
        self.volume = lambda: 0.0                  # o App informa de onde vem o som
        self.suave = 0.0
        self.inicio = (0, 0, 0, 0)
        self.animar()

    def apertar(self, e):
        self.inicio = (e.x_root, e.y_root, self.r.winfo_x(), self.r.winfo_y())

    def arrastar(self, e):
        x, y, jx, jy = self.inicio
        self.r.geometry(f"+{jx + e.x_root - x}+{jy + e.y_root - y}")

    def soltar(self, e):
        if abs(e.x_root - self.inicio[0]) + abs(e.y_root - self.inicio[1]) < 6:
            self.app.clicar()

    def menu(self, e):
        m = tk.Menu(self.r, tearoff=0)
        m.add_command(label="Dormir" if self.estado != "dormindo" else "Acordar", command=self.app.alternar_sono)
        m.add_command(label="Encerrar", command=self.app.sair)
        m.tk_popup(e.x_root, e.y_root)

    def mostrar_quadro(self, quadro):
        ctypes.memmove(self.bits, quadro.tobytes(), JAN_L * JAN_A * 4)
        tam = wintypes.SIZE(JAN_L, JAN_A)
        origem = wintypes.POINT(0, 0)
        mistura = BLENDFUNCTION(0, 0, 255, 1)
        user32.UpdateLayeredWindow(self.hwnd, None, None, ctypes.byref(tam), self.dc, ctypes.byref(origem), 0,
                                   ctypes.byref(mistura), 2)

    def animar(self):
        # parada ou dormindo, menos quadros para gastar menos processador
        passo = {"esperando": 80, "dormindo": 160, "carregando": 80}.get(self.estado, 40)
        inicio = time.perf_counter()
        self.t += passo / 1000
        self.suave += (self.volume() - self.suave) * 0.55
        self.mostrar_quadro(self.desenho.quadro(self.t, self.estado, self.legenda, self.suave))
        self.r.after(max(5, passo - int((time.perf_counter() - inicio) * 1000)), self.animar)
