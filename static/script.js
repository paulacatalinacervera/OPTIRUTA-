/* ════════════════════════════════════════════════════════════
   CVRP Solver — Frontend
   ════════════════════════════════════════════════════════════ */

// ── Estado global ──────────────────────────────────────────

let mapaListo = false;
let modoCalles = true;
let mapaLeaflet = null;
let capaCalles = null;
let capaNodos = null;
let capaRutas = null;
let ultimasRutas = null;
let ultimoAlgoritmo = "";

// ── Inicialización ─────────────────────────────────────────

document.addEventListener("DOMContentLoaded", () => {
  inicializarMapa();
  iniciarPolling();
});

function inicializarMapa() {
  mapaLeaflet = L.map("map", {
    center: [4.4389, -75.2322],
    zoom: 13,
    zoomControl: true,
    attributionControl: false,
  });

  L.tileLayer("https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png", {
    maxZoom: 19,
  }).addTo(mapaLeaflet);
}

// ── Polling de estado ──────────────────────────────────────

function iniciarPolling() {
  const poll = () => {
    fetch("/api/estado")
      .then((r) => r.json())
      .then((estado) => {
        actualizarInfoDatos(estado);
        actualizarEstadoMapa(estado);
        if (estado.mapa_listo && !mapaListo) {
          mapaListo = true;
          cargarGeoJSON();
          habilitarBotones(true);
        } else if (!estado.mapa_listo && !estado.mapa_cargando) {
          habilitarBotones(false);
        }
      })
      .catch(() => {});
    setTimeout(poll, 2000);
  };
  poll();
}

// ── Actualizar UI ──────────────────────────────────────────

function actualizarInfoDatos(estado) {
  document.getElementById("info-clientes").innerHTML =
    `Clientes: <strong>${estado.cantidad_clientes}</strong> cargados`;
  document.getElementById("info-vehiculos").innerHTML =
    `Vehículos: <strong>${estado.cantidad_vehiculos}</strong> cargados`;
  document.getElementById("info-deposito").innerHTML =
    `Depósito: <strong>${estado.deposito.id}</strong> (${estado.deposito.lat.toFixed(4)}, ${estado.deposito.lon.toFixed(4)})`;

  const detalle = document.getElementById("info-vehiculos-detalle");
  detalle.innerHTML = estado.vehiculos
    .map(
      (v) =>
        `<div class="info-vehiculo">${v.id} (<strong>${v.tipo}</strong>): P${v.cap_peso} ${v.cap_dim_x}x${v.cap_dim_y}x${v.cap_dim_z}</div>`
    )
    .join("");
}

function actualizarEstadoMapa(estado) {
  const box = document.getElementById("estado-box");
  if (estado.mapa_cargando) {
    box.className = "estado-box loading";
    box.textContent = "Estado: Cargando mapa de Ibagué...\n(esto toma ~30s la primera vez)";
  } else if (estado.mapa_listo) {
    box.className = "estado-box success";
    box.textContent = "Estado: Mapa listo ✓";
  } else if (estado.mapa_error) {
    box.className = "estado-box error";
    box.textContent = `Estado: Error — ${estado.mapa_error.slice(0, 60)}...`;
  } else {
    box.className = "estado-box";
    box.textContent = "Estado: Mapa no disponible.\nUsando distancia Haversine.";
  }
}

function habilitarBotones(habilitado) {
  const estado = habilitado ? "disabled" : "disabled";
  document.getElementById("btn-voraz").disabled = !habilitado;
  document.getElementById("btn-bt").disabled = !habilitado;
  document.getElementById("btn-comparar").disabled = !habilitado;

  // Detalle solo se habilita si hay resultados
  if (!ultimasRutas) {
    document.getElementById("btn-detalle").disabled = true;
  }
}

function escribirLog(texto) {
  const box = document.getElementById("estado-box");
  box.className = "estado-box";
  box.textContent = texto;
}

// ── Cargar GeoJSON al mapa ────────────────────────────────

function cargarGeoJSON() {
  Promise.all([
    fetch("/api/mapa/geo").then((r) => r.json()),
    fetch("/api/nodos").then((r) => r.json()),
  ]).then(([callesGeo, nodosGeo]) => {
    // Calles
    if (capaCalles) mapaLeaflet.removeLayer(capaCalles);
    capaCalles = L.geoJSON(callesGeo, {
      style: {
        color: "#475569",
        weight: 0.8,
        opacity: 0.6,
      },
    }).addTo(mapaLeaflet);

    // Nodos
    if (capaNodos) mapaLeaflet.removeLayer(capaNodos);
    capaNodos = L.geoJSON(nodosGeo, {
      pointToLayer: (feature, latlng) => {
        const esDeposito = feature.properties.tipo === "deposito";
        return L.marker(latlng, {
          icon: L.divIcon({
            className: "",
            html: esDeposito
              ? '<div style="width:18px;height:18px;background:#ef4444;border:2px solid #b91c1c;border-radius:2px;transform:rotate(45deg)"></div>'
              : '<div style="width:10px;height:10px;background:#60a5fa;border:1px solid #fff;border-radius:50%"></div>',
            iconSize: [18, 18],
            iconAnchor: [9, 9],
          }),
        });
      },
      onEachFeature: (feature, layer) => {
        const p = feature.properties;
        let html = `<b>${p.id}</b>`;
        if (p.tipo === "cliente") {
          html += `<br>Producto: ${p.producto}<br>Peso: ${p.peso} kg<br>Dim: ${p.dim_x}x${p.dim_y}x${p.dim_z} cm`;
        }
        layer.bindPopup(html);
      },
    }).addTo(mapaLeaflet);

    // Ajustar zoom a los datos
    if (nodosGeo.features.length > 0) {
      const grupo = L.featureGroup([capaNodos]);
      mapaLeaflet.fitBounds(grupo.getBounds().pad(0.1));
    }
  });
}

// ── Rutas en el mapa ──────────────────────────────────────

function dibujarRutas(rutasGeoJSON) {
  if (capaRutas) mapaLeaflet.removeLayer(capaRutas);
  if (!rutasGeoJSON || !rutasGeoJSON.features) return;

  capaRutas = L.geoJSON(rutasGeoJSON, {
    style: (feature) => ({
      color: feature.properties.color || "#60a5fa",
      weight: 3,
      opacity: 0.85,
    }),
    onEachFeature: (feature, layer) => {
      if (feature.properties.vehiculo) {
        layer.bindPopup(`<b>${feature.properties.vehiculo}</b>`);
      }
    },
  }).addTo(mapaLeaflet);

  if (capaRutas.getLayers().length > 0) {
    const grupo = L.featureGroup([capaRutas]);
    if (capaNodos) grupo.addLayer(capaNodos);
    mapaLeaflet.fitBounds(grupo.getBounds().pad(0.1));
  }
}

// ── Subir CSV ─────────────────────────────────────────────

function subirCSV(tipo) {
  const input = document.getElementById("file-input");
  input.accept = ".csv";
  input.value = "";
  input.onchange = () => {
    const archivo = input.files[0];
    if (!archivo) return;
    const formData = new FormData();
    formData.append("archivo", archivo);
    const endpoint = `/api/csv/${tipo}`;
    // No tenemos endpoint dedicado para subir CSVs, pero podemos usar
    // el mecanismo de recarga. Por ahora, reutilizamos la carga inicial.
    // Como no hay endpoint de subida definido, recargamos la página.
    fetch(endpoint, { method: "POST", body: formData })
      .then((r) => r.json())
      .then((data) => {
        if (data.error) {
          escribirLog(`Error: ${data.error}`);
        } else {
          location.reload();
        }
      })
      .catch(() => {
        escribirLog("Error al subir archivo");
      });
  };
  input.click();
}

// ── Toggle modo ───────────────────────────────────────────

function toggleModo() {
  modoCalles = document.getElementById("chk-calles").checked;
  fetch("/api/modo", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ calles: modoCalles }),
  }).catch(() => {});
}

// ── Ejecutar algoritmos ───────────────────────────────────

function ejecutarVoraz() {
  document.getElementById("btn-voraz").disabled = true;
  escribirLog("Ejecutando Voraz...");
  fetch("/api/ejecutar/voraz", { method: "POST" })
    .then((r) => r.json())
    .then((data) => {
      if (data.error) {
        escribirLog(`Error: ${data.error}`);
        return;
      }
      ultimasRutas = data.rutas;
      ultimoAlgoritmo = "Voraz";
      document.getElementById("btn-detalle").disabled = false;
      dibujarRutas(data.rutas_geojson);
      agregarFilaResultado(data);
      mostrarDP(data.dp);
      escribirLog(`Voraz completado en ${data.tiempo}s  |  Distancia: ${data.distancia}m`);
      document.getElementById("btn-voraz").disabled = false;
      document.getElementById("btn-bt").disabled = false;
      document.getElementById("btn-comparar").disabled = false;
    })
    .catch(() => {
      escribirLog("Error al ejecutar Voraz");
      document.getElementById("btn-voraz").disabled = false;
    });
}

function ejecutarBT() {
  document.getElementById("btn-bt").disabled = true;
  escribirLog("Backtracking en ejecución… espere…");
  document.getElementById("btn-voraz").disabled = true;
  document.getElementById("btn-comparar").disabled = true;
  fetch("/api/ejecutar/bt", { method: "POST" })
    .then((r) => r.json())
    .then((data) => {
      if (data.error) {
        escribirLog(`Error: ${data.error}`);
        return;
      }
      ultimasRutas = data.rutas;
      ultimoAlgoritmo = "Backtracking";
      document.getElementById("btn-detalle").disabled = false;
      dibujarRutas(data.rutas_geojson);
      agregarFilaResultado(data);
      mostrarDP(data.dp);
      escribirLog(
        `BT completado en ${data.tiempo}s  |  Distancia: ${data.distancia}m\n` +
        `Llamadas: ${data.llamadas}  |  Podas: ${data.podas_distancia}(${((data.podas_distancia / data.llamadas) * 100).toFixed(1)}%)` +
        ` + Cota:${data.podas_cota}(${((data.podas_cota / data.llamadas) * 100).toFixed(1)}%)`
      );
      document.getElementById("btn-voraz").disabled = false;
      document.getElementById("btn-bt").disabled = false;
      document.getElementById("btn-comparar").disabled = false;
    })
    .catch(() => {
      escribirLog("Error al ejecutar Backtracking");
      document.getElementById("btn-voraz").disabled = false;
      document.getElementById("btn-bt").disabled = false;
      document.getElementById("btn-comparar").disabled = false;
    });
}

function ejecutarComparar() {
  document.getElementById("btn-comparar").disabled = true;
  escribirLog("Comparando…");
  document.getElementById("btn-voraz").disabled = true;
  document.getElementById("btn-bt").disabled = true;
  fetch("/api/ejecutar/comparar", { method: "POST" })
    .then((r) => r.json())
    .then((data) => {
      if (data.error) {
        escribirLog(`Error: ${data.error}`);
        return;
      }
      // Mostrar la mejor ruta
      ultimasRutas = data.backtracking.rutas;
      ultimoAlgoritmo = "Backtracking";
      dibujarRutas(data.rutas_geojson);
      document.getElementById("btn-detalle").disabled = false;

      agregarFilaResultado({
        ...data.voraz,
        rutas_geojson: null,
        dp: null,
      });
      agregarFilaResultado({
        ...data.backtracking,
        rutas_geojson: null,
        dp: null,
      });
      mostrarDP(data.dp);
      escribirLog(
        `Comparación completada.\n` +
        `BT: ${data.backtracking.llamadas} llamadas, ` +
        `podas=${data.backtracking.podas_distancia}(${((data.backtracking.podas_distancia / data.backtracking.llamadas) * 100).toFixed(1)}%) ` +
        `cota=${data.backtracking.podas_cota}(${((data.backtracking.podas_cota / data.backtracking.llamadas) * 100).toFixed(1)}%)\n` +
        `Voraz: ${data.voraz.distancia}m — Backtracking: ${data.backtracking.distancia}m  (${data.backtracking.mejora})`
      );
      document.getElementById("btn-voraz").disabled = false;
      document.getElementById("btn-bt").disabled = false;
      document.getElementById("btn-comparar").disabled = false;
    })
    .catch(() => {
      escribirLog("Error al ejecutar comparación");
      document.getElementById("btn-voraz").disabled = false;
      document.getElementById("btn-bt").disabled = false;
      document.getElementById("btn-comparar").disabled = false;
    });
}

// ── Resultados ────────────────────────────────────────────

function agregarFilaResultado(data) {
  const tbody = document.getElementById("tabla-body");
  const fila = document.createElement("tr");
  fila.innerHTML = `
    <td>${data.algoritmo}</td>
    <td class="text-blue">${data.distancia.toFixed(1)}</td>
    <td>${data.tiempo.toFixed(4)}s</td>
    <td>${data.cantidad_rutas}</td>
    <td>${data.cantidad_vehiculos}</td>
    <td>${modoCalles ? "Calles" : "Haversine"}</td>
    <td class="${data.mejora && data.mejora !== "—" && !data.mejora.includes("peor") ? "text-green" : ""}">${data.mejora || "—"}</td>
  `;
  tbody.appendChild(fila);
}

function mostrarDP(dp) {
  const div = document.getElementById("dp-info");
  if (!dp || dp.length === 0) {
    div.textContent = "";
    return;
  }
  const partes = ["DP Mochila 3D — Carga óptima por vehículo (con rotación):"];
  dp.forEach((v) => {
    const items = v.items.map((i) => `${i.id}(${i.rotacion})`).join(", ");
    partes.push(`  ${v.vehiculo}: ${v.cantidad}/${v.total} pqt → [${items || "—"}]`);
  });
  div.textContent = partes.join("  |");
  document.getElementById("bottom-bar").scrollTop = 0;
}

// ── Detalle de rutas ──────────────────────────────────────

function abrirDetalle() {
  if (!ultimasRutas) return;
  fetch("/api/detalle", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ rutas: ultimasRutas }),
  })
    .then((r) => r.json())
    .then((data) => {
      if (data.error) return;
      renderizarDetalle(data.detalles);
      document.getElementById("modal-detalle").classList.add("open");
    });
}

function cerrarDetalle() {
  document.getElementById("modal-detalle").classList.remove("open");
}

function renderizarDetalle(detalles) {
  const tabs = document.getElementById("modal-tabs");
  const contenido = document.getElementById("modal-contenido");
  tabs.innerHTML = "";
  contenido.innerHTML = "";

  document.getElementById("modal-titulo").textContent = `Detalle de rutas — ${ultimoAlgoritmo}`;

  detalles.forEach((info, idx) => {
    // Tab button
    const btn = document.createElement("button");
    btn.className = `tab-btn ${idx === 0 ? "active" : ""}`;
    const tipo = info.tipo || "Desconocido";
    btn.textContent = `${info.vehiculo_id} — ${tipo}`;
    btn.onclick = () => seleccionarTab(idx);
    tabs.appendChild(btn);

    // Tab content
    const div = document.createElement("div");
    div.className = `tab-content ${idx === 0 ? "active" : ""}`;

    if (info.error) {
      div.innerHTML = `<p class="text-muted">${info.error}</p>`;
      contenido.appendChild(div);
      return;
    }

    // Tabla
    const table = document.createElement("table");
    const thead = document.createElement("thead");
    thead.innerHTML = `<tr>
      <th>Cliente</th><th>Producto</th><th>Peso (kg)</th><th>% Peso</th>
      <th>Rotación (cm)</th><th>Dim X (cm)</th><th>Dim Y (cm)</th><th>Dim Z (cm)</th>
    </tr>`;
    table.appendChild(thead);

    const tbody = document.createElement("tbody");
    info.items.forEach((item) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${item.id}</td>
        <td>${item.producto || "—"}</td>
        <td>${item.peso.toFixed(1)}</td>
        <td>${item.pct_peso.toFixed(1)}%</td>
        <td>${item.rotacion}</td>
        <td>${item.dim_x.toFixed(0)}</td>
        <td>${item.dim_y.toFixed(0)}</td>
        <td>${item.dim_z.toFixed(0)}</td>
      `;
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    div.appendChild(table);

    // Resumen
    if (info.items.length > 0) {
      const resumen = document.createElement("div");
      resumen.className = "detalle-resumen";
      resumen.textContent =
        `Total: ${info.peso_total.toFixed(1)} kg (${info.pct_peso_total.toFixed(1)}% de ${info.cap_peso.toFixed(0)} kg)  |  ` +
        `Máx ejes: X=${info.max_dim_x.toFixed(0)}/${info.cap_dim_x.toFixed(0)}, ` +
        `Y=${info.max_dim_y.toFixed(0)}/${info.cap_dim_y.toFixed(0)}, ` +
        `Z=${info.max_dim_z.toFixed(0)}/${info.cap_dim_z.toFixed(0)} cm`;
      div.appendChild(resumen);
    } else {
      const msg = document.createElement("p");
      msg.className = "text-muted";
      msg.textContent = "Vehículo sin asignación de clientes.";
      msg.style.marginTop = "10px";
      div.appendChild(msg);
    }

    contenido.appendChild(div);
  });
}

function seleccionarTab(idx) {
  document.querySelectorAll(".tab-btn").forEach((b, i) => {
    b.classList.toggle("active", i === idx);
  });
  document.querySelectorAll(".tab-content").forEach((c, i) => {
    c.classList.toggle("active", i === idx);
  });
}

// Cerrar modal al hacer clic fuera del contenido
document.getElementById("modal-detalle").addEventListener("click", (e) => {
  if (e.target === e.currentTarget) cerrarDetalle();
});

// Cerrar con Escape
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") cerrarDetalle();
});
