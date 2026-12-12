-- Rimozione selettiva del cantiere sintetico importato da Aurora_Solar_Demo.sql.
-- PostgreSQL 16 / Opsify Solar V3.0. Eseguire come amministratore con ON_ERROR_STOP=1.
-- Non modifica altri cantieri, non azzera sequenze, non tocca la memoria SQLite.
BEGIN;

DO $remove_aurora$
DECLARE
    p integer;
    demo_nodes integer[];
    demo_tasks integer[];
    removed_nodes integer;
    removed_tasks integer;
BEGIN
    -- Impedisce modifiche concorrenti durante l'identificazione e la rimozione.
    LOCK TABLE public.plants, public.task_catalog, public.wbs_nodes,
      public.plant_plots, public.wbs_registry, public.wbs_daily_quantities,
      public.plot_daily_status, public.wbs_curves, public.wbs_curve_node_dates,
      public.opsify_assets IN SHARE ROW EXCLUSIVE MODE;

    IF NOT EXISTS (SELECT 1 FROM public.plants WHERE plant_name = 'Aurora Solar Demo') THEN
        RAISE NOTICE 'Aurora Solar Demo non presente: nessuna riga da rimuovere.';
        RETURN;
    END IF;
    SELECT plant_id INTO STRICT p FROM public.plants WHERE plant_name = 'Aurora Solar Demo';

    -- Controllo dell'identita del demo: i tre task contrassegnati dal file di import.
    -- Non usare ID fissi: l'import li assegna in base al database corrente.
    SELECT array_agg(DISTINCT n.node_id), array_agg(DISTINCT t.task_catalog_id)
      INTO demo_nodes, demo_tasks
      FROM public.wbs_registry r
      JOIN public.wbs_nodes n USING (node_id)
      JOIN public.task_catalog t USING (task_catalog_id)
      WHERE r.plant_id = p
        AND n.parent_node_id IS NULL AND n.level = 1
        AND t.description = 'TEST SINTETICO Aurora Solar Demo - lavorazione fittizia'
        AND t.task_name IN ('Montaggio moduli fotovoltaici Aurora',
                            'Installazione tracker Aurora',
                            'Installazione recinzione Aurora');
    IF coalesce(cardinality(demo_nodes),0) <> 3
       OR coalesce(cardinality(demo_tasks),0) <> 3
       OR (SELECT count(DISTINCT t.task_name) FROM public.task_catalog t
           WHERE t.task_catalog_id = ANY(demo_tasks)) <> 3 THEN
        RAISE EXCEPTION 'Identita del cantiere demo non verificata: rimozione annullata.';
    END IF;

    -- Prima le tabelle figlie, poi il registro, le aree e il cantiere.
    DELETE FROM public.wbs_daily_quantities WHERE plant_id = p;
    DELETE FROM public.plot_daily_status WHERE plant_id = p;
    DELETE FROM public.wbs_curves WHERE plant_id = p;
    DELETE FROM public.wbs_curve_node_dates WHERE plant_id = p;
    DELETE FROM public.opsify_assets WHERE plant_id = p;
    DELETE FROM public.wbs_registry WHERE plant_id = p;
    DELETE FROM public.plant_plots WHERE plant_id = p;
    DELETE FROM public.plants WHERE plant_id = p;

    -- Elimina solo i nodi demo non condivisi, senza figli in altri WBS.
    DELETE FROM public.wbs_nodes n
      WHERE n.node_id = ANY(demo_nodes)
        AND NOT EXISTS (SELECT 1 FROM public.wbs_registry r WHERE r.node_id = n.node_id)
        AND NOT EXISTS (SELECT 1 FROM public.wbs_nodes ch WHERE ch.parent_node_id = n.node_id);
    GET DIAGNOSTICS removed_nodes = ROW_COUNT;
    -- Elimina solo i task demo che non sono piu utilizzati da alcun nodo.
    DELETE FROM public.task_catalog t
      WHERE t.task_catalog_id = ANY(demo_tasks)
        AND t.description = 'TEST SINTETICO Aurora Solar Demo - lavorazione fittizia'
        AND NOT EXISTS (SELECT 1 FROM public.wbs_nodes n WHERE n.task_catalog_id = t.task_catalog_id);
    GET DIAGNOSTICS removed_tasks = ROW_COUNT;

    RAISE NOTICE 'Aurora Solar Demo rimosso (plant_id=%). Nodi demo non condivisi rimossi: %. Task demo non condivisi rimossi: %.', p, removed_nodes, removed_tasks;
END;
$remove_aurora$;

-- Stessa validazione e aggiornamento usati dalla procedura amministrativa V3.0.
-- Run as database owner, in the SAME transaction as trusted import SQL.
-- The source schema's foreign keys and uniqueness constraints remain authoritative.
SET CONSTRAINTS ALL IMMEDIATE;
DO $validate$
BEGIN
 IF EXISTS (SELECT 1 FROM public.plants p WHERE NOT EXISTS (SELECT 1 FROM public.plant_plots pp WHERE pp.plant_id=p.plant_id)) THEN
  RAISE EXCEPTION 'Import non valido: impianto senza aree';
 END IF;
 IF EXISTS (SELECT 1 FROM public.plants GROUP BY lower(btrim(plant_name)) HAVING count(*)>1)
 OR EXISTS (SELECT 1 FROM public.plant_plots GROUP BY plant_id,lower(btrim(plot_name)) HAVING count(*)>1) THEN
  RAISE EXCEPTION 'Import non valido: nomi duplicati senza distinzione di maiuscole';
 END IF;
 IF EXISTS (SELECT 1 FROM public.plants WHERE btrim(plant_name)='') OR EXISTS (SELECT 1 FROM public.plant_plots WHERE btrim(plot_name)='') THEN
  RAISE EXCEPTION 'Import non valido: nome vuoto';
 END IF;
 IF EXISTS (SELECT 1 FROM public.plant_plots WHERE upper(btrim(plot_name))='PV PLANT' AND plot_name<>'PV PLANT') THEN
  RAISE EXCEPTION 'Usare esattamente PV PLANT per il plot totale secondo la convenzione dello schema';
 END IF;
 IF EXISTS (SELECT 1 FROM public.wbs_daily_quantities q JOIN public.wbs_registry r USING(plant_id,plot_id,node_id) WHERE NOT r.is_leaf) THEN
  RAISE EXCEPTION 'Import non valido: quantità su nodo non foglia';
 END IF;
 IF EXISTS (SELECT 1 FROM public.wbs_registry r JOIN public.wbs_nodes n USING(node_id) WHERE n.parent_node_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM public.wbs_registry p WHERE (p.plant_id,p.plot_id,p.node_id)=(r.plant_id,r.plot_id,n.parent_node_id))) THEN
  RAISE EXCEPTION 'Import non valido: gerarchia WBS incompleta nel plot';
 END IF;
 IF EXISTS (SELECT 1 FROM public.wbs_curves WHERE progress<0 OR progress>1) THEN
  RAISE EXCEPTION 'Import non valido: avanzamento fuori [0,1]';
 END IF;
 IF EXISTS (SELECT 1 FROM public.wbs_registry r JOIN public.wbs_nodes n USING(node_id) WHERE n.level=1 GROUP BY r.plant_id,r.plot_id HAVING abs(coalesce(sum(r.weight),0)-1)>0.0001 OR count(*) FILTER (WHERE r.weight IS NULL OR r.weight<0)>0) THEN
  RAISE EXCEPTION 'Import non valido: pesi delle radici WBS non normalizzati';
 END IF;
END;
$validate$;
REFRESH MATERIALIZED VIEW bi.mv_wbs_curves_latest;
-- Existing grants are retained by REFRESH; newly added rows are readable through the same role.
SELECT p.plant_name, count(*) AS areas FROM public.plants p JOIN public.plant_plots pp USING(plant_id) GROUP BY p.plant_name ORDER BY p.plant_name;

COMMIT;
