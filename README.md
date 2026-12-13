# FTTH GPON Designer

Web app interna per progettare reti FTTH GPON su mappa: dal POP/OLT fino al PTE, con budget ottico e distinta
materiali calcolati dal disegno. Architettura e piano a fasi:
[documento di progetto](https://claude.ai/artifact/9d3x7ThCgRJo8Hguj6QmAt).

**Stato: fase 2 (infrastruttura e nodi)** — login, progetti, import di civici ed edifici, disegno di nodi
(POP, armadi, muffole, PTE, pozzetti, pali) e tratte per tipo di posa con tubi e minitubi, riepilogo dei metri.

| Parte | Tecnologia |
| --- | --- |
| Frontend | React + TypeScript, MapLibre GL, Vite |
| Backend | Python, FastAPI, SQLAlchemy + GeoAlchemy2, Alembic |
| Database | PostgreSQL 16 + PostGIS 3.4 |
| Import GIS | pyogrio / GDAL (GeoJSON, GeoPackage, KML, shapefile in .zip) |

## Installazione

Per il server aziendale Ubuntu (HTTPS con Caddy e backup notturno del database) segui
[docs/installazione-ubuntu.md](docs/installazione-ubuntu.md). In breve:

```bash
cp .env.example .env          # imposta SECRET_KEY, DB_PASSWORD e SITE_ADDRESS
docker compose up -d --build
docker compose exec backend python -m app.cli create-admin --email tu@azienda.it --name "Nome Cognome"
```

Poi apri `https://<SITE_ADDRESS>`. Gli altri utenti li crea un amministratore con `POST /api/users`; la
documentazione interattiva dell'API è su `https://<SITE_ADDRESS>/api/docs`.

## Sviluppo

Serve PostgreSQL con PostGIS in locale (oppure un container `postgis/postgis:16-3.4` con la porta 5432 esposta).

```bash
# Backend
cd backend
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
cp .env.example .env
.venv/bin/alembic upgrade head
.venv/bin/python -m app.cli create-admin --email tu@esempio.it --name "Nome"
.venv/bin/uvicorn app.main:app --reload            # http://localhost:8000/api/docs

# Test (usano il database ftth_test)
createdb -U ftth ftth_test
.venv/bin/python -m pytest

# Frontend
cd ../frontend
npm install
npm run dev                                         # http://localhost:5173, /api inoltrato alla porta 8000
```

## Import di civici ed edifici

Formati: GeoJSON, GeoPackage, KML, shapefile compresso in `.zip`. Il sistema di riferimento viene convertito in
WGS84; senza CRS dichiarato si assume WGS84. I poligoni vengono salvati come sagoma più un punto interno.

I campi vengono riconosciuti da nomi comuni (senza distinzione tra maiuscole e minuscole), oppure indicati a mano
nella finestra di import:

| Dato | Nomi riconosciuti |
| --- | --- |
| Indirizzo | indirizzo, via, address, toponimo, odonimo |
| Civico | civico, numero, num_civ, n_civico, housenumber |
| Unità immobiliari | ui, uiu, unita, n_ui, num_ui, unita_immobiliari, units, abitazioni |
| Tipo edificio | tipo, tipologia, kind, tipo_edificio |

## Cartografia

La mappa di base usa le tile standard di OpenStreetMap, adatte a un uso leggero. Per un uso intenso o per le
ortofoto imposta `VITE_ORTHO_TILES` con un servizio di cui hai i diritti d'uso.

## Disegno della rete

- **Nodi**: scegli il tipo nella barra a sinistra e clicca sulla mappa. Il codice (es. `PZ-001`, `PTE-003`) viene
  assegnato in automatico e si può cambiare.
- **Tratte**: scegli il tipo di posa, clicca i punti, chiudi con doppio clic o Invio. Backspace toglie l'ultimo
  punto, Esc annulla. Il cursore si aggancia a nodi e vertici vicini; gli estremi entro 3 m da un nodo vengono
  collegati a quel nodo.
- **Modifica**: con *Seleziona* clicca un nodo o una tratta per modificarne attributi, tubi e minitubi. Un nodo
  selezionato si può trascinare, e le tratte collegate lo seguono.
- **Riepilogo**: metri per tipo di posa, metri di tubo per diametro e numero di nodi per tipo.
