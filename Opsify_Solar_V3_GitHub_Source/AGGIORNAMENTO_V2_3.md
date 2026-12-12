# Opsify Solar V2.3 — Follow-up contestuali e date parziali

## Installazione

Estrarre questo archivio **nella cartella del progetto già installato** (quella che contiene `compose.yaml`) accettando le sostituzioni. La patch è cumulativa rispetto alle V2.1 e V2.2: conserva l'interfaccia semplificata e la cancellazione delle chat. Il file Compose, `.env`, il dump e i volumi non vengono sostituiti.

Con Docker Desktop in esecuzione:

```bash
docker compose up -d --build --no-deps api ui
```

Aprire http://localhost:8501 e ricaricare la pagina. Non eseguire `docker compose down -v`. Le risposte storiche già salvate non vengono riscritte; si può continuare la chat o aprirne una nuova. I chiarimenti V2.2 già salvati sono recuperabili dalla richiesta originale quando questa contiene un frammento di data; se necessario ripetere la risposta con l'anno.

## Politica di contesto

- Una domanda nuova e ambigua non importa automaticamente il contesto di un'altra chat. Per richiamare analisi da altre conversazioni serve un riferimento esplicito, non ambiguo.
- Nella stessa chat, follow-up, correzioni di periodo, cambi di plot e nuove richieste sul medesimo perimetro possono riusare i campi confermati. Le informazioni esplicite più recenti prevalgono.
- L'anno viene ereditato solo se il contesto temporale è univoco. Un intervallo incompleto conserva un frammento strutturato; una risposta «2026» completa giorno e mese già raccolti. Un intervallo su più anni richiede l'anno quando ambiguo.
- «Dal 20 agosto» modifica l'inizio conservando la fine confermata; «fino al 31 agosto» modifica la fine. «Il 20 agosto» indica un singolo giorno. Una data invertita richiede solo l'estremo mancante. In una nuova chat una richiesta senza data finale richiede un chiarimento, non una fine inventata.
- Un cambio di plot conserva il periodo e l'intento quando è un follow-up; gli identificativi delle attività specifiche non vengono trasferiti automaticamente tra plot.
- L'agente Qwen continua a decidere quali strumenti chiamare, con osservazioni, validazione e fallback esplicito. Riceve il perimetro aggiornato e, quando pertinenti, i nomi degli strumenti usati in precedenza. Non riutilizza le vecchie quantità come fatti del nuovo periodo.

## Test manuali (valori attesi verificati offline sul dump originale)

### Conversazione 1

1. «Quante chiusure ci sono state a Ramacca PLOT B dal 24 al 28 agosto 2026?» → 3 chiusure convenzionali (24–26), 2 giorni con quantità positiva (27–28).
2. «E dal 20 agosto invece?» → 20–28 agosto 2026, stesso plot; 5 chiusure convenzionali (20–21 e 24–26), 2 giorni senza dati (22–23), 2 giorni con quantità positiva (27–28).
3. «E invece in plot A?» → 20–28 agosto 2026, plot A; 6 chiusure convenzionali, 2 giorni senza dati, 1 giorno con quantità positiva.

### Conversazione 2

1. «Cosa è successo a Ramacca plot B dal 24 al 28 agosto, quante chiusure ci sono state?» → Chiede solo l'anno.
2. «2026» → Completa la richiesta originale: 3 chiusure convenzionali e 2 giorni con quantità positiva.
3. «E invece in plot A?» → 24–28 agosto 2026, 4 chiusure convenzionali e 1 giorno con quantità positiva.

### Conversazione 3 (nuova)

«Cosa è successo a Ramacca?» → Chiede plot e periodo; non usa automaticamente gli estremi delle chat precedenti.

La distinzione tra chiusure convenzionali, zero registrato e fermo operativo effettivo rimane invariata.

## Verifiche

```bash
docker compose exec api python -m pytest -q
```

93 test locali superati, 5 integrazioni Docker/PostgreSQL/Ollama saltate nell'ambiente di sviluppo. I test riproducono i tre casi segnalati, verificano anche i parametri delle query con un database simulato e un modello test-double, la persistenza dei chiarimenti, la compatibilità dei draft V2.2 e il benchmark precedente. I conteggi attesi provengono dall'audit indipendente del dump; non sono risposte ottenute da Qwen reale. Il collaudo con il modello e PostgreSQL in esecuzione va effettuato sul computer dell'utente.

Per le integrazioni:

```bash
docker compose exec -e RUN_DB_TESTS=1 -e RUN_MODEL_TESTS=1 api python -m pytest -q tests/test_integration.py
```
