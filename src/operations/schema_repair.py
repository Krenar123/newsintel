# -*- coding: utf-8 -*-
"""Bring a database that drifted away from its migrations back in line.

The API's lifespan calls `create_all_tables(engine)` on every start.
SQLAlchemy's `create_all` creates tables that do not exist and never
alters tables that do, and it writes nothing to `alembic_version`. So a
long-running database ends up in a state nobody designed:

* every **table** a later migration would have created already exists,
  because a start-up made it;
* every **column** a later migration would have added to an existing
  table is missing, because `create_all` cannot add one;
* `alembic_version` still names an old revision, so `alembic upgrade
  head` tries to create the tables that are already there and dies on
  the first one.

The owner's own database was exactly there on 29 November 2026: stamped
`3ed592c0780e`, eight revisions behind, holding `entity_roles`,
`client_entitlements`, `brief_subscribers` and `legal_articles` that no
migration had recorded, and missing the six columns that three shipped
features read -- the TOTP secret, the second-factor flag on a session,
and the three identity-verification columns. `alembic upgrade head`
failed on `table legal_articles already exists`.

The repair is deliberately **additive only**. It adds missing tables,
columns and indexes, stamps the migration head, and verifies the result
against the models. Anything else the comparison reports -- a table the
models no longer define, a dropped column, a changed type -- is printed
and left alone. Dropping a table in a product that holds a politician's
attack history is not something a repair script decides on its own.
"""

from __future__ import annotations

import dataclasses
import datetime
import shutil
from pathlib import Path
from typing import Optional

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, inspect, text
from sqlalchemy.schema import AddConstraint, CreateIndex, CreateTable

from src.models.database import Base, load_all_models

#: Operations this will perform. Everything else is reported.
ADDITIVE = {"add_table", "add_column", "add_index", "add_constraint"}


@dataclasses.dataclass
class Plan:
    """What is missing, and what cannot be fixed this way."""
    additive: list = dataclasses.field(default_factory=list)
    refused: list = dataclasses.field(default_factory=list)
    applied: list = dataclasses.field(default_factory=list)
    backup_path: Optional[str] = None
    stamped: Optional[str] = None
    remaining: list = dataclasses.field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "additive": self.additive,
            "refused": self.refused,
            "applied": self.applied,
            "backup_path": self.backup_path,
            "stamped": self.stamped,
            "remaining": self.remaining,
        }


def _describe(diff) -> tuple[str, str]:
    """(kind, human description) for one entry from `compare_metadata`."""
    if isinstance(diff, list):
        # A column change arrives as a list of tuples sharing a column.
        kinds = {entry[0] for entry in diff if isinstance(entry, tuple)}
        return "modify", f"modify {sorted(kinds)}"
    kind = diff[0]
    if kind == "add_table":
        return kind, f"add table {diff[1].name}"
    if kind == "remove_table":
        return kind, f"table {diff[1].name} is not in the models"
    if kind == "add_column":
        return kind, f"add column {diff[2]}.{diff[3].name}"
    if kind == "remove_column":
        return kind, f"column {diff[2]}.{diff[3].name} is not in the models"
    if kind in ("add_index", "remove_index"):
        return kind, f"{kind} {getattr(diff[1], 'name', '?')}"
    if kind in ("add_constraint", "remove_constraint"):
        return kind, f"{kind} {getattr(diff[1], 'name', '?')}"
    return kind, str(kind)


def _literal_default(column) -> Optional[str]:
    """The model's own default, as SQL, when it is a plain value.

    Only scalars: a callable default (`utc_now`, `uuid4`) belongs to the
    application and has no single value that is right for rows written
    before the column existed.
    """
    default = getattr(column, "default", None)
    if default is not None and getattr(default, "is_scalar", False):
        value = default.arg
        if isinstance(value, bool):
            return "1" if value else "0"
        if isinstance(value, (int, float)):
            return str(value)
        if isinstance(value, str):
            escaped = value.replace("'", "''")
            return f"'{escaped}'"
    server_default = getattr(column, "server_default", None)
    if server_default is not None and getattr(server_default, "arg", None) is not None:
        return str(server_default.arg)
    return None


def inspect_drift(engine: Engine) -> tuple[list, list]:
    """Split what the models want from what only a human should decide.

    `load_all_models` first, and it is not a formality. A model is in
    `Base.metadata` only once its module has been imported, and this
    module imports `src.models.database` alone. On 29 November 2026
    that left `alerts` and `alert_notifications` -- declared in
    `src.processing.alerts`, read by the API on every
    `GET /api/v1/alerts` -- out of the comparison entirely, so the
    report named two live tables as "not in the models" and they were
    dropped from the owner's database on the strength of it. The
    endpoint returned 500 afterwards.

    The comparison was never wrong. It was asked what is in this
    database that is not in the metadata I am holding, and the answer
    was read as what is in this database that the product does not
    use. A tool that exists to say what the schema should be has to
    hold the whole schema before it opens its mouth.
    """
    load_all_models()
    with engine.connect() as connection:
        diffs = compare_metadata(
            MigrationContext.configure(connection), Base.metadata
        )
    additive, refused = [], []
    for diff in diffs:
        kind, described = _describe(diff)
        (additive if kind in ADDITIVE else refused).append((kind, described, diff))
    return additive, refused


def backup_sqlite(engine: Engine, label: str = "schema-repair") -> Optional[str]:
    """A copy of the file before anything is written to it.

    Only for SQLite. A managed PostgreSQL has snapshots, and copying one
    from here would be pretending to a guarantee this cannot give.
    """
    if engine.dialect.name != "sqlite":
        return None
    source = Path(engine.url.database or "")
    if not source.exists():
        return None
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    target = source.with_name(f"{source.stem}.{label}.{stamp}{source.suffix}")
    shutil.copy2(source, target)
    return str(target)


class NoBackupPossible(RuntimeError):
    """Asked to write to a database this cannot take a copy of first."""


def repair(
    engine: Engine,
    *,
    apply: bool = False,
    stamp_revision: Optional[str] = None,
    backup: bool = True,
    snapshot_confirmed: bool = False,
) -> Plan:
    """Report the drift, and close it when asked to."""
    additive, refused = inspect_drift(engine)
    plan = Plan(
        additive=[described for _, described, _ in additive],
        refused=[described for _, described, _ in refused],
    )
    if not apply:
        return plan

    if backup:
        plan.backup_path = backup_sqlite(engine)
        # `backup_sqlite` returns None on anything that is not a local
        # file, which is the right thing for it to do and the wrong
        # thing to carry on from quietly. On the managed database this
        # product is heading for, `--apply` would otherwise have run
        # with no copy taken and said nothing about it -- the one step
        # that makes the rest safe, skipped in exactly the place it
        # matters most. The operator takes the provider's snapshot and
        # says so.
        if plan.backup_path is None and not snapshot_confirmed:
            raise NoBackupPossible(
                f"No file to copy on a {engine.dialect.name} database. "
                "Take a snapshot with your provider, then re-run saying so."
            )

    dialect = engine.dialect
    with engine.begin() as connection:
        for kind, described, diff in additive:
            if kind == "add_table":
                connection.execute(CreateTable(diff[1]))
            elif kind == "add_column":
                table, column = diff[2], diff[3]
                spec = column.type.compile(dialect)
                # A column the models declare NOT NULL needs a value for
                # the rows already there, and the model's own default is
                # the only honest one -- it is what every row created
                # since the column shipped already holds. Added without
                # it the column lands nullable, and the next comparison
                # reports the table as still not matching, which is a
                # repair that does not finish.
                default = _literal_default(column)
                clause = f'ALTER TABLE "{table}" ADD COLUMN "{column.name}" {spec}'
                if not column.nullable:
                    if default is None:
                        # Nothing to put in the existing rows, and
                        # inventing one is worse than saying so.
                        plan.refused.append(
                            f"{described}: NOT NULL with no default, add it by hand"
                        )
                        continue
                    clause += f" NOT NULL DEFAULT {default}"
                elif default is not None:
                    clause += f" DEFAULT {default}"
                connection.execute(text(clause))
            elif kind == "add_index":
                connection.execute(CreateIndex(diff[1]))
            elif kind == "add_constraint":
                connection.execute(AddConstraint(diff[1]))
            plan.applied.append(described)

    if stamp_revision:
        with engine.begin() as connection:
            inspector = inspect(engine)
            if "alembic_version" not in inspector.get_table_names():
                connection.execute(text(
                    "CREATE TABLE alembic_version "
                    "(version_num VARCHAR(32) NOT NULL PRIMARY KEY)"
                ))
            connection.execute(text("DELETE FROM alembic_version"))
            connection.execute(
                text("INSERT INTO alembic_version (version_num) VALUES (:rev)"),
                {"rev": stamp_revision},
            )
        plan.stamped = stamp_revision

    still_additive, still_refused = inspect_drift(engine)
    plan.remaining = [d for _, d, _ in still_additive] + [d for _, d, _ in still_refused]
    return plan


__all__ = ["NoBackupPossible", "Plan", "backup_sqlite", "inspect_drift", "repair"]
