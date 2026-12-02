# 🛁 Cotizador IA · del email del cliente a la cotización en minutos

**Proyecto de Forward Deployed Engineer.** Herramienta construida y desplegada para el comercial de exportación de un fabricante de mobiliario de baño en Valencia: pega el email de un cliente y obtiene la cotización en **Excel y PDF**, con la **foto de cada producto**, en inglés y en condiciones EXW.

**[▶ Probar la demo](https://cotizador-ia-demo.streamlit.app)** · **[Página del proyecto](https://aromerorausell-sys.github.io/cotizaci-n-vac-o/)** · **[Caso de estudio](#el-caso-en-30-segundos)**

| | Antes (medido en el discovery) | Objetivo | Resultado real |
|---|---|---|---|
| Tiempo por cotización | 45-90 min | ≤ 10 min | **≤ 15 min**, revisión incluida (−67 % a −83 %) |
| Horas a la semana en cotizaciones | 7,5-15 h | ≤ 1,7 h | **≤ 2,5 h** (5-12,5 h ahorradas) |
| Errores de precio o código | ocasionales | 0 | en medición |

> ⚠️ **Todo lo que hay en este repositorio es inventado.** La demo usa un catálogo ficticio (`data/demo`): marca, series, códigos, precios e imágenes no existen. Las tarifas reales de la empresa nunca se suben (ver [Seguridad de los datos](#seguridad-de-los-datos)).

![Pegar el email del cliente](docs/img/1_email.png)

---

## El caso en 30 segundos

**Problema.** El comercial hace unas **10 cotizaciones a la semana** y cada una le lleva **entre 45 y 90 minutos**: buscar cada pieza en tres tarifas Excel, copiar códigos y precios, calcular un descuento en cascada, hacer capturas del catálogo PDF y pasarlo todo a un Excel final en inglés. Son **7,5-15 horas semanales** de trabajo manual, con errores de precio y de composición de vez en cuando.

**Discovery.** Entrevista por audios de WhatsApp, análisis de sus tarifas y de sus cotizaciones reales (solo en local, nunca publicadas). De ahí salieron las reglas que la herramienta tenía que respetar: descuento en cascada sobre PVP (−40 % fijo y un segundo escalón), sets de mueble + lavabo + espejo + luz, inglés, EXW y foto por línea.

**Solución.** Una app web en Streamlit: **la IA interpreta el email y el código calcula**. Claude convierte el texto en una petición estructurada. Códigos, precios y descuentos salen siempre de la tarifa, con un cálculo determinista y testeado.

**Despliegue.** Dos entornos con el mismo código: una **demo pública** con catálogo inventado y la **versión real privada** con contraseña, cuyas tarifas viajan cifradas y nunca pasan por GitHub.

---

## Cómo funciona

```mermaid
flowchart LR
    A[Email del cliente] --> B[1 · Extractor<br/>Claude → petición estructurada]
    B --> C[2 · Resolver<br/>códigos del catálogo]
    C --> D[3 · Precios<br/>−40 % + 2.º dto.]
    D --> E[4 · Compatibilidad]
    E --> F[Revisión en pantalla]
    F --> G[Excel + PDF<br/>con fotos]
    classDef ia fill:#e3f0ff,stroke:#2b6cb0;
    classDef det fill:#e6f6ea,stroke:#2f855a;
    class B ia;
    class C,D,E,G det;
```
*Azul: lo que hace la IA. Verde: lo que hace el código. A la IA nunca se le envían precios.*

| 1 · Revisa lo que ha entendido | 2 · Cotización con fotos y netos |
|---|---|
| ![Revisión](docs/img/2_revision.png) | ![Cotización](docs/img/3_descarga.png) |

**El PDF que recibe el cliente** (catálogo de la demo):

![PDF de cliente](docs/img/4_pdf_cliente.png)

### Diseñado para equivocarse poco
- **Nunca inventa un código.** Si una línea es ambigua o no existe, enseña las opciones parecidas y el comercial elige con un clic.
- **Todo a la vista.** Lo que ha entendido la IA aparece en una tabla editable antes de calcular.
- **Cálculo exacto.** `Decimal` y redondeo comercial a 2 decimales en el neto unitario. Los totales se suman con los netos ya redondeados.
- **Avisos, no bloqueos:** descuento por encima del habitual, primer escalón distinto de −40, o mueble y lavabo que no encajan.
- **Funciona sin IA.** Sin clave de API, o si la API falla, un parser de reglas cubre los formatos habituales ("Set completo Aria 60 y 80 roble, −40 −24").
- **Ficheros siempre al día.** Si cambias algo después de generar, la app te pide generar de nuevo.

---

## Decisiones de ingeniería (FDE)

| Decisión | Por qué |
|---|---|
| **La IA interpreta, el código calcula** | Un precio mal calculado le cuesta dinero al comercial. El LLM solo extrae (structured outputs + Pydantic). El cálculo es determinista y tiene tests *golden*. |
| **Revisión humana antes de generar** | El comercial firma la oferta. Ve y corrige en una tabla lo que ha entendido la IA, en segundos. |
| **Parser de reglas como respaldo** | La herramienta no puede dejar de funcionar porque falle una API o no haya clave. |
| **Copiar su plantilla, no inventar otra** | La salida tiene las mismas columnas que sus cotizaciones de siempre. Así la adopción es inmediata: solo cambia el descuento. |
| **Mismo código para demo y real** | Solo cambia la carpeta de datos (`DATA_MODE=demo` o `real`). Lo que se enseña en público es exactamente lo que usa él. |
| **ReportLab en vez de WeasyPrint** | Sin dependencias del sistema: funciona igual en Windows, Docker y Streamlit Cloud. |
| **Tarifas cifradas fuera de Git** | La versión real necesita estar online (viaja una semana al mes) sin exponer precios de la empresa. |

## Seguridad de los datos
- `data/real/`, `.env`, cualquier `.xlsx`/`.pdf`/`.xlsb` y las bases de datos están en `.gitignore`.
- **La versión real online** descarga al arrancar un paquete cifrado (Fernet) y lo descifra con una clave guardada en los Secrets de Streamlit (`core/datapack.py`). Sin la clave, el fichero es ilegible. El acceso va con contraseña.
- **A la IA solo se le envía el texto de la petición** y los nombres de series y acabados. Nunca precios, clientes ni datos de la tarifa.
- Los tests con casos reales (`tests/test_real_examples.py`) leen sus datos de una carpeta privada y se saltan si no existe.
- La demo pública usa un catálogo 100 % inventado con el mismo esquema que el real (`etl/generate_synthetic.py`).

---

## Probar la demo en local (2 minutos)

```bash
git clone https://github.com/aromerorausell-sys/cotizaci-n-vac-o.git
cd cotizaci-n-vac-o
pip install -r requirements.txt
python -m etl.generate_synthetic      # crea el catálogo inventado
streamlit run app.py
```

Pulsa **"Cargar un email de ejemplo"** → **Interpretar** → **Generar Excel y PDF**.

Para usar Claude en lugar del parser de reglas: `cp .env.example .env` y rellena `ANTHROPIC_API_KEY`.

## Modo real (privado)

```bash
# 1. Tarifas Excel → data/real (carpeta ignorada por Git)
python -m etl.load_tarifas --general <tarifa_general.xlsx> --folleto <tarifa_folleto.xlsx> \
                           --pdf-en <catalogo.pdf> --pdf-es <folleto.pdf>
# 2. Fotos sacadas de los catálogos PDF
python -m etl.extract_images --data data/real <folleto.pdf> <catalogo.pdf>
# 3a. En local, con contraseña
DATA_MODE=real APP_PASSWORD=... streamlit run app.py
# 3b. Online: paquete cifrado + Secrets DATA_MODE=real, DATA_URL, DATA_KEY
python -m etl.make_datapack salida/
```

Cuando llega una tarifa nueva se repiten los pasos 1 y 2. También hay un paquete para instalar en un portátil sin nube (`python -m etl.make_package`), con lanzadores de doble clic para Windows y Mac. Con Docker: ver el [`Dockerfile`](Dockerfile).

## Tests

```bash
pytest
```

Casos *golden* del descuento en cascada calculados a mano, el resolver (erratas, ambigüedades, códigos inexistentes), la compatibilidad, el parser de emails, los ficheros de salida y una prueba de la app completa.

## Estructura

```
app.py                 Streamlit: pegar email → revisar → descargar
core/
  models.py            Pydantic: QuoteRequest (lo que da la IA), QuoteLine, Quote
  extractor.py         Claude (structured outputs) + parser de reglas de respaldo
  resolver.py          De "Aria 80 roble" a un código, con búsqueda difusa (rapidfuzz)
  pricing.py           Descuento en cascada, redondeo y avisos
  engine.py            Une resolver + precios + compatibilidad
  catalog.py           SQLite de solo lectura, construida desde CSV
  render_xlsx.py       Excel con foto por línea
  render_pdf.py        PDF con la misma estructura (ReportLab)
  history.py           Numeración de cotizaciones e historial de uso
  datapack.py          Descarga y descifrado de las tarifas en la nube
etl/
  generate_synthetic.py   Catálogo inventado de la demo
  load_tarifas.py         Tarifas Excel → CSV normalizados
  extract_images.py       Fotos de los catálogos PDF → código
  make_datapack.py        Paquete cifrado para la versión online
data/demo/             Catálogo sintético (en Git)
data/real/             Tarifas reales (NUNCA en Git)
tests/
```

**Stack:** Python · Streamlit · Claude API (structured outputs) · Pydantic · SQLite · rapidfuzz · openpyxl · ReportLab · PyMuPDF · cryptography · pytest · Docker.

## Próximos pasos
- Seguir midiendo con el comercial: errores, uso real y satisfacción.
- n8n + Gmail: el email entra y se deja un borrador de respuesta listo para revisar.
- Catálogo modular y más idiomas.

---

Hecho por **Alejandro Romero**, estudiante de Ingeniería en Inteligencia Artificial (UPV).
