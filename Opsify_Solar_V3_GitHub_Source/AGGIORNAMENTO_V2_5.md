# Opsify Solar V2.5 — Intervalli temporali e intenti

Aggiornamento cumulativo delle V2.1–V2.4. Estrarre nella cartella del progetto esistente (dove si trova `compose.yaml`) accettando le sostituzioni. Non cambia Compose, il dump, Ollama o il volume SQLite. Conservare il file `.env`.

```bash
docker compose up -d --build --no-deps api ui
```

Ricaricare http://localhost:8501. Ripetere la domanda completa o aprire una nuova chat per collaudare: le risposte errate già salvate non vengono ricalcolate retroattivamente.

## Correzioni

- Il parser conserva entrambi gli estremi anche quando si scrive «dal 12 al 23», senza mese/anno. Un chiarimento con «ottobre» o «ottobre 2026» completa gli estremi invece di sostituirli con un mese intero.
- Riconosce «dal 12 al 23 del 2026 ottobre», «dal 12 al 23 di ottobre 2026», «ottobre del 2026» e risposte come «ho detto 2026» a una richiesta di chiarimento.
- Se l'anno è assente, utilizza quello già stabilito nella conversazione oppure l'unico anno della copertura storica del perimetro scelto. La copertura proviene dal catalogo PostgreSQL e non da una data hardcoded. Per Sorbolo: 12–23 ottobre 2026; per i plot di Ramacca: 13 ottobre 2025–4 settembre 2026. A Ramacca, senza contesto univoco, chiede l'anno. Non presume il mese in una nuova chat e non limita o modifica una data esplicitamente richiesta, anche se esterna alla copertura.
- Un riepilogo generale non può diventare una ricerca WBS soltanto perché il modello ha scambiato il cantiere o una data per un'attività. Per un riepilogo operativo è necessaria almeno l'evidenza `stoppages`; per l'intero impianto aggregato almeno `progress`. La ricerca WBS resta disponibile per richieste esplicite o una specifica attività testuale da risolvere. Il modello mantiene il controllo sulla scelta degli strumenti pertinenti, sulla sequenza e sugli approfondimenti; le chiamate di fallback sono tracciate. Il nuovo controllo non è un sostituto dell'interprete temporale universale: formulazioni ambigue o non riconosciute possono ancora richiedere chiarimenti.
- Memoria tra conversazioni su richiesta esplicita, follow-up, cancellazione e riepiloghi V2.4 restano invariati.

## Test manuali

1. Nuova chat: «Senti mi dici cosa è successo a Sorbolo dal 12 al 23». Atteso: chiede solo il mese, conservando giorni e anno 2026.
2. Rispondere «ottobre» oppure «dal 12 al 23 del 2026 ottobre». Atteso: perimetro Sorbolo, PV PLANT, 12–23 ottobre 2026, nessuna richiesta di un nodo WBS.
3. Nuova chat: «Cosa è successo a Sorbolo dal 12 al 23 ottobre?». Atteso: risposta diretta sullo stesso periodo nel 2026.
4. Nuova chat: «Fermi a Ramacca PLOT B dal 24 al 28 agosto». Atteso: chiede l'anno; rispondere «ho detto 2026». Deve analizzare 24–28 agosto 2026.
5. «Fermi a Sorbolo dal 12 al 23 ottobre 2025». Atteso: conserva il 2025 esplicito, segnala la mancanza di copertura, non sostituisce l'anno con il 2026.
6. «Cerca le attività relative alle recinzioni a Sorbolo». Atteso: la ricerca delle lavorazioni è consentita.

### Riferimento numerico indipendente

Il dump originale, verificato con SHA256, contiene quantità/stati di Sorbolo dal 12 al 23 ottobre 2026. Nell'intervallo inclusivo di 12 giorni: 10 giorni con almeno una quantità positiva (12–16 e 19–23 ottobre), 2 senza dati (17 e 18 ottobre), nessuna chiusura convenzionale classificata. I giorni senza dati non sono fermi accertati. Riferimento calcolato con `evaluation/offline_snapshot.py` e `evaluation/gold.py`, non con il modello.

## Verifiche

133 test superati (25 nuovi), 5 test d'integrazione saltati. I test su decisioni del modello usano un test double controllato, non Qwen reale. Il dump è stato verificato offline; non sono stati eseguiti Docker, PostgreSQL o Ollama in questo ambiente. Per collaudare l'installazione reale:

```bash
docker compose exec api python -m pytest -q
docker compose exec -e RUN_DB_TESTS=1 -e RUN_MODEL_TESTS=1 api python -m pytest -q tests/test_integration.py
```
