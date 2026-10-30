# ms02 — Mercados

## 1. Descripción

ms02 — Mercados es la fuente única de verdad de la información estática del
dominio Mercado: catálogo de bolsas, acciones habilitadas, zonas horarias,
horarios regulares, feriados, horarios especiales y restricciones. También
responde si un mercado está abierto y cuál es su próxima apertura, y publica
los eventos `MercadoAbierto`, `MercadoCerrado` y `HorarioMercadoCambiado`.

No sirve precios, volúmenes ni variaciones: esos datos pertenecen a ms03
(Datos de Mercado).

## 2. Tabla resumen de endpoints

| Método | Ruta pública | Propósito |
|---|---|---|
| GET | `/api/mercados` | Lista los mercados con su estado actual y horario regular. |
| GET | `/api/mercados/{codigo}` | Detalle de un mercado: zona horaria, horario y restricciones vigentes. |
| GET | `/api/mercados/{codigo}/estado` | Indica si el mercado está abierto y la próxima apertura/cierre. |
| GET | `/api/mercados/{codigo}/calendario` | Feriados y horarios especiales del mercado. |
| GET | `/api/mercados/{codigo}/acciones` | Acciones habilitadas para operar en el mercado. |
| GET | `/api/acciones/{ticker}` | Propiedades estáticas de una acción. |
| PUT | `/api/admin/mercados/{codigo}/horario` | Modifica el horario regular; publica `HorarioMercadoCambiado`. |
| POST | `/api/admin/mercados/{codigo}/feriados` | Registra un feriado o un horario especial. |
| POST | `/api/admin/mercados/{codigo}/restricciones` | Crea una restricción temporal de mercado o de acción. |
| DELETE | `/api/admin/mercados/{codigo}/restricciones?id={id}` | Retira una restricción temporal. |
| POST | `/api/admin/mercados/{codigo}/acciones/{ticker}` | Habilita una acción en el mercado. |
| DELETE | `/api/admin/mercados/{codigo}/acciones/{ticker}` | Deshabilita una acción en el mercado. |

> `GET /salud` no pasa por el Gateway, no requiere JWT y se usa para health
> checks internos.

## 3. Detalle técnico de los endpoints

### Convenciones comunes

- **Base pública:** `https://<host>/api` a través de inf01 (Nginx).
- **Autenticación:** `Authorization: Bearer <JWT>` emitido por ms01 en todas las
  rutas. En `/api/admin/*` el JWT debe incluir el rol `administrador`.
- **Cuerpo:** `Content-Type: application/json` en `PUT` y `POST`.
- **Fechas y horas:** `date-time` en ISO 8601 UTC (`2026-10-30T13:30:00Z`), horas
  en `HH:MM:SS`, fechas en `YYYY-MM-DD` y zonas horarias IANA
  (`America/New_York`).
- **Códigos de mercado:** `NYSE`, `NASDAQ`, `LSE`, `TSE`, `ASX`. Alcance inicial:
  `NYSE` y `NASDAQ`.
- **Errores:** `Content-Type: application/problem+json` con el formato RFC 7807:

```json
{
  "type": "https://accionesud.example/errores/no-encontrado",
  "title": "No encontrado",
  "status": 404,
  "detail": "No existe el mercado con código XYZ.",
  "instance": "/api/mercados/XYZ"
}
```

En errores `400` puede aparecer `errores` con el detalle por campo:

```json
{
  "type": "https://accionesud.example/errores/validacion",
  "title": "Datos inválidos",
  "status": 400,
  "detail": "El campo cierre debe ser posterior a apertura.",
  "instance": "/api/admin/mercados/NYSE/horario",
  "errores": [
    {
      "campo": "cierre",
      "mensaje": "Debe ser posterior a apertura."
    }
  ]
}
```

### GET `/api/mercados`

Devuelve el catálogo de mercados con su estado actual.

- **Parámetros:** ninguno.
- **Cabeceras:** `Authorization: Bearer <JWT>`.

**Respuesta `200`:**

```json
[
  {
    "codigo": "NYSE",
    "nombre": "New York Stock Exchange",
    "pais": "US",
    "zonaHoraria": "America/New_York",
    "moneda": "USD",
    "estado": "cerrado",
    "apertura": "09:30:00",
    "cierre": "16:00:00",
    "proximaApertura": "2026-10-30T13:30:00Z",
    "proximoCierre": null
  },
  {
    "codigo": "NASDAQ",
    "nombre": "Nasdaq Stock Market",
    "pais": "US",
    "zonaHoraria": "America/New_York",
    "moneda": "USD",
    "estado": "cerrado",
    "apertura": "09:30:00",
    "cierre": "16:00:00",
    "proximaApertura": "2026-10-30T13:30:00Z",
    "proximoCierre": null
  }
]
```

**Errores:** `401` JWT ausente o vencido; `500` error interno.

### GET `/api/mercados/{codigo}`

Devuelve el detalle del mercado: horario regular, días de operación y
restricciones vigentes.

- **Parámetros:** `codigo` (path, obligatorio): código del mercado.
- **Cabeceras:** `Authorization: Bearer <JWT>`.

**Respuesta `200`:**

```json
{
  "codigo": "NYSE",
  "nombre": "New York Stock Exchange",
  "pais": "US",
  "zonaHoraria": "America/New_York",
  "moneda": "USD",
  "estado": "cerrado",
  "apertura": "09:30:00",
  "cierre": "16:00:00",
  "proximaApertura": "2026-10-30T13:30:00Z",
  "proximoCierre": null,
  "diasOperacion": ["LUNES", "MARTES", "MIERCOLES", "JUEVES", "VIERNES"],
  "horarioRegular": {
    "apertura": "09:30:00",
    "cierre": "16:00:00",
    "zonaHoraria": "America/New_York",
    "diasOperacion": ["LUNES", "MARTES", "MIERCOLES", "JUEVES", "VIERNES"]
  },
  "restriccionesVigentes": [
    {
      "id": "2f1a3b4c-5d6e-7f8a-9b0c-1d2e3f4a5b6c",
      "codigoMercado": "NYSE",
      "alcance": "accion",
      "ticker": "TSLA",
      "tipo": "suspension",
      "descripcion": "Suspensión por noticia material",
      "desde": "2026-10-30T14:00:00Z",
      "hasta": "2026-10-30T15:00:00Z",
      "activa": true,
      "creada": "2026-10-30T13:55:00Z"
    }
  ],
  "actualizado": "2026-10-30T09:12:00Z"
}
```

**Errores:** `401` JWT ausente o vencido; `404` mercado inexistente; `500` error
interno.

### GET `/api/mercados/{codigo}/estado`

Indica si el mercado acepta órdenes en este instante y cuándo ocurre el próximo
cambio de estado.

- **Parámetros:** `codigo` (path, obligatorio): código del mercado.
- **Cabeceras:** `Authorization: Bearer <JWT>`.

**Respuesta `200`:**

```json
{
  "codigo": "NYSE",
  "estado": "cerrado",
  "abierto": false,
  "proximaApertura": "2026-10-30T13:30:00Z",
  "proximoCierre": null,
  "proximoEvento": "Apertura 09:30 ET",
  "motivo": "horario_regular",
  "actualizado": "2026-10-30T09:12:00Z"
}
```

`motivo` puede ser `horario_regular`, `horario_especial`, `feriado` o
`restriccion`.

**Errores:** `401` JWT ausente o vencido; `404` mercado inexistente; `500` error
interno.

### GET `/api/mercados/{codigo}/calendario`

Devuelve los feriados y horarios especiales del mercado.

- **Parámetros:** `codigo` (path, obligatorio): código del mercado.
- **Cabeceras:** `Authorization: Bearer <JWT>`.

**Respuesta `200`:**

```json
{
  "codigo": "NYSE",
  "zonaHoraria": "America/New_York",
  "feriados": [
    {
      "id": "7d9f2f0e-9d5a-4e6b-8a1c-2f3d4e5f6a7b",
      "codigoMercado": "NYSE",
      "fecha": "2026-12-25",
      "nombre": "Navidad",
      "tipo": "feriado",
      "cerrado": true,
      "apertura": null,
      "cierre": null,
      "actualizado": "2026-01-15T00:00:00Z"
    }
  ],
  "horariosEspeciales": [
    {
      "id": "1a2b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d",
      "codigoMercado": "NYSE",
      "fecha": "2026-11-27",
      "nombre": "Cierre temprano (Black Friday)",
      "tipo": "horario_especial",
      "cerrado": false,
      "apertura": "09:30:00",
      "cierre": "13:00:00",
      "actualizado": "2026-01-15T00:00:00Z"
    }
  ],
  "actualizado": "2026-10-30T09:12:00Z"
}
```

**Errores:** `401` JWT ausente o vencido; `404` mercado inexistente; `500` error
interno.

### GET `/api/mercados/{codigo}/acciones`

Lista las acciones habilitadas para operar en el mercado.

- **Parámetros:** `codigo` (path, obligatorio): código del mercado.
- **Cabeceras:** `Authorization: Bearer <JWT>`.

**Respuesta `200`:**

```json
[
  {
    "ticker": "AAPL",
    "empresa": "Apple Inc.",
    "sector": "Tecnología",
    "codigoMercado": "NASDAQ",
    "moneda": "USD",
    "estado": "habilitada",
    "habilitada": true,
    "actualizado": "2026-10-28T18:00:00Z"
  },
  {
    "ticker": "MSFT",
    "empresa": "Microsoft Corporation",
    "sector": "Tecnología",
    "codigoMercado": "NASDAQ",
    "moneda": "USD",
    "estado": "habilitada",
    "habilitada": true,
    "actualizado": "2026-10-28T18:00:00Z"
  }
]
```

**Errores:** `401` JWT ausente o vencido; `404` mercado inexistente; `500` error
interno.

### GET `/api/acciones/{ticker}`

Devuelve las propiedades estáticas de una acción. No incluye cotización.

- **Parámetros:** `ticker` (path, obligatorio): ticker de la acción (ej. `AAPL`).
- **Cabeceras:** `Authorization: Bearer <JWT>`.

**Respuesta `200`:**

```json
{
  "ticker": "AAPL",
  "empresa": "Apple Inc.",
  "sector": "Tecnología",
  "codigoMercado": "NASDAQ",
  "moneda": "USD",
  "estado": "habilitada",
  "habilitada": true,
  "actualizado": "2026-10-28T18:00:00Z"
}
```

**Errores:** `401` JWT ausente o vencido; `404` acción inexistente; `500` error
interno.

### PUT `/api/admin/mercados/{codigo}/horario`

Actualiza el horario regular del mercado. Al confirmar la transacción publica
`HorarioMercadoCambiado` mediante outbox.

- **Parámetros:** `codigo` (path, obligatorio): código del mercado.
- **Cabeceras:** `Authorization: Bearer <JWT con rol administrador>` y
  `Content-Type: application/json`.

**Cuerpo de la petición:**

```json
{
  "apertura": "09:30:00",
  "cierre": "16:00:00",
  "zonaHoraria": "America/New_York",
  "diasOperacion": ["LUNES", "MARTES", "MIERCOLES", "JUEVES", "VIERNES"],
  "vigenteDesde": "2026-11-01"
}
```

`zonaHoraria` y `diasOperacion` son opcionales; si se omiten se conserva la
configuración actual. `cierre` debe ser posterior a `apertura`.

**Respuesta `200`:** mismo esquema `MercadoDetalle` de
`GET /api/mercados/{codigo}`.

**Errores:** `400` datos inválidos; `401` JWT ausente o vencido; `403` sin rol
administrador; `404` mercado inexistente; `500` error interno.

### POST `/api/admin/mercados/{codigo}/feriados`

Registra un feriado o un horario especial.

- **Parámetros:** `codigo` (path, obligatorio): código del mercado.
- **Cabeceras:** `Authorization: Bearer <JWT con rol administrador>` y
  `Content-Type: application/json`.

**Cuerpo para un feriado:**

```json
{
  "fecha": "2026-12-25",
  "nombre": "Navidad",
  "tipo": "feriado",
  "cerrado": true
}
```

**Cuerpo para un horario especial:**

```json
{
  "fecha": "2026-11-27",
  "nombre": "Cierre temprano (Black Friday)",
  "tipo": "horario_especial",
  "cerrado": false,
  "apertura": "09:30:00",
  "cierre": "13:00:00"
}
```

**Respuesta `201`:**

```json
{
  "id": "7d9f2f0e-9d5a-4e6b-8a1c-2f3d4e5f6a7b",
  "codigoMercado": "NYSE",
  "fecha": "2026-12-25",
  "nombre": "Navidad",
  "tipo": "feriado",
  "cerrado": true,
  "apertura": null,
  "cierre": null,
  "actualizado": "2026-10-30T13:55:00Z"
}
```

**Errores:** `400` datos inválidos; `401` JWT ausente o vencido; `403` sin rol
administrador; `404` mercado inexistente; `409` ya existe un evento para esa
fecha; `500` error interno.

### POST `/api/admin/mercados/{codigo}/restricciones`

Crea una restricción temporal sobre el mercado completo o sobre una acción.

- **Parámetros:** `codigo` (path, obligatorio): código del mercado.
- **Cabeceras:** `Authorization: Bearer <JWT con rol administrador>` y
  `Content-Type: application/json`.

**Cuerpo de la petición:**

```json
{
  "alcance": "accion",
  "ticker": "TSLA",
  "tipo": "suspension",
  "descripcion": "Suspensión por noticia material",
  "desde": "2026-10-30T14:00:00Z",
  "hasta": "2026-10-30T15:00:00Z"
}
```

`ticker` es obligatorio cuando `alcance` es `accion`. `tipo` puede ser
`suspension`, `limite_operacion`, `horario_restringido` u `otro`.

**Respuesta `201`:**

```json
{
  "id": "2f1a3b4c-5d6e-7f8a-9b0c-1d2e3f4a5b6c",
  "codigoMercado": "NYSE",
  "alcance": "accion",
  "ticker": "TSLA",
  "tipo": "suspension",
  "descripcion": "Suspensión por noticia material",
  "desde": "2026-10-30T14:00:00Z",
  "hasta": "2026-10-30T15:00:00Z",
  "activa": true,
  "creada": "2026-10-30T13:55:00Z"
}
```

**Errores:** `400` datos inválidos; `401` JWT ausente o vencido; `403` sin rol
administrador; `404` mercado o acción inexistente; `409` restricción en
conflicto; `500` error interno.

### DELETE `/api/admin/mercados/{codigo}/restricciones?id={id}`

Retira una restricción temporal.

- **Parámetros:**
  - `codigo` (path, obligatorio): código del mercado.
  - `id` (query, obligatorio): UUID de la restricción.
- **Cabeceras:** `Authorization: Bearer <JWT con rol administrador>`.

**Respuesta `204`:** sin cuerpo.

**Errores:** `400` `id` ausente o inválido; `401` JWT ausente o vencido; `403`
sin rol administrador; `404` restricción inexistente; `500` error interno.

### POST `/api/admin/mercados/{codigo}/acciones/{ticker}`

Habilita una acción para que pueda operarse en el mercado.

- **Parámetros:**
  - `codigo` (path, obligatorio): código del mercado.
  - `ticker` (path, obligatorio): ticker de la acción.
- **Cabeceras:** `Authorization: Bearer <JWT con rol administrador>`.

**Respuesta `200`:**

```json
{
  "ticker": "AAPL",
  "empresa": "Apple Inc.",
  "sector": "Tecnología",
  "codigoMercado": "NASDAQ",
  "moneda": "USD",
  "estado": "habilitada",
  "habilitada": true,
  "actualizado": "2026-10-30T13:00:00Z"
}
```

**Errores:** `400` ticker inválido; `401` JWT ausente o vencido; `403` sin rol
administrador; `404` mercado o acción inexistente; `500` error interno.

### DELETE `/api/admin/mercados/{codigo}/acciones/{ticker}`

Deshabilita una acción para que no pueda operarse en el mercado.

- **Parámetros:**
  - `codigo` (path, obligatorio): código del mercado.
  - `ticker` (path, obligatorio): ticker de la acción.
- **Cabeceras:** `Authorization: Bearer <JWT con rol administrador>`.

**Respuesta `200`:**

```json
{
  "ticker": "AAPL",
  "empresa": "Apple Inc.",
  "sector": "Tecnología",
  "codigoMercado": "NASDAQ",
  "moneda": "USD",
  "estado": "deshabilitada",
  "habilitada": false,
  "actualizado": "2026-10-30T13:00:00Z"
}
```

**Errores:** `400` ticker inválido; `401` JWT ausente o vencido; `403` sin rol
administrador; `404` mercado o acción inexistente; `500` error interno.

### GET `/salud`

Health check interno. No pasa por el Gateway y no requiere JWT.

- **Parámetros:** ninguno.
- **Cabeceras:** ninguna.

**Respuesta `200`:**

```json
{
  "servicio": "ms02",
  "estado": "ok",
  "version": "1.0.0",
  "dependencias": {
    "db01": "ok",
    "db04": "ok",
    "db05": "ok"
  }
}
```
