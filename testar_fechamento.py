"""Fecha o áudio no meio de uma fala, várias vezes, em processos separados. Toca em volume zero."""
import subprocess
import sys

CODIGO = r'''
import threading, time, faulthandler, sys
import numpy as np
faulthandler.enable()
import assistente, voz
o = assistente.Ouvinte(); o.iniciar()
v = voz.Voz()
mudo = (np.zeros(24000 * 6, np.int16), 24000)
threading.Thread(target=lambda: v.tocar("teste", mudo), daemon=True).start()
time.sleep(float(sys.argv[1]))
assistente.desligar_audio(v, o)
print("fechou")
'''
falhas = 0
for i in range(12):
    r = subprocess.run([sys.executable, "-c", CODIGO, str(0.05 + i * 0.12)], capture_output=True, text=True, timeout=120)
    ok = r.returncode == 0 and "fechou" in r.stdout
    falhas += not ok
    if not ok:
        print("saída", hex(r.returncode & 0xFFFFFFFF), r.stderr[-300:])
print(f"fechamento no meio da fala: {12 - falhas}/12 sem queda")
sys.exit(1 if falhas else 0)
