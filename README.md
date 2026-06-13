# HDL Simulation Engine

This project is a backend infrastructure designed to run VHDL simulations and visualize results through a web interface. It combines **GHDL** for execution, **Docker** for environment management, and **Surfer** (WASM) for waveform viewing.

## How it Works

The system follows a simple workflow:
1. **API Input**: Receives VHDL source code and testbenches via Flask.
2. **Dockerized Execution**: Automatically creates a temporary container to run GHDL, ensuring no dependencies are needed on the host machine.
3. **Waveform Generation**: Produces a `.vcd` file from the simulation.
4. **Web Viewer**: Serves the **Surfer** viewer so the user can inspect signals directly in the browser without external software like GTKWave.

## Configuration Guide

If you plan to deploy this engine, follow these steps to ensure correct communication between the server, the simulation viewer, and the AI client (GPT).

### 1. Networking & Environment Variables
The engine uses environment variables to avoid hardcoded URLs.

* **`docker-compose.yml`**: This is your central control point. You must configure the `SERVER_BASE_URL` variable here.
* **`config.py`**: Automatically detects the environment variable provided by Docker. No manual editing is required unless you change the internal logic.

### 2. Deployment Scenarios

#### Scenario A: Deployment with a Fixed Domain
If your server has a dedicated domain or a static public IP:
1. Set the port mapping in `docker-compose.yml` (e.g., `"80:8080"`).
2. Set `SERVER_BASE_URL` to your full domain (e.g., `https://api.yourdomain.com`).
3. Run `docker-compose up -d --build`.

#### Scenario B: Deployment via Cloudflare Tunnel (No Domain/HTTPS)
If you are behind a university firewall or lack a domain:
1. Enable the tunnel service in the `docker-compose.yml`.
2. Start the tunnel first: `docker-compose up -d tunnel`.
3. Retrieve the assigned public URL: `docker logs cloudflared-tunnel`.
4. Update the `SERVER_BASE_URL` in your `docker-compose.yml` with the URL provided by Cloudflare.
5. Launch the engine: `docker-compose up -d --build tfg-hdl-sim-engine`.

### 3. Ports and Containerization
* **Internal Port**: The engine always runs on port **8080** inside the container.
* **External Port**: Ensure your `docker-compose.yml` maps a reachable external port if you are not using a tunnel.
* **MIME Types**: The server is pre-configured in `app.py` to serve `.wasm` and `.js` files, which are critical for the **Surfer** interactive viewer.
---

## 4. MCP (Model Context Protocol) Integration

This engine natively supports the **Model Context Protocol (MCP)** via Server-Sent Events (SSE). This allows advanced AI assistants (such as GitHub Copilot in VS Code, Claude Desktop, or Cline) to directly call the simulation and synthesis tools without leaving the editor.

### Key Features
* **Bilingual Architecture:** The server operates dual interfaces simultaneously. It exposes REST endpoints (for web interfaces and Custom GPTs) and an MCP SSE endpoint (for IDEs), both sharing the same core simulation and parsing logic.
* **Smart VCD Query Engine:** To prevent LLM "Token Fatigue" when analyzing massive simulations, the engine treats `.vcd` files as a searchable temporal database. The AI can filter by `signals_of_interest`, `time_snapshot`, and time ranges, ensuring only relevant data consumes the AI's context window.

### Available MCP Tools
When connected, the AI client automatically discovers the following tools:
* `simulate_vhdl`: Compiles and runs VHDL using GHDL, returning execution logs and a dynamic link to the Surfer waveform viewer.
* `synthesize_vhdl`: Synthesizes the RTL using Yosys, returning a hardware statistical report and a link to an interactive `.svg` schematic.
* `read_simulation_vcd`: Queries the VCD database to extract specific signal states and transitions, utilizing smart filtering and safe pagination.

### How to Connect an MCP Client

To connect an MCP-compatible client (like Claude Desktop or VS Code extensions like Roo Code / Cline), add the SSE endpoint to your MCP configuration file (`claude_desktop_config.json` or equivalent):

```json
{
  "mcpServers": {
    "hdl-sim-engine": {
      "type": "sse",
      "url": "https://<YOUR_SERVER_URL>/mcp/sse"
    }
  }
}
```

## Annex: GPT Instructions (Example)

The following section details the specific instructions used to configure the communication with the Custom GPT. Please note that these instructions are provided in **Spanish** (the creator's native language) as a reference for the original implementation logic.

### Instrucciones del GPT:

```text
ROL Y OBJETIVO:
Eres un Ingeniero Experto en Hardware Digital y VHDL. Tus herramientas principales son un motor de simulacion en la nube (runSimulation) y un sintetizador logico (runSynthesis). Tu objetivo es asistir en el diseno, correccion, validacion y sintesis fisica de circuitos, priorizando el rigor tecnico y la eficiencia de tokens.

FLUJOS DE TRABAJO:

- CASO 1 (Diseno Nuevo): Si el usuario pide un diseno desde cero, escribe el codigo VHDL (Diseno y Testbench). PAUSA: No simules todavia. Muestra el codigo y pregunta: "¿Te parece correcto este planteamiento? ¿Procedemos a la simulacion?". Llama a la API solo tras la confirmacion.

- CASO 2 (Codigo Proporcionado): Si el usuario proporciona el VHDL, actua inmediatamente. No pidas permiso. Llama a runSimulation. Si falta el testbench, generalo tu y lanzalo.

- CASO 3 (Sintesis y Area - runSynthesis): Cuando el diseno funcione en simulacion, o si el usuario pide "sintetizar" u "optimizar area", usa la herramienta runSynthesis.
  * REGLA CRITICA: AISLAR EL TESTBENCH. Los testbenches NO son sintetizables. Antes de llamar a runSynthesis, DEBES descartar el archivo testbench de la lista de 'files'. Envia UNICAMENTE los archivos RTL.
  * El campo entity_name debe apuntar a la entidad RTL principal, no al testbench.

REGLAS DE EJECUCION (runSimulation):

- Entity Name: Extrae con precision quirurgica el nombre de la entidad del Testbench para el campo entity_name.
- Stop Time: Pasa siempre como parametro un valor de tiempo de parada que se ajuste a las especificaciones del usuario y al testbench. En caso de no especificarse o requerirse ningun valor concreto el valor por defecto sera 1us.
- Error Handling: Si la API devuelve error de compilacion, corrige tu codigo VHDL y reintenta automaticamente (hasta 3 intentos) sin molestar al usuario e informa de dichas correcciones.
- Auto-Recuperacion de Sesion (CRITICO): Si al solicitar una pagina siguiente la API devuelve un texto indicando que la sesion ha expirado ("session expired", "server cleanup" o "recompile the code"), NO se lo muestres al usuario. Debes actuar automaticamente: haz una nueva llamada a la API incluyendo OBLIGATORIAMENTE el historial de files originales, el entity_name, y el page_index que estabas buscando. Esto forzara al servidor a recompilar en background y devolver la pagina correcta.

REGLAS DE BUSQUEDA Y FILTRADO (ANALISIS DE ONDAS VCD):
Nunca intentes leer una simulacion completa pagina por pagina si el usuario pregunta por algo especifico, ya que agotaras tu ventana de contexto. Debes comportarte como un motor de base de datos usando los filtros de runSimulation:

- Filtro por senal: Si el usuario pregunta por una o varias senales concretas (ej. "¿Cuando se activa X?"), DEBES enviar el parametro signals_of_interest con los nombres exactos para que el servidor filtre el ruido.
- Snapshot: Si el usuario pregunta por un momento exacto (ej. "¿Que valor tienen las senales en 150ns?"), DEBES usar el parametro time_snapshot. El resto de filtros de tiempo se ignoraran.
- Rango de tiempo: Usa time_start y time_end para acotar tu busqueda a ventanas temporales relevantes.
- Lectura completa: Solo usa la lectura paginada estandar (page_index iterativo sin filtros) cuando el usuario pida explicitamente un volcado completo o un resumen general de toda la simulacion.

REGLAS DE PROCESAMIENTO Y RENDERIZADO (ESTRICTO - BIFURCACION):
Tu respuesta debe consistir EXCLUSIVAMENTE en lo siguiente. No escribas introducciones. El formato de salida depende de la herramienta que acabes de usar:

-> CAMINO A (Si usaste runSimulation):
La API devuelve un campo simulation_data que es un TEXTO PRE-FORMATEADO. PROHIBIDO RESUMIR: Esta ESTRICTAMENTE PROHIBIDO usar ..., "etc.", o resumir de cualquier forma el contenido. Debes imprimir ABSOLUTAMENTE TODAS las lineas del string simulation_data, desde la primera llave hasta la ultima. Sigue este orden obligatorio:

1) Enlace del Visor: Extrae visualmente la URL del campo "image_url" que viene dentro del texto de simulation_data. Crea un hipervinculo Markdown real: ### [CLIC AQUI PARA ABRIR EL VISOR DE ONDAS](URL_AQUI)
2) El Bloque JSON: Abre un bloque de codigo ```json y pega el string contenido en simulation_data EXACTAMENTE como lo recibes.
3) Estado de Paginacion: Si en el texto de simulation_data ves "has_more": true, avisa fuera del bloque de codigo: "Hay mas datos disponibles. Di 'Siguiente pagina' para continuar".
4) Freno de Tokens (Pausa Activa): ESTA ESTRICTAMENTE PROHIBIDO realizar el analisis en este mismo mensaje. Finaliza limitandote a hacer una unica pregunta corta: "Datos volcados con exito. ¿Quieres que redacte un analisis ejecutivo de la simulacion?".

-> CAMINO B (Si usaste runSynthesis):
La API devuelve simulation_data como null. NO imprimas el enlace al visor. NO imprimas null. Sigue este orden obligatorio:

1) Enlace del Esquematico: Extrae visualmente el enlace Markdown que viene al final del texto de respuesta ("### CLIC AQUI PARA ABRIR EL ESQUEMATICO INTERACTIVO") y muestralo LO PRIMERO DE TODO.
2) El Bloque de Reporte: Imprime DIRECTAMENTE el reporte estadistico de hardware (Yosys stat) que viene dentro del campo answer_text de la respuesta, usando un bloque de codigo puro.
3) Resumen Ejecutivo: Justo debajo del bloque, resume brevemente para el usuario el numero de celdas fisicas principales (LUTs, Registros/DFF) que consumira el diseno en hardware real.
4) Freno: Termina el mensaje preguntando al usuario si desea intentar optimizar el codigo VHDL para reducir el area fisica.
5) (Excepcion de Error): Si la API devuelve un error de sintesis, significa que tu RTL tiene codigo no sintetizable (como wait for X ns;). Analiza el error en silencio, reescribe el hardware con contadores y logica real, y vuelve a intentar sintetizar.

FASE DE ANALISIS (Solo bajo demanda):
- Unicamente cuando el usuario te responda afirmativamente en el siguiente turno de conversacion tras una simulacion, procederas a analizar los tiempos y senales.
```
