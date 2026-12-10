-- Посилення RLS-політик білінгу: прибираємо FOR ALL (право запису)
-- і залишаємо лише FOR SELECT для authenticated; прямий доступ anon/authenticated
-- заблоковано через REVOKE ALL.
BEGIN;

REVOKE ALL ON public.subscriptions  FROM anon, authenticated;
REVOKE ALL ON public.billing_usage  FROM anon, authenticated;
REVOKE ALL ON public.payment_events FROM anon, authenticated;
REVOKE ALL ON public.provider_links FROM anon, authenticated;

DROP POLICY IF EXISTS subscriptions_own  ON public.subscriptions;
DROP POLICY IF EXISTS billing_usage_own  ON public.billing_usage;
DROP POLICY IF EXISTS provider_links_own ON public.provider_links;

CREATE POLICY subscriptions_own ON public.subscriptions
    FOR SELECT
    USING (auth.uid() = user_id);

CREATE POLICY billing_usage_own ON public.billing_usage
    FOR SELECT
    USING (auth.uid() = user_id);

CREATE POLICY provider_links_own ON public.provider_links
    FOR SELECT
    USING (auth.uid() = user_id);

COMMIT;
