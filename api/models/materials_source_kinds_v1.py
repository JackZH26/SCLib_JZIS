"""Versioned figure source kind; no data is reclassified or deleted."""

LEGACY_KINDS = ("prose", "abstract", "table", "synthetic_fact", "legacy")
SOURCE_KINDS = (*LEGACY_KINDS, "figure")
CONSTRAINT = "ck_material_claims_source_kind"


def _replace(kinds):
    allowed = ", ".join("'" + kind + "'" for kind in kinds)
    return (
        "ALTER TABLE public.material_claims DROP CONSTRAINT "
        + CONSTRAINT
        + ", ADD CONSTRAINT "
        + CONSTRAINT
        + " CHECK (source_kind IN ("
        + allowed
        + "))"
    )


def upgrade_statements():
    return ("SET LOCAL lock_timeout='5s'", _replace(SOURCE_KINDS))


def downgrade_statements():
    return (
        "SET LOCAL lock_timeout='5s'",
        "LOCK TABLE public.material_claims IN ACCESS EXCLUSIVE MODE",
        """DO $aps119$ BEGIN
          IF EXISTS (SELECT 1 FROM public.material_claims WHERE source_kind='figure') THEN
            RAISE EXCEPTION 'Refusing figure-source downgrade: retained figure claims exist';
          END IF;
        END $aps119$""",
        _replace(LEGACY_KINDS),
    )
