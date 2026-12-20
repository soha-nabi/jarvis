/*
# Supabase Cron Schedule Template for JARVIS Background Execution

This migration enables pg_cron and pg_net if available on the project.
To activate the live HTTP cron job, replace <CRON_SECRET> and run the commented
cron.schedule snippet in the Supabase SQL Editor after deploying `automation-runner`.
*/

CREATE EXTENSION IF NOT EXISTS pg_cron;
CREATE EXTENSION IF NOT EXISTS pg_net;

-- Example activation SQL (run manually after setting Edge Function secrets):
-- SELECT cron.schedule(
--   'jarvis-automation-runner-5m',
--   '*/5 * * * *',
--   $$
--   SELECT net.http_post(
--     url := 'https://pwgmrfqwwwebivnbqajk.supabase.co/functions/v1/automation-runner',
--     headers := jsonb_build_object(
--       'Content-Type', 'application/json',
--       'x-cron-secret', '<CRON_SECRET>'
--     ),
--     body := '{}'::jsonb
--   );
--   $$
-- );
