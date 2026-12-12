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
