# La Isla Informa

Sistema que busca noticias de Canarias y de España, comprueba que estén confirmadas, las redacta,
crea su imagen y te las manda por Telegram. Solo se publica en Instagram lo que tú apruebas.

## Cómo funciona

1. **Buscar** (3 veces al día, flujo `buscar.yml`): lee los medios y las fuentes oficiales de
   `config/fuentes.yaml`, agrupa los artículos que cuentan lo mismo y se queda con las noticias
   **confirmadas** (una fuente oficial, o al menos dos medios de grupos distintos).
2. **Redactar**: la IA (Claude) escribe titular, resumen y texto usando solo lo que dicen las
   fuentes, y descarta rumores, opinión y bulos desmentidos. También descarta los sucesos y noticias
   locales de fuera de Canarias, salvo los muy importantes o muy mediáticos. Se comprueba con el flujo
   «Probar el filtro de noticias» (`src/probar_filtro.py`), que no publica nada.
3. **Imagen**: se crea con las plantillas de la marca (`plantillas/`).
4. **Telegram**: te llega cada noticia con dos botones, ✅ Aprobar y ❌ Descartar.
5. **Publicar** (cada 20 minutos, flujo `revisar.yml`): lo aprobado se publica en Instagram entre
   las 8:00 y las 22:00, como máximo 3 al día y con 2 horas entre publicaciones. Las de
   «Última hora» se publican en cuanto las apruebas. Lo que no apruebes en 12 horas caduca.
6. **Última hora automática**: si una noticia urgente la confirma una fuente oficial o al menos
   3 medios de grupos distintos, y ningún verificador la desmiente, se publica sola (entre las
   8:00 y las 22:00) y Telegram te avisa. Para desactivarlo, crea la variable de repositorio
   `ULTIMA_HORA_AUTOMATICA` con el valor `no`.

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
Las apps nuevas de Meta usan el **inicio de sesión unificado**, que pide un portfolio empresarial.

1. En [developers.facebook.com](https://developers.facebook.com/), crea una app con el caso de uso
   de **Instagram** (filtro «Administración de contenido») y conecta tu portfolio empresarial.
2. En **API de Instagram › API setup with Unified login**, crea una configuración con:
   inicio de sesión «General», identificador «Identificador de acceso de usuario del sistema (SUAT)»,
   caducidad «Nunca», y como activo tu cuenta de Instagram.
3. En el paso **Genera identificadores de acceso**, añade la cuenta de La Isla Informa y genera el
   token. Guárdalo en el secreto `INSTAGRAM_TOKEN`.
4. En **Actions › Puesta en marcha - ver id de Instagram › Run workflow**, el registro muestra el
   id de la cuenta. Guárdalo en `INSTAGRAM_USER_ID`.

Este token no caduca. Si usas el método antiguo (token que empieza por «IG»), dura 60 días: mira abajo.

### Renovar el token

El token de Instagram dura 60 días. El flujo `renovar-token.yml` lo renueva el día 1 de cada mes
si existe el secreto `GH_PAT`: un token de GitHub de grano fino (Settings › Developer settings ›
Fine-grained tokens) solo para este repositorio, con permiso **Secrets: Read and write**.
Sin `GH_PAT`, te avisa por Telegram para que generes uno nuevo como en «Conectar Instagram».

## Probar a mano

En **Actions**, abre «Buscar noticias» o «Revisar aprobaciones y publicar» y pulsa **Run workflow**.

## Avisos por isla y alertas útiles

- Cada noticia de una isla empieza con «📍 Isla» y lleva siempre su etiqueta (#Tenerife, #GranCanaria…).
  Fuera de las horas pico, si una isla aún no ha salido en el día, su noticia pasa delante.
- **Avisos de AEMET** (`src/alertas.py`): cada 30 minutos se lee el RSS oficial de avisos para Canarias.
  Cada aviso nuevo sale una vez, con la etiqueta en el color de su nivel y sin gastar IA. El amarillo
  entra en la cola; el naranja y el rojo salen como última hora. Si AEMET lo amplía o lo sube de nivel,
  sale de nuevo. Un aviso que ya terminó no se publica. Se quita con la variable `ALERTAS_AEMET=no`.
- Carreteras, guaguas, vuelos y barcos: búsquedas propias en `config/fuentes.yaml`, y las noticias de
  servicio puntúan más para salir antes. Siguen la verificación normal (oficial o dos medios).

## Encuesta semanal

El domingo a las 12:00, la IA (una llamada a la semana, dos como mucho) elige un tema ligero de las noticias de la
semana y prepara una pregunta neutral con 2 a 4 opciones. Nunca política, sucesos, migración ni religión;
si no hay tema adecuado, esa semana no hay encuesta. Tampoco vale un tema que ya pasó o que pase antes de
que cierre la encuesta (3 días): se descarta y se prueba con otro. Instagram solo admite encuestas por API en el muro,
así que va como publicación con encuesta (dura 3 días) y también en historias, con su propia imagen vertical, para invitar a votar. En
Facebook se pide la respuesta en comentarios. Se quita con `ENCUESTA_SEMANAL=no`; el día y la hora se
cambian con `ENCUESTA_DIA` (0 lunes … 6 domingo) y `ENCUESTA_HORA`.

## Informe semanal

El lunes a las 9:00 te llega por Telegram un informe de la semana en Instagram: seguidores ganados,
publicaciones por formato (Reels, imágenes, carruseles), las 5 que mejor funcionaron con su enlace, la
media por isla y los temas que más gustan. Sirve para ajustar los temas. No gasta IA. Para alcance,
guardados y compartidos, el token necesita el permiso `instagram_manage_insights`; sin él cuenta solo
«me gusta» y comentarios. Se quita con `INFORME_SEMANAL=no`.

## Muro e historias

Para no cansar a los seguidores, al muro (Instagram y Facebook) van como mucho 3 noticias al día:
las más importantes de la cola, las de hora pico, la última hora y los avisos naranja o rojo de AEMET. El
cupo se reparte a lo largo del día. El resto sale solo en historias de Instagram y de la página de
Facebook. Los carruseles de las 8:00 y las 20:00 y la encuesta van aparte. Se cambia con la variable
`MAX_MURO_DIA`.

Las noticias ya no se publican como Reel (ni se generan sus vídeos): salen como imagen en el muro o
como historia. Para volver a los Reels de noticias, poner la variable `REELS_NOTICIAS=si`.

## Reels de leyendas

Los Reels ya no son de noticias: son leyendas e historias reales de Canarias (Gara y Jonay, Guayota,
San Borondón, el Garoé, Nelson en Santa Cruz, Timanfaya…), con dibujos planos animados por código
(sin IA, `plantillas/leyenda.html`) y narrados con una voz de ElevenLabs (o, si no hay clave de
ElevenLabs, de Google Text-to-Speech Chirp 3 HD). El texto sale palabra a palabra al ritmo de la voz.
Salen los miércoles y sábados a las 18:00 en Instagram y Facebook, en el orden de
`config/leyendas.yaml`; al acabar la lista se vuelve a empezar. Para añadir una leyenda basta con
escribirla en ese archivo (cada escena dura lo que tarda la voz).

- ElevenLabs: secreto `ELEVENLABS_API_KEY` y variable `VOZ_ELEVENLABS` (id de la voz). Plan Starter
  (~6 $/mes); el uso previsto (~8.000 caracteres al mes) cabe de sobra. Modelo: `MODELO_ELEVENLABS`.
- Alternativa: secreto `GOOGLE_TTS_KEY` (Google Cloud con Text-to-Speech habilitada).
- Variables: `LEYENDAS=no` lo apaga; `LEYENDAS_DIAS` (0 = lunes, por defecto `2,5`), `LEYENDAS_HORA`
  (`18`) y `VOZ_LEYENDAS` (`es-ES-Chirp3-HD-Charon`).
- Música de fondo: 10 piezas propias en `musica/leyendas/` (creadas con
  `herramientas/componer_musica_leyendas.py`, sin derechos de terceros), en cuatro ambientes:
  misterio, épica, romántica y tradicional (timple). Cada leyenda indica su ambiente con `musica:` y
  cada Reel coge una pieza distinta de las últimas usadas.
- Instagram no admite por la API Reels de más de ~40 s: recibe una versión corta (~35 s, campo
  `corta` de cada leyenda) y Facebook la entera. Variable `MAX_SEGUNDOS_INSTAGRAM` (por defecto 39).
- Muestra sin publicar: `python -m src.leyendas muestra gara-y-jonay salida.mp4` (añade `--corta`
  para la versión de Instagram).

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

## Historias y Reels

Cada noticia propuesta llega a Telegram con su imagen y, justo debajo, la vista previa del Reel
(vídeo vertical de unos 15-20 s, sin voz). Puedes elegir:

- **🖼 Publicar imagen**: se publica la imagen en el perfil.
- **🎬 Publicar Reel**: se publica el vídeo como Reel (también aparece en el perfil).
- **❌ Descartar**.

En los dos casos se publica además una historia con la noticia. Los Reels llevan de fondo una de las
sintonías propias de `musica/` (creadas con `herramientas/componer_musica.py`, sin derechos de terceros).
