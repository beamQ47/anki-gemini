-- Історія версій для безпечного застосування й відкату AI-пропозицій (останні 10 версій на об'єкт).
BEGIN;

CREATE TABLE IF NOT EXISTS public.style_versions (
    id         uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    seq        bigserial   NOT NULL,
    style_id   uuid        NOT NULL REFERENCES public.styles(id) ON DELETE CASCADE,
    user_id    uuid        NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    name       text        NOT NULL DEFAULT '',
    css        text        NOT NULL DEFAULT '',
    summary    text        NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.style_versions ADD COLUMN IF NOT EXISTS seq bigserial;
CREATE INDEX IF NOT EXISTS style_versions_style_seq_idx
    ON public.style_versions (style_id, seq DESC);

CREATE TABLE IF NOT EXISTS public.deck_versions (
    id          uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    seq         bigserial   NOT NULL,
    deck_id     uuid        NOT NULL REFERENCES public.decks(id) ON DELETE CASCADE,
    user_id     uuid        NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    title       text        NOT NULL DEFAULT '',
    field_names jsonb       NOT NULL DEFAULT '[]'::jsonb,
    css         text        NOT NULL DEFAULT '',
    templates   jsonb       NOT NULL DEFAULT '[]'::jsonb,
    snapshot    jsonb       NOT NULL DEFAULT '[]'::jsonb,
    summary     text        NOT NULL DEFAULT '',
    created_at  timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.deck_versions ADD COLUMN IF NOT EXISTS seq bigserial;
CREATE INDEX IF NOT EXISTS deck_versions_deck_seq_idx
    ON public.deck_versions (deck_id, seq DESC);

ALTER TABLE public.style_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.deck_versions ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS style_versions_own ON public.style_versions;
CREATE POLICY style_versions_own ON public.style_versions
    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

DROP POLICY IF EXISTS deck_versions_own ON public.deck_versions;
CREATE POLICY deck_versions_own ON public.deck_versions
    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

COMMIT;
