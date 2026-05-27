"""
Módulo backend del CVRP Solver — Ibagué, Tolima.

Contiene:
- Clases Cliente y Vehiculo (modelo de datos)
- Funciones de distancia (Haversine) y rotaciones 3D
- MapaUrbano: integración con OSMnx (calles reales de Ibagué)
- Mochila 3D: DP para maximizar paquetes por vehículo
- CVRPBacktracking: búsqueda exacta con poda (CVRP)
- GreedySolver: heurística del vecino más cercano
"""

import math
import csv
import random
import copy
from itertools import combinations


# ═══════════════════════════════════════════════════════════════════
#  MODELO DE DATOS
# ═══════════════════════════════════════════════════════════════════

class Cliente:
    """Punto de entrega con coordenadas geográficas y dimensiones de paquete."""
    def __init__(self, identificador, latitud, longitud, peso, dim_x, dim_y, dim_z, producto=""):
        self.id = identificador
        self.lat = float(latitud)
        self.lon = float(longitud)
        self.peso = float(peso)
        self.dim_x = float(dim_x)
        self.dim_y = float(dim_y)
        self.dim_z = float(dim_z)
        self.producto = producto
        self.osm_node = None  # ID del nodo OSM más cercano

    def __repr__(self):
        return self.id


class Vehiculo:
    """Vehículo de reparto con capacidad de peso y dimensiones tridimensionales."""
    def __init__(self, identificador, tipo, cap_peso, cap_dim_x, cap_dim_y, cap_dim_z):
        self.id = identificador
        self.tipo = tipo
        self.cap_peso = float(cap_peso)
        self.cap_dim_x = float(cap_dim_x)
        self.cap_dim_y = float(cap_dim_y)
        self.cap_dim_z = float(cap_dim_z)

    def __repr__(self):
        return self.id


# ═══════════════════════════════════════════════════════════════════
#  DISTANCIA GEOGRÁFICA (Haversine)
# ═══════════════════════════════════════════════════════════════════

def haversine(punto_a, punto_b):
    """Distancia en metros entre dos puntos (lat,lon) usando la fórmula de Haversine."""
    RADIO_TIERRA = 6_371_000
    delta_lat = math.radians(punto_b.lat - punto_a.lat)
    delta_lon = math.radians(punto_b.lon - punto_a.lon)
    seno_lat = math.sin(delta_lat / 2)
    seno_lon = math.sin(delta_lon / 2)
    cos_a = math.cos(math.radians(punto_a.lat))
    cos_b = math.cos(math.radians(punto_b.lat))
    angulo = seno_lat ** 2 + cos_a * cos_b * seno_lon ** 2
    return RADIO_TIERRA * 2 * math.atan2(math.sqrt(angulo), math.sqrt(1 - angulo))


# ═══════════════════════════════════════════════════════════════════
#  ROTACIONES 3D  —  verifica si un paquete cabe en un vehículo
# ═══════════════════════════════════════════════════════════════════

def generar_rotaciones(dim_x, dim_y, dim_z):
    """Genera las 6 permutaciones posibles de las 3 dimensiones del paquete."""
    return [
        (dim_x, dim_y, dim_z), (dim_x, dim_z, dim_y),
        (dim_y, dim_x, dim_z), (dim_y, dim_z, dim_x),
        (dim_z, dim_x, dim_y), (dim_z, dim_y, dim_x)
    ]


def mejor_rotacion(cliente, vehiculo):
    """
    Encuentra la rotación del paquete que minimiza el desperdicio volumétrico
    dentro del vehículo. Retorna (rx, ry, rz) o None si no cabe.
    """
    mejor_waste = float("inf")
    mejor_rotacion_encontrada = None
    for rotacion_x, rotacion_y, rotacion_z in generar_rotaciones(
            cliente.dim_x, cliente.dim_y, cliente.dim_z):
        if (rotacion_x <= vehiculo.cap_dim_x and
                rotacion_y <= vehiculo.cap_dim_y and
                rotacion_z <= vehiculo.cap_dim_z):
            waste = ((vehiculo.cap_dim_x - rotacion_x) *
                     (vehiculo.cap_dim_y - rotacion_y) *
                     (vehiculo.cap_dim_z - rotacion_z))
            if waste < mejor_waste:
                mejor_waste = waste
                mejor_rotacion_encontrada = (rotacion_x, rotacion_y, rotacion_z)
    return mejor_rotacion_encontrada


def cabe_en_vehiculo(cliente, vehiculo):
    """Retorna True si existe alguna rotación que permita al paquete caber."""
    return mejor_rotacion(cliente, vehiculo) is not None


# ═══════════════════════════════════════════════════════════════════
#  CARGA DE ARCHIVOS CSV
# ═══════════════════════════════════════════════════════════════════

def cargar_clientes(ruta_archivo):
    """Carga lista de Cliente desde clientes.csv (formato: id,lat,lon,peso,dim_x,dim_y,dim_z,producto)."""
    clientes = []
    with open(ruta_archivo, encoding="utf-8") as archivo:
        for fila in csv.DictReader(archivo):
            clientes.append(Cliente(
                fila["id"].strip(),
                fila["lat"], fila["lon"],
                fila["peso"],
                fila["dim_x"], fila["dim_y"], fila["dim_z"],
                fila.get("producto", "").strip()
            ))
    return clientes


def cargar_vehiculos(ruta_archivo):
    """Carga lista de Vehiculo desde vehiculos.csv (hasta 8 vehículos)."""
    vehiculos = []
    with open(ruta_archivo, encoding="utf-8") as archivo:
        for fila in csv.DictReader(archivo):
            vehiculos.append(Vehiculo(
                fila["id"].strip(),
                fila["tipo"].strip(),
                fila["cap_peso"],
                fila["cap_dim_x"], fila["cap_dim_y"], fila["cap_dim_z"]
            ))
    return vehiculos[:8]


def cargar_nodos(ruta_archivo):
    """Carga el depósito único desde nodos.csv (formato: id,lat,lon)."""
    with open(ruta_archivo, encoding="utf-8") as archivo:
        fila = next(csv.DictReader(archivo))
        return Cliente(fila["id"].strip(), fila["lat"], fila["lon"], 0, 0, 0, 0, "")


# ═══════════════════════════════════════════════════════════════════
#  GENERACIÓN ALEATORIA  (alrededor del centro de Ibagué)
# ═══════════════════════════════════════════════════════════════════

LAT_CENTRO_IBAGUE = 4.4389
LON_CENTRO_IBAGUE = -75.2322


def generar_aleatorio(cantidad_clientes, cantidad_vehiculos,
                       cap_peso, cap_x, cap_y, cap_z, semilla):
    """Genera datos aleatorios alrededor de Ibagué (útil para pruebas)."""
    random.seed(semilla)
    clientes = []
    for i in range(cantidad_clientes):
        clientes.append(Cliente(
            f"C{i+1}",
            LAT_CENTRO_IBAGUE + random.uniform(-0.045, 0.045),
            LON_CENTRO_IBAGUE + random.uniform(-0.045, 0.045),
            random.randint(5, 30),
            random.randint(10, 60),
            random.randint(10, 50),
            random.randint(10, 40),
            ""
        ))
    vehiculos = [Vehiculo(f"V{i+1}", "Genérico", cap_peso, cap_x, cap_y, cap_z)
                 for i in range(cantidad_vehiculos)]
    return clientes, vehiculos


# ═══════════════════════════════════════════════════════════════════
#  ORDENAMIENTO ESPACIAL  (Divide & Vencerás)
# ═══════════════════════════════════════════════════════════════════

def ordenar_por_angulo(clientes, deposito):
    """
    Ordena los clientes por ángulo polar respecto al depósito.
    Esto acelera el backtracking al explorar rutas espacialmente coherentes primero,
    lo que permite podar más temprano.
    """
    clientes.sort(key=lambda c: math.atan2(
        c.lat - deposito.lat, c.lon - deposito.lon))


# ═══════════════════════════════════════════════════════════════════
#  DP MOCHILA 3D  — Asignación óptima de paquetes a un vehículo
# ═══════════════════════════════════════════════════════════════════

def mochila_3d(paquetes, vehiculo):
    """
    Maximiza la cantidad de paquetes que caben en el vehículo.
    Cada paquete debe tener una rotación que quepa en las 3 dimensiones.
    La restricción acumulativa es solo el peso total.

    Retorna:
        (max_paquetes, [(cliente, (rx, ry, rz)), ...])
    """
    # Filtrar paquetes que tienen al menos una rotación que cabe
    elegibles = []
    for paquete in paquetes:
        rotacion = mejor_rotacion(paquete, vehiculo)
        if rotacion is not None:
            elegibles.append((paquete, rotacion))

    if not elegibles:
        return 0, []

    # DP 1D sobre el peso (las dimensiones ya se verificaron con mejor_rotacion)
    peso_maximo = int(vehiculo.cap_peso)
    dp = [0] * (peso_maximo + 1)
    for paquete, _ in elegibles:
        peso_paquete = int(paquete.peso)
        for peso_actual in range(peso_maximo, peso_paquete - 1, -1):
            candidato = dp[peso_actual - peso_paquete] + 1
            if candidato > dp[peso_actual]:
                dp[peso_actual] = candidato

    # Reconstruir la combinación ganadora (fuerza bruta porque n ≤ 20)
    maximo_valor = dp[peso_maximo]
    for cantidad_objetivo in range(maximo_valor, 0, -1):
        for combinacion in combinations(elegibles, cantidad_objetivo):
            if sum(paquete.peso for paquete, _ in combinacion) <= peso_maximo:
                return maximo_valor, list(combinacion)
    return maximo_valor, []


# ═══════════════════════════════════════════════════════════════════
#  CÁLCULO DE CARGA POR RUTA
#  Muestra qué lleva cada vehículo y las capacidades usadas
# ═══════════════════════════════════════════════════════════════════

def calcular_carga_por_ruta(vehiculo, clientes_en_ruta):
    """
    Para una ruta asignada a un vehículo, calcula:
    - Por cada cliente: peso, %peso, rotación usada, dimensión en cada eje
    - Totales: peso total, %peso total, dimensión máxima usada en cada eje

    Retorna:
        dict con:
            vehiculo_id: str
            tipo: str
            cap_peso: float
            cap_dim_x/y/z: float
            items: lista de dict con id, producto, peso, pct_peso, rotacion_str,
                   dim_x, dim_y, dim_z (valores rotados)
            peso_total: float
            pct_peso_total: float
            max_dim_x/y/z: float (la mayor dimensión usada en cada eje; 0 si no hay clientes)
    """
    if not clientes_en_ruta:
        return {
            "vehiculo_id": vehiculo.id,
            "tipo": vehiculo.tipo,
            "cap_peso": vehiculo.cap_peso,
            "cap_dim_x": vehiculo.cap_dim_x,
            "cap_dim_y": vehiculo.cap_dim_y,
            "cap_dim_z": vehiculo.cap_dim_z,
            "items": [],
            "peso_total": 0,
            "pct_peso_total": 0,
            "max_dim_x": 0,
            "max_dim_y": 0,
            "max_dim_z": 0,
        }

    items = []
    peso_total = 0
    max_dim_x = max_dim_y = max_dim_z = 0

    for cliente in clientes_en_ruta:
        rotacion = mejor_rotacion(cliente, vehiculo)
        if rotacion is None:
            continue
        rot_x, rot_y, rot_z = rotacion
        pct_peso = (cliente.peso / vehiculo.cap_peso) * 100
        items.append({
            "id": cliente.id,
            "producto": cliente.producto,
            "peso": cliente.peso,
            "pct_peso": pct_peso,
            "rotacion": f"{rot_x:.0f}x{rot_y:.0f}x{rot_z:.0f}",
            "dim_x": rot_x,
            "dim_y": rot_y,
            "dim_z": rot_z,
        })
        peso_total += cliente.peso
        max_dim_x = max(max_dim_x, rot_x)
        max_dim_y = max(max_dim_y, rot_y)
        max_dim_z = max(max_dim_z, rot_z)

    return {
        "vehiculo_id": vehiculo.id,
        "tipo": vehiculo.tipo,
        "cap_peso": vehiculo.cap_peso,
        "cap_dim_x": vehiculo.cap_dim_x,
        "cap_dim_y": vehiculo.cap_dim_y,
        "cap_dim_z": vehiculo.cap_dim_z,
        "items": items,
        "peso_total": peso_total,
        "pct_peso_total": (peso_total / vehiculo.cap_peso) * 100,
        "max_dim_x": max_dim_x,
        "max_dim_y": max_dim_y,
        "max_dim_z": max_dim_z,
    }


# ═══════════════════════════════════════════════════════════════════
#  MAPA URBANO  — integración con OSMnx (calles reales de Ibagué)
# ═══════════════════════════════════════════════════════════════════

class MapaUrbano:
    """
    Descarga y gestiona el grafo de calles de una ciudad mediante OSMnx.
    Proporciona distancias reales por calle y coordenadas de rutas.
    """

    def __init__(self, ciudad):
        self.ciudad = ciudad
        self.grafo_calles = None
        self.clientes = []
        self.deposito = None
        self.listo = False
        self.error = None
        self._cache_distancia = {}
        self._cache_camino = {}
        self._cache_completa = False

    @property
    def lista_para_uso(self):
        """Indica si el mapa está cargado y las distancias precomputadas."""
        return self.listo and self._cache_completa

    def cargar(self):
        """Descarga el grafo de calles desde OpenStreetMap (OSMnx)."""
        import osmnx as ox
        import networkx as nx
        try:
            self.grafo_calles = ox.graph_from_place(self.ciudad, network_type="drive")
            self.listo = True
        except Exception as error:
            self.error = str(error)
            self.listo = False

    def actualizar(self, clientes, deposito):
        """
        Asigna nodos OSM a los objetos y precomputa distancias y caminos.
        Debe llamarse después de cargar() y siempre que cambien los datos.
        """
        self.clientes = clientes
        self.deposito = deposito
        if not self.listo or self.grafo_calles is None:
            return
        self._asignar_nodos_osm()
        self._precomputar_distancias()

    def _asignar_nodos_osm(self):
        """Encuentra el nodo OSM más cercano a cada cliente y al depósito."""
        import osmnx as ox
        for cliente in self.clientes:
            cliente.osm_node = ox.nearest_nodes(
                self.grafo_calles, cliente.lon, cliente.lat)
        self.deposito.osm_node = ox.nearest_nodes(
            self.grafo_calles, self.deposito.lon, self.deposito.lat)

    def _precomputar_distancias(self):
        """
        Calcula y cachea la distancia más corta por calle y las coordenadas
        del camino entre cada par de puntos (depósito + clientes).
        """
        import networkx as nx
        self._cache_completa = False
        self._cache_distancia.clear()
        self._cache_camino.clear()

        todos_los_nodos = [self.deposito] + self.clientes
        cantidad = len(todos_los_nodos)

        for i in range(cantidad):
            for j in range(i + 1, cantidad):
                origen, destino = todos_los_nodos[i], todos_los_nodos[j]
                try:
                    camino = nx.shortest_path(
                        self.grafo_calles, origen.osm_node, destino.osm_node,
                        weight="length")
                    distancia_calles = sum(
                        self.grafo_calles.edges[nodo_u, nodo_v, 0].get("length", 1)
                        for nodo_u, nodo_v in zip(camino[:-1], camino[1:]))
                    coordenadas = [
                        (self.grafo_calles.nodes[nodo]["x"],
                         self.grafo_calles.nodes[nodo]["y"])
                        for nodo in camino]
                except Exception:
                    distancia_calles = haversine(origen, destino)
                    coordenadas = [(origen.lon, origen.lat),
                                   (destino.lon, destino.lat)]

                clave = (id(origen), id(destino))
                inversa = (id(destino), id(origen))
                self._cache_distancia[clave] = distancia_calles
                self._cache_distancia[inversa] = distancia_calles
                self._cache_camino[clave] = coordenadas
                self._cache_camino[inversa] = coordenadas[::-1]

        self._cache_completa = True

    def distancia(self, punto_a, punto_b):
        """
        Retorna la distancia precomputada (en metros) por calle entre dos puntos.
        Lanza RuntimeError si no se ha llamado a actualizar() primero.
        """
        clave = (id(punto_a), id(punto_b))
        if clave not in self._cache_distancia:
            raise RuntimeError(
                f"Distancia no precomputada entre {punto_a.id} y {punto_b.id}. "
                "Ejecute actualizar() primero."
            )
        return self._cache_distancia[clave]

    def obtener_camino(self, punto_a, punto_b):
        """
        Retorna la lista de coordenadas (lon, lat) del camino por calle.
        Si no está en caché, lo calcula bajo demanda.
        """
        clave = (id(punto_a), id(punto_b))
        if clave in self._cache_camino:
            return self._cache_camino[clave]
        import networkx as nx
        try:
            camino = nx.shortest_path(
                self.grafo_calles, punto_a.osm_node, punto_b.osm_node,
                weight="length")
            coordenadas = [
                (self.grafo_calles.nodes[nodo]["x"],
                 self.grafo_calles.nodes[nodo]["y"])
                for nodo in camino]
        except Exception:
            coordenadas = [(punto_a.lon, punto_a.lat),
                           (punto_b.lon, punto_b.lat)]
        inversa = (id(punto_b), id(punto_a))
        self._cache_camino[clave] = coordenadas
        self._cache_camino[inversa] = coordenadas[::-1]
        return coordenadas

    def a_geojson(self):
        """
        Serializa el grafo de calles como FeatureCollection GeoJSON.
        Cada arista es una LineString con coordenadas (lon, lat).
        """
        import networkx as nx
        features = []
        aristas_vistas = set()
        for nodo_u, nodo_v, llave in self.grafo_calles.edges(keys=True):
            if (nodo_u, nodo_v) in aristas_vistas:
                continue
            aristas_vistas.add((nodo_u, nodo_v))
            datos = self.grafo_calles[nodo_u][nodo_v][llave]
            if "geometry" in datos:
                xs, ys = datos["geometry"].xy
                coords = [[float(x), float(y)] for x, y in zip(xs, ys)]
            else:
                coords = [
                    [float(self.grafo_calles.nodes[nodo_u]["x"]),
                     float(self.grafo_calles.nodes[nodo_u]["y"])],
                    [float(self.grafo_calles.nodes[nodo_v]["x"]),
                     float(self.grafo_calles.nodes[nodo_v]["y"])]
                ]
            features.append({
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": coords},
                "properties": {}
            })
        return {"type": "FeatureCollection", "features": features}

    def ruta_a_geojson(self, punto_a, punto_b):
        """
        Retorna un Feature GeoJSON LineString con el camino por calle
        entre punto_a y punto_b.
        """
        coords = self.obtener_camino(punto_a, punto_b)
        coords_geo = [[float(lon), float(lat)] for lon, lat in coords]
        return {
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": coords_geo},
            "properties": {}
        }

    def rutas_a_geojson(self, rutas, colores=None, vehiculos=None):
        """
        Retorna un FeatureCollection GeoJSON con todas las rutas (polilíneas
        de colores), cada ruta como un Feature con property 'color' y 'vehiculo'.
        """
        if colores is None:
            colores = ["#e6194b", "#3cb44b", "#4363d8", "#f58231",
                       "#911eb4", "#42d4f4", "#f032e6", "#bfef45"]
        features = []
        for indice, ruta in enumerate(rutas):
            if not ruta:
                continue
            color = colores[indice % len(colores)]
            v_id = f"V{indice + 1}"
            v_tipo = ""
            if vehiculos and indice < len(vehiculos):
                v_tipo = vehiculos[indice].tipo
            etiqueta = f"{v_id} — {v_tipo}" if v_tipo else v_id
            puntos = [self.deposito] + ruta + [self.deposito]
            coords_completas = []
            for k in range(len(puntos) - 1):
                coords = self.obtener_camino(puntos[k], puntos[k + 1])
                coords_completas.extend(
                    [[float(lon), float(lat)] for lon, lat in coords])
            features.append({
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": coords_completas},
                "properties": {"color": color, "vehiculo": etiqueta}
            })
        return {"type": "FeatureCollection", "features": features}

    def dibujar(self, eje, rutas=None, colores=None):
        """
        Dibuja el grafo de calles + clientes + depósito + rutas sobre un
        eje de matplotlib.
        """
        eje.clear()
        if not self.listo or self.grafo_calles is None:
            eje.text(0.5, 0.5, "Mapa no disponible",
                     transform=eje.transAxes, ha="center", va="center", fontsize=12)
            return

        # Dibujar aristas del grafo (calles)
        aristas_unicas = set()
        for nodo_u, nodo_v, llave in self.grafo_calles.edges(keys=True):
            if (nodo_u, nodo_v) not in aristas_unicas:
                aristas_unicas.add((nodo_u, nodo_v))
                datos_arista = self.grafo_calles[nodo_u][nodo_v][llave]
                if "geometry" in datos_arista:
                    xs, ys = datos_arista["geometry"].xy
                    eje.plot(xs, ys, "#cccccc", linewidth=0.3, alpha=0.6, zorder=1)
                else:
                    eje.plot([self.grafo_calles.nodes[nodo_u]["x"],
                              self.grafo_calles.nodes[nodo_v]["x"]],
                             [self.grafo_calles.nodes[nodo_u]["y"],
                              self.grafo_calles.nodes[nodo_v]["y"]],
                             "#cccccc", linewidth=0.3, alpha=0.6, zorder=1)

        # Depósito (cuadrado rojo)
        if self.deposito:
            eje.scatter(self.deposito.lon, self.deposito.lat,
                        c="#d32f2f", s=130, marker="s",
                        edgecolors="#b71c1c", linewidths=2, zorder=5)
            eje.annotate(self.deposito.id,
                         (self.deposito.lon, self.deposito.lat),
                         fontsize=8, weight="bold", color="#d32f2f",
                         ha="center", va="bottom",
                         xytext=(0, 8), textcoords="offset points", zorder=6)

        # Clientes (círculos azules)
        if self.clientes:
            latitudes = [cliente.lat for cliente in self.clientes]
            longitudes = [cliente.lon for cliente in self.clientes]
            eje.scatter(longitudes, latitudes, c="#81d4fa", s=35,
                        edgecolors="#333", linewidths=0.5, zorder=5)
            for cliente in self.clientes:
                eje.annotate(cliente.id, (cliente.lon, cliente.lat),
                             fontsize=5.5, ha="center", va="bottom",
                             xytext=(0, 4), textcoords="offset points", zorder=6)

        # Rutas (líneas de colores sobre calles)
        if rutas and colores:
            for indice_ruta, ruta in enumerate(rutas):
                color = colores[indice_ruta % len(colores)]
                puntos = [self.deposito] + ruta + [self.deposito]
                for k in range(len(puntos) - 1):
                    coordenadas = self.obtener_camino(puntos[k], puntos[k + 1])
                    eje.plot([c[0] for c in coordenadas],
                             [c[1] for c in coordenadas],
                             color=color, linewidth=2.5, zorder=4)
                if ruta:
                    punto_medio = ruta[len(ruta) // 2]
                    eje.annotate(f"V{indice_ruta + 1}",
                                 (punto_medio.lon, punto_medio.lat),
                                 fontsize=7.5, weight="bold", color=color,
                                 ha="center", va="center",
                                 bbox=dict(boxstyle="round,pad=0.15",
                                           facecolor="white", edgecolor=color,
                                           alpha=0.85),
                                 zorder=7)

        eje.set_title(f"Mapa Urbano — {self.ciudad}", fontsize=10, weight="bold")
        eje.set_xlabel("Longitud")
        eje.set_ylabel("Latitud")
        eje.margins(0.04)


# ═══════════════════════════════════════════════════════════════════
#  BACKTRACKING + PODA  — solución exacta para CVRP
# ═══════════════════════════════════════════════════════════════════

class CVRPBacktracking:
    """
    Resuelve el CVRP (Capacitated Vehicle Routing Problem) mediante
    backtracking con podas:
      1. Poda por capacidad de peso
      2. Poda por dimensión 3D (cabe_en_vehiculo)
      3. Poda por distancia parcial >= mejor distancia encontrada
      4. Poda por cota inferior (LB): distancia mínima a cualquier cliente restante

    El orden de exploración es por ángulo polar (Divide & Vencerás) para
    encontrar buenas soluciones temprano y podar más.
    """

    def __init__(self, clientes, vehiculos, deposito, funcion_distancia=None):
        self.clientes = clientes[:]
        self.vehiculos = vehiculos[:8]
        self.deposito = deposito
        self.cantidad_clientes = len(clientes)
        self.cantidad_vehiculos = len(vehiculos)
        self.funcion_distancia = funcion_distancia or haversine
        self.llamadas = 0          # contador de nodos explorados
        self.podas_distancia = 0   # podas por distancia parcial
        self.podas_cota = 0        # podas por cota inferior
        self.max_llamadas = 2_000_000
        self._cache_distancias = {}  # caché local del solver

    def _distancia_cache(self, origen, destino):
        """Distancia con caché local (evita recalcular en el mismo solver)."""
        clave = (id(origen), id(destino))
        try:
            return self._cache_distancias[clave]
        except KeyError:
            distancia = self.funcion_distancia(origen, destino)
            self._cache_distancias[clave] = distancia
            return distancia

    def _cota_inferior(self, clientes_pendientes, ultimo_visitado):
        """
        Cota inferior simple: la distancia mínima desde el último visitado
        a cualquier cliente pendiente. Si ya supera la mejor distancia, se poda.
        """
        if not clientes_pendientes:
            return 0
        return min(self._distancia_cache(ultimo_visitado, cliente)
                   for cliente in clientes_pendientes)

    def resolver(self):
        """
        Ejecuta la búsqueda. Usa la solución voraz como cota superior inicial.
        Retorna (rutas, distancia_total).
        """
        # Ordenar por ángulo para exploración espacialmente coherente
        ordenar_por_angulo(self.clientes, self.deposito)

        # Cota superior inicial: solución voraz
        solucion_voraz = GreedySolver(
            self.clientes, self.vehiculos, self.deposito, self.funcion_distancia)
        _, distancia_voraz = solucion_voraz.resolver()

        self.mejor_solucion = None
        self.mejor_distancia = (distancia_voraz if distancia_voraz < float("inf")
                                else float("inf"))
        self.llamadas = 0
        self.podas_distancia = 0
        self.podas_cota = 0
        self._cache_distancias.clear()

        self._backtrack(
            rutas_completas=[],
            clientes_pendientes=self.clientes[:],
            indice_vehiculo=0,
            ruta_actual=[],
            peso_acumulado=0,
            distancia_acumulada=0,
            ultimo_visitado=self.deposito
        )

        return self.mejor_solucion or [], self.mejor_distancia

    def _backtrack(self, rutas_completas, clientes_pendientes,
                   indice_vehiculo, ruta_actual, peso_acumulado,
                   distancia_acumulada, ultimo_visitado):
        """Exploración recursiva con podas."""
        self.llamadas += 1

        # ── Límite de llamadas (evita timeout en instancias grandes) ──
        if self.llamadas > self.max_llamadas:
            return

        # ── Poda por cota inferior ──
        if (distancia_acumulada +
                self._cota_inferior(clientes_pendientes, ultimo_visitado)
                >= self.mejor_distancia):
            self.podas_cota += 1
            return

        # ── Poda por distancia acumulada ──
        if distancia_acumulada >= self.mejor_distancia:
            self.podas_distancia += 1
            return

        # ── Caso base: todos los clientes asignados ──
        if not clientes_pendientes:
            distancia_total = (distancia_acumulada +
                               self._distancia_cache(ultimo_visitado, self.deposito))
            if distancia_total < self.mejor_distancia:
                solucion = (rutas_completas + [ruta_actual]
                            if ruta_actual else rutas_completas)
                self.mejor_solucion = copy.deepcopy(solucion)
                self.mejor_distancia = distancia_total
            return

        # ── No hay más vehículos disponibles ──
        if indice_vehiculo >= self.cantidad_vehiculos:
            self.podas_distancia += 1
            return

        vehiculo = self.vehiculos[indice_vehiculo]

        # ── Rama 1: agregar cliente factible a la ruta actual ──
        clientes_factibles = []
        for cliente in clientes_pendientes:
            if (peso_acumulado + cliente.peso <= vehiculo.cap_peso and
                    cabe_en_vehiculo(cliente, vehiculo)):
                clientes_factibles.append(cliente)

        # Ordenar por distancia (los más cercanos primero → mejor poda)
        clientes_factibles.sort(
            key=lambda cl: self._distancia_cache(ultimo_visitado, cl))

        for cliente in clientes_factibles:
            nueva_distancia = (distancia_acumulada +
                               self._distancia_cache(ultimo_visitado, cliente))
            if nueva_distancia < self.mejor_distancia:
                restantes = [p for p in clientes_pendientes if p is not cliente]
                self._backtrack(
                    rutas_completas, restantes, indice_vehiculo,
                    ruta_actual + [cliente],
                    peso_acumulado + cliente.peso,
                    nueva_distancia, cliente)

        # ── Rama 2: cerrar ruta actual y empezar siguiente vehículo ──
        if ruta_actual:
            distancia_retorno = (distancia_acumulada +
                                 self._distancia_cache(ultimo_visitado, self.deposito))
            if distancia_retorno < self.mejor_distancia:
                self._backtrack(
                    rutas_completas + [ruta_actual],
                    clientes_pendientes, indice_vehiculo + 1,
                    [], 0, distancia_retorno, self.deposito)
        else:
            self._backtrack(
                rutas_completas, clientes_pendientes, indice_vehiculo + 1,
                [], 0, distancia_acumulada, self.deposito)


# ═══════════════════════════════════════════════════════════════════
#  VORAZ (VECINO MÁS CERCANO)  — heurística constructiva
# ═══════════════════════════════════════════════════════════════════

class GreedySolver:
    """
    Heurística del vecino más cercano con restricciones de capacidad.
    Para cada vehículo: desde el depósito, va al cliente factible más cercano.
    Cuando no hay más clientes que quepan, vuelve al depósito y comienza el
    siguiente vehículo.
    """

    def __init__(self, clientes, vehiculos, deposito, funcion_distancia=None):
        self.clientes = clientes[:]
        self.vehiculos = vehiculos[:8]
        self.deposito = deposito
        self.funcion_distancia = funcion_distancia or haversine

    def resolver(self):
        """Construye rutas vorazmente. Retorna (rutas, distancia_total)."""
        clientes_restantes = list(self.clientes)
        rutas = []
        distancia_total = 0

        for vehiculo in self.vehiculos:
            if not clientes_restantes:
                break

            ruta = []
            peso_acumulado = 0.0
            posicion_actual = self.deposito

            while True:
                mejor_cliente = None
                mejor_distancia = float("inf")
                for cliente in clientes_restantes:
                    if (peso_acumulado + cliente.peso <= vehiculo.cap_peso and
                            cabe_en_vehiculo(cliente, vehiculo)):
                        distancia = self.funcion_distancia(posicion_actual, cliente)
                        if distancia < mejor_distancia:
                            mejor_distancia = distancia
                            mejor_cliente = cliente

                if mejor_cliente is None:
                    break  # no hay más clientes factibles para este vehículo

                ruta.append(mejor_cliente)
                distancia_total += mejor_distancia
                peso_acumulado += mejor_cliente.peso
                posicion_actual = mejor_cliente
                clientes_restantes.remove(mejor_cliente)

            if ruta:
                # Regresar al depósito
                distancia_total += self.funcion_distancia(
                    posicion_actual, self.deposito)
                rutas.append(ruta)

        return rutas, distancia_total
