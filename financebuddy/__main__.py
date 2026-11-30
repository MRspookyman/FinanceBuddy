# Arranque de FinanceBuddy: abre la carpeta de datos, levanta el servidor local y abre el navegador.
#
# Uso: FinanceBuddy.exe  |  python -m financebuddy [--datos CARPETA] [--puerto N] [--sin-navegador] [--bandeja]
#                                                  [--ejemplo] [--hoy AAAA-MM-DD] [--pruebas]
#   --ejemplo  usa una carpeta temporal con datos ficticios (para probar la app sin tocar tus datos)
#   --hoy      fija la fecha de «hoy» (pruebas)
#   --bandeja  arranca en la bandeja sin abrir el navegador (así la abre Windows al iniciar sesión: autoarranque.py)
#
# Si algo impide arrancar (la carpeta de datos no se puede abrir, el archivo está dañado, el puerto está ocupado por otro
# programa), se explica en un cuadro de Windows: el .exe no tiene consola y antes se cerraba sin decir nada.
import argparse, ctypes, json, os, subprocess, sys, tempfile, threading, urllib.request, webbrowser

SI = 6  # el botón «Sí» de un cuadro con dos botones (IDYES)
AUTOMATICO = False  # con --sin-navegador (pruebas, scripts) no se abre ningún cuadro: nadie lo podría cerrar

def decir(texto, titulo="FinanceBuddy", preguntar=False):
    """Enseña un mensaje al usuario: cuadro de Windows (el .exe no tiene consola) y, si la hay, también por consola.
    `preguntar`: botones Sí/No → True si pulsa «Sí»."""
    try: print(texto, file=sys.stderr)
    except Exception: pass
    if AUTOMATICO: return False
    if sys.platform == "darwin": return _decir_mac(texto, titulo, preguntar)
    try:
        estilo = (0x04 | 0x20) if preguntar else (0x00 | 0x30)  # Sí/No con icono de pregunta · Aceptar con icono de aviso
        return ctypes.windll.user32.MessageBoxW(None, texto, titulo, estilo) == SI
    except Exception:
        return False  # fuera de Windows (o sin interfaz): sin cuadro, el mensaje ya ha salido por consola

def _comillas_as(t):
    return '"' + str(t).replace("\\", "\\\\").replace('"', '\\"') + '"'

def _decir_mac(texto, titulo, preguntar):
    """El mismo cuadro en Mac (osascript: viene con el sistema). → True si pulsa «Sí»."""
    botones = '{"No", "Sí"} default button "Sí"' if preguntar else '{"Aceptar"} default button "Aceptar"'
    orden = f"display dialog {_comillas_as(texto)} with title {_comillas_as(titulo)} buttons {botones} with icon {'note' if preguntar else 'caution'}"
    try:
        r = subprocess.run(["osascript", "-e", orden], capture_output=True, text=True, timeout=600)
        return preguntar and r.returncode == 0 and "Sí" in r.stdout
    except Exception:
        return False

# Navegadores que saben abrir una página como ventana propia (--app: sin pestañas ni barra de direcciones), por orden
_VENTANA_MAC = ["/Applications/Google Chrome.app", "/Applications/Microsoft Edge.app", "/Applications/Chromium.app",
                os.path.expanduser("~/Applications/Google Chrome.app")]
_VENTANA_WIN = [os.path.join(os.environ.get(v, ""), *r) for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")
                for r in (("Microsoft", "Edge", "Application", "msedge.exe"), ("Google", "Chrome", "Application", "chrome.exe")) if os.environ.get(v)]

def abrir_ventana(url):
    """Abre la app en una ventana propia, como un programa más (Chrome o Edge en modo app). Si no hay ninguno, en una
    pestaña del navegador de siempre."""
    try:
        if sys.platform == "darwin":
            app = next((a for a in _VENTANA_MAC if os.path.isdir(a)), None)
            if app:  # -n: si el navegador ya está abierto, sin -n no le llegaría --app
                subprocess.Popen(["open", "-na", app, "--args", f"--app={url}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); return
        elif os.name == "nt":
            exe = next((e for e in _VENTANA_WIN if os.path.isfile(e)), None)
            if exe:
                subprocess.Popen([exe, f"--app={url}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True); return
    except Exception:
        pass  # si no se puede, como siempre
    webbrowser.open(url)

def _bandeja(url, srv, app=None, espera=20):
    """Icono en la bandeja de Windows: se ve que la app sigue en marcha y se puede abrir o cerrar desde ahí (opcional: sin pystray, no pasa nada).
    Con `app`, el icono enseña además los avisos de Windows (recordar.py), si el usuario los ha activado en Ajustes.
    `espera`: segundos hasta el primer aviso.
    → el icono si hay que ponerlo en marcha en el hilo principal (Mac: `ic.run()`), o None."""
    try:
        import pystray
        from PIL import Image
        from . import rutas
        icono = Image.open(os.path.join(os.path.dirname(rutas.PAQUETE), "recursos", "icono.ico")) if os.path.exists(os.path.join(os.path.dirname(rutas.PAQUETE), "recursos", "icono.ico")) else Image.new("RGB", (64, 64), "#4A7052")
        def salir(ic, _=None):
            ic.stop(); threading.Thread(target=srv.shutdown, daemon=True).start()
        menu = pystray.Menu(pystray.MenuItem("Abrir FinanceBuddy", lambda ic, _=None: abrir_ventana(url), default=True), pystray.MenuItem("Cerrar FinanceBuddy", salir))
        ic = pystray.Icon("FinanceBuddy", icono, "FinanceBuddy (en marcha)", menu)
        mac = sys.platform == "darwin"  # en Mac el icono de la barra de menús solo funciona en el hilo principal
        if not mac: ic.run_detached()
        if app is not None:
            from . import recordar
            recordar.vigilar(app, lambda texto: ic.notify(texto, "FinanceBuddy"), espera=espera)
        return ic if mac else None
    except Exception:
        return None

def _reparar(raiz, error, dialogo=None):
    """El archivo de datos está dañado: ofrece volver a la última copia de seguridad (la de antes se guarda, no se borra nada).
    → True si se ha restaurado y se puede volver a intentar."""
    from . import almacen, rutas
    dialogo = dialogo or decir
    carpeta = rutas.Carpeta(raiz)
    copia = almacen.ultima_copia(carpeta.copias)
    if not copia:
        dialogo(f"El archivo de datos está dañado y no hay ninguna copia de seguridad para recuperarlo.\n\n{error.ruta}\n({error.causa})\n\n"
                "Si tienes una copia en otro sitio, ponla en esa carpeta con el nombre datos.db. Si no, al volver a abrir la app empezarás de cero.")
        return False
    if not dialogo(f"El archivo de datos está dañado y no se puede abrir:\n{error.ruta}\n({error.causa})\n\n"
                   f"¿Quieres volver a la última copia de seguridad?\n{os.path.basename(copia)}\n\n"
                   "El archivo dañado no se borra: se guarda al lado por si acaso.", preguntar=True):
        return False
    try:
        roto = almacen.restaurar_archivo(carpeta.db, copia)
    except OSError as e:
        dialogo(f"No se ha podido restaurar la copia: {rutas.motivo(e)}.")
        return False
    dialogo(f"Listo: FinanceBuddy sigue con la copia del {os.path.basename(copia)[6:16]}.\n\nEl archivo dañado se ha guardado como:\n{os.path.basename(roto)}")
    return True

def _abrir_app(raiz, a):
    """Abre la carpeta de datos y, si el archivo está dañado, ofrece recuperarlo. → App, o None si no se puede seguir."""
    from . import almacen, rutas, servidor
    for intento in (1, 2):
        try:
            return servidor.App(raiz, hoy=a.hoy, pruebas=a.pruebas, fija=bool(a.datos or a.ejemplo or a.pruebas), ejemplo=a.ejemplo)
        except almacen.BaseDañada as e:
            if intento == 2 or not _reparar(raiz, e): return None
        except almacen.BaseMasNueva as e:
            decir(f"Los datos de esta carpeta los ha guardado una versión más nueva de FinanceBuddy:\n{e.ruta}\n\n"
                  "Esta versión no sabe leerlos y podría estropearlos, así que no los abre. Instala la última versión de FinanceBuddy.")
            return None
        except OSError as e:
            decir(f"No se ha podido abrir la carpeta de datos:\n{raiz}\n\nMotivo: {rutas.motivo(e)}.\n\n"
                  "Comprueba que el disco está conectado y que la carpeta existe. Puedes elegir otra carpeta borrando el archivo:\n" + rutas.AJUSTES)
            return None
        except Exception as e:
            decir(f"FinanceBuddy no ha podido arrancar con los datos de:\n{raiz}\n\n{type(e).__name__}: {e}")
            return None
    return None

def main(argv=None):
    global AUTOMATICO
    if sys.stdout is None: sys.stdout = open(os.devnull, "w")  # .exe sin consola
    if sys.stderr is None: sys.stderr = open(os.devnull, "w")
    from . import rutas, servidor
    ap = argparse.ArgumentParser(prog="FinanceBuddy")
    ap.add_argument("--datos"); ap.add_argument("--puerto", type=int, default=8765)
    ap.add_argument("--sin-navegador", action="store_true"); ap.add_argument("--ejemplo", action="store_true")
    ap.add_argument("--hoy"); ap.add_argument("--pruebas", action="store_true"); ap.add_argument("--bandeja", action="store_true")
    a = ap.parse_args(argv)
    AUTOMATICO = a.sin_navegador
    abrir = not a.sin_navegador and not a.bandeja  # --bandeja: la ha abierto Windows al iniciar sesión; el navegador, cuando lo pidas tú
    url = f"http://127.0.0.1:{a.puerto}/"
    # Primero el puerto y después los datos: si ya hay una FinanceBuddy abierta, esta no tiene que tocar su base de datos
    # (dos programas escribiendo a la vez en ella: el segundo se quedaba esperando y acababa en un cuadro de error).
    try:
        srv = servidor.crear(None, a.puerto)
    except OSError:
        # Ya hay una FinanceBuddy abierta en ese puerto: solo abrir el navegador
        try:
            urllib.request.urlopen(url, timeout=2)
            if abrir: abrir_ventana(url)
            return 0
        except Exception:
            decir(f"El puerto {a.puerto} lo está usando otro programa, así que FinanceBuddy no puede abrirse.\n\n"
                  "Cierra ese programa o abre FinanceBuddy con otro puerto:\n" + ("open -a FinanceBuddy --args --puerto 8766" if sys.platform == "darwin" else "FinanceBuddy.exe --puerto 8766"))
            return 1
    if a.ejemplo:
        raiz = a.datos or os.path.join(tempfile.gettempdir(), "FinanceBuddy-ejemplo")
        from . import ejemplo
        ejemplo.crear(raiz, hoy=a.hoy)
    else:
        raiz = a.datos or rutas.leer_ajustes().get("datos") or rutas.carpeta_por_defecto()
    app = _abrir_app(raiz, a)
    if app is None:
        srv.server_close(); return 1
    servidor.Manejador.app = app
    print(f"FinanceBuddy en {url} · datos en {raiz}")
    if abrir: threading.Timer(0.5, lambda: abrir_ventana(url)).start()
    if not a.sin_navegador:
        from . import autoarranque, recordar
        autoarranque.al_dia(app.fija)
        # Si la has abierto tú, lo que toca ya lo ves en el Inicio: el primer aviso, a las horas. Si la ha abierto Windows, enseguida.
        ic = _bandeja(url, srv, None if a.ejemplo else app, espera=20 if a.bandeja else recordar.CADA)
        if ic is not None:  # Mac: el servidor en otro hilo y el icono en este; «Cerrar FinanceBuddy» lo para todo
            def servir():
                srv.serve_forever()
                ic.stop()  # cerrada desde Ajustes (/api/salir): que se quite también el icono y acabe el proceso
            threading.Thread(target=servir, daemon=True).start()
            try: ic.run()
            except KeyboardInterrupt: pass
            srv.shutdown(); srv.server_close()
            return 0
    try: srv.serve_forever()
    except KeyboardInterrupt: pass
    return 0

if __name__ == "__main__":
    sys.exit(main())
