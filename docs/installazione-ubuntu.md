# Installazione su server Ubuntu

Guida per installare FTTH GPON Designer su un server aziendale Ubuntu (22.04 o 24.04) con accesso a internet.
Alla fine l'app risponde in HTTPS all'indirizzo del server e salva un backup del database ogni notte.

## 1. Requisiti

- Ubuntu 22.04 o 24.04, 2 CPU, 4 GB di RAM, 20 GB di disco (più lo spazio per i backup).
- Un indirizzo IP fisso per il server (es. `192.168.1.50`), oppure un nome DNS interno.
- Porte 80 e 443 raggiungibili dai PC dei colleghi.

## 2. Installare Docker

Dalla [guida ufficiale di Docker per Ubuntu](https://docs.docker.com/engine/install/ubuntu/):

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker $USER   # poi esci e rientra nella sessione SSH
sudo systemctl enable docker containerd   # Docker parte da solo all'accensione del server
```

## 3. Scaricare il codice

Il repository è privato: crea su GitHub una
[deploy key](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/managing-deploy-keys) in sola
lettura per il server, poi:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/ftth_deploy -N ""
cat ~/.ssh/ftth_deploy.pub        # incolla in GitHub > repository > Settings > Deploy keys
GIT_SSH_COMMAND="ssh -i ~/.ssh/ftth_deploy" git clone git@github.com:vdesantis-hub/ftth-gpon-designer.git /opt/ftth
cd /opt/ftth
git config core.sshCommand "ssh -i ~/.ssh/ftth_deploy"
```

## 4. Configurare

```bash
cp .env.example .env
sed -i "s|^SECRET_KEY=.*|SECRET_KEY=$(openssl rand -base64 48 | tr -d '\n')|" .env
sed -i "s|^DB_PASSWORD=.*|DB_PASSWORD=$(openssl rand -hex 24)|" .env
nano .env    # imposta SITE_ADDRESS con l'IP del server, es. 192.168.1.50
```

| Variabile | Cosa fa |
| --- | --- |
| `SITE_ADDRESS` | IP (o nome) con cui i colleghi aprono l'app, es. `192.168.1.50` |
| `TLS` | `internal`: certificato della CA interna di Caddy, per la rete aziendale. Con un indirizzo IP va lasciato `internal`. Un'email: certificato Let's Encrypt, solo se il nome è pubblico e le porte 80/443 sono raggiungibili da internet |
| `BACKUP_DIR` | Cartella dei backup sul server (consigliato un disco o una cartella di rete diversa) |
| `BACKUP_HOUR`, `BACKUP_KEEP_DAYS` | Ora del backup giornaliero e giorni di conservazione |

## 5. Avviare

```bash
docker compose up -d --build
docker compose exec backend python -m app.cli create-admin --email tu@azienda.it --name "Nome Cognome"
```

Apri `https://<SITE_ADDRESS>` dal browser, per esempio `https://192.168.1.50`. L'IP deve essere fisso: se cambia, aggiorna `SITE_ADDRESS` e riavvia con `docker compose up -d`.

Se il firewall `ufw` è attivo:

```bash
sudo ufw allow 80/tcp && sudo ufw allow 443/tcp
```

### Certificato con `TLS=internal`

Il browser avvisa che il certificato non è attendibile finché i PC non si fidano della CA interna di Caddy.
Il certificato della CA si estrae così e si distribuisce ai PC (per esempio con una policy di dominio):

```bash
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./ftth-ca.crt
```

Se l'azienda ha già una propria CA o un certificato per il server, si può usare quello al posto di Caddy interno:
basta montarlo nel container e cambiare la riga `tls` del `deploy/Caddyfile` in `tls /percorso/cert.pem /percorso/key.pem`.

## 6. Backup e ripristino

Il servizio `backup` salva ogni notte un file `ftth-AAAAMMGG-HHMM.dump` in `BACKUP_DIR` e cancella quelli più
vecchi di `BACKUP_KEEP_DAYS` giorni. Copia quella cartella anche fuori dal server.

Backup immediato:

```bash
docker compose exec backup sh -c 'pg_dump -h db -U ftth -d ftth -Fc -f /backups/ftth-manuale-$(date +%Y%m%d-%H%M).dump'
```

Ripristino (sostituisce i dati attuali):

```bash
docker compose stop backend
docker compose exec backup pg_restore -h db -U ftth -d ftth --clean --if-exists /backups/ftth-AAAAMMGG-HHMM.dump
docker compose start backend
```

## 7. Aggiornare l'app

```bash
cd /opt/ftth
git pull
docker compose up -d --build
```

Le migrazioni del database partono da sole all'avvio del backend. Conviene fare un backup immediato prima.

## 8. Controlli utili

```bash
docker compose ps                    # stato dei servizi
docker compose logs -f backend       # log dell'API
docker compose logs backup           # esito dei backup
```

## 9. Collegare l'ACS (monitoraggio di OLT e ONT)

L'app legge dall'ACS stato e potenze degli ONT, stato delle OLT e allarmi, e li mostra sulla mappa. Usa un token di **sola lettura**.

1. Sull'ACS genera un token e avvialo con la variabile `ACS_READ_TOKEN` (diverso da `ACS_API_TOKEN`):
   ```bash
   openssl rand -hex 32
   ```
2. Nel `.env` dell'app:
   ```
   ACS_URL=http://indirizzo-acs:7557
   ACS_TOKEN=<lo stesso valore di ACS_READ_TOKEN>
   ACS_PUBLIC_URL=https://indirizzo-acs-per-il-browser   # facoltativo, per i link "Apri nell'ACS"
   ```
3. `docker compose up -d` per applicare.

Dove gira l'ACS:
- **Su un altro server**: `ACS_URL` con il suo indirizzo IP. L'ACS deve ascoltare su quell'indirizzo (`-api-addr 0.0.0.0:7557`) e il firewall deve lasciar passare solo il server dell'app.
- **Sullo stesso server**: `ACS_URL=http://host.docker.internal:7557`. L'ACS deve ascoltare anche sull'interfaccia di Docker (es. `-api-addr 0.0.0.0:7557` con la porta 7557 chiusa verso l'esterno dal firewall).
- **Sul Mac con Docker Desktop**: `ACS_URL=http://host.docker.internal:7557` funziona anche con l'ACS su `127.0.0.1:7557`.

Controllo: nella mappa compare il riquadro **Monitoraggio ACS**. Se l'ACS non risponde o rifiuta il token, il riquadro lo scrive in rosso.

## 10. Riavvio automatico (crash e spegnimenti)

L'app e l'ACS ripartono da soli in tre casi:

| Cosa succede | Chi lo risolve |
|---|---|
| Un servizio va in crash e si chiude | Docker lo riavvia subito (`restart: always`); l'ACS lo riavvia systemd (`Restart=always`) |
| Un servizio resta acceso ma bloccato (non risponde) | Il controllo di salute lo segna `unhealthy` e il servizio `sorveglianza` lo riavvia entro circa 2 minuti |
| Il server si spegne o si riavvia | All'accensione systemd avvia Docker, che riavvia tutti i servizi dell'app, e avvia l'ACS |

Per il terzo caso servono due impostazioni sul server, da fare una volta:

1. Docker deve partire all'accensione (già nella sezione 2):
   ```bash
   sudo systemctl enable docker containerd
   systemctl is-enabled docker        # deve rispondere "enabled"
   ```
2. Dopo un'interruzione di corrente il server deve riaccendersi da solo. Si imposta nel BIOS/UEFI o nella console di gestione remota (iDRAC, iLO, IPMI): voce **AC Power Recovery / Restore on AC Power Loss** su **Power On** (o **Last State**). Senza questa voce il software è pronto, ma il server resta spento finché qualcuno non preme il pulsante.

Controlli:
```bash
docker compose ps                  # la colonna STATUS mostra (healthy) per db, backend, frontend, caddy
docker compose logs sorveglianza   # riavvii fatti per servizi bloccati
```

Prova: `sudo reboot`, poi dopo un paio di minuti apri l'app dal browser senza fare altro.

### ACS sullo stesso server

L'ACS è un programma unico (Go), che si installa come servizio di sistema. Così parte all'accensione e si riavvia se va in crash.

1. Compila l'ACS per Linux (dalla cartella dei sorgenti, su qualsiasi computer con Go):
   ```bash
   GOOS=linux GOARCH=amd64 CGO_ENABLED=0 go build -o acs .
   ```
2. Sul server crea l'utente e le cartelle, e copia il programma e i suoi file (`acs-data.json` e `olt-templates.json` se li hai già):
   ```bash
   sudo useradd --system --home /opt/acs --shell /usr/sbin/nologin acs
   sudo mkdir -p /opt/acs /etc/acs
   sudo cp acs /opt/acs/acs && sudo chmod 755 /opt/acs/acs
   sudo chown -R acs:acs /opt/acs
   ```
3. Configurazione e servizio:
   ```bash
   sudo cp /opt/ftth/deploy/acs/acs.env.esempio /etc/acs/acs.env
   sudo chmod 600 /etc/acs/acs.env
   sudo nano /etc/acs/acs.env          # inserisci ACS_API_TOKEN e ACS_READ_TOKEN
   sudo cp /opt/ftth/deploy/acs/acs.service /etc/systemd/system/acs.service
   sudo systemctl daemon-reload
   sudo systemctl enable --now acs
   systemctl status acs                # deve essere "active (running)"
   ```
4. Firewall: gli ONT devono raggiungere la 7547 e le OLT la 162/udp (trap); la 7557 deve restare chiusa verso l'esterno ma aperta a Docker:
   ```bash
   sudo ufw allow 7547/tcp
   sudo ufw allow 162/udp
   sudo ufw allow from 172.16.0.0/12 to any port 7557 proto tcp   # reti interne di Docker
   ```
5. Nel `.env` del GIS: `ACS_URL=http://host.docker.internal:7557` e `ACS_TOKEN` uguale ad `ACS_READ_TOKEN` (vedi sezione 9).

Log dell'ACS: `journalctl -u acs -f`. Per aggiornarlo: copia il nuovo `acs` in `/opt/acs/` e `sudo systemctl restart acs`.

### Sul Mac con Docker Desktop

Docker Desktop → Settings → General → **Start Docker Desktop when you sign in to your computer**. Con questa voce attiva i servizi dell'app ripartono a ogni accensione del Mac, dopo l'accesso dell'utente.
