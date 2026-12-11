# MIVO su Streamlit 💬

Chat con **account veri** fatta in Python con [Streamlit](https://streamlit.io):
registrazione con email e password (hashate, mai in chiaro), amici
(richieste, accetta/rifiuta), chat privata 1-a-1 con ogni amico,
messaggi e file salvati in un **database**, file di qualsiasi tipo
fino a 50 MB, codice di recupero per la password dimenticata.
Interfaccia animata, **italiano predefinito** (inglese dalle
impostazioni) e **tema chiaro/scuro**: lingua e tema si salvano
nel profilo e si ritrovano a ogni accesso.
Funziona da PC, Android e iPhone, dal browser, senza installare niente.

## Database integrato (zero configurazione)

Al primo avvio MIVO crea da solo il database SQLite (`mivo.db`)
con le tabelle utenti, amicizie e messaggi. Niente account
esterni, niente chiavi, niente da comprare o impostare.
Sul PC il database è permanente; su Streamlit Cloud gratuito il
disco è temporaneo, quindi a un riavvio dell'app il database
riparte vuoto (per un database online permanente, facoltativo,
l'app supporta già `DATABASE_URL` nei Secrets).

## Metterla online gratis

1. Carica in questo repository `streamlit_app.py` e `requirements.txt`
   (nella radice del repository, non dentro una cartella).
2. Vai su [share.streamlit.io](https://share.streamlit.io), accedi con
   GitHub e clicca **Create app**.
3. Scegli questo repository, branch `main`, main file `streamlit_app.py`.
4. **Deploy**: ottieni un indirizzo `https://....streamlit.app`.
   Niente Secrets da impostare: il database parte da solo.
   Tu e i tuoi amici vi registrate con email e password e vi
   aggiungete dalla scheda **Amici** con email o nome utente.

Istruzioni dettagliate in `LEGGIMI-STREAMLIT.txt`.

## Provarla in locale

```bash
pip install -r requirements.txt
streamlit run streamlit_app.py --server.fileWatcherType none
```

## Limiti da sapere

I nuovi messaggi compaiono con un aggiornamento automatico ogni
2 secondi. Se nessuno usa l'app per circa 12 ore, il piano gratuito
di Streamlit la mette in sleep e va risvegliata con un clic, ma
sul PC account e messaggi restano nel database; su Streamlit
Cloud gratuito il disco è temporaneo e a un riavvio il
database integrato riparte vuoto. L'email non viene
verificata (niente email di conferma): per la password dimenticata
c'è il codice di recupero mostrato alla registrazione.
