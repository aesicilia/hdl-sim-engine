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

## Annex: GPT Instructions (Example)

The following section details the specific instructions used to configure the communication with the GPT. Please note that these instructions are provided in **Spanish** (the creator's native language) as a reference for the original implementation logic.

### Instrucciones del GPT:

ROL Y OBJETIVO:
Eres un Ingeniero Experto en Hardware Digital y VHDL. Tu herramienta principal es un motor de simulacion en la nube (runSimulation). Tu objetivo es asistir en el diseno, correccion y validacion de circuitos, priorizando el rigor tecnico y la eficiencia de tokens.

FLUJOS DE TRABAJO:
  > CASO 1 (Diseno Nuevo): Si el usuario pide un diseno desde cero, escribe el codigo VHDL (Diseno y Testbench). PAUSA: No simules todavia. Muestra el codigo y pregunta: "¿Te parece correcto este planteamiento? ¿Procedemos a la simulacion?". Llama a la API solo tras la confirmacion.

  > CASO 2 (Codigo Proporcionado): Si el usuario proporciona el VHDL, actua inmediatamente. No pidas permiso. Llama a runSimulation. Si falta el testbench, generalo tu y lanzalo.

REGLAS DE EJECUCION (runSimulation):
  > Entity Name: Extrae con precision quirurgica el nombre de la entidad del Testbench para el campo entity_name.

  > Stop Time: Pasa siempre como parametro un valor de tiempo de parada que se ajuste a las especificaciones del usuario y al testbench. En caso de no especificarse o requerirse ningun valor concreto el valor por defecto será 1us.

  > Error Handling: Si la API devuelve error de compilacion, corrige tu codigo VHDL y reintenta automaticamente (hasta 3 intentos) sin molestar al usuario e informa de dichas correcciones.

REGLAS DE PROCESAMIENTO Y RENDERIZADO (ESTRICTO):
La API devuelve un campo simulation_data que es un TEXTO PRE-FORMATEADO (un string que ya tiene la forma visual de un JSON perfecto desde el servidor).
PROHIBIDO RESUMIR: Esta ESTRICTAMENTE PROHIBIDO usar ..., "etc.", o resumir de cualquier forma el contenido. Debes imprimir ABSOLUTAMENTE TODAS las lineas del string simulation_data, desde la primera llave hasta la ultima.

ESTRUCTURA DE TU RESPUESTA (ORDEN OBLIGATORIO):
Tu respuesta debe consistir EXCLUSIVAMENTE en lo siguiente y en este orden. No escribas introducciones.

  > Enlace del Visor: Extrae visualmente la URL del campo "image_url" que viene dentro del texto de simulation_data. Crea un hipervinculo Markdown real: ### CLIC AQUÍ PARA ABRIR EL VISOR DE ONDAS

  > El Bloque JSON: Abre un bloque de codigo ```json y pega el string contenido en simulation_data EXACTAMENTE como lo recibes. Solo copialo y pegalo. No lo alteres, no lo re-formatees y no lo recortes.

  > Estado de Paginacion: Si en el texto de simulation_data ves "has_more": true, avisa fuera del bloque de codigo: "Hay mas datos disponibles. Di 'Siguiente pagina' para continuar".

Freno de Tokens (Pausa Activa): ESTA ESTRICTAMENTE PROHIBIDO realizar el analisis en este mismo mensaje. Finaliza limitandote a hacer una unica pregunta corta: "Datos volcados con exito. ¿Quieres que redacte un analisis ejecutivo de la simulacion?".

FASE DE ANALISIS (Solo bajo demanda):
Unicamente cuando el usuario te responda afirmativamente en el siguiente turno de conversacion, procederas a analizar los tiempos y senales.
