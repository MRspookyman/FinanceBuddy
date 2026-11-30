# Prueba de extremo a extremo de la API (lo que hace la página) y de la seguridad del servidor.
import base64, datetime, http.client, json, os, shutil, sys, tempfile, threading, unittest, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from financebuddy import servidor
from pruebas.test_importar import FILAS, excel_santander

class TestFlujo(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.app = servidor.App(self.dir, hoy="2026-09-30")
    def tearDown(self):
        self.app.alm.cerrar(); shutil.rmtree(self.dir, ignore_errors=True)
    def api(self, ruta, d=None):
        return self.app.manejar(ruta, d or {})

    def test_vista_previa_no_guarda_nada_y_coincide_con_la_importacion(self):
        self.api("/api/bienvenida", {"cuentas": [{"nombre": "Nómina", "tipo": "corriente", "saldo": 1000}]})
        ruta = os.path.join(self.dir, "x.xlsx"); excel_santander(ruta, FILAS)
        with open(ruta, "rb") as fh: b64 = base64.b64encode(fh.read()).decode()
        r = self.api("/api/importar/subir", {"nombre": "movimientos.xlsx", "tipo": "banco", "contenido": b64, "previa": True})
        self.assertEqual(r["necesita"], "cuenta"); self.assertTrue(r["subido"])
        antes = (len(self.app.alm.todos("movimiento")), len(self.app.alm.todos("pendiente")), self.app.alm.config("saldo_extracto:Nómina"))
        v = self.api("/api/importar/reintentar", {"archivo": r["archivo"], "tipo": "banco", "cuenta": "Nómina", "perfil": r["perfil"], "previa": True, "subido": True})
        self.assertTrue(v["ok"] and v["subido"], v)
        P = v["previa"]
        # Nada se ha guardado y el archivo sigue ahí para confirmarlo
        self.assertEqual((len(self.app.alm.todos("movimiento")), len(self.app.alm.todos("pendiente")), self.app.alm.config("saldo_extracto:Nómina")), antes)
        self.assertTrue(any(os.path.basename(p) == r["archivo"] for p, _ in __import__("financebuddy.importar", fromlist=["x"]).archivos_pendientes(self.app.carpeta)))
        self.assertGreater(P["movimientos"]["n"], 0); self.assertIsNotNone(P["saldo_final"]); self.assertLessEqual(len(P["muestra"]), 12)
        # Y la importación de verdad da exactamente lo que enseñó la vista previa
        real = self.api("/api/importar/reintentar", {"archivo": r["archivo"], "tipo": "banco", "cuenta": "Nómina", "perfil": r["perfil"]})
        self.assertTrue(real["ok"] and "previa" not in real, real)
        movs, pend = self.app.alm.todos("movimiento"), self.app.alm.todos("pendiente")
        self.assertEqual((P["movimientos"]["n"], P["dudas"]["n"]), (len(movs), len(pend)))
        self.assertEqual(round(sum(m["importe"] for m in movs if m["clase"] == "gasto"), 2), P["movimientos"]["gastos"])
        # Repetir la vista previa con lo ya importado: todo «ya estaba»
        self.assertEqual(self.api("/api/importar/descartar", {"archivo": r["archivo"]})["ok"], False)  # ya está en Procesados

    def importar_ejemplo(self, nombre="movimientos.xlsx", filas=FILAS):
        self.api("/api/bienvenida", {"cuentas": [{"nombre": "Nómina", "tipo": "corriente", "saldo": 1000}]}) if not self.app.alm.todos("cuenta") else None
        ruta = os.path.join(self.dir, "x.xlsx"); excel_santander(ruta, filas)
        with open(ruta, "rb") as fh: b64 = base64.b64encode(fh.read()).decode()
        r = self.api("/api/importar/subir", {"nombre": nombre, "tipo": "banco", "contenido": b64})
        if r.get("necesita") == "cuenta": r = self.api("/api/importar/reintentar", {"archivo": r["archivo"], "tipo": "banco", "cuenta": "Nómina", "perfil": r["perfil"]})
        return r

    def test_repaso_guarda_comprobaciones_manuales_y_conserva_otros_origenes(self):
        a = self.app.alm
        a.guardar("patrimonio", {"fecha": "2026-09-30", "saldos": {"Ahorro": 200}, "origen_saldos": {"Ahorro": "extracto"}})
        r = self.api("/api/saldo_banco", {"fecha": "2026-09-30", "saldos": {"Nómina": 1000}})
        self.assertTrue(r["ok"], r)
        p, = a.todos("patrimonio")
        self.assertEqual(p["origen_saldos"], {"Nómina": "manual", "Ahorro": "extracto"})
        # Confirmar explícitamente una estimación tiene el mismo significado que escribirla.
        self.api("/api/saldo_banco", {"fecha": "2026-09-30", "saldos": {"Ahorro": 200}})
        self.assertEqual(a.todos("patrimonio")[0]["origen_saldos"]["Ahorro"], "manual")

    def test_previa_de_repetido_archiva_sin_escribir_ni_anular_deshacer(self):
        self.importar_ejemplo()
        foto = self.app.alm.instantanea()
        deshacer = self.app.deshacer
        ruta = os.path.join(self.app.carpeta.banco, "repetido.xlsx")
        excel_santander(ruta, FILAS)
        r = self.api("/api/importar/carpeta", {"previa": True})
        self.assertTrue(r["resultados"][0].get("ya_importado"), r)
        self.assertFalse(os.path.exists(ruta))
        self.assertEqual(self.app.alm.instantanea(), foto)
        self.assertIs(self.app.deshacer, deshacer)
        self.assertEqual(self.api("/api/importar/carpeta", {"previa": True})["resultados"], [])

    def test_deshacer_carpeta_repone_todos_los_archivos(self):
        self.importar_ejemplo()  # fija la cuenta del formato
        foto = self.app.alm.instantanea()
        for nombre, fecha in (("a.xlsx", "2026-10-01"), ("b.xlsx", "2026-10-02")):
            excel_santander(os.path.join(self.app.carpeta.banco, nombre), [(fecha, "Compra Lidl", -10)])
        r = self.api("/api/importar/carpeta")
        self.assertTrue(all(x["ok"] for x in r["resultados"]), r)
        self.assertEqual(self.app.deshacer_que, "Importación completa de la carpeta")
        self.assertTrue(self.api("/api/deshacer")["ok"])
        self.assertEqual(self.app.alm.instantanea(), foto)

    def test_importacion_posterior_sin_saldo_anula_deshacer_anterior(self):
        self.app.alm.guardar("cuenta", {"nombre": "Nómina", "tipo": "corriente"})
        self.importar_ejemplo()
        self.assertTrue(self.app.deshacer)
        self.app.alm.guardar("perfil", {"nombre": "Sin saldo inventado", "tipo": "banco", "cuenta": "Nómina",
                                      "columnas": {"fecha": "día", "concepto": "detalle", "importe": "cantidad"}})
        contenido = "día;detalle;cantidad\n01/10/2026;Compra Lidl;-7,00\n".encode("utf-8")
        r = self.api("/api/importar/subir", {"nombre": "nuevo.csv", "tipo": "banco", "contenido": base64.b64encode(contenido).decode()})
        self.assertTrue(r["ok"] and r["nuevas"], r)
        self.assertEqual(self.app.datos()["info"]["deshacer"], "")
        self.assertFalse(self.api("/api/deshacer")["ok"])

    def test_casar_orden_es_escritura_y_anula_deshacer(self):
        from pruebas.test_importar import TestOperaciones
        a = self.app.alm
        a.guardar("cuenta", {"nombre": "Bróker", "tipo": "broker"})
        for nombre, contenido in (("ordenes.csv", TestOperaciones.ORDENES), ("cuenta.csv", TestOperaciones.CUENTA)):
            if nombre == "cuenta.csv":
                self.app.deshacer = a.instantanea()
                self.assertTrue(self.app.deshacer)
            r = self.api("/api/importar/subir", {"nombre": nombre, "tipo": "inversion",
                                               "contenido": base64.b64encode(contenido.encode("cp1252")).decode()})
            self.assertTrue(r["ok"], r)
        self.assertFalse(r.get("ya_importado"), r)
        self.assertEqual(self.app.datos()["info"]["deshacer"], "")
        self.assertTrue(any(x.get("ext_fecha") for x in a.todos("aportacion")))

    def test_quitar_una_importacion_se_puede_deshacer_y_la_pagina_la_recibe(self):
        r = self.importar_ejemplo()
        self.assertTrue(r["ok"] and r["lote"], r)
        (e,) = self.app.datos()["config"]["importaciones"]
        n, p = len(self.app.alm.todos("movimiento")), len(self.app.alm.todos("pendiente"))
        self.assertEqual((e["id"], e["archivo"], e["registros"]), (r["lote"], "movimientos.xlsx", {"movimiento": n, "pendiente": p}))
        antes = sorted(m["ext_texto"] for m in self.app.alm.todos("movimiento"))
        q = self.api("/api/importar/deshacer", {"lote": r["lote"]})
        self.assertTrue(q["ok"] and q["quitados"] == n + p, q)
        self.assertIn("Quitada la importación de «movimientos.xlsx»", q["mensaje"])
        self.assertEqual((self.app.alm.todos("movimiento"), self.app.alm.todos("pendiente"), self.app.datos()["config"]["importaciones"]), ([], [], []))
        self.assertEqual(self.app.datos()["info"]["deshacer"], q["mensaje"])
        # «Deshacer» de siempre repone el lote entero, con su lote, y vuelve a poder quitarse
        self.assertEqual(self.api("/api/deshacer")["mensaje"], "Deshecho")
        self.assertEqual(sorted(m["ext_texto"] for m in self.app.alm.todos("movimiento")), antes)
        self.assertEqual(self.app.datos()["config"]["importaciones"][0]["id"], r["lote"])
        self.assertEqual(self.api("/api/importar/deshacer", {"lote": r["lote"]})["quitados"], n + p)

    def test_quitar_una_importacion_que_ya_no_existe_es_amable(self):
        r = self.importar_ejemplo()
        self.api("/api/importar/deshacer", {"lote": r["lote"]})
        otra = self.api("/api/importar/deshacer", {"lote": r["lote"]})
        self.assertTrue(otra["ok"] and otra["quitados"] == 0, otra)
        self.assertIn("ya no tiene nada", otra["mensaje"])
        self.assertTrue(self.api("/api/importar/deshacer", {"lote": "no-existe"})["ok"])
        self.assertTrue(self.api("/api/importar/deshacer", {})["ok"])

    def test_la_vista_previa_no_deja_importacion_que_quitar(self):
        self.api("/api/bienvenida", {"cuentas": [{"nombre": "Nómina", "tipo": "corriente", "saldo": 1000}]})
        ruta = os.path.join(self.dir, "x.xlsx"); excel_santander(ruta, FILAS)
        with open(ruta, "rb") as fh: b64 = base64.b64encode(fh.read()).decode()
        r = self.api("/api/importar/subir", {"nombre": "m.xlsx", "tipo": "banco", "contenido": b64, "previa": True})
        v = self.api("/api/importar/reintentar", {"archivo": r["archivo"], "tipo": "banco", "cuenta": "Nómina", "perfil": r["perfil"], "previa": True, "subido": True})
        self.assertTrue(v["ok"] and "lote" not in v, v)
        self.assertEqual(self.app.datos()["config"]["importaciones"], [])

    def test_quitar_una_importacion_no_toca_el_saldo_inicial_ni_lo_de_otra(self):
        a = self.importar_ejemplo("a.xlsx")
        b = self.importar_ejemplo("b.xlsx", [("2026-10-01", "Compra Lidl, Madrid", -7.0)])
        self.assertTrue(a["lote"] and b["lote"] and a["lote"] != b["lote"])
        patrimonio = self.app.alm.todos("patrimonio")
        self.api("/api/importar/deshacer", {"lote": a["lote"]})
        self.assertEqual({m["lote"] for m in self.app.alm.todos("movimiento")}, {b["lote"]})
        self.assertEqual(self.app.alm.todos("patrimonio"), patrimonio)
        self.assertEqual([e["id"] for e in self.app.datos()["config"]["importaciones"]], [b["lote"]])

    def test_arrancar_con_windows_solo_se_ofrece_en_la_app_instalada(self):
        e = self.app.datos()["info"]["arranque"]
        self.assertEqual((e["disponible"], e["activo"]), (False, False))  # estas pruebas no son el .exe
        with self.assertRaises(ValueError) as err: self.api("/api/arranque", {"activar": True})
        self.assertIn("app instalada", str(err.exception))

    def test_la_vista_previa_ensena_las_filas_que_no_se_han_podido_leer(self):
        self.api("/api/bienvenida", {"cuentas": [{"nombre": "Nómina", "tipo": "corriente", "saldo": 1000}]})
        csv = "Fecha;Concepto;Importe;Categoría\n01/09/2026;Mercadona;-23,45;Supermercado\n05/09/2026;Kiosko;-3,2O;Otros\n"  # la plantilla de la app, rellenada a mano
        r = self.api("/api/importar/subir", {"nombre": "plantilla.csv", "tipo": "banco", "contenido": base64.b64encode(csv.encode("utf-8")).decode(), "previa": True})
        self.assertEqual(r["necesita"], "cuenta")
        v = self.api("/api/importar/reintentar", {"archivo": r["archivo"], "tipo": "banco", "cuenta": "Nómina", "perfil": r["perfil"], "previa": True, "subido": True})
        self.assertEqual(v["previa"]["movimientos"]["n"], 1)
        self.assertEqual([(x["fila"], x["que"], x["valor"]) for x in v["previa"]["ilegibles"]], [(3, "el importe", "-3,2O")])
        self.assertEqual(self.app.alm.todos("movimiento"), [])  # la vista previa no guarda nada

    def test_anotar_saldos_a_mitad_de_mes_no_cierra_el_mes(self):
        self.api("/api/bienvenida", {"cuentas": [{"nombre": "Nómina", "tipo": "corriente", "saldo": 1000}]})
        r = self.api("/api/cierre", {"fecha": "2026-10-06", "mes": "2026-10", "saldos": {"Nómina": 900}, "notas": "a medias"})
        self.assertTrue(r["ok"]); self.assertFalse(r["cerrado"]); self.assertIn("Saldos del 06/10/2026", r["mensaje"])
        self.assertEqual(self.app.alm.todos("cierre"), [])
        ultimo = self.app.alm.todos("patrimonio")[-1]
        self.assertEqual((ultimo["fecha"], ultimo["saldos"]["Nómina"], ultimo["nota"]), ("2026-10-06", 900, "a medias"))  # los saldos se guardan, y la nota no se pierde
        # Con los saldos del último día del mes (o de después) sí se cierra; y anotar luego otros de mitad de mes no toca el cierre
        self.assertTrue(self.api("/api/cierre", {"fecha": "2026-10-31", "mes": "2026-10", "saldos": {"Nómina": 800}})["cerrado"])
        self.assertTrue(self.api("/api/cierre", {"fecha": "2026-12-02", "mes": "2026-11", "saldos": {"Nómina": 700}})["cerrado"])
        self.assertFalse(self.api("/api/cierre", {"fecha": "2026-10-20", "mes": "2026-10", "saldos": {"Nómina": 850}})["cerrado"])
        self.assertEqual(sorted((c["mes"], c["fecha"]) for c in self.app.alm.todos("cierre")), [("2026-10", "2026-10-31"), ("2026-11", "2026-12-02")])

    def test_el_cierre_guarda_una_foto_que_no_cambia_al_editar_movimientos(self):
        self.api("/api/bienvenida", {"cuentas": [{"nombre": "Nómina", "tipo": "corriente", "saldo": 1000}]})
        mov = self.api("/api/guardar", {"tipo": "movimiento", "datos": {"fecha": "2026-10-05", "clase": "gasto", "categoria": "Ocio", "importe": 40, "cuenta": "Nómina", "concepto": "Cine"}})
        foto = {"hecha": "2026-11-01", "ingresos": "1850,5", "gastos": 40, "ahorro": 1810.5, "patrimonio": 960, "invertido": 0, "metido": 100,
                "categorias": {"Ocio": 40, "Raro": "x"}, "inventado": 1}
        self.assertTrue(self.api("/api/cierre", {"fecha": "2026-10-31", "mes": "2026-10", "saldos": {"Nómina": 960}, "foto": foto})["cerrado"])
        c = self.app.alm.todos("cierre")[0]
        # Se valida: números redondeados, solo las claves conocidas, y lo que no es número no entra
        self.assertEqual(c["foto"], {"hecha": "2026-11-01", "ingresos": 1850.5, "gastos": 40, "ahorro": 1810.5, "patrimonio": 960, "invertido": 0, "metido": 100, "categorias": {"Ocio": 40}})
        # Editar el movimiento no toca la foto; ni editar la nota del cierre desde Ajustes
        self.api("/api/guardar", {"tipo": "movimiento", "id": mov["id"], "datos": {"fecha": "2026-10-05", "clase": "gasto", "categoria": "Ocio", "importe": 99, "cuenta": "Nómina", "concepto": "Cine"}})
        self.api("/api/guardar", {"tipo": "cierre", "id": c["id"], "datos": {**c, "notas": "con nota"}})
        c2 = self.app.alm.todos("cierre")[0]
        self.assertEqual((c2["foto"]["gastos"], c2["notas"]), (40, "con nota"))
        # Cerrar otra vez sin foto (un cliente antiguo) conserva la que había; con foto nueva, la sustituye
        self.api("/api/cierre", {"fecha": "2026-10-31", "mes": "2026-10", "saldos": {"Nómina": 950}})
        self.assertEqual(self.app.alm.todos("cierre")[0]["foto"]["gastos"], 40)
        self.api("/api/cierre", {"fecha": "2026-10-31", "mes": "2026-10", "saldos": {"Nómina": 950}, "foto": {**foto, "gastos": 99}})
        self.assertEqual(self.app.alm.todos("cierre")[0]["foto"]["gastos"], 99)
        # Un mes cerrado sin foto (cierres de antes) sigue funcionando; y a mitad de mes no hay cierre ni foto
        self.assertTrue(self.api("/api/cierre", {"fecha": "2026-11-30", "mes": "2026-11", "saldos": {"Nómina": 900}})["cerrado"])
        self.assertNotIn("foto", [c for c in self.app.alm.todos("cierre") if c["mes"] == "2026-11"][0])
        self.assertFalse(self.api("/api/cierre", {"fecha": "2026-12-10", "mes": "2026-12", "saldos": {"Nómina": 900}, "foto": foto})["cerrado"])
        self.assertEqual([c["mes"] for c in self.app.alm.todos("cierre")], ["2026-10", "2026-11"])

    def test_primer_extracto_da_el_saldo_inicial_y_se_puede_deshacer(self):
        self.api("/api/guardar", {"tipo": "cuenta", "datos": {"nombre": "Nómina", "tipo": "corriente", "extracto": True}})
        ruta = os.path.join(self.dir, "x.xlsx"); excel_santander(ruta, FILAS)
        with open(ruta, "rb") as fh: b64 = base64.b64encode(fh.read()).decode()
        r = self.api("/api/importar/subir", {"nombre": "movimientos.xlsx", "tipo": "banco", "contenido": b64, "previa": False})
        r = self.api("/api/importar/reintentar", {"archivo": r["archivo"], "tipo": "banco", "cuenta": "Nómina", "perfil": r["perfil"]})
        self.assertTrue(r["ok"], r)
        pat = self.app.alm.todos("patrimonio")
        self.assertEqual(len(pat), 1); self.assertEqual(pat[0]["saldos"]["Nómina"], self.app.alm.config("saldo_extracto:Nómina")["saldo"])
        # Deshacer la última decisión de «Por revisar»
        p = self.app.alm.todos("pendiente")[0]
        antes = len(self.app.alm.todos("movimiento"))
        self.api("/api/resolver", {"id": p["id"], "accion": "ignorar"})
        self.assertEqual(len(self.app.alm.todos("pendiente")), 3)
        self.assertTrue(self.api("/api/deshacer")["ok"])
        self.assertEqual((len(self.app.alm.todos("pendiente")), len(self.app.alm.todos("movimiento"))), (4, antes))
        self.assertFalse(self.api("/api/deshacer")["ok"])

    def test_deshacer_no_se_lleva_lo_que_se_hizo_despues(self):
        # «Deshacer» repone la foto entera de antes: si después se guarda otra cosa, ya no se ofrece (se perdería).
        self.api("/api/bienvenida", {"cuentas": [{"nombre": "Nómina", "tipo": "corriente", "saldo": 1000}]})
        self.app.deshacer, self.app.deshacer_que = self.app.alm.instantanea(), "Decisión anterior"
        self.assertTrue(self.app.datos()["info"]["deshacer"])
        # consultar no anula nada…
        self.api("/api/categoria/uso", {})
        self.api("/api/importar/carpeta", {"previa": True})
        self.assertTrue(self.app.datos()["info"]["deshacer"])
        # …guardar algo, sí
        self.api("/api/guardar", {"tipo": "movimiento", "datos": {"fecha": "2026-09-29", "concepto": "Después", "importe": 12, "clase": "gasto", "cuenta": "Nómina"}})
        self.assertEqual(self.app.datos()["info"]["deshacer"], "")
        self.assertFalse(self.api("/api/deshacer")["ok"])
        self.assertEqual([m["concepto"] for m in self.app.alm.todos("movimiento")], ["Después"])
        # una tanda de «Por revisar» (mantener) sigue deshaciéndose junta
        self.app.deshacer, self.app.deshacer_que = self.app.alm.instantanea(), "Decisión anterior"
        foto = self.app.deshacer
        self.app.manejar("/api/config", {"mantener": True, "acento": "azul"})
        self.assertIs(self.app.deshacer, foto)

    def test_cambiar_la_categoria_desde_la_lista_uno_y_en_bloque(self):
        self.api("/api/bienvenida", {"cuentas": [{"nombre": "Nómina", "tipo": "corriente", "saldo": 1000}]})
        nuevo = lambda c, cat, clase="gasto", **x: self.api("/api/guardar", {"tipo": "movimiento", "datos": {"fecha": "2026-09-10", "concepto": c, "importe": 20,
                                                                                                            "clase": clase, "categoria": cat, "cuenta": "Nómina", **x}})["id"]
        a, b = nuevo("Tienda A", "Otros", auto={"historial": True}), nuevo("Tienda B", "Otros")
        ing = nuevo("Cobro", "Otros ingresos", "ingreso")
        div = nuevo("Compra grande", "Otros", importe=50)
        partes = self.api("/api/movimiento/dividir", {"id": div, "partes": [{"importe": 30, "categoria": "Hogar"}, {"importe": 20, "categoria": "Ocio"}]})
        self.assertTrue(partes["ok"], partes)
        p1, p2 = sorted(m["id"] for m in self.app.alm.todos("movimiento") if m.get("parte_de"))
        cat = lambda i: self.app.alm.obtener("movimiento", i)["categoria"]
        # Una fila cambia de categoría, conserva su procedencia y se puede deshacer.
        self.assertTrue(self.app.alm.obtener("movimiento", a).get("auto"))
        r = self.api("/api/movimiento/categoria", {"ids": [a], "categoria": "Ocio"})
        self.assertEqual(r["mensaje"], "Ahora es Ocio")
        self.assertEqual(cat(a), "Ocio"); self.assertTrue(self.app.alm.obtener("movimiento", a).get("auto"))
        self.assertTrue(self.app.datos()["info"]["deshacer"])
        self.assertTrue(self.api("/api/deshacer")["ok"])
        self.assertEqual(cat(a), "Otros")
        # Una parte de un dividido, sola en su fila, sí cambia de categoría (como desde su ficha)
        self.api("/api/movimiento/categoria", {"ids": [p1], "categoria": "Compras"})
        self.assertEqual(cat(p1), "Compras")
        # En bloque: las partes y lo que es de otro tipo se quedan igual, y lo dice
        r = self.api("/api/movimiento/categoria", {"ids": [a, b, p2, ing], "categoria": "Hogar"})
        self.assertEqual((cat(a), cat(b), cat(p2), cat(ing)), ("Hogar", "Hogar", "Ocio", "Otros ingresos"))
        self.assertIn("2 movimientos", r["mensaje"]); self.assertIn("1 parte de un movimiento dividido", r["mensaje"]); self.assertIn("1 que no es un gasto", r["mensaje"])
        self.assertTrue(self.api("/api/deshacer")["ok"])
        self.assertEqual((cat(a), cat(b), cat(p1)), ("Otros", "Otros", "Compras"))  # deshace solo lo último
        # Lo que no vale no toca nada (ni la foto de deshacer)
        for d in ({"ids": [a], "categoria": "No existe"}, {"ids": [], "categoria": "Hogar"}, {"ids": [a], "categoria": "Otros ingresos"},
                  {"ids": [p1, p2], "categoria": "Hogar"}):
            with self.assertRaises(ValueError, msg=d): self.api("/api/movimiento/categoria", d)
        self.assertEqual((cat(a), cat(p1), cat(p2)), ("Otros", "Compras", "Ocio"))
        # Otra escritura después anula el «Deshacer», como todas
        self.api("/api/movimiento/categoria", {"ids": [a, b], "categoria": "Viajes"})
        self.api("/api/guardar", {"tipo": "cuenta", "datos": {"nombre": "Otra", "tipo": "corriente"}})
        self.assertFalse(self.api("/api/deshacer")["ok"])
        self.assertNotIn("/api/movimiento/categoria", servidor.NO_ANULAN_DESHACER)

    def test_saldo_banco_no_cierra_el_mes_ni_toca_los_valores(self):
        self.api("/api/bienvenida", {"cuentas": [{"nombre": "Nómina", "tipo": "corriente", "saldo": 1000}]})
        self.app.alm.guardar("activo", {"nombre": "Fondo", "clase": "fondo", "valor": 500, "fecha_valor": "2026-08-31"})
        ant = self.app.alm.todos("patrimonio")[0].get("valores", {})
        self.assertTrue(self.api("/api/saldo_banco", {"fecha": "2026-10-02", "saldos": {"Nómina": 373.5}})["ok"])
        pat = sorted(self.app.alm.todos("patrimonio"), key=lambda r: r["fecha"])
        self.assertEqual((pat[-1]["fecha"], pat[-1]["saldos"]["Nómina"], pat[-1].get("valores", {})), ("2026-10-02", 373.5, ant))
        self.assertEqual(self.app.alm.todos("cierre"), [])
        self.assertEqual(self.app.alm.todos("activo")[0]["valor"], 500)
        self.api("/api/saldo_banco", {"fecha": "2026-10-02", "saldos": {"Nómina": 400}})   # el mismo día se actualiza, no se duplica
        self.assertEqual(len([r for r in self.app.alm.todos("patrimonio") if r["fecha"] == "2026-10-02"]), 1)

    def test_descartar_un_archivo_subido(self):
        self.api("/api/bienvenida", {"cuentas": [{"nombre": "Nómina", "tipo": "corriente", "saldo": 1000}]})
        ruta = os.path.join(self.dir, "x.xlsx"); excel_santander(ruta, FILAS)
        with open(ruta, "rb") as fh: b64 = base64.b64encode(fh.read()).decode()
        r = self.api("/api/importar/subir", {"nombre": "otro.xlsx", "tipo": "banco", "contenido": b64, "previa": True})
        self.assertTrue(self.api("/api/importar/descartar", {"archivo": r["archivo"]})["ok"])
        self.assertEqual(self.app.datos()["info"]["archivos"], [])

    def test_descartar_quita_el_de_su_carpeta_aunque_haya_otro_igual_y_no_anula_deshacer(self):
        # Dos «movimientos.csv», uno en Banco y otro en Inversión: quitar el de Inversión no puede borrar el extracto del banco
        self.api("/api/bienvenida", {"cuentas": [{"nombre": "Nómina", "tipo": "corriente", "saldo": 1000}]})
        c = self.app.carpeta
        for d in (c.banco, c.inversion):
            with open(os.path.join(d, "movimientos.csv"), "w", encoding="utf-8") as fh: fh.write("Col A;Col B\nuno;dos\n")
        r = self.api("/api/importar/carpeta", {"previa": True})
        self.assertEqual(sorted(x["carpeta"] for x in r["resultados"]), ["banco", "inversion"])   # cada tarjeta sabe de dónde es
        foto = self.app.deshacer = object(); self.app.deshacer_que = "algo"
        self.assertTrue(self.api("/api/importar/descartar", {"archivo": "movimientos.csv", "carpeta": "inversion"})["ok"])
        self.assertIs(self.app.deshacer, foto)   # no toca la base: el «Deshacer» de antes sigue ahí
        self.assertEqual(self.app.datos()["info"]["archivos"], [{"nombre": "movimientos.csv", "tipo": "banco"}])
        self.assertFalse(self.api("/api/importar/descartar", {"archivo": "movimientos.csv", "carpeta": "inversion"})["ok"])

    def test_simular_deshace_aunque_falle(self):
        alm = self.app.alm
        with alm.simular(): alm.guardar("cuenta", {"nombre": "Fantasma", "tipo": "corriente"})
        self.assertEqual(alm.todos("cuenta"), [])
        with self.assertRaises(ValueError):
            with alm.simular(): alm.guardar("cuenta", {"nombre": "Otra", "tipo": "corriente"}); raise ValueError("fallo")
        self.assertEqual(alm.todos("cuenta"), [])
        alm.guardar("cuenta", {"nombre": "Real", "tipo": "corriente"})   # y la base sigue funcionando
        self.assertEqual([c["nombre"] for c in alm.todos("cuenta")], ["Real"])

    def test_plantilla_de_excel_tiene_desplegable_y_se_importa_con_su_categoria(self):
        import io, openpyxl
        self.api("/api/bienvenida", {"cuentas": [{"nombre": "Nómina", "tipo": "corriente", "saldo": 1000}]})
        r = self.api("/api/plantilla")
        self.assertTrue(r["ok"]); self.assertTrue(r["nombre"].endswith(".xlsx"))
        wb = openpyxl.load_workbook(io.BytesIO(base64.b64decode(r["contenido"])))
        self.assertEqual(wb.sheetnames[0], "Movimientos")
        self.assertEqual([c.value for c in wb["Movimientos"][1]], ["Fecha", "Concepto", "Importe", "Categoría"])
        lista = [c[0].value for c in wb["Listas"].iter_rows(min_row=2)]
        self.assertEqual(set(lista), {c["nombre"] for c in self.app.alm.todos("categoria")})
        validaciones = {v.type for v in wb["Movimientos"].data_validations.dataValidation}
        self.assertEqual(validaciones, {"list", "date", "decimal"})
        # La rellena como lo haría el usuario y la importa: la categoría elegida manda (aunque ninguna regla conozca el comercio)
        ws = wb["Movimientos"]
        for fila in [(datetime.datetime(2026, 9, 3), "Bar de la esquina", -12.5, "Ocio"), (datetime.datetime(2026, 9, 4), "Regalo de la abuela", 50, "Otros ingresos"),
                     (datetime.datetime(2026, 9, 5), "Cosa rara xyz", -8, None), (datetime.datetime(2026, 9, 6), "Devolución del cine", 9, "Ocio"),
                     (datetime.datetime(2026, 9, 7), "Gasto en categoría de ingreso", -5, "Nómina"), (datetime.datetime(2026, 9, 8), "Categoría inventada", -7, "No existe")]:
            ws.append(list(fila))
        ruta = os.path.join(self.dir, "plantilla.xlsx"); wb.save(ruta)
        with open(ruta, "rb") as fh: b64 = base64.b64encode(fh.read()).decode()
        r = self.api("/api/importar/subir", {"nombre": "plantilla.xlsx", "tipo": "banco", "contenido": b64, "cuenta": "Nómina"})
        if r.get("necesita") == "cuenta":
            r = self.api("/api/importar/reintentar", {"archivo": r["archivo"], "tipo": "banco", "cuenta": "Nómina", "perfil": r["perfil"]})
        self.assertTrue(r["ok"], r); self.assertEqual(r["perfil"], "Plantilla de FinanceBuddy")
        movs = {m["concepto"]: m for m in self.app.alm.todos("movimiento")}
        bar = movs["Bar De La Esquina"] if "Bar De La Esquina" in movs else next(m for m in movs.values() if "esquina" in m["concepto"].lower())
        self.assertEqual((bar["clase"], bar["categoria"], bar["importe"]), ("gasto", "Ocio", 12.5))
        regalo = next(m for m in movs.values() if "abuela" in m["concepto"].lower())
        self.assertEqual((regalo["clase"], regalo["categoria"]), ("ingreso", "Otros ingresos"))
        dev = next(m for m in movs.values() if m["fecha"] == "2026-09-06")
        self.assertEqual((dev["clase"], dev["categoria"]), ("reembolso", "Ocio"))   # positivo en categoría de gasto = te devuelven
        # Sin categoría, en una de ingreso con signo de gasto o inventada: lo decide el resto (reglas) y, si no sabe, queda por revisar
        self.assertEqual(len(self.app.alm.todos("pendiente")), 3)

    def test_reparto_objetivo_suma_100_y_se_puede_quitar(self):
        ids = [self.api("/api/guardar", {"tipo": "activo", "datos": {"nombre": n, "clase": "fondo", "ter": 0.2}})["id"] for n in ("A", "B", "C")]
        r = self.api("/api/objetivos", {"objetivos": {str(ids[0]): "60", str(ids[1]): "40,0", str(ids[2]): ""}})
        self.assertTrue(r["ok"], r)
        act = {x["nombre"]: x for x in self.app.alm.todos("activo")}
        self.assertEqual((act["A"]["objetivo"], act["B"]["objetivo"], act["C"].get("objetivo")), (60, 40, None))
        self.assertEqual(act["A"]["ter"], 0.2)  # el resto del activo no se toca
        with self.assertRaises(ValueError): self.api("/api/objetivos", {"objetivos": {str(ids[0]): "60", str(ids[1]): "30"}})
        with self.assertRaises(ValueError): self.api("/api/objetivos", {"objetivos": {str(ids[0]): "150"}})
        self.assertEqual({x["nombre"]: x.get("objetivo") for x in self.app.alm.todos("activo")}, {"A": 60, "B": 40, "C": None})  # lo rechazado no cambia nada
        self.api("/api/objetivos", {"objetivos": {}})
        self.assertTrue(all("objetivo" not in x for x in self.app.alm.todos("activo")))

    def test_activo_largo_plazo(self):
        r = self.api("/api/guardar", {"tipo": "activo", "datos": {"nombre": "Fondo A", "clase": "fondo"}})
        self.assertTrue(r["ok"], r)
        self.api("/api/guardar", {"tipo": "activo", "datos": {"nombre": "Colchón", "clase": "fondo", "largo_plazo": False}})
        A = {a["nombre"]: a for a in self.app.datos()["registros"]["activo"]}
        self.assertTrue(A["Fondo A"]["largo_plazo"])        # si falta, vale sí
        self.assertFalse(A["Colchón"]["largo_plazo"])

    def test_flujo_completo(self):
        self.assertEqual(self.app.datos()["registros"]["cuenta"], [])
        self.api("/api/bienvenida", {"cuentas": [{"nombre": "Nómina", "tipo": "corriente", "saldo": 1000}, {"nombre": "Ahorro", "tipo": "ahorro", "saldo": "2.000,50"}],
                                     "limite": 500, "fondo_meses": 3, "recurrentes": [{"nombre": "Alquiler", "clase": "gasto", "categoria": "Vivienda", "importe": 600, "dia": 1}]})
        D = self.app.datos()
        self.assertEqual([c["nombre"] for c in D["registros"]["cuenta"]], ["Nómina", "Ahorro"])
        self.assertEqual(D["registros"]["patrimonio"][0]["saldos"], {"Nómina": 1000.0, "Ahorro": 2000.5})
        self.assertEqual(D["config"]["limite_variable"], 500)
        self.assertEqual(D["registros"]["objetivo"][0]["cuenta"], "Ahorro")
        # Subir el extracto: la primera vez pregunta la cuenta
        ruta = os.path.join(self.dir, "x.xlsx"); excel_santander(ruta, FILAS)
        with open(ruta, "rb") as fh: b64 = base64.b64encode(fh.read()).decode()
        r = self.api("/api/importar/subir", {"nombre": "movimientos.xlsx", "tipo": "banco", "contenido": b64})
        self.assertEqual(r["necesita"], "cuenta")
        r = self.api("/api/importar/reintentar", {"archivo": r["archivo"], "tipo": "banco", "cuenta": "Nómina", "perfil": r["perfil"]})
        self.assertTrue(r["ok"], r)
        self.assertEqual(len(self.app.datos()["pendientes"]), 3)
        for p in self.app.datos()["pendientes"]:
            self.api("/api/resolver", {"id": p["id"], "accion": "guardar", "clase": "gasto" if p["fila"]["importe"] < 0 else "ingreso",
                                       "categoria": "Hogar" if p["fila"]["importe"] < 0 else "Otros ingresos"})
        self.assertEqual(self.app.datos()["pendientes"], [])
        # Cierre
        r = self.api("/api/cierre", {"fecha": "2026-09-30", "mes": "2026-09", "saldos": {"Nómina": "2542,30", "Ahorro": 2200.5}, "notas": "ok"})
        self.assertTrue(r["ok"])
        D = self.app.datos()
        self.assertEqual(D["registros"]["cierre"][0]["mes"], "2026-09")
        self.assertEqual(D["registros"]["patrimonio"][-1]["saldos"]["Nómina"], 2542.3)
        # Editar y borrar
        r = self.api("/api/guardar", {"tipo": "categoria", "datos": {"nombre": "Mascotas 2", "grupo": "variable"}})
        self.api("/api/borrar", {"tipo": "categoria", "id": r["id"]})
        with self.assertRaises(ValueError): self.api("/api/guardar", {"tipo": "pendiente", "datos": {}})
        with self.assertRaises(ValueError): self.api("/api/vaciar", {"confirmar": "no"})
        self.api("/api/vaciar", {"confirmar": "BORRAR"})
        self.assertEqual(self.app.datos()["registros"]["movimiento"], [])
        self.assertTrue(any("antes de vaciar" in n for n in self.app.copias()))

    def test_subida_detecta_el_tipo(self):
        self.api("/api/bienvenida", {"cuentas": [{"nombre": "Nómina", "tipo": "corriente", "saldo": 1000}]})
        ruta = os.path.join(self.dir, "x.xlsx"); excel_santander(ruta, FILAS)
        with open(ruta, "rb") as fh: b64 = base64.b64encode(fh.read()).decode()
        r = self.api("/api/importar/subir", {"nombre": "extracto.xlsx", "tipo": None, "contenido": b64})
        self.assertEqual((r.get("necesita"), r.get("tipo")), ("cuenta", "banco"))  # Santander reconocido sin decirle el tipo
        r = self.api("/api/importar/reintentar", {"archivo": r["archivo"], "tipo": r["tipo"], "cuenta": "Nómina", "perfil": r["perfil"]})
        self.assertTrue(r["ok"], r)
        P = self.app.datos()["pendientes"]
        self.assertTrue(P and all("sugerencia" in p for p in P if p["fila"]["clase"] != "transferencia"))

    def test_config_de_apariencia(self):
        self.api("/api/config", {"acento": "verde", "inicio": ["gasto", "semana", "<script>"]})
        c = self.app.datos()["config"]
        self.assertEqual((c["acento"], c["inicio"]), ("verde", ["gasto", "semana"]))
        self.api("/api/config", {"acento": "url(x)"})
        self.assertEqual(self.app.datos()["config"]["acento"], "violeta")

    def test_config_del_companero(self):
        for valor, esperado in (("no", "no"), ("si", "si"), ("desconocido", "si"), (None, "si")):
            self.api("/api/config", {"mascota": valor})
            self.assertEqual(self.app.datos()["config"]["mascota"], esperado)
        for valor, esperado in (("  Bruma  ", "Bruma"), ("abcdefghijklmnopq", "abcdefghijklmnop"), ("", ""), (None, "")):
            self.api("/api/config", {"mascota_nombre": valor})
            self.assertEqual(self.app.datos()["config"]["mascota_nombre"], esperado)

    def test_registros_por_pagina_acotado(self):
        for dado, esperado in ((25, 25), (5, 10), (500, 200), ("abc", 40)):
            self.api("/api/config", {"por_pagina": dado})
            self.assertEqual(self.app.datos()["config"]["por_pagina"], esperado)

    def test_meta_de_ahorro_es_un_numero_no_negativo_y_no_toca_el_limite(self):
        self.api("/api/config", {"limite_variable": 600})
        for dado, esperado in ((400, 400), ("250,5", 250.5), (-50, 0), ("", 0)):
            self.api("/api/config", {"meta_ahorro": dado})
            self.assertEqual(self.app.datos()["config"]["meta_ahorro"], esperado, dado)
        self.assertEqual(self.app.datos()["config"]["limite_variable"], 600)  # la meta solo propone: el límite lo cambia el usuario

    def test_quitar_a_mano_el_gasto_de_un_bizum_no_se_vuelve_a_enlazar(self):
        from financebuddy import bizums
        g = self.api("/api/guardar", {"tipo": "movimiento", "datos": {"fecha": "2026-09-10", "clase": "gasto", "categoria": "Supermercado", "importe": 40, "concepto": "Super"}})["id"]
        b = self.api("/api/guardar", {"tipo": "movimiento", "datos": {"fecha": "2026-09-11", "clase": "reembolso", "categoria": "Supermercado", "importe": 20,
                                                                     "concepto": "Parte de Ana", "ext_texto": "Bizum de Ana"}})["id"]
        bizums.enlazar(self.app.alm)
        m = self.app.alm.obtener("movimiento", b)
        self.assertEqual(m.get("reembolsa"), g)
        m.pop("reembolsa"); self.api("/api/guardar", {"tipo": "movimiento", "id": b, "datos": m})  # el formulario guarda sin el enlace
        bizums.enlazar(self.app.alm)
        m = self.app.alm.obtener("movimiento", b)
        self.assertTrue(m.get("sin_gasto")); self.assertFalse(m.get("reembolsa"))
        m["reembolsa"] = g; self.api("/api/guardar", {"tipo": "movimiento", "id": b, "datos": m})  # volver a elegirlo lo desmarca
        self.assertFalse(self.app.alm.obtener("movimiento", b).get("sin_gasto"))

    def test_corregir_borrar_y_anotar_saldos_se_puede_deshacer(self):
        # Corregir un movimiento, borrarlo, cambiarle la categoría desde su ficha o anotar saldos deja «Deshacer», que lo repone
        self.api("/api/bienvenida", {"cuentas": [{"nombre": "Nómina", "tipo": "corriente", "saldo": 1000}]})
        g = self.api("/api/guardar", {"tipo": "movimiento", "datos": {"fecha": "2026-09-10", "clase": "gasto", "categoria": "Supermercado", "importe": 40, "concepto": "Super", "cuenta": "Nómina"}})
        self.assertFalse(g.get("deshacer"))  # apuntar uno nuevo no (se borra)
        m = self.app.alm.obtener("movimiento", g["id"])
        r = self.api("/api/guardar", {"tipo": "movimiento", "id": g["id"], "datos": {**m, "importe": 45}})
        self.assertTrue(r["deshacer"]); self.assertEqual(self.app.datos()["info"]["deshacer"], "Cambios en el movimiento")
        self.assertTrue(self.api("/api/deshacer")["ok"])
        self.assertEqual(self.app.alm.obtener("movimiento", g["id"])["importe"], 40)
        self.api("/api/recategorizar", {"id": g["id"], "categoria": "Ocio"})
        self.assertTrue(self.api("/api/deshacer")["ok"])
        self.assertEqual(self.app.alm.obtener("movimiento", g["id"])["categoria"], "Supermercado")
        self.assertTrue(self.api("/api/borrar", {"tipo": "movimiento", "id": g["id"]})["deshacer"])
        self.assertIsNone(self.app.alm.obtener("movimiento", g["id"]))
        self.assertTrue(self.api("/api/deshacer")["ok"])
        self.assertIsNotNone(self.app.alm.obtener("movimiento", g["id"]))
        antes = len(self.app.alm.todos("patrimonio"))
        self.assertTrue(self.api("/api/saldo_banco", {"fecha": "2026-09-30", "saldos": {"Nómina": 960}})["deshacer"])
        self.assertTrue(self.api("/api/deshacer")["ok"])
        self.assertEqual(len(self.app.alm.todos("patrimonio")), antes)

    def test_subida_rechaza_otros_formatos(self):
        r = self.api("/api/importar/subir", {"nombre": "virus.exe", "contenido": ""})
        self.assertFalse(r["ok"])
        r = self.api("/api/importar/subir", {"nombre": "..\\..\\x.csv", "tipo": "banco", "contenido": base64.b64encode(b"a;b\n").decode()})
        self.assertTrue(os.path.exists(os.path.join(self.app.carpeta.banco, "x.csv")) or not r["ok"])

class TestSeguridad(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.app = servidor.App(cls.dir)
        cls.srv = servidor.crear(cls.app, 8796)  # no 8797/8798: tandas.py los usa a la vez para las pantallas y los flujos
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close(); cls.app.alm.cerrar(); shutil.rmtree(cls.dir, ignore_errors=True)
    def pedir(self, metodo, ruta, token=None, host="127.0.0.1:8796", cuerpo=None):
        c = http.client.HTTPConnection("127.0.0.1", 8796, timeout=5)
        h = {"Host": host}
        if token: h["X-FB-Token"] = token
        c.request(metodo, ruta, body=json.dumps(cuerpo) if cuerpo is not None else None, headers=h)
        try:
            r = c.getresponse(); return r.status, r.read()
        finally: c.close()
    def test_sin_clave_no_hay_datos(self):
        self.assertEqual(self.pedir("GET", "/api/datos")[0], 403)
        self.assertEqual(self.pedir("POST", "/api/vaciar", cuerpo={"confirmar": "BORRAR"})[0], 403)
    def test_con_clave(self):
        self.assertEqual(self.pedir("GET", "/api/datos", self.app.token)[0], 200)
    def test_tras_un_post_sin_clave_la_siguiente_peticion_no_sale_rota(self):
        """B-150: con la clave vieja (la app reiniciada), el 403 dejaba el cuerpo sin leer en la conexión y la siguiente petición
        por ella llegaba con ese cuerpo delante («{"tipo":…}GET»): la página cargaba con un 501."""
        c = http.client.HTTPConnection("127.0.0.1", 8796, timeout=5)
        try:
            c.request("POST", "/api/borrar", body=json.dumps({"tipo": "recordatorio", "id": 1}), headers={"Host": "127.0.0.1:8796", "X-FB-Token": "vieja"})
            r = c.getresponse(); r.read()
            self.assertEqual(r.status, 403)
            self.assertEqual(r.getheader("Connection"), "close")  # el navegador no la vuelve a usar
            c.request("GET", "/", headers={"Host": "127.0.0.1:8796"})  # http.client abre otra conexión: la página sale entera
            r = c.getresponse(); b = r.read()
            self.assertEqual(r.status, 200); self.assertIn(self.app.token.encode(), b)
        finally: c.close()
    def test_estado_de_precios_se_consulta_por_post(self):
        # La página lo pide con POST (FB.api con cuerpo); por GET no existe. Un GET aquí dejó la actualización «sin acabar» para siempre.
        self.assertEqual(self.pedir("POST", "/api/precios/estado", self.app.token, cuerpo={})[0], 200)
        self.assertEqual(self.pedir("GET", "/api/precios/estado", self.app.token)[0], 404)
    def test_host_ajeno(self):
        self.assertEqual(self.pedir("GET", "/", host="malo.com")[0], 403)
        self.assertEqual(self.pedir("GET", "/api/datos", self.app.token, host="malo.com")[0], 403)
    def test_ruta_fuera_de_web(self):
        self.assertEqual(self.pedir("GET", "/web/../../servidor.py")[0], 404)
        self.assertEqual(self.pedir("GET", "/web/%2e%2e/%2e%2e/servidor.py")[0], 404)
        self.assertEqual(self.pedir("GET", "/web/..%5c..%5cservidor.py")[0], 404)

    def test_no_sirve_archivos_de_fuera_por_su_ruta_entera(self):
        """Una ruta absoluta dentro de /web/ servía CUALQUIER archivo del ordenador (incluida la base de datos) sin clave."""
        secreto = os.path.join(self.dir, "secreto.txt")
        with open(secreto, "w", encoding="utf-8") as fh: fh.write("esto no sale de aquí")
        for ruta in (secreto, secreto.replace("\\", "/"), self.app.carpeta.db):
            self.assertEqual(self.pedir("GET", "/web/" + urllib.parse.quote(ruta))[0], 404, ruta)
        self.assertEqual(self.pedir("GET", "/web/icono.svg")[0], 200)  # lo de la carpeta web sí se sirve
    def test_pagina(self):
        s, b = self.pedir("GET", "/")
        self.assertEqual(s, 200); self.assertIn(self.app.token.encode(), b)
    def test_todas_las_pantallas_se_cargan(self):
        """Un archivo de web/paneles que no esté en MODULOS no llega a la página (p. ej. «Mi año», anual.js)."""
        s, b = self.pedir("GET", "/paneles.js")
        self.assertEqual(s, 200)
        modulos = json.loads(b)["modulos"]
        carpeta = os.path.join(os.path.dirname(servidor.__file__), "web", "paneles")
        self.assertEqual(sorted(modulos), sorted(f[:-3] for f in os.listdir(carpeta) if f.endswith(".js")))
        self.assertLess(modulos.index("anual"), modulos.index("pantallas"))  # pantallas.js usa vistaAnual

if __name__ == "__main__":
    unittest.main()
