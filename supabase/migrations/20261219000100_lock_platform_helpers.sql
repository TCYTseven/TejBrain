-- The project ships a SECURITY DEFINER helper (rls_auto_enable) that the Data API
-- exposes to anon/authenticated. TejBrain never calls it over the API; revoke it.
do $$
begin
  if exists (select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
             where n.nspname = 'public' and p.proname = 'rls_auto_enable') then
    revoke execute on function public.rls_auto_enable() from public, anon, authenticated;
  end if;
end $$;
