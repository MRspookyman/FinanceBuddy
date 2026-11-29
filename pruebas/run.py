# Abre cada pantalla en Edge sin ventana (headless) contra un servidor con datos de ejemplo y muestra los errores de
# la página (#log). Con --tests ejecuta además las pruebas de cálculos (pruebas_calculos.js).
#
# Uso: python pruebas/run.py [pantalla1,pantalla2] [--tests] [--flujos] [--shot] [--tema=oscuro] [--ancho=N] [--alto=N] [--datos=CARPETA]
#   --flujos: en vez de recorrer pantallas, hace los flujos con clics de pruebas_flujos.js (apuntar, resolver dudas, borrar…)
#   --capturas: captura cada pantalla en claro y en oscuro (para repasar de un vistazo que ninguna se ha roto)
#   --guion=ARCHIVO.js: unos clics sueltos con las mismas ayudas que los flujos (ir, hasta, campo, escribir, porTexto, caso…); con
#            --shot captura después la pantalla indicada. Para mirar cómo queda algo sin tocar pruebas_flujos.js
#   --puerto=N: otro puerto (8799 si no se dice) y su propia carpeta de datos y capturas (%TEMP%\fb-pruebas\N), para pasar varias a la vez
#   --datos: usa esa carpeta de datos en lugar de crear una de ejemplo (p. ej. para ver tus datos reales); sin --tests
#   FB_NAVEGADOR: ruta de otro Chrome/Chromium (en Mac se busca solo en /Applications; en Linux hay que decirla)
# Códigos de salida: 0 bien · 1 algo falla · 3 no hay navegador con el que probar (build.bat lo avisa y sigue).
import html, os, re, subprocess, sys, tempfile, time, urllib.request
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SALIDA = os.path.join(tempfile.gettempdir(), "fb-pruebas")
# Navegadores con modo sin ventana (el primero que exista)
EDGES = [r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
         r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
         "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
         "/Applications/Chromium.app/Contents/MacOS/Chromium"]
PANTALLAS = "inicio,movimientos,inversion,importar,revisar,apuntar,cerrar,valores,ajustes,fijos,gestionar/movimiento,gestionar/cuenta,editar/movimiento/nuevo,editar/recurrente/nuevo,renta,anual,independencia,bienvenida,gestionar/categoria,editar/regla/nuevo,ajustes/datos,cuentas,repaso,repaso/saldos"
HOY = "2026-09-30"

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = dict(a[2:].split("=", 1) if "=" in a else (a[2:], "1") for a in sys.argv[1:] if a.startswith("--"))
    global SALIDA
    if "puerto" in flags: SALIDA = os.path.join(SALIDA, flags["puerto"])  # otro puerto, otra carpeta: así se pueden pasar varias a la vez
    entorno = dict(os.environ)
    if "guion" in flags:  # las ayudas de pruebas_flujos.js + los casos del guion
        base = open(os.path.join(RAIZ, "pruebas", "pruebas_flujos.js"), encoding="utf-8").read().split("  // ── casos ──")[0]
        os.makedirs(SALIDA, exist_ok=True)
        entorno["FB_GUION"] = os.path.join(SALIDA, "guion.js")
        with open(entorno["FB_GUION"], "w", encoding="utf-8") as fh: fh.write(base + open(flags["guion"], encoding="utf-8").read() + "\n  return casos;\n})();\n")
        flags["flujos"] = "1"
    if "tests" in flags and "datos" in flags:  # pruebas_calculos.js comprueba cifras y nombres de los datos de ejemplo
        print("Con --datos no se pasan las pruebas de cálculos (van con los datos de ejemplo): solo se recorren las pantallas.")
        del flags["tests"]
    pantallas = ["inicio"] if "flujos" in flags and "guion" not in flags else (args[0] if args else "inicio" if "guion" in flags else PANTALLAS).split(",")
    edge = next((e for e in [os.environ.get("FB_NAVEGADOR", "")] + EDGES if e and os.path.exists(e)), None)
    if not edge:
        print("No encuentro Chrome ni Edge (o indica otro con la variable FB_NAVEGADOR): me salto las pruebas de pantalla.")
        return 3
    os.makedirs(SALIDA, exist_ok=True)
    puerto = int(flags.get("puerto", 8799))
    cmd = [sys.executable, "-m", "financebuddy", "--sin-navegador", "--puerto", str(puerto), "--hoy", flags.get("hoy", HOY), "--pruebas"]
    if "datos" in flags: cmd += ["--datos", flags["datos"]]
    else: cmd += ["--ejemplo", "--datos", os.path.join(SALIDA, "datos")]
    srv = subprocess.Popen(cmd, cwd=RAIZ, env=entorno, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        for _ in range(100):
            try: urllib.request.urlopen(f"http://127.0.0.1:{puerto}/", timeout=1); break
            except Exception: time.sleep(0.1)
        else: sys.exit("El servidor no arranca: " + srv.stderr.read().decode(errors="replace")[-2000:])
        perfil = tempfile.mkdtemp()
        fallos = 0
        for i, v in enumerate(pantallas):
            qs = "&".join((["pruebas=1"] if ("tests" in flags or "flujos" in flags) and "datos" not in flags and i == 0 else []) + (["flujos=1"] if "flujos" in flags else [])
                          + (["tema=" + flags["tema"]] if "tema" in flags else []))
            url = f"http://127.0.0.1:{puerto}/{'?' + qs if qs else ''}#{v}"
            tam = f"--window-size={flags.get('ancho', '1440' if 'capturas' in flags else '1200')},{flags.get('alto', '2600')}"
            base = [edge, "--headless", "--disable-gpu", "--no-first-run", f"--user-data-dir={perfil}", f"--virtual-time-budget={60000 if 'flujos' in flags else 6000}"]
            if os.name != "nt": base.append("--no-sandbox")
            # Los flujos (más de 100) tardan ~85 s solos y más con las otras tandas a la vez: 120 s se quedaba corto
            out = subprocess.run(base + [tam, "--dump-dom", url], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300 if "flujos" in flags else 120).stdout
            m = re.search(r'<div id="log">(.*?)</div>', out, re.S)
            texto = html.unescape(m.group(1)).strip() if m else "(sin log)"
            h1 = re.search(r"<h1[^>]*>(.*?)</h1>", out, re.S)
            if not out.strip(): texto = "(el navegador no devolvió la página)"
            if "Error" in texto or "✕" in texto or not out.strip(): fallos += 1
            print(f"── {v} [{html.unescape(h1.group(1)) if h1 else '—'}]: {texto or 'ok'}")
            # quieto=1: sin animaciones, o las cifras salen a medio contar en la foto
            if "shot" in flags:
                png = os.path.join(SALIDA, f"{v.replace('/', '-')}{'-' + flags['tema'] if 'tema' in flags else ''}.png")
                subprocess.run(base + [tam, f"--screenshot={png}", f"http://127.0.0.1:{puerto}/?quieto=1{'&flujos=1' if 'guion' in flags else ''}{'&tema=' + flags['tema'] if 'tema' in flags else ''}#{v}"], capture_output=True, timeout=120)
            if "capturas" in flags:  # ?tema= fuerza el tema solo en esa carga (nucleo.js)
                for tema in ("claro", "oscuro"):
                    png = os.path.join(SALIDA, f"{v.replace('/', '-')}-{tema}.png")
                    subprocess.run(base + [tam, "--hide-scrollbars", f"--screenshot={png}", f"http://127.0.0.1:{puerto}/?quieto=1&tema={tema}#{v}"], capture_output=True, timeout=120)
        if "shot" in flags or "capturas" in flags: print("capturas en", SALIDA)
        return 1 if fallos else 0
    finally:
        srv.terminate()

if __name__ == "__main__":
    sys.exit(main())
