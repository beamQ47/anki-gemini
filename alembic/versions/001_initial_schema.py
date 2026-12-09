"""initial_schema

Revision ID: 001_initial_schema
Revises:
Create Date: 2026-12-01 00:00:00.000000

"""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, UUID

from alembic import op

# revision identifiers, used by Alembic.
revision = "001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Enable uuid-ossp extension for gen_random_uuid()
    op.execute('CREATE EXTENSION IF NOT EXISTS "pgcrypto"')

    # ---------------------------------------------------------------- styles
    op.create_table(
        "styles",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.Text, nullable=False, server_default="Стиль"),
        sa.Column("css", sa.Text, nullable=False, server_default=""),
        sa.Column("created_at", TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        schema="public",
    )

    op.create_index("styles_user_name_idx", "styles", ["user_id", sa.text("lower(name)")], unique=True, schema="public")
    op.create_index("styles_user_updated_idx", "styles", ["user_id", sa.text("updated_at DESC")], schema="public")

    # ---------------------------------------------------------------- decks
    op.create_table(
        "decks",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("parent_id", UUID(as_uuid=True), nullable=True),
        sa.Column("style_id", UUID(as_uuid=True), nullable=True),
        sa.Column("title", sa.Text, nullable=False, server_default="Моя колода"),
        sa.Column("state", sa.Text, nullable=False, server_default="draft"),
        sa.Column("anki_deck_id", sa.BigInteger, unique=True, nullable=True),
        sa.Column("anki_model_id", sa.BigInteger, unique=True, nullable=True),
        sa.Column("model_name", sa.Text, nullable=False, server_default=""),
        sa.Column("field_names", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("css", sa.Text, nullable=False, server_default=""),
        sa.Column("templates", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("styles", JSONB, nullable=False, server_default=sa.text("'{\"activeId\": \"\", \"items\": []}'::jsonb")),
        sa.Column("created_at", TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("published_at", TIMESTAMP(timezone=True), nullable=True),
        sa.CheckConstraint("state IN ('draft', 'published')", name="decks_state_check"),
        sa.CheckConstraint("jsonb_typeof(field_names) = 'array'", name="decks_field_names_check"),
        sa.CheckConstraint("jsonb_typeof(templates) = 'array'", name="decks_templates_check"),
        sa.CheckConstraint("jsonb_typeof(styles) = 'object'", name="decks_styles_check"),
        schema="public",
    )

    op.create_index("decks_user_id_idx", "decks", ["user_id"], schema="public")
    op.create_index("decks_parent_id_idx", "decks", ["parent_id"], schema="public")
    op.create_index("decks_state_idx", "decks", ["user_id", "state"], schema="public")
    op.create_index("decks_style_id_idx", "decks", ["style_id"], schema="public")

    # Unique sibling title index: user_id + COALESCE(parent_id, zero_uuid) + lower(title)
    op.execute(
        """
        CREATE UNIQUE INDEX decks_sibling_title_idx
        ON public.decks (user_id,
                         COALESCE(parent_id, '00000000-0000-0000-0000-000000000000'::uuid),
                         lower(title))
        """
    )

    # ---------------------------------------------------------------- notes
    op.create_table(
        "notes",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("deck_id", UUID(as_uuid=True), nullable=False),
        sa.Column("guid", sa.Text, nullable=False),
        sa.Column("field_values", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("position", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("deck_id", "guid", name="notes_deck_id_guid_key"),
        sa.CheckConstraint("jsonb_typeof(field_values) = 'object'", name="notes_field_values_check"),
        schema="public",
    )

    op.create_index("notes_deck_id_idx", "notes", ["deck_id"], schema="public")
    op.create_index("notes_updated_idx", "notes", ["deck_id", sa.text("updated_at DESC")], schema="public")

    # ---------------------------------------------------------------- triggers
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.touch_updated_at()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            NEW.updated_at = now();
            RETURN NEW;
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.validate_deck_model()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            bad jsonb;
        BEGIN
            SELECT e INTO bad
            FROM jsonb_array_elements(NEW.field_names) e
            WHERE jsonb_typeof(e) <> 'string' OR btrim(e #>> '{}') = ''
            LIMIT 1;

            IF bad IS NOT NULL THEN
                RAISE EXCEPTION 'field_names мусить бути масивом непорожніх рядків, знайдено: %', bad
                    USING ERRCODE = 'check_violation';
            END IF;

            IF jsonb_typeof(NEW.templates) <> 'array' THEN
                RAISE EXCEPTION 'templates мусить бути масивом' USING ERRCODE = 'check_violation';
            END IF;

            -- styles: об'єкт із двома полями, items — масив об'єктів з id/name/css.
            IF jsonb_typeof(NEW.styles) <> 'object' THEN
                RAISE EXCEPTION 'styles мусить бути об''єктом, знайдено: %', jsonb_typeof(NEW.styles)
                    USING ERRCODE = 'check_violation';
            END IF;

            IF jsonb_typeof(COALESCE(NEW.styles->'items', 'null'::jsonb)) <> 'array' THEN
                RAISE EXCEPTION 'styles.items мусить бути масивом'
                    USING ERRCODE = 'check_violation';
            END IF;

            SELECT e INTO bad
            FROM jsonb_array_elements(NEW.styles->'items') e
            WHERE jsonb_typeof(e) <> 'object'
               OR jsonb_typeof(e->'id') <> 'string'
               OR btrim(e->>'id') = ''
               OR jsonb_typeof(e->'css') <> 'string'
            LIMIT 1;

            IF bad IS NOT NULL THEN
                RAISE EXCEPTION 'стиль без id або css: %', bad
                    USING ERRCODE = 'check_violation';
            END IF;

            RETURN NEW;
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE TRIGGER decks_validate BEFORE INSERT OR UPDATE ON public.decks
        FOR EACH ROW EXECUTE FUNCTION public.validate_deck_model();
        """
    )

    op.execute(
        """
        CREATE TRIGGER decks_touch BEFORE UPDATE ON public.decks
        FOR EACH ROW EXECUTE FUNCTION public.touch_updated_at();
        """
    )

    op.execute(
        """
        CREATE TRIGGER notes_touch BEFORE UPDATE ON public.notes
        FOR EACH ROW EXECUTE FUNCTION public.touch_updated_at();
        """
    )

    op.execute(
        """
        CREATE TRIGGER styles_touch BEFORE UPDATE ON public.styles
        FOR EACH ROW EXECUTE FUNCTION public.touch_updated_at();
        """
    )

    # ---------------------------------------------------------------- RLS
    op.execute("REVOKE ALL ON public.decks FROM anon;")
    op.execute("REVOKE ALL ON public.notes FROM anon;")
    op.execute("REVOKE ALL ON public.styles FROM anon;")
    op.execute("REVOKE ALL ON public.decks FROM authenticated;")
    op.execute("REVOKE ALL ON public.notes FROM authenticated;")
    op.execute("REVOKE ALL ON public.styles FROM authenticated;")

    op.execute("ALTER TABLE public.decks ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE public.notes ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE public.styles ENABLE ROW LEVEL SECURITY;")

    op.execute(
        """
        CREATE POLICY decks_own ON public.decks
        FOR ALL
        USING      (auth.uid() = user_id)
        WITH CHECK (auth.uid() = user_id);
        """
    )

    op.execute(
        """
        CREATE POLICY styles_own ON public.styles
        FOR ALL
        USING      (auth.uid() = user_id)
        WITH CHECK (auth.uid() = user_id);
        """
    )

    op.execute(
        """
        CREATE POLICY notes_own ON public.notes
        FOR ALL
        USING (
            EXISTS (SELECT 1 FROM public.decks d
                    WHERE d.id = notes.deck_id AND d.user_id = auth.uid())
        )
        WITH CHECK (
            EXISTS (SELECT 1 FROM public.decks d
                    WHERE d.id = notes.deck_id AND d.user_id = auth.uid())
        );
        """
    )


def downgrade() -> None:
    # Drop RLS policies
    op.execute("DROP POLICY IF EXISTS notes_own ON public.notes;")
    op.execute("DROP POLICY IF EXISTS styles_own ON public.styles;")
    op.execute("DROP POLICY IF EXISTS decks_own ON public.decks;")

    op.execute("ALTER TABLE public.styles DISABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE public.notes DISABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE public.decks DISABLE ROW LEVEL SECURITY;")

    # Drop triggers
    op.execute("DROP TRIGGER IF EXISTS styles_touch ON public.styles;")
    op.execute("DROP TRIGGER IF EXISTS notes_touch ON public.notes;")
    op.execute("DROP TRIGGER IF EXISTS decks_touch ON public.decks;")
    op.execute("DROP TRIGGER IF EXISTS decks_validate ON public.decks;")

    op.execute("DROP FUNCTION IF EXISTS public.validate_deck_model();")
    op.execute("DROP FUNCTION IF EXISTS public.touch_updated_at();")

    # Drop tables (cascade will drop indexes)
    op.drop_table("notes", schema="public")
    op.drop_table("decks", schema="public")
    op.drop_table("styles", schema="public")

    # Note: pgcrypto extension is not dropped as it might be used by other tables
