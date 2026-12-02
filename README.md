# pymap

Tool a riga di comando che genera una mappa vettoriale **SVG** (strade, fiumi/laghi,
ferrovie) a partire da dati [OpenStreetMap](https://www.openstreetmap.org), interrogando
[Overpass API](https://overpass-api.de/). Oltre all'SVG, genera automaticamente anche
un **JPG in formato di stampa A2** (420×594mm) della stessa mappa.

## Installazione

Richiede Python 3.10+. Dipendenze: `requests` (Overpass/Nominatim) e `Pillow` (rendering
raster del JPG).

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

Questo installa anche il comando `pymap` nell'ambiente virtuale (in alternativa, senza
installare il pacchetto, si può sempre lanciare `python -m pymap.cli ...`).

## Uso rapido

L'area geografica può essere specificata in tre modi (uno solo, mutuamente esclusivi):

### 1. Bounding box esplicito

```bash
pymap --bbox 41.8862 12.4644 41.8934 12.4740 -o output/quartiere.svg
```

### 2. Centro + raggio

```bash
pymap --center 41.8898 12.4692 --radius 500 -o output/quartiere.svg
# oppure in km:
pymap --center 41.8898 12.4692 --radius-km 1.5 -o output/quartiere.svg
```

### Scala fissa per la stampa

Con `--scale N` il JPG A2 esce esattamente in scala 1:N. pymap calcola da solo l'area
che riempie il foglio (al netto dei 12 mm di margine), a partire dal centro:

```bash
pymap --center 44.3530 11.7147 --scale 5000 --a2-orientation landscape -o output/imola.svg
```

A 1:5000 su A2 orizzontale l'area è 2850 × 1980 m: 1 km a terra = 200 mm sul foglio.
`--scale` funziona con `--center` o `--place` (usa il centro del luogo geocodificato) e
sostituisce `--radius`/`--radius-km`. Con `--shift E N` sposti il centro di qualche centinaio di metri, per esempio verso la parte costruita della città. La scala vale per il JPG; l'SVG mantiene le stesse
proporzioni dentro il suo canvas.

### 3. Nome di un luogo (geocodifica via Nominatim)

```bash
pymap --place "Trastevere, Roma, Italia" -o output/trastevere.svg
```

La geocodifica rispetta la usage policy di Nominatim (User-Agent identificativo,
massimo 1 richiesta al secondo). Il bounding box restituito da Nominatim può essere
allargato con `--bbox-pad 0.15` (+15% di margine su ogni lato).

## Esempi con personalizzazione dello stile

```bash
pymap --place "Bologna, Italia" \
  --width 2400 --height 1600 \
  --road-color "#2b2b2b" --road-width-scale 1.2 \
  --water-color "#5b9bd5" \
  --rail-color "#8a2be2" --rail-dasharray "8,4" \
  -o output/bologna.svg
```

Proiezione Mercator invece della equirettangolare di default:

```bash
pymap --center 45.4642 9.1900 --radius-km 2 --projection mercator -o output/milano.svg
```

## Opzioni principali

| Opzione | Descrizione | Default |
|---|---|---|
| `--bbox MIN_LAT MIN_LON MAX_LAT MAX_LON` | Bounding box esplicito | — |
| `--center LAT LON` | Centro area (richiede `--radius`/`--radius-km`) | — |
| `--place NOME` | Nome del luogo da geocodificare | — |
| `--radius` / `--radius-km` | Raggio intorno a `--center`, in metri/km | — |
| `--shift E N` | Sposta il centro di E metri a est e N metri a nord (negativi: ovest/sud) | — |
| `--municipio LAT LON` / `--municipio-place LUOGO` / `--municipio-center` | Disegna il simbolo del Municipio (in SVG e JPG) in un punto, in un luogo geocodificato o al centro della mappa | — |
| `--vicolo` / `--vicolo-at LAT LON` | Evidenzia in viola un vicolo cieco reale (30–120 m) entro 500 m dal Municipio, oppure quello più vicino al punto indicato | — |
| `--scale N` | Scala fissa 1:N del JPG A2 (con `--center` o `--place`) | — |
| `--bbox-pad` | Margine extra sul bbox risolto da `--place` (frazione) | `0.0` |
| `--width` / `--height` | Dimensioni canvas SVG in px | `1920` / `1080` |
| `--padding` | Margine minimo interno in px | `30` |
| `--projection` | `equirectangular` o `mercator` | `equirectangular` |
| `--background-color` | Colore di sfondo (SVG e JPG) | `#ffffff` |
| `--road-color`, `--road-width-scale` | Colore/spessore strade | `#4a4a4a`, `1.0` |
| `--water-color`, `--water-width-scale` | Colore/spessore fiumi e laghi | `#7fb3d5`, `1.0` |
| `--rail-color`, `--rail-dasharray`, `--rail-width-scale` | Colore/tratteggio/spessore ferrovie | `#555555`, `6,3`, `1.0` |
| `--decimals` | Decimali di arrotondamento coordinate SVG | `2` |
| `--timeout` | Timeout query Overpass (secondi) | `60` |
| `--max-area-km2` | Area massima consentita (controllo di sicurezza) | `400` |
| `--no-trams` | Escludi tram/subway/light_rail, solo `railway=rail` | disattivato |
| `-o`, `--output` | Percorso file SVG di output | `output/map.svg` |
| `--svg-only` | Salta la generazione del JPG A2 | disattivato |
| `--jpg-output` | Percorso del JPG (default: come `-o` con estensione `.jpg`) | — |
| `--dpi` | Risoluzione del JPG in DPI | `300` |
| `--a2-orientation` | `portrait` o `landscape` | `portrait` |
| `--jpg-quality` | Qualità di compressione JPEG (1-95) | `90` |
| `-v`, `-vv` | Aumenta verbosità (info / debug) | — |

Esegui `pymap --help` per l'elenco completo e aggiornato.

### Il JPG in formato A2

Ad ogni esecuzione, oltre all'SVG, viene generato anche un JPG in formato ISO A2
(420×594mm) con la stessa mappa, salvato di default accanto all'SVG con la stessa
base e estensione `.jpg` (es. `-o output/roma.svg` → anche `output/roma.jpg`).
Non usa un rasterizzatore SVG esterno: disegna direttamente la geometria proiettata
con Pillow, con spessori delle linee definiti in millimetri (non in px) così restano
proporzionati indipendentemente dal DPI scelto. A 300 DPI l'immagine è di ~4961×7016px
(o ruotata in `landscape`). Per generare solo l'SVG usa `--svg-only`.

## Cosa viene estratto

- **Strade** (`way[highway]`), raggruppate per stile in 6 categorie con spessori
  crescenti: `path` (footway/cycleway/track/pedestrian) < `residential` < `tertiary`
  < `secondary` < `primary` < `motorway`.
- **Corsi d'acqua** (`way[waterway]`: river/canal/stream/drain/ditch) come linee, più
  **laghi/bacini** (`way[natural=water]` e `relation[type=multipolygon][natural=water]`)
  come poligoni riempiti.
- **Ferrovie** (`way[railway]`: rail, tram, subway, light_rail — disattivabili con
  `--no-trams`), con tratteggio configurabile.

Ogni categoria finisce in un gruppo `<g>` SVG con `id`/`class` dedicati (es.
`g.road-motorway`, `g.waterway-river`, `g.railway-rail`), per poter ristilizzare
facilmente il file dopo la generazione (es. via CSS in un secondo momento).

## Note tecniche

- Le query Overpass hanno un timeout esplicito (`[timeout:N]`) e vengono ritentate
  con backoff esponenziale sugli errori transitori (429/5xx/406 — quest'ultimo perché
  alcuni mirror del servizio rifiutano lo User-Agent di default delle librerie HTTP).
- Prima di interrogare Overpass viene stimata l'area del bounding box: se supera
  `--max-area-km2` (default 400 km²) il comando si ferma subito con un errore chiaro,
  invece di lasciare che Overpass rifiuti la richiesta o vada in timeout dopo una
  lunga attesa.
- Se una categoria non ha elementi nell'area scelta, viene semplicemente omessa
  dall'SVG (nessun errore); se l'area non contiene alcun dato viene mostrato un
  warning e viene comunque scritto un SVG con il solo sfondo.
- La proiezione (equirettangolare corretta per la latitudine media, o Mercator)
  preserva le proporzioni dell'area e centra il contenuto nel canvas.
