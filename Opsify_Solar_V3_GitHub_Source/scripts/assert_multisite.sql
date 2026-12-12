DO $check$
DECLARE p integer;
BEGIN
 SELECT plant_id INTO STRICT p FROM public.plants WHERE plant_name='TEST SINTETICO Aurora';
 IF (SELECT count(*) FROM public.plant_plots WHERE plant_id=p)<>2 THEN RAISE EXCEPTION 'Numero aree errato'; END IF;
 IF (SELECT sum(value) FROM public.wbs_daily_quantities WHERE plant_id=p AND plot_id=101) IS DISTINCT FROM 20::numeric THEN RAISE EXCEPTION 'Quantità Nord errata'; END IF;
 IF (SELECT sum(value) FROM public.wbs_daily_quantities WHERE plant_id=p AND plot_id=205) IS DISTINCT FROM 3::numeric THEN RAISE EXCEPTION 'Quantità Est errata'; END IF;
 IF (SELECT progress FROM bi.mv_wbs_curves_latest WHERE plant_id=p AND plot_id=101 AND curve_name='ACTUAL' AND ref_date='2027-01-13') IS DISTINCT FROM 0.20::numeric THEN RAISE EXCEPTION 'Refresh ACTUAL non riuscito'; END IF;
 IF (SELECT progress FROM bi.mv_wbs_curves_latest WHERE plant_id=p AND plot_id=101 AND curve_name='PM_PLAN' AND ref_date='2027-01-13') IS DISTINCT FROM 1::numeric THEN RAISE EXCEPTION 'Refresh piano non riuscito'; END IF;
 IF (SELECT count(*) FROM bi.v_plot_daily_status WHERE plant_id=p AND plot_id=101)<>3 THEN RAISE EXCEPTION 'Stati giornalieri errati'; END IF;
 RAISE NOTICE 'Test SQL multi-cantiere superato. I dati sintetici saranno annullati.';
END;
$check$;
