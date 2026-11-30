# La Isla Informa

Sistema que busca noticias de Canarias y de España, comprueba que estén confirmadas, las redacta,
crea su imagen y te las manda por Telegram. Solo se publica en Instagram lo que tú apruebas.

## Cómo funciona

1. **Buscar** (3 veces al día, flujo `buscar.yml`): lee los medios y las fuentes oficiales de
   `config/fuentes.yaml`, agrupa los artículos que cuentan lo mismo y se queda con las noticias
   **confirmadas** (una fuente oficial, o al menos dos medios de grupos distintos).
2. **Redactar**: la IA (Claude) escribe titular, resumen y texto usando solo lo que dicen las
   fuentes, y descarta rumores, opinión y bulos desmentidos.
3. **Imagen**: se crea con las plantillas de la marca (`plantillas/`).
4. **Telegram**: te llega cada noticia con dos botones, ✅ Aprobar y ❌ Descartar.
5. **Publicar** (cada 20 minutos, flujo `revisar.yml`): lo aprobado se publica en Instagram entre
   las 8:00 y las 22:00, como máximo 3 al día y con 2 horas entre publicaciones. Las de
   «Última hora» se publican en cuanto las apruebas. Lo que no apruebes en 12 horas caduca.

## Puesta en marcha

En el repositorio, ve a **Settings › Secrets and variables › Actions › New repository secret**
y crea estos secretos:

| Secreto | Qué es | De dónde sale |
|---|---|---|
| `TELEGRAM_TOKEN` | La clave del bot | @BotFather te la dio al crear el bot |
| `TELEGRAM_CHAT_ID` | Tu número de chat | Paso «Id de Telegram», abajo |
| `ANTHROPIC_API_KEY` | La clave de la IA | console.anthropic.com › API Keys |
| `INSTAGRAM_TOKEN` | Permiso para publicar | Paso «Conectar Instagram», abajo |
| `INSTAGRAM_USER_ID` | El número de tu cuenta de Instagram | Paso «Conectar Instagram», abajo |
| `GH_PAT` (opcional) | Para renovar solo el token de Instagram | Paso «Renovar el token», abajo |

### Id de Telegram

1. Abre tu bot en Telegram y pulsa **Iniciar** (o escríbele «hola»).
2. En GitHub, pestaña **Actions › Puesta en marcha - ver id de Telegram › Run workflow**.
3. Abre la ejecución: el registro muestra `Chat de <tu nombre>: 123456789`. Ese número es
   `TELEGRAM_CHAT_ID`.

### Conectar Instagram

La cuenta de Instagram debe ser **profesional** (Empresa o Creador). No hace falta página de Facebook.

1. Entra en [developers.facebook.com](https://developers.facebook.com/) con tu Facebook y crea una
   app (**Crear app**). Como caso de uso elige el de **Instagram** (gestionar mensajes y contenido).
2. En **API de Instagram › Configuración de la API con inicio de sesión de Instagram**, pulsa
   **Añadir cuenta** y entra con la cuenta de La Isla Informa.
3. Pulsa **Generar token**. Copia el token en el secreto `INSTAGRAM_TOKEN` y el número de la
   cuenta que aparece al lado en `INSTAGRAM_USER_ID`.

La app puede quedarse en modo desarrollo: para publicar en tu propia cuenta no hace falta revisión de Meta.

### Renovar el token

El token de Instagram dura 60 días. El flujo `renovar-token.yml` lo renueva el día 1 de cada mes
si existe el secreto `GH_PAT`: un token de GitHub de grano fino (Settings › Developer settings ›
Fine-grained tokens) solo para este repositorio, con permiso **Secrets: Read and write**.
Sin `GH_PAT`, te avisa por Telegram para que generes uno nuevo como en «Conectar Instagram».

## Probar a mano

En **Actions**, abre «Buscar noticias» o «Revisar aprobaciones y publicar» y pulsa **Run workflow**.

## Cambiar ajustes

- Fuentes: `config/fuentes.yaml`.
- Reglas de redacción: `src/redactar.py`.
- Ritmo (publicaciones al día, horario, horas entre publicaciones): variables al principio de
  `src/ajustes.py`.

## Coste aproximado

GitHub Actions es gratis en un repositorio público. La IA (Claude Opus 5.5) cuesta unos 3 o 4
céntimos por noticia redactada: con unas 12 noticias al día, alrededor de 10 a 15 € al mes.
Para gastar menos, crea la variable de repositorio `MODELO_IA` (Settings › Secrets and variables ›
Actions › Variables) con `claude-sonnet-5-5` (más o menos la mitad) o `claude-haiku-5-5`
(menos de 1 € al mes, con algo menos de calidad), (el flujo `buscar.yml` ya la lee).
