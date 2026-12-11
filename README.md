# Cuánto reservar para una slice de voz crítica en 5G SA

Scripts, configuración y resultados del trabajo que hicimos para el curso Redes Inalámbricas y Móviles II (FIEE, UNI, 2026).

Autores: Gabriel Marcelo Ferré Castro y Guillermo Alfonso Pérez Loyola.

En una emergencia, los rescatistas comparten la red con un público que la está saturando. Con slicing se les puede reservar capacidad, pero hay que decidir cuánta. Aquí lo medimos: N llamadas de voz piden una demanda D, les reservamos R = k·D en un enlace congestionado y buscamos a partir de qué k la voz cumple. Consideramos que cumple si el percentil 99 del retardo de ida no pasa de 75 ms y la pérdida no pasa de 1 %. Los 75 ms son el Packet Delay Budget del 5QI 65; el 1 % es un umbral nuestro.

![Arquitectura del laboratorio](docs/arquitectura.png)

Todo corre en una VM. free5GC hace de núcleo y UERANSIM emula el gNB y dos UE, uno por slice. La reserva se aplica en N6, después de la UPF, con colas HTB de Open vSwitch. En N3 no se puede clasificar por la IP del UE porque va dentro del túnel GTP-U.

## Resultados

| k | Corridas | No cumplen | Sin interrupciones | De ellas, no cumplen |
|---|---|---|---|---|
| sin reserva | 90 | 90 | – | – |
| 0,9 | 90 | 90 | – | – |
| 1,0 | 180 | 27 | 144 | 0 |
| 1,1 | 180 | 27 | 137 | 0 |
| 1,25 | 180 | 24 | 151 | 0 |
| 1,5 | 90 | 21 | 67 | 0 |
| 2,0 | 90 | 14 | 73 | 0 |

Sin reserva, el P99 mediano va de 0,76 a 1,7 s, según la capacidad y la carga. Con k ≥ 1 baja a 1,2 ms en las corridas sin interrupciones.

Las corridas que fallan con k ≥ 1 tienen una interrupción antes de la cola, y ahí la reserva no ayuda. Buena parte venía del ARP: la UPF preguntaba por la MAC de `dn`, la pregunta caía en la cola del público, que estaba llena, y la voz se cortaba uno o dos segundos. Al mandar ese ARP a la cola de voz, los cortes bajaron de 50 a 6 en 270 corridas con los mismos parámetros. Contamos como corte una interrupción en la que se pierde al menos el 90 % de los paquetes.

También hubo retenciones de medio segundo en las que los paquetes llegan tarde pero no se pierden. No encontramos la causa; sospechamos del emulador de radio. Con k = 1 la cola no se recupera de ellas, porque no le sobra capacidad para vaciarse. Por eso conviene dejar algo de margen:

    k ≥ (h + T) / (T + 0,075)

donde h es la duración de la retención y T el tiempo en que se quiere volver a la normalidad, ambos en segundos. Para h = 0,6 y T = 5 sale k = 1,10.

## Qué hace falta

Lo probamos con estas versiones:

- Ubuntu 22.04.5, 4 vCPU y 8 GB de RAM
- free5GC v4.2.3 (free5gc-compose) con gtp5g 0.9.5
- UERANSIM, commit 48554b7, compilado en `~/UERANSIM`
- Open vSwitch 2.17.12, irtt 0.9.0, iperf3 3.9
- Python 3.10 con lo que está en `requirements.txt`

Los scripts buscan free5GC en `~/free5gc-compose` y usan `sudo` para tocar la red.

Antes de empezar hay que cambiar dos cosas en free5GC:

1. Registrar los dos UE en la WebUI con tarificación offline. Los datos están en `config/ue-mc.yaml` y `config/ue-be.yaml`; las claves son las de ejemplo de UERANSIM.
2. Subir `urrThreshold` en `smfcfg.yaml` de 1000 a 100000000000. Con el valor original el SMF recibe un reporte por cada kB de tráfico, y en nuestro caso llegó a 6,6 GB de memoria antes de que el sistema lo matara.

## Cómo se usa

Levantar el laboratorio y hacer una corrida de 10 llamadas con k = 1,25 sobre un enlace de 10 Mb/s, con 20 Mb/s de carga:

```bash
./scripts/start_all.sh
RES=results ./scripts/run_case.sh prueba 10000 1070 10 20000 30 1
```

Los argumentos son etiqueta, C, R, llamadas, carga (las tasas en kb/s), duración en segundos y número de repetición. Si se repite una corrida con los mismos valores, se borra la anterior.

Los barridos completos. El primero tarda unas 8 horas y el segundo unas 3:

```bash
RES=mi_barrido ./scripts/sweep.sh
ARP_CRIT=1 RES=mi_barrido_arp ./scripts/sweep.sh
```

El segundo fue con la regla de ARP y solo con k = 1,0, 1,1 y 1,25. `sweep.sh` genera siempre el plan completo, así que para repetirlo igual hay que copiar antes `barrido_arp/plan.txt` a la carpeta nueva.

UERANSIM a veces pierde la conexión entre el UE y el gNB. El barrido lo comprueba antes de cada corrida y, si hace falta, reinicia todo. Nos pasó seis veces en total (`reinicios.log`).

Para ver las colas en vivo, `python3 scripts/panel.py` y abrir el puerto 8765. Para apagar, `./scripts/stop_all.sh`.

## Datos

- `barrido/` y `barrido_arp/`: una fila por corrida en `resultados.csv`, con 630 y 270 corridas. El primero tiene 632 filas porque dos se repitieron; vale la más reciente.
- `diag/`: la prueba de 60 s con la que encontramos lo del ARP, con y sin la regla.
- `analisis/`: lo que sale de `analyze.py`, con el resumen en `resumen.txt` y las figuras en `figs/`.

Los datos crudos pesan 1,7 GB y no están aquí. Sin ellos `analyze.py` no corre, pero las figuras sí se pueden rehacer:

```bash
python3 scripts/figuras.py analisis diag analisis/figs
```

## Limitaciones

La radio es emulada, así que esto solo dice algo del transporte, y solo en uplink. La voz es de tasa constante, sin supresión de silencios. Son cinco repeticiones de 30 s por configuración: alcanza para acotar la probabilidad de falla en 0,5 %, no para hablar de confiabilidades más altas.
