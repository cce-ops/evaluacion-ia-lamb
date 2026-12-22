# Evaluación con IA (LAMB) — bloque 4 de la consolidación

Aplicación única que reúne las **4 herramientas de evaluación con IA** de la
asignatura **Projectes d'Enginyeria** sobre la plantilla
[`lamb-tool-template`](https://github.com/Lamb-Project/lamb-tool-template)
(**Python 3.12 + FastAPI + Jinja2 + SQLite + LTI 1.1**) para integrarse como
una sola actividad en Atenea/Moodle.

Consolida en un solo repositorio y una sola app:

- `cce-ops/evaluador-presentaciones-lamb` (SlideJudge)
- `cce-ops/projectjudge-lamb` (ProjectJudge)
- `cce-ops/generador-examenes-lamb` (Generador y corrector de exámenes)
- `cce-ops/herramienta-lids-lamb` (Rueda LIDS)

Los repositorios individuales anteriores se mantienen intactos como archivo.
Este repositorio sustituye al antiguo portal `-lamb` del bloque: ya no hay
portal separado ni SSO entre apps; todo vive en una sola aplicación.

## Herramientas incluidas (4)

| Herramienta | Ruta | Rol | Qué hace | IA |
|-------------|------|-----|----------|----|
| **Evaluador de Presentaciones** (SlideJudge) | `/tools/presentaciones` | Profesorado y alumnado (si está visible) | Analiza diapositivas PDF/PPTX con rúbrica y ejemplos de referencia; feedback cualitativo sin notas numéricas | Sí |
| **Evaluador de Proyectos** (ProjectJudge) | `/tools/proyectos` | Solo profesorado | Evalúa informes con rúbrica, hasta 2 referencias, mapa de apartados, síntesis y exportación MD/DOCX | Sí |
| **Generador y corrector de Exámenes** | `/tools/examenes` | Solo profesorado | Genera exámenes desde apuntes, corrige test/problemas y analiza desarrollos | Sí |
| **Rueda LIDS — Diagnóstico de Ecodiseño** | `/tools/lids` | Profesorado y alumnado (si está visible) | Diagnóstico guiado producto/servicio con la rueda LIDS y sugerencias de ecodiseño | Opcional |

El **profesorado** ve siempre las cuatro herramientas y puede ocultar o mostrar
`presentaciones` y `lids` al alumnado desde `/admin`. Las herramientas
`proyectos` y `examenes` son siempre solo para profesorado.

## Sin BYOK (sin claves en el navegador)

No hay campos de API key ni de modelo en las herramientas. Todas las llamadas
de IA salen del backend usando la configuración guardada por el administrador
en `/admin` (`ia_base_url`, `ia_api_key`, `ia_model`). Si la IA no está
configurada, la interfaz sigue siendo navegable y las acciones de IA devuelven
un aviso claro (HTTP 503).

## Estructura del repositorio

```
.
├── app/
│   ├── main.py                 # ensambla FastAPI y monta routers
│   ├── config.py               # boot config (env obligatorios)
│   ├── db.py                   # SQLite: usuarios, sesiones, visibilidad, actividades
│   ├── settings_store.py       # config en tiempo de ejecución (BD, editada en /admin)
│   ├── sessions.py             # sesiones LTI + sesiones de administración
│   ├── ia_client.py            # cliente de servidor para el servicio de IA
│   ├── lti/
│   │   ├── validation.py       # validación OAuth 1.0a de lanzamientos entrantes
│   │   └── outcomes.py         # replaceResult (envío de notas al LMS)
│   ├── routers/
│   │   ├── lti_launch.py       # puerta de entrada LTI -> /tools
│   │   ├── selector.py         # selector único /tools y vista /demo
│   │   ├── presentaciones.py   # rutas /demo/presentaciones y /tools/presentaciones
│   │   ├── proyectos.py        # rutas /demo/proyectos y /tools/proyectos
│   │   ├── examenes.py         # rutas /demo/examenes y /tools/examenes
│   │   ├── lids.py             # rutas /demo/lids y /tools/lids
│   │   ├── admin.py            # consola de administración (/admin)
│   │   └── _common.py          # control de acceso y renderizado común
│   ├── tools/                  # lógica de las 4 herramientas (adaptada a ia_client)
│   ├── static/                 # CSS + JS de cada herramienta
│   └── templates/              # Jinja2 (selector, 4 herramientas, admin…)
├── tests/test_app.py           # pruebas de selector, permisos, LTI y flujos con IA simulada
├── data/                       # SQLite (volumen en Docker)
├── Dockerfile
├── docker-compose.yaml
├── requirements.txt
├── requirements-dev.txt
├── .env.example
└── LICENSE (GPL-3.0)
```

## Puesta en marcha local

### Con Docker (recomendado)

```bash
git clone https://github.com/cce-ops/evaluacion-ia-lamb.git
cd evaluacion-ia-lamb
cp .env.example .env
# Edita .env y rellena ADMIN_USERNAME, ADMIN_PASSWORD, PUBLIC_BASE_URL
docker compose up --build
```

La app queda en `http://localhost:8080` (en local, `PUBLIC_BASE_URL` puede ser
`http://localhost:8080`; en producción debe ser la URL pública HTTPS).

### Sin Docker

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edita .env y rellena los obligatorios
uvicorn app.main:app --port 8080
```

## Configuración en `/admin`

1. Entra en `http://localhost:8080/admin` con `ADMIN_USERNAME` / `ADMIN_PASSWORD`.
2. **LTI 1.1**: define `lti_consumer_key` y `lti_secret` (deben coincidir con
   la actividad de Herramienta Externa del LMS). La URL de lanzamiento que
   muestra la consola es `PUBLIC_BASE_URL/lti/launch`.
3. **Servicio de IA**: define `ia_base_url`, `ia_api_key` e `ia_model`
   (admite varios modelos separados por comas; se prueban en orden). El
   endpoint debe ser compatible con `POST {base}/models/{modelo}:generateContent`
   (formato Gemini `generateContent`, con `systemInstruction`,
   `responseMimeType` y `responseSchema`).
4. **Visibilidad**: marca o desmarca `presentaciones` y `lids` para el
   alumnado. `proyectos` y `examenes` no aparecen al alumnado.

Los secretos se guardan en SQLite y nunca se envían al navegador. El formulario
solo indica si cada secreto está configurado.

## Pruebas y demos sin LMS

```bash
pip install -r requirements-dev.txt
pytest tests/ -v
```

Vista de revisión (sin LTI): `/demo` y `/demo/presentaciones`, `/demo/proyectos`,
`/demo/examenes`, `/demo/lids`. En producción las páginas y APIs usan `/tools/...`
y el JS añade `?session=<token>` a cada llamada (fallback para iframes).

### Probar LTI 1.1 sin credenciales de Atenea

Se puede usar el simulador oficial
[`Lamb-Project/lamb-lti-test-tool`](https://github.com/Lamb-Project/lamb-lti-test-tool)
con la consumer key y el secreto definidos en `/admin`. No hacen falta
credenciales reales de Atenea para validar el lanzamiento y el selector; la
prueba con Atenea se hará cuando la app esté desplegada en una URL pública.

## Despliegue

- La app necesita una URL pública **HTTPS** estable; `PUBLIC_BASE_URL` debe ser
  exactamente esa URL (sin barra final).
- Un solo contenedor/proceso por bloque; el volumen `data/` debe persistir
  porque contiene la configuración de `/admin`, usuarios y sesiones.
- Detrás de un proxy inverso, reenviar `Host` y `X-Forwarded-Proto` y no
  recortar la ruta `/lti/launch`.
- El registro en Atenea es una única actividad de Herramienta Externa por
  bloque, apuntando a `https://<dominio>/lti/launch`.
- La app no incluye servidor de IA propio: el administrador debe apuntar
  `ia_*` a la instancia/asistente de LAMB o al proxy de IA que corresponda.
