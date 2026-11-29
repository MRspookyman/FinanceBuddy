# Arrancar al iniciar sesión (OPCIONAL, apagado de serie): que el sistema abra la app en la bandeja (en Mac, la barra de menús),
# sin navegador, para que los avisos (recordar.py) lleguen aunque no la hayas abierto tú.
# Windows: un valor en el registro del usuario (HKCU\…\Run: no pide permisos de administrador); se quita desde Ajustes o desde el
# Administrador de tareas. Mac: un LaunchAgent del usuario (~/Library/LaunchAgents/…plist, tampoco pide permisos); se quita desde
# Ajustes o en Ajustes del Sistema → General → Ítems de inicio.
# Solo la app instalada (el .exe o el .app) con tus datos de siempre: ni desde el código fuente ni desde una app de pruebas o de
# ejemplo, que no deben tocar tu sistema.
import os, plistlib, sys
from . import rutas

CLAVE = r"Software\Microsoft\Windows\CurrentVersion\Run"
NOMBRE = "FinanceBuddy"
ETIQUETA = "com.financebuddy.app"  # Mac: nombre del LaunchAgent
PLIST = os.path.join(os.path.expanduser("~"), "Library", "LaunchAgents", ETIQUETA + ".plist")

def orden():
    """Lo que el sistema ejecuta al iniciar sesión, o None si esto no es la app instalada.
    Windows: la línea del registro. Mac: la lista de argumentos del LaunchAgent."""
    if not rutas.CONGELADO: return None
    return [sys.executable, "--bandeja"] if rutas.MAC else f'"{sys.executable}" --bandeja'

def _leer():
    if rutas.MAC:
        try:
            with open(PLIST, "rb") as fh: return plistlib.load(fh).get("ProgramArguments")
        except (OSError, ValueError, plistlib.InvalidFileException):
            return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLAVE) as k: return winreg.QueryValueEx(k, NOMBRE)[0]
    except (ImportError, OSError):
        return None

def _escribir(activar):
    if rutas.MAC:
        if activar:
            os.makedirs(os.path.dirname(PLIST), exist_ok=True)
            with open(PLIST, "wb") as fh:
                plistlib.dump({"Label": ETIQUETA, "ProgramArguments": orden(), "RunAtLoad": True, "ProcessType": "Interactive"}, fh)
        else:
            try: os.remove(PLIST)
            except FileNotFoundError: pass
        return
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CLAVE) as k:
        if activar: winreg.SetValueEx(k, NOMBRE, 0, winreg.REG_SZ, orden())
        else:
            try: winreg.DeleteValue(k, NOMBRE)
            except FileNotFoundError: pass

def estado(fija=False):
    """Para la página: {disponible, activo, motivo, sistema}. `activo`: el sistema arranca ESTA app (una entrada que apunta a otra
    carpeta no cuenta)."""
    o = orden()
    base = {"sistema": rutas.SISTEMA}
    if fija: return {**base, "disponible": False, "activo": False, "motivo": "No se puede cambiar con datos de ejemplo ni desde una app de pruebas."}
    if not o: return {**base, "disponible": False, "activo": False, "motivo": "Solo en la app instalada (" + ("FinanceBuddy.app" if rutas.MAC else "FinanceBuddy.exe") + ")."}
    return {**base, "disponible": True, "activo": _leer() == o, "motivo": ""}

def poner(activar, fija=False):
    """Pone o quita la entrada. → el estado nuevo. ValueError (con el motivo) si aquí no se puede."""
    e = estado(fija)
    if not e["disponible"]: raise ValueError(e["motivo"])
    try: _escribir(activar)
    except OSError as err:
        raise ValueError(f"{rutas.EL_SISTEMA[0].upper() + rutas.EL_SISTEMA[1:]} no ha dejado cambiarlo: {rutas.motivo(err)}.")
    return estado(fija)

def al_dia(fija=False):
    """Al abrir la app: si estaba puesto pero apunta a otro sitio (moviste la carpeta de la app), que apunte a esta."""
    o = orden()
    if fija or not o: return
    v = _leer()
    if v and v != o:
        try: poner(True)
        except ValueError: pass
