# FTTH GPON Designer

Web app interna per progettare reti FTTH GPON su mappa: dal POP/OLT fino al PTE, con budget ottico e distinta
materiali calcolati dal disegno. Architettura e piano a fasi:
[documento di progetto](https://claude.ai/artifact/9d3x7ThCgRJo8Hguj6QmAt).

Comprende import di civici ed edifici, disegno di nodi e tratte con tubi, cavi, splitter con fibre assegnate in
automatico, giunzioni e ODF, budget ottico, controlli, distinta, documentazione ed export, e per la gestione della
rete stato degli elementi, storico con annulla, guasti con clienti coinvolti, ricerca OTDR e foto. Il **manuale
d'uso** per gli utenti è nell'app (link **Manuale** in alto, pagina `/manuale`).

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

## Accesso e ruoli

L'app è pensata per stare su internet, quindi l'accesso è protetto:

- **Password** di almeno 12 caratteri, con almeno tre tipi tra minuscole, maiuscole, cifre e simboli; niente password comuni o con il proprio nome.
- **Verifica in due passi obbligatoria**: al primo accesso ognuno inquadra un codice QR con un'app di autenticazione (Google Authenticator, Microsoft Authenticator, Authy…) e poi a ogni accesso scrive il codice di 6 cifre. Riceve anche 10 codici di recupero da conservare, utili se perde il telefono.
- **Blocco** dell'account per 15 minuti dopo 5 password sbagliate, e limite di tentativi per indirizzo IP.
- **Sessione** in un cookie protetto (HttpOnly, Secure, SameSite=Strict): si esce dopo 60 minuti senza attività e comunque dopo 12 ore. Cambiare password chiude le altre sessioni.
- **Registro** di accessi, tentativi falliti e modifiche, visibile agli amministratori.
- Intestazioni di sicurezza (CSP, HSTS, blocco dell'inserimento in altri siti) già configurate in nginx e Caddy.

| Ruolo | Cosa può fare |
|---|---|
| Amministratore | tutto, compresi utenti e registro |
| Progettista | crea e modifica progetti e rete |
| Tecnico | vede tutto; modifica cartelle, giunzioni, ODF, note dei nodi e stato degli elementi; segnala e chiude guasti; carica foto |
| Consultazione | vede, stampa la documentazione ed esporta |

L'amministratore crea gli utenti da **Utenti** (in alto a destra): l'app genera una password provvisoria da comunicare a voce, che l'utente cambia al primo accesso. Da lì si cambia email (solo gli amministratori, per sé e per gli altri), ruolo, si disattiva un utente, si reimposta la password o si azzera la verifica in due passi (per chi ha cambiato telefono).

Dal server, se l'unico amministratore resta fuori:

```bash
docker compose exec backend python -m app.cli reset-2fa --email tu@azienda.it   # riattiva la verifica al prossimo accesso
docker compose exec backend python -m app.cli unlock --email tu@azienda.it      # sblocca dopo troppi tentativi
docker compose exec backend python -m app.cli set-email --email vecchia@azienda.it --new-email nuova@azienda.it
```

Gli utenti già esistenti prima di questo aggiornamento diventano Amministratore (se lo erano) o Progettista, e al primo accesso attivano l'app di autenticazione.

## Sviluppo

Serve PostgreSQL con PostGIS in locale (oppure un container `postgis/postgis:16-3.4` con la porta 5432 esposta).

```bash
# Backend
cd backend
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
cp .env.example .env
.venv/bin/alembic upgrade head
.venv/bin/python -m app.cli create-admin --email tu@esempio.it --name "Nome"
.venv/bin/uvicorn app.main:app --reload            # http://localhost:8000/api/docs (con API_DOCS=true)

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

### Satellite di Esri (consigliato)

Con una chiave di **ArcGIS Location Platform** compaiono i pulsanti **Satellite** e **Ibrido** (satellite con strade
e nomi) sulla mappa, e gli sfondi **Satellite Esri** e **Ibrido Esri** per le tavole PDF e la documentazione. La
chiave resta sul server: il browser chiede le tessere all'app, che le chiede a Esri senza salvarle su disco.

1. Su [location.arcgis.com](https://location.arcgis.com) crea un account ArcGIS Location Platform (gratuito: ogni mese
   2 milioni di tessere comprese, poi si paga a consumo solo se aggiungi un metodo di pagamento).
2. Nel portale apri **Content → New item → Developer credentials → API key credentials**.
3. Nei permessi (privileges), in **Location services**, spunta **Basemaps** (immagini satellitari) e, se compare a parte,
   **Static basemap tiles** (strade e nomi dell'ibrido). Crea la chiave e copiala subito: viene mostrata una sola volta.
4. Nel file `.env` del server scrivi `ESRI_API_KEY=la-tua-chiave` e riavvia con `docker compose up -d`.

Se la chiave non può usare le tessere statiche, l'ibrido prende strade e nomi dagli strati di riferimento pubblici di
Esri (World Transportation e World Boundaries and Places). Se le immagini non compaiono,
`docker compose logs backend | grep -i esri` mostra la risposta di Esri.

### Satellite di Google

**Attenzione:** dall'8 luglio 2025 Google non dà più il satellite della Map Tiles API ai progetti con fatturazione
nello Spazio economico europeo (errore 403 "not available for your account and region"). In Italia usa Esri.


Con una chiave della **Map Tiles API** di Google compaiono i pulsanti **Satellite Google** e **Ibrido Google**
(satellite con strade e nomi) sulla mappa, e gli stessi due sfondi per le tavole PDF. La chiave resta sul server: il browser chiede le tessere all'app, che le
inoltra a Google senza salvarle (come chiedono le regole d'uso); logo e copyright di Google sono sempre visibili.

1. Su [console.cloud.google.com](https://console.cloud.google.com) crea un progetto e attiva la fatturazione
   (c'è una quota gratuita mensile, poi si paga a consumo).
2. In "API e servizi" → "Libreria" abilita **Map Tiles API**.
3. In "Credenziali" crea una **chiave API**; nelle restrizioni scegli "Limita chiave" → Map Tiles API e, se il server
   esce su internet con un IP fisso, limita la chiave a quell'indirizzo IP.
4. Nel file `.env` del server scrivi `GOOGLE_MAPS_API_KEY=la-tua-chiave` e riavvia con `docker compose up -d`.

### Strati WFS (geoportale di Roma Capitale)

Il pulsante **Scarica da WFS (geoportale)** elenca gli strati del servizio WFS del
[geoportale di Roma Capitale](https://geoportale.comune.roma.it/servizi/) e scarica gli elementi nell'area visibile
della mappa (al massimo 5.000 per volta, area fino a circa 20 × 20 km). Lo strato può diventare:

- uno **strato di riferimento** sulla mappa, con colore, visibilità ed eliminazione nel pannello "Strati WFS"; clic
  su un elemento per vederne gli attributi;
- **edifici e civici** del progetto, come un import da file (riconosce indirizzo, civico e unità immobiliari).

Altri servizi WFS si aggiungono nel `.env` con `WFS_SERVERS` (`Nome|url` separati da `;`): il server scarica solo da
questi indirizzi.

### Ricerca di vie e civici

In alto a destra sulla mappa (in basso su tablet e telefono) c'è la casella **Cerca via o civico**: si scrive, per esempio,
"via Appia Nuova 10" e si preme Invio. Prima compaiono i civici del progetto che corrispondono, poi vie e luoghi da
OpenStreetMap (servizio Nominatim, preferendo la zona inquadrata). Clic su un risultato: la mappa ci va e mette un
segnaposto; ✕ lo toglie. La ricerca parte solo all'invio e i risultati restano in memoria, come chiede la policy d'uso
del servizio pubblico (al massimo una richiesta al secondo). Con `GEOCODER_URL=` vuoto nel `.env` si cerca solo nel progetto.

### OpenStreetMap e ortofoto

La mappa di base usa le tile standard di OpenStreetMap, adatte a un uso leggero. Per un uso intenso o per le
ortofoto imposta `VITE_ORTHO_TILES` con un servizio di cui hai i diritti d'uso.

## Disegno della rete

- **Nodi**: scegli il tipo nella barra a sinistra e clicca sulla mappa. Il codice (es. `PZ-001`, `PTE-003`) viene
  assegnato in automatico e si può cambiare.
- **Tratte**: scegli il tipo di posa, clicca i punti, chiudi con doppio clic o Invio. Backspace toglie l'ultimo
  punto, Esc annulla. Il cursore si aggancia a nodi e vertici vicini; gli estremi entro 3 m da un nodo vengono
  collegati a quel nodo.
- **Nodi messi dopo le tratte**: un nodo messo (o spostato) entro 3 m dall'estremo libero di una tratta la aggancia;
  messo sopra una tratta la divide in due pezzi che finiscono sul nodo (i cavi passano dai due pezzi). Una tratta che
  parte dall'estremo libero o da metà di un'altra tratta, senza nodo, riceve un pozzetto in quel punto.
- **Estremi liberi e 🔗 Ricollega tratte ai nodi**: gli estremi non agganciati sono cerchietti rossi sulla mappa (lì i
  cavi non passano). Il pulsante sistema i dati già disegnati: aggancia gli estremi vicini ai nodi, divide le tratte
  sotto i nodi, mette pozzetti dove due tratte si toccano senza nodo, e dice quanti estremi restano liberi.
- **Modifica**: con *Seleziona* clicca un nodo o una tratta per modificarne attributi, tubi e minitubi. Un nodo
  selezionato si può trascinare, e le tratte collegate lo seguono.
- **Percorso della tratta**: selezionata una tratta, trascina i suoi vertici (pallini bianchi) per spostarla; i
  pallini piccoli a metà dei segmenti aggiungono un vertice, il doppio clic su un vertice lo toglie. Gli estremi
  agganciati a un nodo restano sul nodo (si spostano spostando il nodo); i cavi che passano nella tratta la seguono.
- **Riepilogo**: metri per tipo di posa, metri di tubo per diametro e numero di nodi per tipo.

### Misure e pozzetti a intervallo

- **📏 Misura distanza** (in cima agli strumenti): clic sui punti (si agganciano a nodi e vertici), la lunghezza totale
  e dell'ultimo tratto compare in basso; doppio clic o Invio ferma la misura, il clic successivo ne inizia un'altra.
  Non salva nulla.
- **Pozzetti ogni N m** (scheda della tratta selezionata): mette un pozzetto ogni N metri dall'inizio della tratta e la
  divide in tratte più corte con la stessa posa, profondità, tubi e note. I cavi che la percorrevano passano dalle nuove
  tratte. La lunghezza della tratta è nel titolo della scheda (es. "Tratta · 367 m").

### Guasti e interventi

- Nella scheda di un nodo, una tratta o un cavo, **⚠ Segnala guasto o intervento** apre la segnalazione. Per un cavo
  si può indicare la fibra. Prima di salvare si vedono i clienti coinvolti: gli edifici il cui percorso ottico passa
  da quell'elemento, con le unità immobiliari, evidenziati in rosso sulla mappa. Un nodo coinvolge anche i cavi che
  lo attraversano senza fermarsi (per esempio in un pozzetto).
- Un guasto può mettere l'elemento nello stato "Guasto"; chiudendolo si può rimetterlo "In esercizio".
- **⚠ Guasti e interventi** (barra laterale) elenca quelli aperti, in corso e chiusi: *Mostra* porta all'elemento ed
  evidenzia i clienti; *In corso*, *Chiudi* (con la descrizione di cosa è stato fatto) e *Riapri*. I guasti aperti
  sono cerchi rossi sulla mappa. Li apre e li chiude anche il Tecnico; li elimina solo chi disegna.

### Ricerca guasto OTDR

**📍 Ricerca guasto OTDR** (barra laterale) apre un pannello sulla mappa: inserisci la distanza misurata con l'OTDR e
l'app segna il punto (cerchio viola) e dice tra quali nodi si trova, per esempio "50 m dopo PZ-003, 33 m prima di
ARM-001".
- *Lungo un cavo*: scegli il cavo e il nodo dove è collegato lo strumento.
- *Dall'OLT a un edificio*: seleziona l'edificio sulla mappa; la distanza si percorre lungo tutto il suo percorso
  ottico (cavi, cavo drop verso l'ONT o collegamento d'utente).
- La scorta di ogni cavo si considera arrotolata metà in ciascun nodo di estremità. **Eccesso fibra** (dal datasheet
  del cavo) toglie la parte di fibra in più rispetto al cavo; il valore resta salvato nel browser.
- Dal risultato, **⚠ Segnala guasto qui** apre la segnalazione sul cavo con il punto già posizionato.

### Foto e documenti

Nodi, tratte, cavi, cartelle di giunzione (nella finestra delle giunzioni) e guasti hanno una sezione **Foto e
documenti**. **📷 Scatta foto** apre la fotocamera del telefono o del tablet; **📎 Allega file** carica foto, PDF,
testo, Excel, Word, ZIP o misure OTDR (.sor), fino a 20 MB l'uno e 50 per elemento.
- Le foto sono raddrizzate e ridotte a 2560 px sul lato lungo, con una miniatura; i file stanno nel database e
  quindi nel backup notturno.
- Li carica anche il Tecnico; ognuno modifica ed elimina i propri, chi disegna anche quelli degli altri.
- Se un elemento viene cancellato e poi ripristinato con Annulla, le sue foto ricompaiono.

### Annulla, ripristina e storico

- **↶ Annulla** e **↷ Ripristina** (in cima alla barra laterale, o Ctrl/Cmd+Z e Ctrl/Cmd+Maiusc+Z) annullano e
  rifanno le tue ultime modifiche al progetto, una alla volta, comprese le cancellazioni per area.
- **Storico**: tutte le modifiche del progetto, con data, utente e cosa è cambiato. Dallo storico si annulla o si
  ripristina anche una modifica non recente (il Progettista anche quelle degli altri, il Tecnico solo le sue). Se gli
  stessi elementi sono stati cambiati dopo, l'app lo dice e chiede di annullare prima le modifiche successive.
- Nella scheda di un nodo, una tratta o un cavo, **Storico** mostra solo le modifiche di quell'elemento.
- Lo storico è registrato dal database (trigger sulle tabelle della rete, tabelle `change_log` e `change_sets`);
  le modifiche alle regole di progetto e agli strati WFS non sono nello storico.

### Stato degli elementi

Nodi, tratte e cavi hanno uno stato: in progetto (predefinito), in costruzione, in esercizio, guasto, dismesso. Si
cambia dalla scheda dell'elemento selezionato (anche il ruolo Tecnico può farlo) oppure per tutti gli elementi di
un'area con **Stato in un'area**. Con **Colora nodi, tratte e cavi per stato** la mappa usa i colori dello stato al
posto di quelli del tipo. Lo stato è anche negli export GIS (campo `stato`).

### Cancella in un'area

**🗑 Cancella in un'area** (in cima agli strumenti, solo per chi può disegnare): clic per i vertici, doppio clic o
Invio per chiudere l'area. Si apre un riepilogo: scegli cosa cancellare (nodi, tratte, cavi, edifici) e vedi quanti
elementi e quali codici verranno cancellati. Contano solo gli elementi interamente dentro l'area. Cancellando nodi o
tratte si cancellano anche i cavi che vi partono, arrivano o passano, anche se escono dall'area (il riepilogo li
elenca a parte), e si scollegano i percorsi ottici che li usano. Niente viene cancellato finché non premi
**Cancella definitivamente**; si rimedia con ↶ Annulla.

### Tratte lungo le strade

Sotto i tipi di tratta c'è **Segui le strade**: si cliccano solo i punti principali (inizio, eventuali svolte, fine) e
la tratta viene tracciata lungo le strade di OpenStreetMap, **a destra o a sinistra** rispetto al verso in cui si
disegna, a una distanza dall'asse scelta (predefinita 3 m), oppure al centro. Gli estremi restano sui nodi cliccati.
Per una tratta già disegnata: selezionala e premi **Aggancia al bordo strada** (usa lato e distanza scelti, passando per
i vertici attuali). Dopo si può ritoccare il percorso trascinando i vertici. La scelta resta salvata nel browser. Il servizio usato è quello
pubblico di FOSSGIS (profilo a piedi, che passa anche dove le auto non vanno), configurabile con `ROUTER_URL`.

## Rete ottica

- **Cavi**: scegli il numero di fibre, clicca il nodo di partenza e quello di arrivo. Il cavo segue in automatico
  la sequenza più corta di tratte agganciate ai nodi. Codici `CV-001`…, scorta e tipo di fibra modificabili.
- **Drop e ONT**: il nodo *ONT cliente* (`ONT-001`…) è la terminazione dal cliente. I *cavi drop* da 1 o 2 fibre
  si disegnano come gli altri cavi, di solito dal PTE all'ONT su una tratta (es. aerea); sulla mappa sono grigi e
  sottili e in distinta compaiono come "Cavo drop". Nell'ONT non si mettono splitter.
- **Splitter**: dal pannello di POP, armadio, muffola o PTE. Negli armadi e nei POP sono di primo livello, nei PTE
  e nelle muffole di secondo; perdita predefinita 1:8 = 10,5 dB. Ogni splitter si alimenta da una porta PON
  (primo livello) o dall'uscita di uno splitter di livello superiore: l'app assegna la prima fibra libera di ogni
  cavo sul percorso più breve, e ogni cambio di cavo è una giunzione.
- **Porte PON**: numero di porte dell'OLT nel pannello del POP (predefinito 16).
- **Edifici → PTE**: assegna ogni edificio al PTE più vicino entro la distanza scelta, rispettando la capacità
  (unità immobiliari ≤ uscite degli splitter del PTE).
- **Percorso ottico**: clic su un edificio per vedere OLT, porta, cavi, fibre, giunzioni, splitter, lunghezza e
  perdita degli splitter.

## Cartelle, giunzioni e ODF

Dal pannello di un nodo, pulsante **Cartelle, giunzioni e ODF**:

- **Cartelle** da 6, 12 o 24 giunti, numerate nel nodo; si possono ridimensionare o eliminare (i giunti passano nei
  posti liberi delle altre cartelle).
- **Giunzioni dei percorsi**: create in automatico quando il percorso di uno splitter passa da un cavo all'altro nel
  nodo, e sistemate nella prima posizione libera. Spariscono da sole se il percorso cambia.
- **Giunzioni a mano**: fibra di un cavo con fibra di un altro (o dello stesso) cavo che arriva nel nodo, per esempio
  fibre passanti o di scorta. Le fibre giuntate a mano non vengono più usate per nuovi percorsi.
- Fibre e tubetti con il **codice colori TIA/EIA-598** (12 colori, 12 fibre per tubetto): blu, arancione, verde,
  marrone, grigio, bianco, rosso, nero, giallo, viola, rosa, acqua.
- **Piano di giunzione** del nodo in Excel; la distinta del progetto ha anche il foglio "Giunzioni" con tutti i nodi
  e conta le cartelle per capienza.
- **ODF** da 12, 24, 48, 96 o 144 fibre, in qualunque nodo tranne l'ONT (più ODF per nodo, con nome o posizione).
  Sulle porte si attestano le fibre dei cavi in arrivo: **Collega tutto il cavo** mette in ordine le fibre libere sulle
  porte libere (si può scegliere da quale fibra e da quale porta partire), **Collega la fibra** attesta una sola fibra
  sulla porta scelta. Una fibra attestata su un ODF non si giunta nello stesso nodo, e viceversa; può invece andare a
  una porta OLT o a uno splitter del nodo.
- **Bretelle** tra due porte di ODF dello stesso nodo (anche di due ODF diversi, anche porte ancora vuote), con note:
  ogni porta ha al massimo una bretella. Compaiono nella colonna "Bretella verso" dell'elenco ODF e nella distinta. Gli ODF compaiono nel piano Excel del nodo, nella distinta (conteggio per
  capienza e foglio "ODF") e nella documentazione di un'area.

## Budget, controlli e distinta

- **Regole di progetto** (pulsante nella barra laterale): classe e budget OLT (predefinito C++ 35 dB), attenuazione
  della fibra (0,35 dB/km), giunzione (0,1 dB), connettore (0,5 dB), connettori fissi e per splitter, margine
  (3 dB), rapporto massimo per porta PON, distanza massima edificio-PTE, splitter predefiniti 1:8 + 1:8.
- **Budget ottico** per edificio: fibra + giunzioni + connettori + splitter + margine, confrontato con il budget.
  Il tratto finale è il cavo drop dal PTE dell'edificio all'ONT, se c'è un ONT entro il raggio scelto nelle regole
  (predefinito 50 m) collegato da un cavo drop a quel PTE; altrimenti è la distanza in linea d'aria edificio-PTE.
  I valori di attenuazione predefiniti sono indicativi: confermali sui datasheet nelle Regole di progetto.
  In mappa gli edifici sono verdi (entro budget), rossi (fuori budget), arancioni (percorso incompleto) o grigi
  (senza PTE).
- **Controlli**: edifici senza PTE o fuori budget, splitter non alimentati, rapporto per porta PON oltre il massimo,
  PTE oltre capacità o senza splitter, collegamenti d'utente troppo lunghi, tratte non agganciate, cavi quasi pieni.
  Un clic porta all'elemento in mappa.
- **Distinta materiali** in Excel: metri per tipo di posa, tubi, cavi per tipo, nodi, splitter, giunzioni e
  collegamenti d'utente, più i fogli con il budget di ogni edificio, i controlli e le regole usate.

## Documentazione di un'area

Pensata anche per il progetto unico con tutta la rete: nella barra laterale **Stampa documentazione di un'area**,
poi clic sulla mappa per i vertici dell'area (doppio clic o Invio per chiudere), oppure **di tutto il progetto**.
Nella finestra si scrive l'intestazione (azienda, titolo, area o località, redatto da, revisione, note, logo PNG o
JPEG), che resta salvata nel browser, e si scelgono le parti:

- tavola A3 inquadrata sull'area, con il bordo dell'area, legenda e cartiglio con l'intestazione;
- distinta materiali, edifici con budget ottico, piani di giunzione dei nodi e controlli, su pagine A4 con
  intestazione, logo e numero di pagina.

Si scarica il **PDF** o un **pacchetto ZIP** con PDF, Excel, DXF e GeoPackage dell'area. Entrano gli elementi che
toccano l'area (le tratte e i cavi che la attraversano sono interi). API: `POST /api/projects/{id}/documentazione`.

## Esportazione

Dalla sezione **Esporta progetto** della barra laterale (o `GET /api/projects/{id}/export/{formato}`):

| Formato | Uso | Contenuto |
|---|---|---|
| Tavola PDF | stampa, invio | A3 orizzontale: planimetria con legenda, cartiglio, scala e nord; seconda pagina con la distinta |
| DXF | AutoCAD e altri CAD | coordinate UTM in metri (fuso calcolato dal progetto), layer `FTTH_*` per tratte (per tipo di posa), cavi, nodi, edifici, collegamenti e testi |
| GeoPackage | QGIS | un file con i livelli `edifici`, `nodi`, `tratte`, `cavi`, `collegamenti` in WGS84 |
| Shapefile | GIS che non leggono GeoPackage | archivio zip, uno shapefile per livello (UTF-8, campi di massimo 10 caratteri) |
| KML | Google Earth | un file con una cartella per livello |
| GeoJSON | web e scambio dati | archivio zip, un file per livello |

**Sfondo della tavola PDF**: mappa OpenStreetMap (predefinito), ortofoto oppure nessuno, dal menu sotto i
pulsanti. Il server scarica le tessere e le tiene in cache (volume `tiles`), quindi deve poter raggiungere
`tile.openstreetmap.org`; se non ci riesce la tavola esce comunque, senza sfondo e con una nota. L'ortofoto compare
tra le scelte quando nel `.env` è impostato `VITE_ORTHO_TILES` (lo stesso indirizzo usato dalla mappa web, ad
esempio un servizio WMTS/XYZ regionale). Per un uso intenso delle tessere OSM conviene un fornitore dedicato:
basta impostare `BASEMAP_TILES` sul backend. La planimetria del PDF è in Web Mercator; la scala grafica tiene
conto della latitudine.

Campi principali: gli edifici portano indirizzo, UI, PTE, distanza dal PTE, esito del budget, perdita e riserva in
dB; i nodi codice, tipo e splitter; le tratte posa, lunghezza, profondità e tubi; i cavi codice, fibre totali e
usate, tipo e lunghezza.
