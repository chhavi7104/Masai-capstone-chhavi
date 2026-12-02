-- Run once in the Supabase SQL editor if you manage the schema yourself (the app does this automatically
-- at start-up when ENABLE_RLS=true). Row Level Security with no policies = the public Data API (anon key)
-- cannot read or write these tables. The backend uses the database owner role, which bypasses RLS.
DO $$
DECLARE t record;
BEGIN
  FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t.tablename);
  END LOOP;
END $$;
