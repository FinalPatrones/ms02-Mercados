# ms02 — Mercados

Microservicio de **Acciones UD**, plataforma web de day trading del proyecto final de *Diseño Arquitectural de Software y Patrones* (Universidad Distrital).

| Campo | Valor |
|---|---|
| ID | ms02 |
| Dominio | Mercado |
| Lenguaje / framework | Python · Django |
| Almacenamiento | db01 PostgreSQL (`bd_mercados`) · db04 redis-cache · db05 redis-state |
| Contratos | [contratos.md](contratos.md) (borrador) |
| Estado | Esqueleto del framework inicializado; sin lógica de negocio |

## Qué hace

Es la **fuente única de verdad de la información estática de los mercados**: qué mercados y acciones están habilitados, sus zonas horarias, horarios, feriados y restricciones, y si un mercado está abierto en un momento dado.

- Catálogo de mercados (NYSE, NASDAQ, LSE, TSE, ASX, según el alcance definido) con su zona horaria.
- Catálogo de acciones habilitadas por mercado: ticker, nombre de la empresa y sector.
- Horario regular, feriados y horarios especiales; restricciones temporales sobre un mercado o una acción.
- Responde "¿está abierto?" y calcula la próxima apertura (necesario para encolar órdenes fuera de horario).
- Planificador con **líder único** que publica `MercadoAbierto` y `MercadoCerrado` exactamente una vez.
- Módulo de administración para modificar horarios y publicar `HorarioMercadoCambiado`.

## Para qué lo hace

Las órdenes solo se pueden ejecutar con el mercado abierto, y las órdenes fuera de horario deben liberarse en el momento exacto de la apertura. Si cada servicio llevara su propio calendario, habría desacuerdos sobre cuándo abre un mercado y las órdenes encoladas podrían liberarse dos veces o ninguna. ms02 centraliza ese conocimiento y lo anuncia por eventos. Además permite que un administrador cambie horarios **sin desplegar código**.

## Cómo lo hace

**Stack previsto**

- Django con **Django Admin** para el módulo de configuración de mercados (CRUD administrativo casi sin código).
- `zoneinfo` (biblioteca estándar) para zonas horarias y cambios de horario de verano.
- Planificador con APScheduler o Celery beat.
- Cliente de RabbitMQ (por ejemplo `pika`/`kombu`) para publicar en inf02, vhost `/critico`.

**Líder único:** varias réplicas pueden estar corriendo, pero solo la que obtiene el lock `lock:scheduler-mercados` en db05 dispara los eventos de apertura y cierre. Así `MercadoAbierto` se anuncia una sola vez y ms04 no libera dos veces las órdenes encoladas.

**Caché de estado:** el estado abierto/cerrado de cada mercado se guarda en db04 (`mercado:{codigo}:estado`) para lecturas rápidas de ms04 y del frontend.

**Publicación de eventos:** outbox transaccional en `bd_mercados`.

**Datos**

| Almacén | Contenido |
|---|---|
| db01 · `bd_mercados` | mercados, acciones, horarios, feriados, restricciones, outbox |
| db04 | `mercado:{codigo}:estado` |
| db05 | `lock:scheduler-mercados` (elección de líder) |

**Eventos**

- Publica: `MercadoAbierto`, `MercadoCerrado`, `HorarioMercadoCambiado`.

**Principios de diseño**

| Principio | Qué facilita |
|---|---|
| Fuente única de verdad | Los horarios viven en un solo lugar; nadie duplica calendarios. |
| Configuración sobre código | Cambiar un horario o feriado no requiere desplegar. |
| Exclusión mutua (líder único) | La apertura se anuncia una sola vez aunque haya varias réplicas. |
| Separación por tasa de cambio | Lo estático (ms02) está separado de lo que cambia cada segundo (ms03). |

## Pendientes

- **PV-01:** alcance de bolsas. Alpaca solo cubre EE. UU.; LSE, TSE y ASX dependen del acta de constitución.

## Ejecución local

Esqueleto generado con `django-admin startproject config .` (Django 6.1.2) y la app `mercados`.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py test        # pruebas
python manage.py runserver   # levanta el servicio en http://localhost:8000
```

Requiere Python 3.12 o superior. Por ahora usa SQLite; la conexión a db01 (PostgreSQL) se configura al implementar.

## Referencias

- Catálogo de arquitectura, sección 3.1.
- [contratos.md](contratos.md)
