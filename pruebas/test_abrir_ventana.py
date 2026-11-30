# Abrir la app en una ventana propia (Chrome o Edge con --app) y, si no hay ninguno, en una pestaña del navegador de siempre.
# No abre nada de verdad: se sustituyen subprocess.Popen y webbrowser.open.
import os, sys, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from financebuddy import __main__ as principal

URL = "http://127.0.0.1:8799/"

class AbrirVentana(unittest.TestCase):
    def _abrir(self, plataforma, nombre_os, existe):
        with mock.patch.object(principal.sys, "platform", plataforma), mock.patch.object(principal.os, "name", nombre_os), \
             mock.patch.object(principal.os.path, "isdir", side_effect=existe), mock.patch.object(principal.os.path, "isfile", side_effect=existe), \
             mock.patch.object(principal.subprocess, "Popen") as popen, mock.patch.object(principal.webbrowser, "open") as web:
            principal.abrir_ventana(URL)
        return popen, web

    def test_mac_con_chrome_abre_ventana_propia(self):
        popen, web = self._abrir("darwin", "posix", lambda r: r == "/Applications/Google Chrome.app")
        self.assertEqual(popen.call_args[0][0], ["open", "-na", "/Applications/Google Chrome.app", "--args", f"--app={URL}"])
        web.assert_not_called()

    def test_windows_con_edge_abre_ventana_propia(self):
        edge = os.path.join("C:\\Program Files (x86)", "Microsoft", "Edge", "Application", "msedge.exe")
        with mock.patch.object(principal, "_VENTANA_WIN", [edge]):
            popen, web = self._abrir("win32", "nt", lambda r: r == edge)
        self.assertEqual(popen.call_args[0][0], [edge, f"--app={URL}"])
        web.assert_not_called()

    def test_sin_chrome_ni_edge_abre_pestana(self):
        for plataforma, nombre_os in (("darwin", "posix"), ("win32", "nt"), ("linux", "posix")):
            popen, web = self._abrir(plataforma, nombre_os, lambda r: False)
            popen.assert_not_called()
            web.assert_called_once_with(URL)

    def test_si_falla_al_lanzar_abre_pestana(self):
        with mock.patch.object(principal.sys, "platform", "darwin"), mock.patch.object(principal.os.path, "isdir", return_value=True), \
             mock.patch.object(principal.subprocess, "Popen", side_effect=OSError("no")), mock.patch.object(principal.webbrowser, "open") as web:
            principal.abrir_ventana(URL)
        web.assert_called_once_with(URL)

if __name__ == "__main__":
    unittest.main()
