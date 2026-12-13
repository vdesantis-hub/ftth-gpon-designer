# FTTH GPON Designer

Web app interna per progettare reti FTTH GPON su mappa: dal POP/OLT fino al PTE, con budget ottico e distinta
materiali calcolati dal disegno. Architettura e piano a fasi:
[documento di progetto](https://claude.ai/artifact/9d3x7ThCgRJo8Hguj6QmAt).

**Stato: fase 1 (fondamenta)** — login, progetti, mappa, import di civici ed edifici.

| Parte | Tecnologia |
| --- | --- |
| Frontend | React + TypeScript, MapLibre GL, Vite |
| Backend | Python, FastAPI, SQLAlchemy + GeoAlchemy2, Alembic |
| Database | PostgreSQL 16 + PostGIS 3.4 |
| Import GIS | pyogrio / GDAL (GeoJSON, GeoPackage, KML, shapefile in .zip) |

## Avvio rapido con Docker

```bash
cp .env.example .env          # imposta SECRET_KEY con una stringa lunga e casuale
docker compose up -d --build
docker compose exec backend python -m app.cli create-admin --email tu@esempio.it --name "Nome Cognome"
```

Poi apri <http://localhost:8080> e accedi con l'utente appena creato. Gli altri utenti li crea un amministratore
con `POST /api/users`; la documentazione interattiva dell'API è su <http://localhost:8080/api/docs>.

## Sviluppo

Serve PostgreSQL con PostGIS in locale (oppure solo il servizio `db` del compose: `docker compose up -d db` e
aggiungi `ports: ["5432:5432"]`).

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
