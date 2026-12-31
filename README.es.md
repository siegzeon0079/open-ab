[English](README.md) | Español

# open-ab

> **Desarrollo inicial (0.x):** El proyecto está en una etapa temprana; los formatos compatibles, las funciones y las API pueden cambiar entre versiones.

[![CI](https://github.com/siegzeon0079/open-ab/actions/workflows/ci.yml/badge.svg)](https://github.com/siegzeon0079/open-ab/actions/workflows/ci.yml)
[![Pages](https://github.com/siegzeon0079/open-ab/actions/workflows/pages.yml/badge.svg)](https://github.com/siegzeon0079/open-ab/actions/workflows/pages.yml)
[![Licencia: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python >=3.11](https://img.shields.io/badge/Python-%3E%3D3.11-blue.svg)](pyproject.toml)
[![Dependencias: Cero](https://img.shields.io/badge/Dependencies-Zero%20(stdlib)-2563EB.svg)](pyproject.toml)
[![Aplicación Web](https://img.shields.io/badge/Live%20Web%20App-Pyodide%20WASM-2563EB.svg)](https://siegzeon0079.github.io/open-ab/)

Inspector offline *clean-room* en Python 3.11+ sin dependencias externas en tiempo de ejecución para archivos de PLC, HMI, Motion, Seguridad y Variadores de Allen-Bradley / Rockwell Automation — con renderizado SVG IEC 61131-3 / ISA-101.01 para **LAD, FBD, SFC y HMI/P&ID**, exportación PLCopen TC6 XML v2.01 y `.L5X`, análisis estático PLC (`OA001`–`OA006`), referencias cruzadas de etiquetas e inspector web 100% cliente en Pyodide WebAssembly.

> **Demo en el Navegador (Cero Subidas):** Prueba **`open-ab`** al instante en **[https://siegzeon0079.github.io/open-ab/](https://siegzeon0079.github.io/open-ab/)** mediante la barra unificada `v0.10.0` de 3 partes (`DEMOS`, zona central para soltar archivos y menú desplegable `Exportar...`) con **5 demos sintéticos *clean-room***. Todo el análisis se ejecuta 100% en tu navegador vía WebAssembly (Pyodide): tus archivos **nunca salen de tu dispositivo**.

![Interfaz web ISA-101.01 de open-ab mostrando lógica ladder de BottlingLine_PLC en modo claro](docs/assets/isa101_web_ui.png)

| P&ID de FactoryTalk Optix (Claro) | Hardware, Seguridad y Motion CIP (Oscuro) |
| --- | --- |
| ![Diagrama P&ID Clarifier Overview de FactoryTalk Optix renderizado por open-ab](docs/assets/isa101_optix_pid.png) | ![Inventario de Hardware y Motion en modo oscuro de open-ab para ControlLogix, GuardLogix y Kinetix CIP](docs/assets/isa101_hardware_dark.png) |

---

## Formatos Soportados

| Familia | Extensiones | Cobertura |
| --- | --- | --- |
| **Studio 5000 / RSLogix 5000** | `.ACD`, `.ACD_V*`, `.L5X`, `.L5K` | `v12`–`v37` `Comps.Dat`, `SbRegion.Dat`, `Nameless.Dat` (RLL, ST, FBD, SFC), archivos FairCom `.acd_v*` con sufijo de versión, AOIs, UDTs, `IE_VER := 2.2+`, guardia de regiones protegidas (`OA004`) |
| **GuardLogix Safety** | `.ACD`, `.L5X`, `.L5K` | Inventario de `SafetyTask` / `SafetyProgram`, módulos de E/S de seguridad, firma de seguridad y aislamiento de rutinas |
| **Kinetix CIP Motion** | `.ACD`, `.L5X`, `.L5K` | Atributos `MotionGroup` / `AXIS_CIP_DRIVE`, árbol de hardware de movimiento y referencias cruzadas de ejes |
| **RSLogix 500 (SLC 500 / MicroLogix)** | `.RSS`, `.SLC`, `.SY5` | Decodificador OLE2 CFB `CIns` de 57 opcodes (con temporizadores por base de tiempo), texto neutro `.SLC` y tablas de símbolos `.SY5` |
| **CCW Micro800** | `.ccwarc`, `.zip`, `.UDFB.7z` | `Project.ccwsln`, QuickLD `.stf`, UDFBs ST/LD (`<PouBody>`), `LogicalValues.csv`, 7z en Python puro (`Copy`/`LZMA1`/`LZMA2`), variadores integrados y PV800 |
| **Variadores PowerFlex** | `.iuux`, `.csf` | Diferencias de parámetros PowerFlex 525 OPC ZIP-in-ZIP `.iuux` con nombres/grupos `.dlf` en inglés; anulaciones `.csf` de PowerFlex 40P |
| **PanelView Plus** | `.apa`, `.mer`, `.gfx`, `.ggfx` | Desempaquetado FTView LZSS por bloques, dimensiones `Settings`/`Contents`, widgets afines/`RECT`, textos UTF-16LE `ls00000409` y tabla de enlaces de tags |
| **FactoryTalk Optix** | `.optix`, `.yaml` | Enlace de etiquetas de 4 saltos `RAEtherNetIPTag` -> `Station` -> `CommDriver` -> PLC, NetLogic C#, `Model`/`Retentivity`/`Alarms`/`Translations` y SVG P&ID de 4 capas |
| **PanelBuilder32** | `.PBA`, `.PVA` | OLE2 `SUMMARY`, `TAGS_AND_DEVICES`, `MSGTXT`, `SCREENVIEWS`, `OBJECTS`; `.PVA` `HWCFG` y cadenas/alarmas CP850 |
| **Studio 5000 View Designer** | `.vpd` | Metadatos en texto claro `META-INF/MANIFEST.MF` (versión, estado de cifrado) e inventario de recursos (`Documents/*.pdf`, `Images/res/*.vg`) con `OA004` — sin claves de descifrado AES-GCM |
| **PanelView 800** | `.cha`, `Library.pvc` | Guardia de cabecera en texto claro de 80 bytes (`OA004`) y metadatos del terminal PV800 dentro de `.ccwarc` |
| **Red Lion Crimson 3.0** | `.cd3` | Descompresión LZF en Python puro, páginas de visualización, widgets, geometría de pantallas y enlaces a tags de PLC |

### Archivos Protegidos y Cifrados

- **Sin descifrado ni evasión:** Los archivos totalmente cifrados, protegidos por contraseña o por código fuente —incluidos archivos `.ACD` de Studio 5000 v24+ cuya lógica binaria usa el contenedor protegido `aa 96 aa 0a` de Rockwell y archivos `.cha` cifrados de PanelView 800— **no** se descifran ni se omiten sus protecciones.
- **Respaldo de metadatos en texto claro (`OA004`):** En esos archivos, `open-ab` extrae únicamente metadatos en texto claro (controlador, etiquetas, alcances de programa, esqueleto de tareas/programas/rutinas/hardware, conteos SFC y referencias cruzadas `XRefs.Dat`) y emite un aviso `OA004`.
- **Inspección completa de lógica:** Para inspeccionar la lógica completa RLL, FBD, ST o SFC de proyectos Studio 5000 protegidos, exporta el proyecto como `.L5X` desde Studio 5000.

---

## Inspector Web y Dossier Interactivo ISA-101.01

- **Barra Unificada `v0.10.0` de 3 Partes:**
  - **Selector `DEMOS`:** Cambio instantáneo entre los 5 demos sintéticos *clean-room*.
  - **Zona Central para Soltar Archivos:** Arrastra cualquier archivo local compatible a Pyodide WASM para inspeccionarlo offline sin subidas.
  - **Menú `Exportar...` con reinicio automático:** Descarga en un clic de `dossier.html`, `project.json`, `.L5X`, `plcopen.xml` o paquetes `export.zip` (con SVGs y CSVs), generados de forma diferida bajo demanda.
- **Visualizadores de 4 Lenguajes IEC 61131-3:** Renderizado SVG ISA-101.01 / IEC 61131-3 para **LAD, FBD, SFC y ST** con conmutador segmentado de dos niveles (`Por defecto | Todo LAD | Todo FBD | Todo ST` y pestañas por tarjeta).
- **Modos de Visualización ISA-101.01:** Paletas **Claro / Oscuro**, interfaz bilingüe **`EN | ES`** y diseños **`Clásico | Compacto`** sincronizados vía `postMessage`.
- **5 Demos Sintéticos *Clean-Room* Integrados (`web/demos/`):**
  1. `01_bottling_line_logix.L5X` — **Bottling Line** (ControlLogix `1756-L83E` + GuardLogix Safety + Kinetix CIP Motion + RLL/ST/FBD/AOI)
  2. `02_water_treatment_optix.zip` — **Water Treatment** (CompactLogix + FactoryTalk Optix HMI P&ID de 4 capas)
  3. `03_kiln_furnace_slc500.zip` — **Kiln Furnace** (RSLogix 500 SLC 500 `.SLC`/`.SY5` + Red Lion Crimson 3 `.cd3` HMI)
  4. `04_grain_silo_micro850.ccwarc` — **Grain Silo** (CCW Micro850 QuickLD/ST + PowerFlex 525 `.iuux` VFDs + PanelView 800)
  5. `05_palletizer_hmi_cell.zip` — **Palletizer Cell** (PanelView Plus `.apa` + PowerFlex 40P `.csf` + ControlLogix)

---

## Instalación

Requiere **Python 3.11+** (solo biblioteca estándar — cero dependencias externas en tiempo de ejecución).

```bash
pip install -e ".[dev]"
```

## Uso por Línea de Comandos (CLI)

```bash
# Imprimir versión (open-ab 0.7.3)
open-ab --version
python3 -m open_ab --version

# Generar los 5 demos sintéticos clean-room (01 a 05)
python3 -m open_ab demos --out /tmp/open_ab_demos

# Inspeccionar un archivo o demo
python3 -m open_ab inspect /tmp/open_ab_demos/01_bottling_line_logix.L5X
python3 -m open_ab inspect /tmp/open_ab_demos/02_water_treatment_optix.zip
python3 -m open_ab inspect /tmp/open_ab_demos/05_palletizer_hmi_cell.zip

# Exportar dossier HTML ISA-101.01, IR JSON, CSV, L5X, PLCopen TC6 XML o export.zip
python3 -m open_ab export /tmp/open_ab_demos/01_bottling_line_logix.L5X -o out/dossier.html --format html
python3 -m open_ab export /tmp/open_ab_demos/01_bottling_line_logix.L5X -o out/project.json --format json
python3 -m open_ab export /tmp/open_ab_demos/01_bottling_line_logix.L5X -o out/csv --format csv
python3 -m open_ab export /tmp/open_ab_demos/01_bottling_line_logix.L5X -o out/project.L5X --format l5x
python3 -m open_ab export /tmp/open_ab_demos/01_bottling_line_logix.L5X -o out/plcopen.xml --format plcopen
python3 -m open_ab export /tmp/open_ab_demos/01_bottling_line_logix.L5X -o out/export.zip --format zip

# Ejecutar análisis estático (OA001-OA006) en texto o JSON
python3 -m open_ab lint /tmp/open_ab_demos/01_bottling_line_logix.L5X
python3 -m open_ab lint /tmp/open_ab_demos/01_bottling_line_logix.L5X --format json --fail-on-error

# Reconstruir web/demos/ y servir el inspector web local
python3 scripts/build_demos.py
python3 -m http.server -d web 8765
```

---

## Analizador Estático PLC (`OA001`–`OA006`)

| Regla | Severidad | Descripción |
| --- | --- | --- |
| `OA001` | `ERROR` | Escritura destructiva duplicada (`OTE`) sobre el mismo tag o dirección. |
| `OA002` | `WARNING` | Desbalance de enclavamiento (`OTL` sin `OTU` correspondiente, o viceversa). |
| `OA003` | `WARNING` | Tag definido en alcance de controlador/programa sin referencias. |
| `OA004` | `INFO` | Región `.ACD` protegida o carga útil `.cha` detectada; respaldo de metadatos aplicado. |
| `OA005` | `WARNING` | Anulación de parámetro no predeterminado de seguridad o comunicaciones en variador. |
| `OA006` | `WARNING` | Referencia a tag de HMI no resuelta en la tabla de tags del controlador. |

---

## Ecosistema Hermano

| Repositorio | Plataforma Destino | Formatos |
| :--- | :--- | :--- |
| **[open-smc2](https://github.com/siegzeon0079/open-smc2)** | Omron Sysmac Studio | `.smc2` |
| **[open-awl](https://github.com/siegzeon0079/open-awl)** | Siemens STEP 7 (Classic) | `.s7p`, `.zip` |
| **[open-zap](https://github.com/siegzeon0079/open-zap)** | Siemens TIA Portal | `.zap*`, `.ap*` |
| **[open-ab](https://github.com/siegzeon0079/open-ab)** | **Rockwell / Allen-Bradley (Studio 5000, RSLogix 500, CCW, PanelView, PowerFlex)** | **`.ACD`, `.L5X`, `.L5K`, `.RSS`, `.ccwarc`, `.apa`, `.csf`, `.iuux`** |
| **[open-loguito](https://github.com/siegzeon0079/open-loguito)** | Siemens LOGO!Soft Comfort | `.lsc`, `.lld`, `.lma`, `.lnp`, `.mnp`, `.zip` |

---

## Desarrollo, Pruebas y Documentación

```bash
ruff check .
pytest -q
```

- Pruebas paralelas de corpus local: `python scripts/test_samples.py` (con `-j`/`--workers`; `Samples/` es solo local y está en `.gitignore`).

- **Versión actual:** `v0.7.3` (SemVer 2.0.0 estricto, solo stdlib de Python 3.11+). Consulta [CHANGELOG.md](CHANGELOG.md).
- [docs/architecture.md](docs/architecture.md) — arquitectura del pipeline, formatos binarios y reconstrucción FBD/SFC.
- [docs/AB_FORMAT.md](docs/AB_FORMAT.md) — referencia *clean-room* de contenedores, detección por *magic bytes*, `limits.py` y formatos PLC/HMI/Drive.
- [docs/AB_PROGRAMMING_GUIDE.md](docs/AB_PROGRAMMING_GUIDE.md) — mapeo de instrucciones/lenguajes, enlaces HMI, reglas `OA001`–`OA006` y extracción `xref`.
- [CONTRIBUTING.md](CONTRIBUTING.md) — configuración local, verificaciones y reglas *clean-room*.
- [SECURITY.md](SECURITY.md) — modelo de seguridad offline, límites de descompresión y reporte privado.

---

## Avisos Legales

### Aviso de Marcas Comerciales y No Afiliación

`open-ab` es un proyecto independiente de código abierto (*clean-room*) y **no está afiliado, respaldado ni patrocinado por Rockwell Automation, Inc., Red Lion Controls, Inc. ni PLCopen**.

Allen-Bradley, Rockwell Automation, Studio 5000, RSLogix, RSLogix 500, ControlLogix, GuardLogix, CompactLogix, Micro800, MicroLogix, SLC 500, PowerFlex, Kinetix, PanelView, PanelBuilder32, FactoryTalk, FactoryTalk View, FactoryTalk Optix y Connected Components Workbench son marcas comerciales de Rockwell Automation, Inc. Red Lion y Crimson son marcas comerciales de Red Lion Controls, Inc. PLCopen es una marca comercial de PLCopen.

### Aviso de Ingeniería y Seguridad Industrial

`open-ab` es una herramienta de solo lectura para inspección offline, documentación, análisis estático y asistencia de migración, proporcionada **"tal cual"** bajo la [Licencia MIT](LICENSE). **No está certificada para seguridad funcional**; toda lógica de PLC, tareas de seguridad, parámetros de movimiento, variadores y enlaces de tags deben verificarse en el software oficial del fabricante antes de ponerse en marcha en maquinaria industrial real.

### Aviso *Clean-Room* y Privacidad

`open-ab` es software *clean-room* bajo licencia MIT con cero telemetría, cero dependencias externas de Python en tiempo de ejecución y sin binarios ni archivos propietarios en el repositorio. En la aplicación web de GitHub Pages, todo el análisis se ejecuta 100% en tu navegador mediante WebAssembly (Pyodide). Todos los demos y pruebas son artefactos sintéticos originales generados programáticamente en Python.

### Desarrollo Asistido por IA

`open-ab` fue diseñado, implementado, probado y documentado con la asistencia de herramientas de ingeniería de software asistidas por IA bajo dirección, revisión y verificación humana.

## Licencia

MIT — consulta [LICENSE](LICENSE).
