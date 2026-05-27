"""
Servidor web CVRP Solver — Ibagué, Tolima.
"""

import os
import threading
import time

from flask import Flask, jsonify, request, render_template

from backend import (
    Cliente, Vehiculo, haversine,
    cargar_clientes, cargar_vehiculos, cargar_nodos,
    mochila_3d, calcular_carga_por_ruta,
    CVRPBacktracking, GreedySolver, MapaUrbano
)

DIRECTORIO_BASE = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__)

clientes = []
vehiculos = []
deposito = Cliente("Deposito", 4.4389, -75.2322, 0, 0, 0, 0, "")
mapa = None
mapa_cargando = False
modo_calles = True


def cargar_csvs_iniciales():
    global clientes, vehiculos, deposito
    for nombre, func, attr in [
        ("clientes.csv", cargar_clientes, "clientes"),
        ("vehiculos.csv", cargar_vehiculos, "vehiculos"),
        ("nodos.csv", cargar_nodos, "nodo"),
    ]:
        ruta = os.path.join(DIRECTORIO_BASE, nombre)
        if not os.path.exists(ruta):
            continue
        try:
            if attr == "nodo":
                deposito = func(ruta)
            elif attr == "clientes":
                clientes = func(ruta)
            elif attr == "vehiculos":
                vehiculos = func(ruta)
        except Exception:
            pass


def iniciar_carga_mapa():
    global mapa, mapa_cargando
    mapa_cargando = True
    hilo = threading.Thread(target=_hilo_carga_mapa, daemon=True)
    hilo.start()


def _hilo_carga_mapa():
    global mapa, mapa_cargando
    try:
        m = MapaUrbano("Ibagué, Tolima, Colombia")
        m.cargar()
        if m.listo:
            m.actualizar(clientes, deposito)
        mapa = m
    except Exception:
        mapa = None
    finally:
        mapa_cargando = False


def obtener_funcion_distancia():
    global modo_calles
    if modo_calles and mapa and mapa.lista_para_uso:
        return mapa.distancia
    return haversine


def _reconectar_mapa():
    global mapa
    if mapa and mapa.lista_para_uso:
        mapa.actualizar(clientes, deposito)


def _calcular_dp():
    resultado = []
    for v in vehiculos:
        valor, items = mochila_3d(clientes, v)
        detalle_items = []
        for c, (rx, ry, rz) in items:
            detalle_items.append({
                "id": c.id,
                "rotacion": f"{rx:.0f}x{ry:.0f}x{rz:.0f}"
            })
        resultado.append({
            "vehiculo": v.id,
            "cantidad": valor,
            "total": len(clientes),
            "items": detalle_items,
        })
    return resultado


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/estado")
def api_estado():
    return jsonify({
        "mapa_listo": mapa is not None and mapa.lista_para_uso if mapa else False,
        "mapa_cargando": mapa_cargando,
        "mapa_error": mapa.error if mapa and mapa.error else None,
        "modo_calles": modo_calles,
        "cantidad_clientes": len(clientes),
        "cantidad_vehiculos": len(vehiculos),
        "deposito": {
            "id": deposito.id,
            "lat": deposito.lat,
            "lon": deposito.lon
        },
        "vehiculos": [
            {
                "id": v.id,
                "tipo": v.tipo,
                "cap_peso": v.cap_peso,
                "cap_dim_x": v.cap_dim_x,
                "cap_dim_y": v.cap_dim_y,
                "cap_dim_z": v.cap_dim_z,
            }
            for v in vehiculos
        ]
    })


@app.route("/api/nodos")
def api_nodos():
    features = [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [deposito.lon, deposito.lat]},
            "properties": {"tipo": "deposito", "id": deposito.id}
        }
    ]
    for c in clientes:
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [c.lon, c.lat]},
            "properties": {
                "tipo": "cliente",
                "id": c.id,
                "producto": c.producto,
                "peso": c.peso,
                "dim_x": c.dim_x,
                "dim_y": c.dim_y,
                "dim_z": c.dim_z,
            }
        })
    return jsonify({"type": "FeatureCollection", "features": features})


@app.route("/api/mapa/geo")
def api_mapa_geo():
    global mapa
    if mapa and mapa.lista_para_uso:
        return jsonify(mapa.a_geojson())
    return jsonify({"type": "FeatureCollection", "features": []})


@app.route("/api/ejecutar/voraz", methods=["POST"])
def api_ejecutar_voraz():
    if not clientes or not vehiculos:
        return jsonify({"error": "No hay datos cargados"}), 400
    func_dist = obtener_funcion_distancia()
    inicio = time.time()
    solver = GreedySolver(clientes, vehiculos, deposito, func_dist)
    rutas, distancia = solver.resolver()
    duracion = time.time() - inicio

    rutas_geojson = None
    if mapa and mapa.lista_para_uso:
        rutas_geojson = mapa.rutas_a_geojson(rutas, vehiculos=vehiculos)

    dp = _calcular_dp()

    return jsonify({
        "algoritmo": "Voraz (Vecino Cercano)",
        "distancia": round(distancia, 1),
        "tiempo": round(duracion, 4),
        "rutas": [[c.id for c in r] for r in rutas],
        "cantidad_rutas": sum(1 for r in rutas if r),
        "cantidad_vehiculos": len(rutas),
        "rutas_geojson": rutas_geojson,
        "dp": dp,
    })


@app.route("/api/ejecutar/bt", methods=["POST"])
def api_ejecutar_bt():
    if not clientes or not vehiculos:
        return jsonify({"error": "No hay datos cargados"}), 400
    func_dist = obtener_funcion_distancia()
    inicio = time.time()
    solver = CVRPBacktracking(clientes, vehiculos, deposito, func_dist)
    rutas, distancia = solver.resolver()
    duracion = time.time() - inicio

    rutas_geojson = None
    if mapa and mapa.lista_para_uso:
        rutas_geojson = mapa.rutas_a_geojson(rutas, vehiculos=vehiculos)

    dp = _calcular_dp()

    return jsonify({
        "algoritmo": "Backtracking + Poda",
        "distancia": round(distancia, 1),
        "tiempo": round(duracion, 4),
        "rutas": [[c.id for c in r] for r in rutas],
        "cantidad_rutas": sum(1 for r in rutas if r),
        "cantidad_vehiculos": len(rutas),
        "llamadas": solver.llamadas,
        "podas_distancia": solver.podas_distancia,
        "podas_cota": solver.podas_cota,
        "rutas_geojson": rutas_geojson,
        "dp": dp,
    })


@app.route("/api/ejecutar/comparar", methods=["POST"])
def api_ejecutar_comparar():
    if not clientes or not vehiculos:
        return jsonify({"error": "No hay datos cargados"}), 400
    func_dist = obtener_funcion_distancia()

    inicio_g = time.time()
    solver_g = GreedySolver(clientes, vehiculos, deposito, func_dist)
    rutas_g, dist_g = solver_g.resolver()
    tiempo_g = round(time.time() - inicio_g, 4)

    inicio_bt = time.time()
    solver_bt = CVRPBacktracking(clientes, vehiculos, deposito, func_dist)
    rutas_bt, dist_bt = solver_bt.resolver()
    tiempo_bt = round(time.time() - inicio_bt, 4)

    mejora_voraz = "\u2014"
    mejora_bt = "\u2014"
    if dist_bt < dist_g:
        pct = (1 - dist_bt / dist_g) * 100
        mejora_bt = f"+{pct:.1f}%"
    elif dist_g < dist_bt:
        pct = (1 - dist_g / dist_bt) * 100
        mejora_voraz = f"+{pct:.1f}%"
    else:
        mejora_voraz = mejora_bt = "Empate"

    rutas_mejores = rutas_bt if dist_bt <= dist_g else rutas_g
    rutas_geojson = None
    if mapa and mapa.lista_para_uso:
        rutas_geojson = mapa.rutas_a_geojson(rutas_mejores, vehiculos=vehiculos)

    dp = _calcular_dp()

    return jsonify({
        "voraz": {
            "algoritmo": "Voraz (Vecino Cercano)",
            "distancia": round(dist_g, 1),
            "tiempo": tiempo_g,
            "rutas": [[c.id for c in r] for r in rutas_g],
            "cantidad_rutas": sum(1 for r in rutas_g if r),
            "mejora": mejora_voraz,
        },
        "backtracking": {
            "algoritmo": "Backtracking + Poda",
            "distancia": round(dist_bt, 1),
            "tiempo": tiempo_bt,
            "rutas": [[c.id for c in r] for r in rutas_bt],
            "cantidad_rutas": sum(1 for r in rutas_bt if r),
            "llamadas": solver_bt.llamadas,
            "podas_distancia": solver_bt.podas_distancia,
            "podas_cota": solver_bt.podas_cota,
            "mejora": mejora_bt,
        },
        "rutas_geojson": rutas_geojson,
        "dp": dp,
    })


@app.route("/api/detalle", methods=["POST"])
def api_detalle():
    data = request.get_json()
    if not data or "rutas" not in data:
        return jsonify({"error": "Body debe contener 'rutas'"}), 400

    rutas_ids = data["rutas"]
    mapa_ids = {c.id: c for c in clientes}
    detalles = []

    for idx, ids_ruta in enumerate(rutas_ids):
        vehiculo = vehiculos[idx] if idx < len(vehiculos) else None
        if vehiculo is None:
            detalles.append({"vehiculo_id": f"V{idx + 1}", "items": [], "error": "sin veh\u00edculo"})
            continue
        clientes_ruta = [mapa_ids[cid] for cid in ids_ruta if cid in mapa_ids]
        info = calcular_carga_por_ruta(vehiculo, clientes_ruta)
        detalles.append(info)

    return jsonify({"detalles": detalles})


@app.route("/api/modo", methods=["POST"])
def api_modo():
    global modo_calles
    data = request.get_json()
    if data and "calles" in data:
        modo_calles = bool(data["calles"])
    return jsonify({"modo_calles": modo_calles})


@app.route("/api/csv/clientes", methods=["POST"])
def api_csv_clientes():
    global clientes
    archivo = request.files.get("archivo")
    if not archivo:
        return jsonify({"error": "No se envi\u00f3 archivo"}), 400
    try:
        ruta = os.path.join(DIRECTORIO_BASE, "clientes.csv")
        archivo.save(ruta)
        clientes = cargar_clientes(ruta)
        _reconectar_mapa()
        return jsonify({"ok": True, "cantidad": len(clientes)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/csv/vehiculos", methods=["POST"])
def api_csv_vehiculos():
    global vehiculos
    archivo = request.files.get("archivo")
    if not archivo:
        return jsonify({"error": "No se envi\u00f3 archivo"}), 400
    try:
        ruta = os.path.join(DIRECTORIO_BASE, "vehiculos.csv")
        archivo.save(ruta)
        vehiculos = cargar_vehiculos(ruta)
        return jsonify({"ok": True, "cantidad": len(vehiculos)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/csv/nodos", methods=["POST"])
def api_csv_nodos():
    global deposito
    archivo = request.files.get("archivo")
    if not archivo:
        return jsonify({"error": "No se envi\u00f3 archivo"}), 400
    try:
        ruta = os.path.join(DIRECTORIO_BASE, "nodos.csv")
        archivo.save(ruta)
        deposito = cargar_nodos(ruta)
        _reconectar_mapa()
        return jsonify({"ok": True, "id": deposito.id})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    print("Cargando CSVs...")
    cargar_csvs_iniciales()
    print(f"  Clientes: {len(clientes)}")
    print(f"  Veh\u00edculos: {len(vehiculos)}")
    print(f"  Dep\u00f3sito: {deposito.id}")
    print("Iniciando carga del mapa de Ibagu\u00e9...")
    iniciar_carga_mapa()
    print("Servidor corriendo en http://127.0.0.1:5000")
    app.run(debug=True, use_reloader=False)
