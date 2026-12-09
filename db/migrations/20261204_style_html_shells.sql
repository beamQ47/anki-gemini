-- Додає HTML-оболонки стилю (front_html / back_html із слотом {{CONTENT}})
-- до styles та style_versions для ідентичного рендеру у веб-прев'ю та .apkg.
BEGIN;

ALTER TABLE public.styles
    ADD COLUMN IF NOT EXISTS front_html text NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS back_html text NOT NULL DEFAULT '';

ALTER TABLE public.style_versions
    ADD COLUMN IF NOT EXISTS front_html text NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS back_html text NOT NULL DEFAULT '';

COMMIT;
