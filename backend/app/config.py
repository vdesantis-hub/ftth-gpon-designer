from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://ftth:ftth@localhost:5432/ftth"
    secret_key: str = "cambia-questa-chiave"
    # Accesso: la sessione scade dopo questi minuti senza attività e comunque dopo queste ore.
    session_idle_minutes: int = 60
    session_max_hours: int = 12
    # Cookie solo su HTTPS (lasciare true: Caddy serve l'app in HTTPS; localhost va bene anche in http).
    cookie_secure: bool = True
    # Seconda verifica con app di autenticazione obbligatoria per tutti.
    totp_required: bool = True
    totp_issuer: str = "FTTH GPON Designer"
    login_max_failures: int = 5
    login_lock_minutes: int = 15
    # Documentazione interattiva delle API (/api/docs): spenta su internet.
    api_docs: bool = False
    cors_origins: list[str] = ["http://localhost:5173"]
    max_upload_mb: int = 50
    # Sfondo delle tavole PDF: tessere XYZ in Web Mercator.
    basemap_tiles: str = ""  # vuoto: OpenStreetMap
    basemap_attribution: str = "© OpenStreetMap contributors"
    ortho_tiles_url: str = ""
    ortho_attribution: str = ""
    tile_cache_dir: str = "/tmp/ftth-tiles"
    # Satellite di Google (Map Tiles API): chiave con la API abilitata; vuota = non disponibile.
    google_maps_api_key: str = ""
    # Satellite di Esri (ArcGIS Location Platform): chiave API con i permessi per le mappe di base; vuota = non disponibile.
    esri_api_key: str = ""
    tile_timeout_s: float = 8
    # Servizi WFS da cui scaricare strati: "Nome|url; Nome|url". Solo questi sono raggiungibili.
    wfs_servers: str = "Geoportale Roma Capitale|https://geoportale.comune.roma.it/geoserver/ows"
    wfs_max_features: int = 5000
    wfs_timeout_s: float = 60
    # Ricerca di vie e civici: servizio Nominatim (OpenStreetMap) o compatibile. Vuoto = solo civici del progetto.
    geocoder_url: str = "https://nominatim.openstreetmap.org/search"
    geocoder_countries: str = "it"
    # "Segui le strade" nel disegno delle tratte: servizio compatibile OSRM (vuoto = funzione spenta).
    router_url: str = "https://routing.openstreetmap.de/routed-foot/route/v1/foot"
    # Monitoraggio di OLT e ONT dall'ACS: indirizzo dell'API e token di SOLA LETTURA (ACS_READ_TOKEN dell'ACS).
    # Vuoti = monitoraggio spento.
    acs_url: str = ""
    acs_token: str = ""
    # Indirizzo dell'interfaccia dell'ACS raggiungibile dal browser, per i link alle pagine di ONT e OLT (facoltativo).
    acs_public_url: str = ""
    # Ogni quanti secondi l'app rilegge l'ACS (e la mappa aggiorna i colori). Minimo 10.
    acs_refresh_s: int = 30
    acs_timeout_s: float = 10
    # Sotto questa potenza ricevuta dall'ONT il segnale è basso (arancione sulla mappa).
    acs_rx_low_dbm: float = -27
    # Un ONT letto dall'ACS più di questi minuti fa ha uno stato sconosciuto (l'ACS legge le OLT ogni 15 minuti).
    acs_stale_minutes: int = 40
    # Abbinamento automatico: distanza massima tra la posizione dell'ONT nell'ACS e il nodo ONT sulla mappa.
    acs_match_distance_m: float = 30


@lru_cache
def get_settings() -> Settings:
    return Settings()
