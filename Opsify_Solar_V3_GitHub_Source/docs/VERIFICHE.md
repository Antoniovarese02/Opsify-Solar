# Stato delle verifiche alla consegna

## Verificato nell'ambiente di preparazione

- Il notebook originale è stato recuperato e conservato in `baseline/`.
- Tutti gli 8 file indicati da `database/SHA256SUMS` corrispondono ai checksum originali.
- Sintassi Python: compilazione dei moduli backend, frontend, evaluation e test.
- YAML Compose: parsing del file valido; non equivale a `docker compose config`.
- Test unitari con test double di SLM/DB: ciclo di scelta tool, rifiuto ID inesistenti, fallback, slot, classificazioni, unità, persistenza su nuova istanza SQLite, reset e isolamento logico.
- Audit indipendente del dump reale: le 14 tabelle grezze corrispondono ai conteggi nel manifest; 30.585 righe quantità, 229.333 punti curva grezzi, 715 stati, 321 righe registro WBS. Confermate le 294 chiusure convenzionali e 11.956 quantità zero corrispondenti. Nodo 49 Ramacca al 2026-09-04: A=0, B=30, C=0. Sorbolo 2026-10-12: 74 righe di misura, 73 zeri.
- Gold offline per tutti i 100 scenari: 90 numerici, 10 casi di ambiguità. Metodo: decodifica COPY dell'archivio esatto, caricamento temporaneo SQLite e query di riferimento indipendenti; controlli sui conteggi e checksum. Il file `evaluation/gold_snapshot.json` contiene i risultati.

## Non verificato qui

L'ambiente non dispone di Docker Engine, server PostgreSQL, driver psycopg installato o Ollama; il tentativo di ottenere i pacchetti di sistema non è riuscito per mancata risoluzione DNS. Quindi non è stato eseguito il build dei container, `pg_restore`, l'intero set di query PostgreSQL o Qwen reale. Il test di integrazione e quello end-to-end sono inclusi ma saltati localmente; devono essere eseguiti sul computer del gruppo. Non sono disponibili misure di latenza del modello, Extraction F1 del SLM, accuracy delle risposte o ablation effettiva: il benchmark è pronto, ma non sono stati inventati risultati.

## Risultato test locale

Vedi `test_report.txt`. Le integrazioni marcate skipped sono attese senza le variabili `RUN_DB_TESTS=1` e `RUN_MODEL_TESTS=1`. Prima della consegna ufficiale eseguire i comandi del README e archiviare i risultati effettivi. La compatibilità runtime di immagini e librerie va confermata con il build reale; le versioni selezionate sono fissate per le principali dipendenze, non costituiscono un lockfile transitivo completo.
