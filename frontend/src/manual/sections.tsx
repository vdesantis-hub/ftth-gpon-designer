import type { ReactNode } from 'react'

/** Testo delle istruzioni: lo usano la pagina /manuale e il pannello «Istruzioni» che si apre sopra ogni pagina. */
export type Section = { id: string; title: string; body: ReactNode }

export const SECTIONS: Section[] = [
  {
    id: 'inizio',
    title: 'Per iniziare',
    body: (
      <>
        <p>
          FTTH GPON Designer serve a progettare reti in fibra su mappa, dal POP con l'OLT fino al PTE e all'ONT del cliente, e a
          gestire la rete esistente: stato degli elementi, guasti, foto e documentazione. Budget ottico, controlli e distinta
          materiali si calcolano da soli dal disegno.
        </p>
        <ol>
          <li>
            Nella pagina iniziale, in <b>Nuovo progetto</b>, scrivi il nome e premi <b>Crea</b>; poi apri il progetto dall'elenco.
          </li>
          <li>
            Importa civici ed edifici (<b>Importa civici o edifici</b> o <b>Scarica da WFS</b>).
          </li>
          <li>Disegna nodi (POP, armadi, muffole, PTE, pozzetti…) e tratte (scavo, minitrincea, aereo, esistente).</li>
          <li>Disegna i cavi tra i nodi, aggiungi gli splitter e alimentali: le fibre si assegnano in automatico.</li>
          <li>Assegna gli edifici ai PTE e controlla budget ottico e controlli.</li>
          <li>Scarica la distinta, la documentazione di un'area o gli export per CAD e GIS.</li>
        </ol>
        <p>
          <b>← Progetti</b>, in alto, riporta all'elenco dei progetti. La barra laterale a sinistra contiene strumenti e schede;
          su tablet e telefono si apre con <b>☰ Pannello</b>.
        </p>
        <p>
          <b>? Istruzioni</b>, in alto a destra, apre queste istruzioni sopra la pagina senza perdere il lavoro; c'è anche una
          casella per cercare una parola. I piccoli <b>?</b> accanto ai titoli della barra laterale e delle finestre aprono
          direttamente la parte che serve. Il tasto <kbd>F1</kbd> fa lo stesso. Da <b>Apri a pagina intera</b> le istruzioni si
          stampano o si salvano in PDF.
        </p>
      </>
    ),
  },
  {
    id: 'accesso',
    title: 'Accesso, ruoli e account',
    body: (
      <>
        <p>
          Si entra con email, password e il codice di 6 cifre dell'app di autenticazione (Google Authenticator, Microsoft
          Authenticator, Authy…). Al primo accesso si inquadra il codice QR e si ricevono 10 <b>codici di recupero</b>: conservali,
          servono se perdi il telefono. Dopo 60 minuti senza attività si esce da soli.
        </p>
        <table className="manual-table">
          <thead>
            <tr>
              <th>Ruolo</th>
              <th>Cosa può fare</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>Amministratore</td>
              <td>tutto, compresi gli utenti (pagina Utenti) e il registro degli accessi</td>
            </tr>
            <tr>
              <td>Progettista</td>
              <td>crea e modifica progetti, rete, cavi, splitter, edifici e regole</td>
            </tr>
            <tr>
              <td>Tecnico</td>
              <td>vede tutto; modifica cartelle, giunzioni, ODF, note dei nodi, stato degli elementi; segnala e chiude guasti; carica foto</td>
            </tr>
            <tr>
              <td>Consultazione</td>
              <td>vede, cerca, stampa la documentazione ed esporta</td>
            </tr>
          </tbody>
        </table>
        <p>
          Dal tuo nome in alto a destra (Il mio account) cambi la password e generi nuovi codici di recupero. Email, ruolo e nuove password le gestisce
          un amministratore dalla pagina <b>Utenti</b>.
        </p>
      </>
    ),
  },
  {
    id: 'mappa',
    title: 'Mappa, sfondi e ricerca',
    body: (
      <ul>
        <li>
          In alto a sinistra scegli lo sfondo: <b>Mappa</b> (OpenStreetMap), <b>Satellite</b> e <b>Ibrido</b> (Esri), <b>Satellite Google</b>, <b>Ibrido Google</b> o{' '}
          <b>Ortofoto</b>, se configurati.
        </li>
        <li>
          <b>Cerca via o civico</b> (in alto a destra, in basso su telefono): scrivi per esempio "via Appia Nuova 10" e premi Invio.
          Prima compaiono i civici del progetto, poi vie e luoghi di OpenStreetMap.
        </li>
        <li>
          <b>Scarica da WFS (geoportale)</b>: scarica gli strati del geoportale nell'area visibile, come strato di riferimento
          (pannello "Strati WFS") o come edifici del progetto.
        </li>
        <li>
          <b>📏 Misura distanza</b>: clic sui punti, doppio clic o Invio per finire. Non salva nulla.
        </li>
        <li>
          <b>Colora nodi, tratte e cavi per stato</b>: colori per stato al posto di quelli per tipo, con la legenda.
        </li>
      </ul>
    ),
  },
  {
    id: 'import',
    title: 'Civici ed edifici',
    body: (
      <>
        <p>
          <b>Importa civici o edifici</b> accetta GeoJSON, GeoPackage, KML e shapefile in .zip. Indirizzo, civico e unità
          immobiliari si riconoscono dai nomi più comuni dei campi (indirizzo/via, civico/numero, ui/unita…), oppure li indichi tu
          nella finestra.
        </p>
        <p>
          Clic su un edificio: vedi il suo <b>percorso ottico</b> (porta OLT, cavi, fibre, giunzioni, splitter, collegamento finale)
          e il budget. <b>Edifici → PTE</b>, nella barra laterale, collega ogni edificio al PTE più vicino entro la distanza scelta,
          rispettando la capacità degli splitter (1 uscita per unità immobiliare).
        </p>
      </>
    ),
  },
  {
    id: 'disegno',
    title: 'Disegnare nodi e tratte',
    body: (
      <ul>
        <li>
          <b>Nodi</b>: scegli il tipo e clicca sulla mappa. Il codice (PZ-001, PTE-003…) è automatico e si può cambiare. Un nodo
          selezionato si trascina e le tratte collegate lo seguono.
        </li>
        <li>
          <b>Tratte</b>: scegli la posa, clicca i punti, chiudi con doppio clic o Invio. Backspace toglie l'ultimo punto, Esc annulla.
          Gli estremi vicini a un nodo (3 m) si agganciano al nodo. Puoi anche disegnare prima le tratte e mettere i nodi dopo:
          un nodo messo sull'estremo di una tratta la aggancia, un nodo messo in mezzo a una tratta la divide in due. Se una
          tratta parte dall'estremo o da metà di un'altra senza nodo, lì viene messo un pozzetto.
        </li>
        <li>
          <b>Estremi liberi</b>: i cerchietti rossi sono estremi di tratta non agganciati a un nodo; lì i cavi non passano
          (errore «Nessuna sequenza di tratte collega…»). <b>🔗 Ricollega tratte ai nodi</b> sistema la rete già disegnata;
          gli estremi che restano liberi vanno portati su un nodo o completati con un nodo.
        </li>
        <li>
          <b>Segui le strade</b>: clicca solo inizio, svolte e fine; la tratta segue la strada a destra o a sinistra, alla distanza
          scelta dall'asse. Per una tratta già disegnata: nella sua scheda premi <b>◀ Lato sinistro</b>, <b>Al centro</b> o{' '}
          <b>Lato destro ▶</b> (sinistra e destra guardando nel verso delle frecce gialle); puoi ripetere per cambiare lato.
        </li>
        <li>
          <b>Modificare il percorso</b>: seleziona la tratta e trascina i pallini bianchi; i pallini piccoli aggiungono un vertice,
          il doppio clic su un vertice lo toglie.
        </li>
        <li>
          <b>Pozzetti ogni N m</b> (scheda della tratta): mette un pozzetto ogni N metri e divide la tratta; i cavi la seguono.
        </li>
        <li>Nella scheda della tratta imposti profondità, tubi e minitubi e note.</li>
      </ul>
    ),
  },
  {
    id: 'schede',
    title: 'Selezionare, modificare ed eliminare',
    body: (
      <ul>
        <li>
          Con <b>Seleziona</b> (o dopo aver finito un disegno) clicca un nodo, una tratta, un cavo o un edificio: a sinistra si apre
          la sua scheda. Su telefono la scheda è nel pannello.
        </li>
        <li>
          Cambia i campi e premi <b>Salva</b>; il pulsante resta grigio finché non c'è niente da salvare, e un messaggio verde
          conferma il salvataggio.
        </li>
        <li>
          <b>Elimina</b>, in fondo alla scheda, chiede sempre conferma. Eliminando un nodo o una tratta si eliminano anche i cavi
          che ci passano. Si rimedia con <b>↶ Annulla</b>.
        </li>
        <li>
          <b>Riepilogo rete</b>, nella barra laterale: metri di tratte per tipo di posa, tubi e numero di nodi per tipo.
        </li>
        <li>
          Nella pagina dei progetti, <b>Elimina</b> cancella un progetto con tutti i suoi dati: non si può annullare.
        </li>
      </ul>
    ),
  },
  {
    id: 'fibra',
    title: 'Cavi, splitter e fibre',
    body: (
      <ul>
        <li>
          <b>Cavi</b>: scegli le fibre (12…144), clicca il nodo di partenza e quello di arrivo. Il cavo segue le tratte più corte.
          Nella scheda: codice, tipo, scorta, note.
        </li>
        <li>
          <b>Tubetti</b>: nella scheda del cavo scegli quante <b>fibre per tubetto</b> (1, 2, 4, 6, 8, 12 o 24) e il{' '}
          <b>colore di ogni tubetto</b>. Se non lo cambi, i tubetti seguono il codice TIA/EIA-598 in ordine (blu, arancione,
          verde…); <b>Colori standard</b> lo ripristina. Dentro ogni tubetto le fibre ripartono dal blu. Tubetto e colori si
          vedono nelle cartelle di giunzione, negli ODF, nel piano Excel e negli export.
        </li>
        <li>
          <b>Drop e ONT</b>: il nodo <i>ONT cliente</i> è la terminazione dal cliente; i <i>cavi drop</i> da 1 o 2 fibre vanno di
          solito dal PTE all'ONT.
        </li>
        <li>
          <b>Splitter</b>: dalla scheda del nodo, <b>Aggiungi splitter</b>. Si alimenta da una porta PON del POP o dall'uscita di
          uno splitter superiore; l'app assegna le fibre libere e crea le giunzioni dove il percorso cambia cavo.
        </li>
        <li>Nella scheda del POP imposti il numero di porte PON dell'OLT.</li>
      </ul>
    ),
  },
  {
    id: 'giunzioni',
    title: 'Cartelle, giunzioni e ODF',
    body: (
      <ul>
        <li>
          Dalla scheda del nodo, <b>Giunzioni</b> (accanto ci sono le coordinate e <b>Apri in Google Maps</b>). Le cartelle sono da
          6, 12 o 24 giunti; le giunzioni dei percorsi si creano da sole nella prima posizione libera.
        </li>
        <li>
          <b>Vista a colonne</b> (in alto, <b>Colonne</b> / <b>Elenco</b>): a sinistra un cavo, al centro la muffola con le cartelle e
          gli splitter del nodo (ingresso e uscite, con la fibra collegata), a destra un altro cavo. Il cavo di ogni colonna si sceglie
          dal menu in cima, <b>⇄</b> li scambia. Le fibre sono raggruppate per tubetto, con quante sono usate; verde = giuntata,
          viola = su ODF o splitter. Per giuntare: clicca una fibra libera, poi quella da unire. Con <b>Fibre in fila</b> a 12 un
          solo clic giunta 12 fibre di seguito (1→1, 2→2...). Le nuove giunzioni vanno nella prima cartella libera o in quella
          cliccata al centro (bordo arancio). Cliccando una fibra già usata si vede l'altro capo evidenziato; la × al centro toglie
          una giunzione manuale. La vista <b>Elenco</b> resta per aggiungere muffole e cartelle e spostare le giunzioni.
        </li>
        <li>
          <b>Muffola in un pozzetto</b> (o in un palo, un armadio, un PTE, un POP): nella scheda del nodo <b>+ Metti una muffola</b>{' '}
          apre la finestra con il modulo della nuova muffola: nome, modello, numero massimo di cartelle, note e cartelle da mettere
          subito. Dalla finestra <b>+ Muffola</b> ne aggiunge altre; <b>✎ Dai un nome</b> o <b>✎ Rinomina e dati</b> cambia nome e
          dati di una muffola già messa. Ogni muffola ha le sue cartelle, numerate da 1 (nel piano Excel «M1·C2» = muffola 1, cartella 2), e
          una cartella si può spostare da una muffola all'altra. Sulla mappa il nodo ha un anello verde. Con la muffola, nel
          pozzetto o nel palo si possono mettere anche gli splitter.
        </li>
        <li>
          <b>Giunzioni a mano</b>: scegli fibra e cavo da unire, per esempio per fibre passanti o di scorta. Colori delle fibre
          secondo TIA/EIA-598; il colore del tubetto è quello impostato nella scheda del cavo.
        </li>
        <li>
          <b>ODF</b> da 12 a 144 porte: l'elenco mostra ogni porta con il <b>retro</b> (la fibra del cavo attestata) e il
          <b>fronte</b>. Clicca una porta (o la matita ✎) per aprirne la scheda: <b>Scegli una fibra</b> per il retro; per il fronte
          scegli <b>Porta PON</b> dell'OLT, <b>Porta di un altro ODF</b> (è una bretella, anche nello stesso ODF) o <b>Porta di
          splitter</b> (ingresso o uscita di uno splitter del nodo); poi le note e <b>Salva</b>. <b>☰ Riempi porte</b> attesta in
          ordine le fibre libere di un cavo sul retro, da una fibra e una porta scelte. <b>Solo porte usate</b> accorcia l'elenco.
          Il nome (o la posizione) dell'ODF si scrive quando lo aggiungi e si cambia con <b>✎ Dai un nome</b> / <b>✎ Rinomina</b>.
        </li>
        <li>Il piano di giunzione del nodo si scarica in Excel. Ogni cartella ha anche le sue foto.</li>
        <li>
          Passando con il mouse su un <b>armadio</b> o un <b>pozzetto</b> vedi subito cosa contiene: ODF con porte occupate e cavi
          attestati, splitter, cartelle di giunzione e cavi.
        </li>
      </ul>
    ),
  },
  {
    id: 'budget',
    title: 'Budget ottico, controlli e distinta',
    body: (
      <ul>
        <li>
          <b>Regole di progetto</b>: budget della classe OLT (predefinito C++ 35 dB), attenuazione della fibra, giunzioni,
          connettori, margine, distanze massime, splitter predefiniti. Sono valori indicativi: verificali sui datasheet.
        </li>
        <li>
          Il budget di ogni edificio somma fibra, giunzioni, connettori, splitter e margine. Se vicino all'edificio c'è un ONT
          collegato al suo PTE con un cavo drop, conta la lunghezza vera del drop; altrimenti la distanza in linea d'aria.
        </li>
        <li>Edifici sulla mappa: verdi entro budget, rossi fuori budget, arancioni incompleti, grigi senza PTE.</li>
        <li>
          <b>Controlli</b>: errori e avvisi del progetto; un clic porta all'elemento.
        </li>
        <li>
          <b>Scarica distinta Excel</b>: metri per posa, tubi, cavi, nodi, splitter, giunzioni, ODF e budget di ogni edificio.
        </li>
      </ul>
    ),
  },
  {
    id: 'gestione',
    title: 'Gestire la rete: stato e operazioni per area',
    body: (
      <ul>
        <li>
          <b>Stato</b> di nodi, tratte e cavi: in progetto, in costruzione, in esercizio, guasto, dismesso. Si cambia in cima alla
          scheda dell'elemento.
        </li>
        <li>
          <b>Stato in un'area</b>: disegna un'area e scegli lo stato da dare a nodi, tratte e cavi che ci stanno dentro.
        </li>
        <li>
          <b>🗑 Cancella in un'area</b>: disegna un'area, scegli cosa cancellare e guarda il riepilogo prima di confermare. Con i
          nodi e le tratte se ne vanno anche i cavi che vi passano. Si rimedia con Annulla.
        </li>
      </ul>
    ),
  },
  {
    id: 'annulla',
    title: 'Annulla, ripristina e storico',
    body: (
      <ul>
        <li>
          <b>↶ Annulla</b> e <b>↷ Ripristina</b>, in cima alla barra laterale, oppure <kbd>Ctrl</kbd>/<kbd>⌘</kbd>+<kbd>Z</kbd> e{' '}
          <kbd>Ctrl</kbd>/<kbd>⌘</kbd>+<kbd>Maiusc</kbd>+<kbd>Z</kbd>: annullano e rifanno le tue ultime modifiche, una alla volta.
        </li>
        <li>
          <b>Storico</b>: chi ha cambiato cosa e quando. Da qui si annulla anche una modifica vecchia (il Progettista anche quelle
          degli altri). Se dopo qualcuno ha toccato gli stessi elementi, l'app lo dice e non procede.
        </li>
        <li>Nella scheda di un elemento, Storico mostra solo le sue modifiche.</li>
      </ul>
    ),
  },
  {
    id: 'guasti',
    title: 'Guasti, interventi e OTDR',
    body: (
      <ul>
        <li>
          Nella scheda di un nodo, una tratta o un cavo: <b>⚠ Segnala guasto o intervento</b>. Prima di salvare vedi i clienti
          coinvolti (edifici e unità immobiliari), evidenziati in rosso sulla mappa. Per un cavo puoi indicare la fibra.
        </li>
        <li>
          <b>⚠ Guasti e interventi</b>, nella barra laterale: elenco con <i>Mostra</i>, <i>In corso</i>, <i>Chiudi</i> (scrivi cosa
          è stato fatto) e <i>Riapri</i>. Chiudendo un guasto l'elemento torna "in esercizio". I guasti aperti sono cerchi rossi
          sulla mappa.
        </li>
        <li>
          <b>📍 Ricerca guasto OTDR</b>: inserisci la distanza misurata, lungo un cavo (scegli dove è collegato lo strumento) o
          dall'OLT verso un edificio selezionato. L'app segna il punto e dice tra quali nodi cade, per esempio "50 m dopo PZ-003, 33 m
          prima di ARM-001". La scorta di ogni cavo è considerata metà in ciascun nodo di estremità; l'eccesso di fibra si prende dal
          datasheet del cavo. Da lì, <b>Segnala guasto qui</b>.
        </li>
      </ul>
    ),
  },
  {
    id: 'monitoraggio',
    title: "Monitoraggio di OLT e ONT dall'ACS",
    body: (
      <ul>
        <li>
          Se l'amministratore ha collegato l'ACS (ACS_URL e ACS_TOKEN nel file .env), nella barra laterale compare il riquadro{' '}
          <b>Monitoraggio ACS</b> con il totale degli ONT online e offline (e gli eventuali guasti probabili). Un clic sui totali apre la
          finestra con l'elenco degli ONT (prima quelli con problemi, filtro per stato e ricerca per codice, seriale o cliente; clic su una
          riga per andare al nodo sulla mappa), la legenda, i guasti probabili e l'abbinamento per posizione. I dati si aggiornano da soli ogni 30 secondi (ACS_REFRESH_S). L'ACS legge le OLT ogni 15 minuti con i comandi, oppure ogni 30-60 secondi se nella scheda dell'OLT è attivo l'SNMP: per uno stato quasi in tempo reale attiva l'SNMP.
        </li>
        <li>
          Nella scheda di un nodo <b>ONT</b> scrivi o scegli dall'elenco il <b>Seriale ONT</b> (per esempio HWTC1A2B3C00) e premi{' '}
          <i>Salva seriale</i>. Da quel momento attorno al nodo c'è un anello colorato: <span className="ok-text">verde</span> online,{' '}
          <span className="warn-text">arancione</span> segnale basso (sotto −27 dBm), <span className="danger-text">rosso</span> offline
          per perdita di segnale, viola spento dal cliente (l'ONT ha avvisato che perdeva l'alimentazione, "dying-gasp"), grigio seriale
          non trovato nell'ACS. Nella scheda ci sono potenze, distanza, causa dell'ultima caduta e <i>Apri nell'ACS</i>.
          Passando con il mouse sopra un nodo ONT compare un riquadro con stato, potenza ricevuta dall'ONT e dall'OLT, potenza
          trasmessa, distanza e ultima caduta, senza aprire la scheda (su tablet e telefono, dove il mouse non c'è, tocca il nodo).
        </li>
        <li>
          <b>Abbina ONT per posizione</b> (finestra del Monitoraggio): per gli ONT a cui nell'ACS è stata data la posizione, propone il nodo
          ONT senza seriale più vicino (entro 30 m). Controlla l'elenco e conferma con <i>Abbina</i>.
        </li>
        <li>
          Nella scheda di un nodo <b>POP</b> scegli quale <b>OLT dell'ACS</b> c'è dentro: vedi se è raggiungibile, quanti ONT ha
          online e offline e gli allarmi di OLT e porte PON. Se un ONT nell'ACS è su un'altra OLT rispetto al POP da cui arriva in
          mappa, la sua scheda lo segnala.
        </li>
        <li>
          <b>Guasto probabile</b>: l'app segue il percorso ottico di ogni ONT (OLT, cavi, armadi, PTE, drop) e cerca il primo
          elemento sotto cui <i>tutti</i> gli ONT controllati sono offline. Per esempio "2 ONT offline (ONT-001, ONT-002): guasto probabile su
          cavo CV-002, subito dopo ARM-001". Il cavo o il nodo è evidenziato in rosso tratteggiato; clic sulla riga per andarci. Gli ONT spenti dal
          cliente non contano. Con un solo cliente offline il guasto può essere ovunque dal punto indicato fino all'ONT, o nell'ONT.
        </li>
        <li>
          L'app legge l'ACS con un token di <b>sola lettura</b>: non può riavviare, configurare o cancellare nulla.
        </li>
        <li>
          Se l'ACS non riesce a contattare un'OLT, i suoi ONT non risultano né online né offline: diventano grigi, con lo stato{' '}
          <b>sconosciuto</b> e il motivo nella scheda. Lo stesso succede se l'app non raggiunge l'ACS da qualche minuto o se l'ultima
          lettura di un ONT è più vecchia di 40 minuti (ACS_STALE_MINUTES). Gli ONT con stato sconosciuto non contano nella ricerca del guasto.
        </li>
      </ul>
    ),
  },
  {
    id: 'foto',
    title: 'Foto e documenti',
    body: (
      <p>
        Nodi, tratte, cavi, cartelle di giunzione e guasti hanno la sezione <b>Foto e documenti</b>. <b>📷 Scatta foto</b> apre la
        fotocamera del telefono; <b>📎 Allega file</b> carica foto, PDF, Excel, Word, ZIP o misure OTDR (.sor), fino a 20 MB.
        Clic sulla miniatura per aprirla, <i>Scarica</i> per salvarla, <i>Didascalia</i> per descriverla. I file entrano nel backup.
      </p>
    ),
  },
  {
    id: 'stampa',
    title: 'Documentazione ed export',
    body: (
      <ul>
        <li>
          <b>Stampa documentazione di un'area</b>: disegna l'area (o scegli tutto il progetto), scrivi l'intestazione con logo e
          scegli le parti: tavola A3, distinta, edifici e budget, piani di giunzione, controlli. Esce un PDF o uno ZIP con PDF,
          Excel, DXF e GeoPackage.
        </li>
        <li>
          <b>Esporta progetto</b>: tavola PDF A3 (sfondo OpenStreetMap, satellite, ortofoto o nessuno), DXF in UTM per il CAD,
          GeoPackage per QGIS, shapefile, KML per Google Earth, GeoJSON.
        </li>
      </ul>
    ),
  },
  {
    id: 'telefono',
    title: 'Su tablet e telefono',
    body: (
      <ul>
        <li>
          <b>☰ Pannello</b> apre la barra laterale; quando scegli uno strumento si chiude per lasciare spazio alla mappa.
        </li>
        <li>
          Durante il disegno compaiono i pulsanti <b>↶ Punto</b>, <b>✓ Fine</b> e <b>✕ Annulla</b> al posto di Backspace, Invio ed
          Esc.
        </li>
        <li>In campo: seleziona l'elemento, cambia lo stato, segnala il guasto e scatta le foto dalla sua scheda.</li>
      </ul>
    ),
  },
  {
    id: 'problemi',
    title: 'Problemi frequenti',
    body: (
      <dl className="manual-faq">
        <dt>«Nessuna sequenza di tratte collega i due nodi»</dt>
        <dd>
          Tra i due nodi c'è un estremo di tratta non agganciato (cerchietto rosso). Premi <b>🔗 Ricollega tratte ai nodi</b>;
          se resta qualche cerchietto rosso, trascina l'estremo su un nodo o mettici un pozzetto.
        </dd>
        <dt>La mappa di sfondo è grigia o mancano le tessere</dt>
        <dd>
          Controlla la connessione a internet del server. Satellite e Ibrido Esri servono la chiave <code>ESRI_API_KEY</code>;
          se non c'è, usa lo sfondo <b>Mappa</b>.
        </dd>
        <dt>Il codice di 6 cifre non viene accettato</dt>
        <dd>
          L'ora del telefono deve essere automatica (i codici cambiano ogni 30 secondi). Se hai perso il telefono usa un codice di
          recupero, oppure chiedi a un amministratore di azzerare l'autenticazione.
        </dd>
        <dt>Mi ha fatto uscire da solo</dt>
        <dd>Dopo 60 minuti senza attività la sessione scade: rientra. Le modifiche già salvate restano.</dd>
        <dt>Un edificio è grigio o arancione</dt>
        <dd>
          Grigio: non è collegato a un PTE (usa <b>Edifici → PTE</b>). Arancione: il percorso è incompleto, di solito manca lo
          splitter alimentato o un cavo; clicca l'edificio per vedere dove si ferma il percorso ottico.
        </dd>
        <dt>Non vedo un pulsante che vede un collega</dt>
        <dd>Dipende dal ruolo (vedi «Accesso, ruoli e account»): un amministratore può cambiarlo dalla pagina Utenti.</dd>
        <dt>Ho cancellato qualcosa per sbaglio</dt>
        <dd>
          <b>↶ Annulla</b> o <kbd>Ctrl</kbd>/<kbd>⌘</kbd>+<kbd>Z</kbd>; per una modifica più vecchia, <b>Storico</b>. Solo
          l'eliminazione di un intero progetto non si può annullare.
        </dd>
      </dl>
    ),
  },
  {
    id: 'amministratore',
    title: "Per l'amministratore",
    body: (
      <ul>
        <li>
          <b>Utenti</b>: crea gli utenti, scegli il ruolo, cambia email, imposta una nuova password provvisoria, azzera
          l'autenticazione a due fattori, disattiva chi non deve più entrare. Il registro mostra accessi e tentativi falliti.
        </li>
        <li>
          <b>Aggiornare l'app</b>: dopo aver scaricato la versione nuova, rimetti nella cartella il file <code>.env</code> con le
          chiavi e le password, poi ricostruisci con <code>docker compose -p ftth-gpon-designer-main up -d --build</code>. Usare
          sempre lo stesso nome di progetto (<code>-p</code>) tiene il database anche se la cartella cambia nome. Senza{' '}
          <code>.env</code> la ricostruzione fallisce e resta in funzione la versione vecchia.
        </li>
        <li>
          <b>Backup</b>: sul server Ubuntu c'è il backup notturno di database e allegati (vedi{' '}
          <code>docs/installazione-ubuntu.md</code>).
        </li>
      </ul>
    ),
  },
]
