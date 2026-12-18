import datetime
import logging
from typing import Optional
import sqlalchemy
from sqlalchemy.sql import func
from sqlalchemy.dialects.postgresql import JSONB
from ckanext.wri.model.resource_location import ResourceLocation

import ckan.model.meta as meta
from ckan.common import _

from .sql_context import sql_session_scope


log = logging.getLogger(__name__)


def pending_timestamps_match(stored, expected) -> bool:
    """Whether two pending-row timestamps are the same moment.

    Approval reads last_modified and sends it back later, sometimes as a
    datetime and sometimes as the string the API returned. A newer save must
    not look like the row approval read.
    """
    return _normalize_timestamp(stored) == _normalize_timestamp(expected)


def _normalize_timestamp(value):
    if value is None:
        return None
    if isinstance(value, datetime.datetime):
        if value.tzinfo is not None:
            value = value.replace(tzinfo=None)
        return value.strftime("%Y-%m-%d %H:%M:%S.%f")
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1]
    text = text.replace("T", " ")
    if len(text) > 6 and text[-6] in "+-" and text[-3] == ":":
        text = text[:-6].strip()
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.datetime.strptime(text, fmt).strftime(
                "%Y-%m-%d %H:%M:%S.%f"
            )
        except ValueError:
            continue
    return text


pending_datasets = sqlalchemy.Table(
    "pending_datasets",
    meta.metadata,
    sqlalchemy.Column("package_id", sqlalchemy.types.UnicodeText, primary_key=True),
    sqlalchemy.Column("package_data", JSONB, nullable=False),
    sqlalchemy.Column(
        "last_modified",
        sqlalchemy.types.DateTime,
        default=func.now(),
        onupdate=func.now(),
    ),
)


class PendingDatasets(object):
    """Manage pending datasets"""

    def __init__(self, package_id: str, package_data: dict) -> None:
        self.package_id = package_id
        self.package_data = package_data
        self.last_modified = None

    @classmethod
    def get(cls, package_id: str) -> Optional[dict]:
        with sql_session_scope(raise_exceptions=False) as session:
            pending_dataset = (
                session.query(PendingDatasets)
                .filter(PendingDatasets.package_id == package_id)
                .one_or_none()
            )
            if pending_dataset:
                return {
                    "package_id": pending_dataset.package_id,
                    "package_data": pending_dataset.package_data,
                    "last_modified": pending_dataset.last_modified,
                }
            else:
                log.error(_(f"Pending Dataset not found: {package_id}"))
                return

    @classmethod
    def create(
        cls,
        package_id: str,
        package_data: dict,
    ) -> Optional[dict]:
        with sql_session_scope() as session:
            pending_dataset = PendingDatasets(package_id, package_data)
            session.add(pending_dataset)
            session.commit()
            session.refresh(pending_dataset)

            package_data = ResourceLocation.index_dataset_resources_by_location(
                package_data, True
            )

            return {
                "package_id": pending_dataset.package_id,
                "package_data": package_data,
                "last_modified": pending_dataset.last_modified,
            }

    @classmethod
    def update(
        cls,
        package_id: str,
        package_data: dict,
    ) -> Optional[dict]:
        with sql_session_scope(raise_exceptions=False) as session:
            pending_dataset = (
                session.query(PendingDatasets)
                .filter(PendingDatasets.package_id == package_id)
                .one_or_none()
            )

            if pending_dataset:
                pending_dataset.package_data = package_data
                session.commit()
                session.refresh(pending_dataset)

                package_data = ResourceLocation.index_dataset_resources_by_location(
                    package_data, True
                )

                return {
                    "package_id": pending_dataset.package_id,
                    "package_data": package_data,
                    "last_modified": pending_dataset.last_modified,
                }
            else:
                log.error(_(f"Pending Dataset not found: {package_id}"))
                return

    @classmethod
    def delete(cls, package_id: str) -> None:
        with sql_session_scope() as session:
            pending_dataset = (
                session.query(PendingDatasets)
                .filter(PendingDatasets.package_id == package_id)
                .one_or_none()
            )
            if pending_dataset:
                session.delete(pending_dataset)
                session.refresh(pending_dataset)

                return pending_dataset
            else:
                log.error(_(f"Pending Dataset not found: {package_id}"))
                return

    @classmethod
    def delete_if_current(cls, package_id, expected_last_modified, row_was_present):
        """Delete the row approval read, and leave a newer save in place.

        The package row is locked so a save cannot change the pending row
        between this compare and the delete. No row at read time deletes
        nothing: a save that created one since then has to stay.
        """
        import ckan.model as model

        with sql_session_scope() as session:
            locked = (
                session.query(model.Package.id)
                .filter(model.Package.id == package_id)
                .with_for_update()
                .one_or_none()
            )
            if locked is None or not row_was_present:
                return False
            pending_dataset = (
                session.query(PendingDatasets)
                .filter(PendingDatasets.package_id == package_id)
                .one_or_none()
            )
            if pending_dataset is None or not pending_timestamps_match(
                pending_dataset.last_modified, expected_last_modified
            ):
                return False
            session.delete(pending_dataset)
            return True


meta.mapper(PendingDatasets, pending_datasets)
