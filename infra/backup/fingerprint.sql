-- Row count of every table, plus the rules that protect the data. Equal before and after a restore.
select table_name || ' ' || (xpath('/row/n/text()', query_to_xml(
         format('select count(*) as n from public.%I', table_name), false, true, '')))[1]::text
  from information_schema.tables
 where table_schema = 'public' and table_type = 'BASE TABLE'
 order by 1;
select 'constraints ' || count(*) from pg_constraint where connamespace = 'public'::regnamespace;
select 'indexes ' || count(*) from pg_indexes where schemaname = 'public';
select 'triggers ' || count(*) from pg_trigger where not tgisinternal;
