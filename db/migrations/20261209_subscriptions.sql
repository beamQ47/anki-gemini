-- Таблиці реальних підписок Free / Pro, персистентного обліку генерацій,
-- ідемпотентного журналу вебхуків і прив'язки акаунтів Patreon / Telegram Stars.
BEGIN;

CREATE TABLE IF NOT EXISTS public.subscriptions (
    user_id                  uuid        PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    plan                     text        NOT NULL DEFAULT 'free'
                                         CHECK (plan IN ('free', 'pro')),
    status                   text        NOT NULL DEFAULT 'active'
                                         CHECK (status IN ('active', 'past_due', 'canceled', 'expired')),
    billing_cycle            text        CHECK (billing_cycle IN ('monthly', 'yearly')),
    provider                 text        CHECK (provider IN ('patreon', 'telegram_stars', 'manual')),
    provider_customer_id     text,
    provider_subscription_id text,
    current_period_start     timestamptz,
    current_period_end       timestamptz,
    cancel_at_period_end     boolean     NOT NULL DEFAULT false,
    created_at               timestamptz NOT NULL DEFAULT now(),
    updated_at               timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS subscriptions_plan_status_idx
    ON public.subscriptions (plan, status);

CREATE TABLE IF NOT EXISTS public.billing_usage (
    user_id          uuid        NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    period_key       text        NOT NULL,
    generations_used integer     NOT NULL DEFAULT 0 CHECK (generations_used >= 0),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, period_key)
);

CREATE TABLE IF NOT EXISTS public.payment_events (
    id                uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    provider          text        NOT NULL CHECK (provider IN ('patreon', 'telegram_stars', 'manual')),
    provider_event_id text        NOT NULL,
    user_id           uuid        REFERENCES auth.users(id) ON DELETE SET NULL,
    event_type        text        NOT NULL,
    payload           jsonb       NOT NULL DEFAULT '{}'::jsonb,
    processed_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (provider, provider_event_id)
);

CREATE INDEX IF NOT EXISTS payment_events_user_idx
    ON public.payment_events (user_id, processed_at DESC);

CREATE TABLE IF NOT EXISTS public.provider_links (
    user_id           uuid        NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    provider          text        NOT NULL CHECK (provider IN ('patreon', 'telegram_stars')),
    external_user_id  text        NOT NULL,
    external_email    text,
    external_username text,
    linked_at         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, provider),
    UNIQUE (provider, external_user_id)
);

DROP TRIGGER IF EXISTS subscriptions_touch ON public.subscriptions;
CREATE TRIGGER subscriptions_touch BEFORE UPDATE ON public.subscriptions
    FOR EACH ROW EXECUTE FUNCTION public.touch_updated_at();

DROP TRIGGER IF EXISTS billing_usage_touch ON public.billing_usage;
CREATE TRIGGER billing_usage_touch BEFORE UPDATE ON public.billing_usage
    FOR EACH ROW EXECUTE FUNCTION public.touch_updated_at();

REVOKE ALL ON public.subscriptions  FROM anon;
REVOKE ALL ON public.billing_usage  FROM anon;
REVOKE ALL ON public.payment_events FROM anon;
REVOKE ALL ON public.provider_links FROM anon;

REVOKE ALL ON public.subscriptions  FROM authenticated;
REVOKE ALL ON public.billing_usage  FROM authenticated;
REVOKE ALL ON public.payment_events FROM authenticated;
REVOKE ALL ON public.provider_links FROM authenticated;

ALTER TABLE public.subscriptions  ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.billing_usage  ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.payment_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.provider_links ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS subscriptions_own ON public.subscriptions;
CREATE POLICY subscriptions_own ON public.subscriptions
    FOR ALL
    USING      (auth.uid() = user_id)
    WITH CHECK (auth.uid() = user_id);

DROP POLICY IF EXISTS billing_usage_own ON public.billing_usage;
CREATE POLICY billing_usage_own ON public.billing_usage
    FOR ALL
    USING      (auth.uid() = user_id)
    WITH CHECK (auth.uid() = user_id);

DROP POLICY IF EXISTS provider_links_own ON public.provider_links;
CREATE POLICY provider_links_own ON public.provider_links
    FOR ALL
    USING      (auth.uid() = user_id)
    WITH CHECK (auth.uid() = user_id);

COMMIT;
