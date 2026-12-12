-- SYNTHETIC TEST ONLY. Use via manage_data.py test, which always rolls back.
-- No real-world claim about any site. IDs allocated from the current catalog.
DO $demo$
DECLARE
 p integer; task integer; node integer; u integer; actual integer; plan integer; opened integer; reason integer;
BEGIN
 SELECT coalesce(max(plant_id),0)+1 INTO p FROM public.plants;
 SELECT coalesce(max(task_catalog_id),0)+1 INTO task FROM public.task_catalog;
 SELECT coalesce(max(node_id),0)+1 INTO node FROM public.wbs_nodes;
 SELECT unit_id INTO STRICT u FROM public.unit_catalog WHERE unit_code='unit';
 SELECT curve_type_id INTO STRICT actual FROM public.curve_type_catalog WHERE lower(curve_name)='actual';
 SELECT curve_type_id INTO STRICT plan FROM public.curve_type_catalog WHERE lower(curve_name)='pm plan';
 SELECT site_status_id INTO STRICT opened FROM public.site_status_catalog WHERE lower(status_name)='aperto';
 SELECT reason_id INTO STRICT reason FROM public.site_status_reason_catalog WHERE lower(reason_name)='n/a';
 INSERT INTO public.plants(plant_id,plant_name) VALUES(p,'TEST SINTETICO Aurora');
 INSERT INTO public.plant_plots VALUES(p,101,'Campo Nord'),(p,205,'Settore Est 12');
 INSERT INTO public.task_catalog(task_catalog_id,task_name,description) VALUES(task,'TEST SINTETICO - montaggio moduli','Dati fittizi per test di generalizzazione');
 INSERT INTO public.wbs_nodes VALUES(node,NULL,task,1);
 INSERT INTO public.wbs_registry(plant_id,plot_id,node_id,target,weight,is_leaf,display_order,unit_id)
 VALUES(p,101,node,100,1,true,1,u),(p,205,node,50,1,true,1,u);
 INSERT INTO public.wbs_daily_quantities VALUES
 (p,101,node,'2027-01-11',12),(p,101,node,'2027-01-12',8),(p,101,node,'2027-01-13',0),
 (p,205,node,'2027-01-11',3);
 INSERT INTO public.plot_daily_status(plant_id,plot_id,ref_date,site_status_id,reason_id,notes)
 VALUES(p,101,'2027-01-11',opened,reason,'TEST SINTETICO'),(p,101,'2027-01-12',opened,reason,'TEST SINTETICO'),(p,101,'2027-01-13',opened,reason,'TEST SINTETICO'),(p,205,'2027-01-11',opened,reason,'TEST SINTETICO');
 INSERT INTO public.wbs_curve_node_dates(plant_id,plot_id,node_id,curve_type_id,start_date,end_date)
 VALUES(p,101,node,plan,'2027-01-11','2027-01-13'),(p,205,node,plan,'2027-01-11','2027-01-13');
 INSERT INTO public.wbs_curves VALUES
 (p,101,node,actual,'2027-01-11',0.12,'2027-01-13'),(p,101,node,actual,'2027-01-12',0.20,'2027-01-13'),(p,101,node,actual,'2027-01-13',0.20,'2027-01-13'),
 (p,101,node,plan,'2027-01-11',0.25,'2027-01-13'),(p,101,node,plan,'2027-01-12',0.50,'2027-01-13'),(p,101,node,plan,'2027-01-13',1,'2027-01-13'),
 (p,205,node,actual,'2027-01-11',0.06,'2027-01-13'),(p,205,node,plan,'2027-01-11',0.20,'2027-01-13');
END;
$demo$;
