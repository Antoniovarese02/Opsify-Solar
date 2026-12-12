# Protocollo per la discussione e la valutazione — Smart City 2

## Ipotesi di ricerca

L'uso di strumenti esatti e memoria persistente dovrebbe migliorare l'accuratezza del perimetro e la tracciabilità rispetto a un flusso fisso, senza affidare i calcoli numerici a un SLM. L'ipotesi va verificata e può essere smentita: un piccolo modello può scegliere tool non pertinenti, ripetere chiamate o fallire il JSON. L'uso di fallback deve essere incluso nelle metriche.

## Domande e gold

100 scenari: 20 fermi, 20 ritardi, 15 produttività, 10 confronti, 5 avanzamento, 15 memoria, 10 ambiguità, 5 cause. Casi italiani e alcuni in inglese. Gli intervalli sono distribuiti su Ramacca e Sorbolo, con copertura parziale, weekend, assenza di righe e piani diversi. I gold numerici sono derivati da query indipendenti sulle tabelle sorgenti. I test di integrazione confrontano anche le gold offline dello stesso dump. Non utilizzare queste gold come prompt per l'agente.

## Esperimenti

| Modalità | Controller | Memoria letta | Retrieval testuale |
|---|---|---|---|
| agent | Scelta iterativa SLM | sì | ibrido |
| no_memory | Scelta iterativa SLM | no | ibrido |
| no_semantic | Scelta iterativa SLM | sì | lessicale |
| fixed | Tool eseguiti in sequenza fissa | no | lessicale |

Usare lo stesso modello, temperatura, seed e dataset; annotare hardware e digest dei modelli (`docker compose exec ollama ollama list`). Il confronto fixed è una nuova baseline controllata, non la riesecuzione del notebook originale. Per un confronto con il notebook precedente occorre allineare casi, gold e unità, rieseguire la baseline e non comparare direttamente i suoi 12 casi ai 100 nuovi.

L'estrazione SLM raw è un esperimento distinto: per ogni giorno o nodo il modello riceve righe senza classificazione precomputata. Per i fermi etichetta categorie giornaliere, poi gli eventi sono intervalli contigui di stessa classe. Per i ritardi predice codice, quindi l'evento è coppia nodo/codice in ritardo. Il calcolo gold è deterministico. La selezione di eventi già classificati viene misurata separatamente, perché non costituisce estrazione da raw data.

### Metriche da riportare

- Slot match: uguaglianza di impianto, plot, date, nodo e piano gold; confronto due finestre.
- Status match: `ok` o `clarification` atteso; registrare anche `partial` e `error`.
- Tool match: presenza di tool pertinente; non misura minimalità del percorso. Valutare conteggio tool e fallback a parte.
- Fact match: confronto di conteggi/classificazioni/valori/unità con gold; tolleranza 1e-5 sui numeri a virgola mobile.
- Raw extraction: precision = TP/(TP+FP), recall = TP/(TP+FN), F1 = 2TP/(2TP+FP+FN). Metriche micro, oltre ad accuracy delle classi per riga. Casi senza eventi né predizioni: F1 non definito, non 100% automatico.
- Candidate selection: F1 degli ID/eventi selezionati dal modello fra quelli deterministici; distinto dal precedente.
- Memory recall: correttezza del perimetro ereditato nella nuova chat. Nuovo oggetto Memory e nuovo thread, stesso profilo; demo restart dei container.
- Citation integrity: tutti gli ID selezionati appartengono alle evidenze della run. **Non è faithfulness semantica**.
- Latenza, token chat, token embedding, numero di chiamate, fallback; l'esperimento raw ha token/chiamate separati. Le latenze comprendono query e generazione; warm/cold start vanno distinti.

### Revisione umana

Il runner genera un CSV. Per ogni risposta, identificare i claim atomici (quantità, data, unità, motivo, classificazione, assenza di dato). Verificarli usando la query, il perimetro, le righe e gold. Compilare `claim_count_manual`, `supported_claims_manual`, `invented_causes_manual`, `review_notes`. Faithfulness manuale = claim supportati / claim verificati. No-invented-cause rate = risposte senza causa inventata / risposte esaminate. Se una risposta è correttamente prudente ma omette fatti attesi, la faithfulness può essere alta e la completezza bassa: riportare entrambi i fenomeni. Non sostituire la verifica con blacklist.

Per rendere ripetibile la revisione, due persone del gruppo possono valutare indipendentemente un sottoinsieme predefinito di almeno 20 casi, risolvere i disaccordi e riportare quanti casi sono stati effettivamente revisionati. Evitare di dichiarare percentuali prima di aver eseguito gli esperimenti.

### Limiti

Lo snapshot conserva alcune versioni di curva ma non tutte le revisioni dei piani o dei report. I calcoli storici sono retrospettivi, non bitemporali. La provenienza del singolo zero non è sempre osservabile; le note convenzionali consentono una distinzione a livello plot/giorno. Non attribuire cause ai ritardi. Le stime future appartengono al Task 3, non a questo agente. Il retrieval semantico offre candidati ma non è una prova di identità WBS.

## Scaletta per la presentazione (indicativa)

1. Dataset, granularità K, differenza tra quantità e curve.
2. Limiti della pipeline precedente e motivazione del nuovo ciclo agentico.
3. Demo tool calling con traccia e prova del nodo 49.
4. Demo memoria, nuova chat e riavvio.
5. Demo ritardo retrospettivo e distinzione zeri/mancanti.
6. Esperimenti, risultati realmente eseguiti, error analysis e limiti.

Non presentare la traccia del modello come una spiegazione delle sue inferenze interne: mostra azioni, parametri, osservazioni e verifiche eseguite dal programma.

## Esperimento mirato di retrieval WBS

Il benchmark principale misura soprattutto diagnostica, perciò l'ablation semantica da sola può non avere potenza sufficiente. `evaluation/retrieval_benchmark.py` contiene 12 query lessicali, italiane e inglesi, con nodi gold selezionati dal registro reale del PLOT B di Ramacca (anche il caso ambiguo dei quattro nodi di monitoring system trackers). Confronta Hit@1 e Recall@8 tra retrieval lessicale e ibrido, annotando eventuali fallback.

```bash
docker compose exec api python /app/evaluation/retrieval_benchmark.py --output /results/retrieval.json
```
