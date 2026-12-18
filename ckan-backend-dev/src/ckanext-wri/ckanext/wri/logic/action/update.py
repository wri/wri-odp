"""API functions for updating existing data in CKAN."""

from __future__ import annotations

from typing import Optional, TypedDict
from ckan.types import ActionResult, Context, DataDict
from typing_extensions import TypeAlias
import copy
import logging
import ckan.model as model
from ckanext.wri.model.notification import Notification, notification_list_dictize
from ckanext.wri.model.pending_datasets import (
    PendingDatasets,
    pending_timestamps_match,
)
from ckanext.wri.logic.auth import schema
from ckanext.wri.logic.action.rw_helpers import (
    create_dataset_rw,
    create_layer_rw,
    delete_dataset_rw,
    delete_layer_rw,
    edit_layer_rw,
)
from ckanext.wri.logic.action.send_group_notification import (
    GroupNotificationParams,
    send_group_notification,
)
from ckanext.wri.logic.action.action_helpers import stringify_actor_objects, _before_dataset_create_or_update
import ckan.plugins.toolkit as tk
import ckan.logic as logic
from ckan.common import _
import json
import requests
from ckanext.wri.logic.action.get import validate_visibility
import json
from typing import Any, Dict, List, Tuple
from ckan.lib.search import SearchIndexError, index_for
from ckanext.wri.logic import validators as wri_validators

# encoding: utf-8


from ckan.types.logic import ActionResult
import logging
import datetime
import time
import uuid
import json
from typing import Any, Union, TYPE_CHECKING, cast

import ckan.lib.helpers as h
import ckan.plugins as plugins
import ckan.logic as logic
import ckan.logic.schema as schema_
import ckan.lib.dictization.model_dictize as model_dictize
import ckan.lib.dictization.model_save as model_save
import ckan.lib.navl.dictization_functions as dfunc
import ckan.lib.navl.validators as validators
import ckan.lib.plugins as lib_plugins
import ckan.lib.search as search
import ckan.lib.uploader as uploader
import ckan.lib.datapreview
import ckan.lib.app_globals as app_globals

from ckan.common import _, config
from ckan.types import Context, DataDict, ErrorDict, Schema
from ckan.logic.action.update import (
    group_update as old_group_update,
)
from ckanext.wri.logic import validators as wri_validators
from ckan.logic.action.patch import (
    group_patch as old_group_patch,
)

_validate = dfunc.validate
_get_action = logic.get_action
_check_access = logic.check_access
NotFound = logic.NotFound
ValidationError = logic.ValidationError
_get_or_bust = logic.get_or_bust

NotificationGetUserViewedActivity: TypeAlias = None
log = logging.getLogger(__name__)


def notification_update(
    context: Context, data_dict: DataDict
) -> NotificationGetUserViewedActivity:
    """Update notification status for a user"""

    tk.check_access("notification_create", context, data_dict)
    sch = context.get("schema") or schema.default_update_notification_schema()
    data, errors = tk.navl_validate(data_dict, sch, context)
    if errors:
        raise tk.ValidationError(errors)

    model = context["model"]
    session = context["session"]
    user_obj = model.User.get(context["user"])

    if not data_dict.get("id"):
        return

    notification_id = data_dict.get("id")
    recipient_id = data_dict.get("recipient_id")
    sender_id = data_dict.get("sender_id")
    activity_type = data_dict.get("activity_type")
    object_type = data_dict.get("object_type")
    object_id = data_dict.get("object_id")
    time_sent = data_dict.get("time_sent")
    is_unread = data_dict.get("is_unread")
    state = data_dict.get("state")

    user_notifications = Notification.update(
        notification_id=notification_id,
        recipient_id=recipient_id,
        sender_id=sender_id,
        activity_type=activity_type,
        object_type=object_type,
        object_id=object_id,
        time_sent=time_sent,
        is_unread=is_unread,
        state=state,
    )

    notification_dicts = notification_list_dictize(user_notifications, context)
    if not notification_dicts:
        raise logic.NotFound(_("Notification not found"))
    return notification_dicts


def notification_bulk_update(
    context: Context, data_dict: DataDict
) -> NotificationGetUserViewedActivity:
    """Bulk Update notification status for a user"""

    tk.check_access("notification_create", context, data_dict)
    sch = context.get("schema") or schema.default_update_notification_schema()
    payload = data_dict.get("payload", False)
    if not payload:
        raise tk.ValidationError("payload is required")

    first_payload = payload[0]
    data, errors = tk.navl_validate(first_payload, sch, context)
    if errors:
        raise tk.ValidationError(errors)

    model = context["model"]
    session = context["session"]
    user_obj = model.User.get(context["user"])

    filtered_payload = [
        {
            f"_{key}": value
            for key, value in notification.items()
            if key
            in {
                "id",
                "recipient_id",
                "sender_id",
                "activity_type",
                "object_type",
                "object_id",
                "time_sent",
                "is_unread",
                "state",
            }
        }
        for notification in payload
    ]

    user_notifications = Notification.bulk_update(notifications=filtered_payload)

    return user_notifications


def _require_pending_payload_targets_package(context, package_id, package_data):
    """Approval later calls package_update with ignore_auth on this payload.

    package_update writes whichever dataset package_data['id'] names, so that
    id has to be the dataset this pending row is for.
    """
    if not isinstance(package_data, dict):
        raise tk.ValidationError(_("package_data is required"))

    package = None
    if isinstance(package_id, str) and package_id:
        package = context["model"].Package.get(package_id)
    if package is None:
        raise tk.ValidationError(_("Dataset not found"))

    payload_id = package_data.get("id")
    payload_package = None
    if isinstance(payload_id, str) and payload_id:
        payload_package = context["model"].Package.get(payload_id)
    if payload_package is None or payload_package.id != package.id:
        raise tk.ValidationError(
            _("package_data id must match the dataset being updated")
        )

    package_data["id"] = package.id
    return package


def pending_dataset_update(context: Context, data_dict: DataDict):
    """Update a Pending Dataset"""
    context["for_approval"] = True
    _check_access("pending_dataset_update", context, data_dict)
    package_id = data_dict.get("package_id")
    package_data = data_dict.get("package_data")

    if not package_id:
        raise tk.ValidationError(_("package_id is required"))

    if not package_data:
        raise tk.ValidationError(_("package_data is required"))

    # Approval locks this package row, checks the pending timestamp, and
    # deletes that row on commit. A save has to take the same lock and hold
    # it until its own write commits, or it can land after the check and
    # still be deleted.
    package = _require_pending_payload_targets_package(
        context, package_id, package_data
    )
    package_id = package.id

    try:
        _lock_dataset_row(package_id)
        model.Session.expire_all()
        _reject_save_during_approval(package_id)
        pending_dataset = PendingDatasets.update(
            package_id=package_id,
            package_data=package_data,
        )
    except logic.NotFound:
        model.Session.rollback()
        raise
    except tk.ValidationError:
        raise
    except Exception as e:
        model.Session.rollback()
        log.error(e)
        raise tk.ValidationError(e)

    if not pending_dataset:
        raise logic.NotFound(_(f"Pending Dataset not found: {package_id}"))

    return pending_dataset


def issue_delete(context: Context, data_dict: DataDict):
    return "Issue delete is deprecated"


# Stored on the package, outside the dataset schema. Approval advances it even
# when approval status and visibility are left unchanged, which is what lets a
# pending edit tell that its row was consumed before the live metadata write.
APPROVAL_REVISION_KEY = "approval_revision"

# Visibility last written by a pending save. A later direct edit changes the
# live extra without updating this, which is how the two are told apart.
# Comparing the live value with the pending row cannot: a private save can
# replace a public pending row after that public save already wrote the live
# extra.
PENDING_APPLIED_VISIBILITY_KEY = "pending_applied_visibility"

# Set on an approval call. The dataset's own approval_status is not this
# signal: resource_update forwards the live dataset, which is already approved.
ADVANCE_APPROVAL_REVISION_KEY = "advance_approval_revision"

# The pending row approval read, and whether that read found a row. A save
# that lands after the read changes last_modified. Approval applies and
# deletes only when the row is still that one.
PENDING_LAST_MODIFIED_KEY = "pending_last_modified"
PENDING_ROW_PRESENT_KEY = "pending_row_present"

# Set before Resource Watch calls. A pending save takes the package lock and
# refuses to commit while this is current, so approval is not rejected only
# after those external writes. It expires so a crashed approval cannot block
# saves indefinitely.
APPROVAL_RESERVATION_KEY = "approval_reservation"
APPROVAL_RESERVATION_TOKEN_KEY = "approval_reservation_token"
APPROVAL_RESERVATION_SECONDS = 600


def _approval_revision_from_db(package_id: str):
    """Return the committed approval revision, or None when it cannot be read.

    Package.get can serve plugin_data from the identity map. This column
    query is what a failed approval uses to tell a committed write from one
    that only flushed.
    """
    row = (
        model.Session.query(model.Package.plugin_data)
        .filter(model.Package.id == package_id)
        .one_or_none()
    )
    plugin_data = row[0] if row else None
    if not isinstance(plugin_data, dict):
        return 0
    try:
        return int(plugin_data.get(APPROVAL_REVISION_KEY) or 0)
    except (TypeError, ValueError):
        return None


def _approval_revision(package_id: str) -> int:
    package = model.Package.get(package_id)
    plugin_data = package.plugin_data if package is not None else None
    if not plugin_data:
        return 0
    try:
        return int(plugin_data.get(APPROVAL_REVISION_KEY) or 0)
    except (TypeError, ValueError):
        return 0


def _pending_applied_visibility(package_id: str):
    package = model.Package.get(package_id)
    plugin_data = package.plugin_data if package is not None else None
    if not plugin_data:
        return None
    value = plugin_data.get(PENDING_APPLIED_VISIBILITY_KEY)
    if not value:
        return None
    return _visibility_value(value)


def _current_approval_reservation(package_id: str):
    # Read the column from the database. Package.get can return a cached
    # row, and expire_on_commit is off, so that cache can miss a reservation
    # another request just committed.
    row = (
        model.Session.query(model.Package.plugin_data)
        .filter(model.Package.id == package_id)
        .one_or_none()
    )
    plugin_data = row[0] if row else None
    if not isinstance(plugin_data, dict):
        return None
    reservation = plugin_data.get(APPROVAL_RESERVATION_KEY)
    if not isinstance(reservation, dict):
        return None
    expires_at = reservation.get("expires_at")
    if not isinstance(expires_at, str):
        return None
    try:
        deadline = datetime.datetime.fromisoformat(expires_at)
    except ValueError:
        return None
    if deadline <= datetime.datetime.utcnow():
        return None
    return reservation


def _approval_reservation_active(package_id: str) -> bool:
    return _current_approval_reservation(package_id) is not None


def _reject_save_during_approval(package_id: str) -> None:
    if not _approval_reservation_active(package_id):
        return
    model.Session.rollback()
    raise tk.ValidationError(
        _(
            "This dataset is being approved. Save it again in a moment."
        )
    )


def _reserve_pending_approval(package_id: str, row_was_present, last_modified) -> str:
    """Reject a stale or in-progress review, then hold the revision.

    The returned token is the only value that can release this reservation.
    A second approval of the same row must not overwrite it: that attempt's
    cleanup would drop the reservation while the first is still writing
    Resource Watch layers.
    """
    _lock_dataset_row(package_id)
    model.Session.expire_all()
    if _approval_reservation_active(package_id):
        model.Session.rollback()
        raise tk.ValidationError(
            _(
                "This dataset is already being approved. "
                "Approve it again in a moment."
            )
        )
    _reject_stale_approval(package_id, row_was_present, last_modified)
    package = model.Package.get(package_id)
    plugin_data = dict(package.plugin_data or {})
    recorded = (
        last_modified.isoformat()
        if hasattr(last_modified, "isoformat")
        else last_modified
    )
    token = uuid.uuid4().hex
    plugin_data[APPROVAL_RESERVATION_KEY] = {
        "token": token,
        "last_modified": recorded,
        "row_present": bool(row_was_present),
        "expires_at": (
            datetime.datetime.utcnow()
            + datetime.timedelta(seconds=APPROVAL_RESERVATION_SECONDS)
        ).isoformat(),
    }
    package.plugin_data = plugin_data
    model.repo.commit()
    return token


def _require_owned_approval_reservation(package_id: str, token: str) -> None:
    """Reject an approval that no longer owns the reservation, and renew its lease.

    The package row lock is already held. Resource Watch calls can outlast
    the lease. An expired lease is renewed when this token is still the one
    stored. A lease another approval has replaced does not match, so this
    attempt cannot consume the pending row while that approval changes layers.
    """
    model.Session.expire_all()
    package = model.Package.get(package_id)
    plugin_data = dict(package.plugin_data or {}) if package is not None else {}
    reservation = plugin_data.get(APPROVAL_RESERVATION_KEY)
    owner = reservation.get("token") if isinstance(reservation, dict) else None
    if package is None or owner != token:
        model.Session.rollback()
        raise tk.ValidationError(
            _(
                "This approval no longer holds the dataset. "
                "Approve it again."
            )
        )
    renewed = dict(reservation)
    renewed["expires_at"] = (
        datetime.datetime.utcnow()
        + datetime.timedelta(seconds=APPROVAL_RESERVATION_SECONDS)
    ).isoformat()
    plugin_data[APPROVAL_RESERVATION_KEY] = renewed
    package.plugin_data = plugin_data


def _clear_approval_reservation(package_id: str, token: str) -> None:
    """Drop the reservation when this attempt owns it.

    A token that does not match leaves the reservation in place and releases
    the package lock. Another approval's failure must not unblock pending saves.
    """
    _lock_dataset_row(package_id)
    model.Session.expire_all()
    package = model.Package.get(package_id)
    plugin_data = dict(package.plugin_data or {}) if package is not None else {}
    reservation = plugin_data.get(APPROVAL_RESERVATION_KEY)
    owner = reservation.get("token") if isinstance(reservation, dict) else None
    if package is None or not token or owner != token:
        model.Session.rollback()
        return
    plugin_data.pop(APPROVAL_RESERVATION_KEY, None)
    package.plugin_data = plugin_data
    model.repo.commit()


def _set_pending_applied_visibility(package_id: str, visibility: str) -> None:
    package = model.Package.get(package_id)
    if package is None:
        return
    plugin_data = dict(package.plugin_data or {})
    plugin_data[PENDING_APPLIED_VISIBILITY_KEY] = visibility
    package.plugin_data = plugin_data


def _bump_approval_revision(package) -> None:
    plugin_data = dict(package.plugin_data or {})
    try:
        current = int(plugin_data.get(APPROVAL_REVISION_KEY) or 0)
    except (TypeError, ValueError):
        current = 0
    plugin_data[APPROVAL_REVISION_KEY] = current + 1
    package.plugin_data = plugin_data


def _pop_request_marker(data_dict: DataDict, context: Context, key: str):
    """Remove a call marker so validation cannot store it on the package."""
    if isinstance(data_dict, dict) and key in data_dict:
        if isinstance(context, dict):
            context.pop(key, None)
        return True, data_dict.pop(key)
    if isinstance(context, dict) and key in context:
        return True, context.pop(key)
    return False, None


def _consume_approval_revision_marker(context: Context, data_dict: DataDict) -> bool:
    """Whether this write is an approval, then drop the marker.

    resource_update and resource_create load the live dataset and pass it to
    old_package_update. That dataset is already approved, so approval_status
    cannot mean this call approved it. A resource edit that advanced the
    revision would make a concurrent pending save look already consumed, and
    the saved edit would stay out of the approval queue.

    The marker is not a package field. It is removed before validation so a
    later package_show cannot hand it back to the next resource edit.
    """
    from_context = context.pop(ADVANCE_APPROVAL_REVISION_KEY, None) is True
    from_payload = data_dict.pop(ADVANCE_APPROVAL_REVISION_KEY, None) is True
    return from_context or from_payload


def _lock_dataset_row(package_id: str) -> None:
    """Block other edits of this dataset until the current transaction ends.

    Visibility and approval status are package extras, so locking the package
    row is what makes a later conditional write wait for an approval or save
    that is already changing them.
    """
    locked = (
        model.Session.query(model.Package.id)
        .filter(model.Package.id == package_id)
        .with_for_update()
        .one_or_none()
    )
    if locked is None:
        raise NotFound(_("Package was not found."))


def _set_package_extra_value(package_id: str, key: str, value: str) -> None:
    extra = (
        model.Session.query(model.PackageExtra)
        .filter_by(package_id=package_id, key=key)
        .first()
    )
    if extra is None:
        model.Session.add(
            model.PackageExtra(package_id=package_id, key=key, value=value)
        )
        return
    extra.value = value


def _visibility_value(visibility, fallback="draft"):
    if isinstance(visibility, dict):
        visibility = (
            visibility.get("value")
            or visibility.get("label")
            or fallback
        )
    if not visibility:
        visibility = fallback
    return str(visibility or fallback)


# Same values as visibility_type in ckan_dataset.yaml. Used when the scheming
# schema cannot be read. get_dataset_labels treats anything else as draft and
# drops the dataset's public or internal access label.
_VISIBILITY_CHOICES = ("private", "internal", "public", "draft")
_visibility_choice_cache = None


def _visibility_choices():
    global _visibility_choice_cache
    if _visibility_choice_cache:
        return _visibility_choice_cache
    choices = ()
    try:
        import ckanext.scheming.helpers as scheming_helpers

        schema = scheming_helpers.scheming_get_dataset_schema("dataset") or {}
        for field in schema.get("dataset_fields", []):
            if field.get("field_name") != "visibility_type":
                continue
            choices = tuple(
                choice["value"]
                for choice in field.get("choices") or []
                if isinstance(choice, dict) and choice.get("value")
            )
            break
    except Exception:
        log.warning("Could not read visibility_type choices from the dataset schema")
    if not choices:
        choices = _VISIBILITY_CHOICES
    _visibility_choice_cache = choices
    return choices


def _require_visibility_choice(visibility):
    """Return a schema visibility value, or reject the write.

    The pending-metadata update stores this extra directly, so it does not
    pass the select-field validator on the package-update path.
    """
    normalized = _visibility_value(visibility)
    choices = _visibility_choices()
    if normalized not in choices:
        raise tk.ValidationError(
            {
                "visibility_type": _(
                    "Visibility must be one of: %s"
                )
                % ", ".join(choices)
            }
        )
    return normalized


def _pending_row(dataset_id):
    return (
        model.Session.query(PendingDatasets)
        .filter(PendingDatasets.package_id == dataset_id)
        .one_or_none()
    )


def _stored_pending_package_data(dataset_id):
    """Read the pending row on the caller's transaction.

    PendingDatasets.get commits and closes its session, which would drop the
    package-row lock held around this metadata update. The dict is a copy so
    merging a patch cannot write through to the row before the save.
    """
    pending = _pending_row(dataset_id)
    if pending is None:
        return None
    if isinstance(pending.package_data, dict):
        return dict(pending.package_data)
    return {}


def _package_extra_value(package_id: str, key: str):
    extra = (
        model.Session.query(model.PackageExtra)
        .filter_by(package_id=package_id, key=key)
        .first()
    )
    if extra is None:
        return None
    return extra.value


def _set_pending_visibility(dataset_id, visibility) -> None:
    """Keep the pending row on the visibility a direct write just stored.

    Approval applies the pending row. Leaving the old visibility there would
    publish it over the direct change the live dataset is keeping.
    """
    pending = _pending_row(dataset_id)
    if pending is None or not isinstance(pending.package_data, dict):
        return
    package_data = dict(pending.package_data)
    package_data["visibility_type"] = visibility
    pending.package_data = package_data


def _pending_edit_is_current(dataset_id, row_was_present, expected_last_modified):
    pending = _pending_row(dataset_id)
    if not row_was_present:
        return pending is None
    if pending is None:
        return False
    return pending_timestamps_match(pending.last_modified, expected_last_modified)


def _reject_stale_approval(dataset_id, row_was_present, expected_last_modified):
    if _pending_edit_is_current(dataset_id, row_was_present, expected_last_modified):
        return
    model.Session.rollback()
    raise ValidationError(
        _(
            "This dataset was edited while it was being approved. "
            "Review the latest version and approve it again."
        )
    )


def _delete_approved_pending_row(dataset_id, row_was_present, expected_last_modified):
    """Drop the row this approval applied, once the package write is ready.

    The package-row lock is already held. A save that changed the row after
    the read fails the check above and never reaches this delete.
    """
    if not row_was_present:
        return
    pending = _pending_row(dataset_id)
    if pending is None:
        return
    if not pending_timestamps_match(pending.last_modified, expected_last_modified):
        return
    model.Session.delete(pending)


# package_search serves the indexed document. A single Solr blip should not
# leave the previous public copy in place, and it should not look like success.
_VISIBILITY_INDEX_ATTEMPTS = 3


def _search_permission_labels(dataset_id):
    """Labels package_search uses to decide who can see this dataset.

    A public dataset that becomes a draft, leaves the active state, or
    changes owner keeps visibility_type public and still loses the public
    label. The label function is the same one Solr writes at index time.
    """
    import ckan.lib.plugins as lib_plugins

    package = model.Package.get(dataset_id)
    if package is None:
        return None
    return tuple(
        lib_plugins.get_permission_labels().get_dataset_labels(package)
    )


def _visibility_snapshot(dataset_id, metadata_context):
    """Read the dataset under the package-row lock, then release the lock.

    The lock is not held across the Solr call. A visibility write takes the
    same lock, so it cannot commit between this read and the unlock. The
    caller indexes the copy and reads again; a newer permission state does
    not match, so the stale copy is not the document this call leaves in
    search.

    expire_on_commit is off, and the lock query selects only the package id.
    This session can still hold the package from before another worker
    committed. Those cached values have to be dropped before the read, or
    the confirmation compares and publishes the old row.
    """
    try:
        _lock_dataset_row(dataset_id)
        model.Session.expire_all()
        shown = tk.get_action("package_show")(
            metadata_context, {"id": dataset_id}
        )
        labels = _search_permission_labels(dataset_id)
        snapshot = copy.deepcopy(shown)
        model.repo.commit()
        return snapshot, labels
    except Exception:
        model.Session.rollback()
        raise


def _index_committed_visibility(dataset_id, metadata_context) -> None:
    """Publish the committed visibility to search, or hide the dataset.

    The database commit has already succeeded, so rolling the session back
    cannot undo a public-to-private change. package_search returns the indexed
    document and its permission labels without reading the dataset again.
    Retry the update. A document is current only when a later locked read
    still has the permission labels that were indexed. Visibility staying
    public is not enough: draft, state, and ownership change those labels
    too. Leaving this loop without that match means the call may have
    written an older snapshot over a newer publication and then failed to
    put the current one back. Delete the search document anyway. Then raise.
    """
    package_index = index_for("package")
    last_error = None
    published_labels = None
    index_attempts = 0
    publications = 0
    while (
        index_attempts < _VISIBILITY_INDEX_ATTEMPTS
        and publications < _VISIBILITY_INDEX_ATTEMPTS
    ):
        try:
            snapshot, live_labels = _visibility_snapshot(
                dataset_id, metadata_context
            )
        except Exception as exc:
            last_error = exc
            index_attempts += 1
            log.error(
                "Failed to read package %s for search after pending metadata "
                "update (attempt %s/%s): %s",
                dataset_id,
                index_attempts,
                _VISIBILITY_INDEX_ATTEMPTS,
                exc,
            )
            continue
        if published_labels is not None and published_labels == live_labels:
            return
        try:
            # index_package mutates the dict, so each attempt needs its own copy.
            package_index.index_package(copy.deepcopy(snapshot))
        except Exception as exc:
            last_error = exc
            index_attempts += 1
            log.error(
                "Failed to index package %s after pending metadata update "
                "(attempt %s/%s): %s",
                dataset_id,
                index_attempts,
                _VISIBILITY_INDEX_ATTEMPTS,
                exc,
            )
            continue
        published_labels = live_labels
        publications += 1

    try:
        # A visibility write takes this lock before it commits, so it cannot
        # publish between the delete and the unlock.
        _lock_dataset_row(dataset_id)
        package_index.delete_package({"id": dataset_id})
        package_index.commit()
        model.repo.commit()
    except Exception as exc:
        model.Session.rollback()
        log.error(
            "Failed to remove package %s from search after an index error: %s",
            dataset_id,
            exc,
        )
        raise SearchIndexError(
            _(
                "Dataset visibility was saved but search still has the "
                "previous copy"
            )
        ) from exc
    raise SearchIndexError(
        _(
            "Dataset visibility was saved but search could not be updated. "
            "The dataset was removed from search."
        )
    ) from last_error


def _reload_context_user(context):
    """Load the caller again after a pending write closes the scoped session.

    That write expires every object and then closes the session. The user
    left on the context is detached, and the next package_show reads
    sysadmin from it.
    """
    user_name = context.get("user")
    context.pop("auth_user_obj", None)
    if isinstance(user_name, str) and user_name:
        context["auth_user_obj"] = model.User.get(user_name)


def _apply_pending_live_metadata(context, dataset_id, snapshot, proposed_visibility):
    """Mark the live dataset pending after its pending row has been saved.

    An approval that consumed this row is not reported as a saved edit. The
    row is gone. A revision change that left the row in place is a newer edit
    than the one approval applied, so the dataset goes back to pending.

    A live dataset that left the pending state is left untouched. Another
    pending save is not an approval. Both requests can read the same approved
    snapshot, the later one can store a private payload, and the earlier one
    can mark the live dataset pending and public. The visibility written is
    the one on the pending row now, which is the latest saved edit.

    A direct write can change live visibility while the dataset stays pending,
    for example an admin patch. That visibility is not on the pending row.
    Writing the row's visibility would undo it. The row is updated to the
    live value so a later approval does not undo it either. A competing
    pending save replaces the row with a different visibility, and that one
    is applied. The visibility a pending save last wrote is stored on the
    package. Live visibility that still matches it came from that save, not
    from a direct write.

    Only those two extras change. A full package_update would revalidate fields
    that package_show does not return, and it would rewrite the rest of the
    dataset while this request only means to record the pending state.
    """
    _reload_context_user(context)
    metadata_context = {
        "ignore_auth": True,
        "model": context.get("model") or model,
        "session": context.get("session") or model.Session,
        "user": context.get("user"),
        "auth_user_obj": context.get("auth_user_obj"),
    }
    _lock_dataset_row(dataset_id)
    current = tk.get_action("package_show")(metadata_context, {"id": dataset_id})
    stored = _stored_pending_package_data(dataset_id)
    if stored is None:
        model.Session.rollback()
        raise tk.ValidationError(
            _(
                "This dataset was approved while the edit was being saved. "
                "Save it again."
            )
        )
    if _approval_revision(dataset_id) != snapshot.get("approval_revision"):
        # Approval committed and did not take this row. Judge the edit against
        # the dataset as it is now, or the old snapshot looks like a direct
        # visibility change and the edit stays out of the queue.
        snapshot = {
            "approval_status": current.get("approval_status"),
            "visibility_type": current.get("visibility_type"),
            "approval_revision": _approval_revision(dataset_id),
        }
    status_changed = current.get("approval_status") != snapshot.get("approval_status")
    visibility_changed = (
        current.get("visibility_type") != snapshot.get("visibility_type")
    )
    # A live dataset that left the pending state was changed by an approval
    # or another direct write. A competing pending edit leaves it pending.
    if (status_changed or visibility_changed) and current.get(
        "approval_status"
    ) != "pending":
        model.Session.rollback()
        return
    try:
        stored_visibility = _require_visibility_choice(
            stored.get("visibility_type") or proposed_visibility
        )
        proposed = _require_visibility_choice(proposed_visibility)
        live_visibility = _visibility_value(current.get("visibility_type"))
    except tk.ValidationError:
        model.Session.rollback()
        raise
    visibility = stored_visibility
    applied_visibility = _pending_applied_visibility(dataset_id)
    # The pending row still has the visibility this request saved, and the
    # live value is not the one a pending save wrote. A direct edit changed
    # it. A pending save that already published a different visibility matches
    # applied_visibility and must not be copied back over this payload.
    if (
        visibility_changed
        and current.get("approval_status") == "pending"
        and stored_visibility == proposed
        and live_visibility != stored_visibility
        and applied_visibility != live_visibility
    ):
        try:
            visibility = _require_visibility_choice(live_visibility)
        except tk.ValidationError:
            model.Session.rollback()
            raise
        _set_pending_visibility(dataset_id, visibility)
    _set_pending_applied_visibility(dataset_id, visibility)
    _set_package_extra_value(dataset_id, "approval_status", "pending")
    _set_package_extra_value(dataset_id, "visibility_type", visibility)
    model.Session.flush()
    model.repo.commit()
    _index_committed_visibility(dataset_id, metadata_context)


def _organization_visibility(owner_org):
    """Visibility stored on the organization, or public when it was never set."""
    extra = (
        model.Session.query(model.GroupExtra)
        .filter_by(group_id=owner_org, key="visibility", state="active")
        .first()
    )
    if extra is None or not extra.value:
        return "public"
    return extra.value


def _reject_public_dataset_on_private_organization(package, visibility):
    """A private organization cannot hold a public or internal dataset.

    The organization is the one stored on the package. A patch can name that
    same organization as team instead of owner_org, and the private-organization
    rule used to look only at owner_org, so team skipped it. The visibility
    written here is applied to the live dataset immediately.
    """
    if visibility not in ("public", "internal"):
        return
    owner_org = getattr(package, "owner_org", None) if package is not None else None
    if not owner_org:
        return
    if _organization_visibility(owner_org) == "private":
        raise tk.ValidationError(
            {
                "message": _(
                    "Organization has private visibility and cannot create public Datasets"
                )
            }
        )


def package_patch(context: Context, data_dict: DataDict):
    context["for_update"] = True
    dataset_id = data_dict.get("id")
    package = None
    # package_patch accepts a name, but the pending row and the metadata lock
    # are both keyed by the package UUID.
    if isinstance(dataset_id, str) and dataset_id:
        package = (context.get("model") or model).Package.get(dataset_id)
        if package is not None:
            dataset_id = package.id
            data_dict["id"] = package.id

    # Normalize before the private-organization rule. A dict such as
    # {"value": "public"} is not in the raw allow-list, so that rule skipped
    # it and this action then stored public and wrote it onto the live dataset.
    if "visibility_type" in data_dict:
        data_dict["visibility_type"] = _require_visibility_choice(
            data_dict["visibility_type"]
        )
        _reject_public_dataset_on_private_organization(
            package, data_dict["visibility_type"]
        )

    validate_visibility(context, data_dict)

    try:
        wri_validators.dataset_cross_fields(context, data_dict)
    except tk.ValidationError:
        raise
    except Exception as e:
        raise tk.ValidationError(str(e))
    
    # What this request observed. A direct visibility change after this read
    # has to stay, including one that lands before the lock below.
    dataset_details = tk.get_action("package_show")(context, {"id": dataset_id})
    snapshot = {
        "approval_status": dataset_details.get("approval_status"),
        "visibility_type": dataset_details.get("visibility_type"),
        "approval_revision": _approval_revision(dataset_id),
    }
    caller_set_visibility = "visibility_type" in data_dict

    org = None
    if data_dict.get("owner_org"):
        org = tk.get_action("organization_show")(
            context, {"id": data_dict.get("owner_org")}
        )
        org = {
            "id": org.get("id"),
            "name": org.get("name"),
            "title": org.get("title"),
            "description": org.get("description"),
            "image_url": org.get("image_url"),
            "created": org.get("created"),
            "approval_status": org.get("approval_status"),
            "is_organization": org.get("is_organization"),
            "state": org.get("state"),
            "type": org.get("type"),
        }
    data_dict["is_pending"] = True
    data_dict["is_approved"] = False
    data_dict["approval_status"] = "pending"

    # Re-read the pending row under the package lock and merge this patch onto
    # that copy. A save that read the row earlier and omitted visibility_type
    # would otherwise write its old visibility back over a private edit that
    # committed in between, and the live dataset would follow.
    _lock_dataset_row(dataset_id)
    try:
        fresh_pending = _stored_pending_package_data(dataset_id)
        if fresh_pending is not None:
            pending_base = fresh_pending
        else:
            pending_base = dict(
                tk.get_action("package_show")(context, {"id": dataset_id})
            )
        _pending_dataset = {**pending_base, **data_dict}
        if org is not None:
            _pending_dataset["organization"] = org
        _pending_dataset = stringify_actor_objects(_pending_dataset)
        if not caller_set_visibility:
            live_visibility = _package_extra_value(dataset_id, "visibility_type")
            fresh_visibility = _visibility_value(
                pending_base.get("visibility_type") or "draft"
            )
            snapshot_visibility = _visibility_value(
                snapshot.get("visibility_type") or "draft"
            )
            # The pending row still has the visibility this request first saw.
            # Live visibility changed without a pending save, so keep it.
            if (
                live_visibility
                and _visibility_value(live_visibility) != snapshot_visibility
                and fresh_visibility == snapshot_visibility
            ):
                _pending_dataset["visibility_type"] = _require_visibility_choice(
                    live_visibility
                )
        # Normalize and reject before either write. An invalid value stored as
        # an extra is treated as draft and drops the dataset's public access
        # label.
        proposed_visibility = _require_visibility_choice(
            _pending_dataset.get("visibility_type") or "draft"
        )
        _pending_dataset["visibility_type"] = proposed_visibility

        # pending_dataset_update is what decides the caller may store this
        # payload. The live metadata write below uses ignore_auth and commits
        # on its own, so a denial has to happen before that write.
        pending_context_data = {
            "package_id": dataset_id,
            "package_data": _pending_dataset,
        }
        _check_access("pending_dataset_update", context, pending_context_data)
    except Exception:
        model.Session.rollback()
        raise

    created = False
    try:
        pending_update = tk.get_action("pending_dataset_update")(
            context,
            pending_context_data,
        )
    except logic.NotFound:
        pending_update = tk.get_action("pending_dataset_create")(
            context,
            pending_context_data,
        )
        created = True
    _apply_pending_live_metadata(
        context, dataset_id, snapshot, proposed_visibility
    )
    if created and (
        _pending_dataset.get("visibility_type") != "private"
        and _pending_dataset.get("visibility_type") != "draft"
    ):
        collab = tk.get_action("package_collaborator_list")(
            {
                "ignore_auth": True,
                "model": context.get("model") or model,
                "session": context.get("session") or model.Session,
                "user": context.get("user"),
                "auth_user_obj": context.get("auth_user_obj"),
            },
            {"id": dataset_details["id"]},
        )
        send_group_notification(
            context,
            {
                "owner_org": dataset_details.get("owner_org"),
                "creator_id": dataset_details.get("creator_user_id"),
                "collaborator_id": collab,
                "dataset_id": dataset_details["id"],
                "action": "pending_dataset",
            },
        )
    return pending_update.get("package_data")

def find_differences(original: Dict[str, Any], new: Dict[str, Any], path: str = "") -> List[Tuple[str, Any, Any]]:
    """
    Recursively find differences between two dictionaries.
    
    Returns:
        List of tuples containing (field_path, original_value, new_value)
    """
    differences = []
    
    # Check all keys in both dictionaries
    all_keys = set(original.keys()) | set(new.keys())
    
    for key in all_keys:
        current_path = f"{path}.{key}" if path else key
        
        # Key only in original
        if key in original and key not in new:
            differences.append((current_path, original[key], None))
        
        # Key only in new
        elif key not in original and key in new:
            differences.append((current_path, None, new[key]))
        
        # Key in both - check values
        else:
            original_val = original[key]
            new_val = new[key]
            
            # If both are dictionaries, recurse
            if isinstance(original_val, dict) and isinstance(new_val, dict):
                differences.extend(find_differences(original_val, new_val, current_path))
            
            # If both are lists, compare them
            elif isinstance(original_val, list) and isinstance(new_val, list):
                list_diffs = compare_lists(original_val, new_val, current_path)
                differences.extend(list_diffs)

                  # Consider equivalent "empty" values as equal
            elif are_equivalent_empty_values(original_val, new_val):
                pass
            
            elif original_val != new_val:
                differences.append((current_path, original_val, new_val))
    
    return differences

def are_equivalent_empty_values(val1: Any, val2: Any) -> bool:
    empty_equivalents = [
        (None, {}),
        (None, "{}"),
        ({}, None),
        ("{}", None),
        (None, []),
        ([], None),
        (None, ""),
        ("", None),
        ({}, []),
        ("{}", []),
        ([], {}),
        ([], "{}"),
    ]
    
    for a, b in empty_equivalents:
        if (val1 == a and val2 == b) or (val1 == b and val2 == a):
            return True
    return False

def compare_lists(original_list: List[Any], new_list: List[Any], path: str) -> List[Tuple[str, Any, Any]]:
    """Compare two lists and find differences."""
    differences = []
    
    # Compare lengths
    if len(original_list) != len(new_list):
        differences.append((f"{path}[length]", len(original_list), len(new_list)))
    
    # Compare elements up to the shorter length
    min_length = min(len(original_list), len(new_list))
    for i in range(min_length):
        if isinstance(original_list[i], dict) and isinstance(new_list[i], dict):
            differences.extend(find_differences(original_list[i], new_list[i], f"{path}[{i}]"))
        elif original_list[i] != new_list[i]:
            differences.append((f"{path}[{i}]", original_list[i], new_list[i]))
    
    # Handle extra elements in longer list
    if len(original_list) > min_length:
        for i in range(min_length, len(original_list)):
            differences.append((f"{path}[{i}]", original_list[i], None))
    
    if len(new_list) > min_length:
        for i in range(min_length, len(new_list)):
            differences.append((f"{path}[{i}]", None, new_list[i]))
    
    return differences

def _metadata_modified_datetime(value):
    """Return a naive datetime for the package.metadata_modified column.

    package_show returns this field as an ISO string. Query.update assigns
    that value onto the session's package, and expire_on_commit is off, so
    the next package_show in the same session calls isoformat on a string.
    """
    if isinstance(value, datetime.datetime):
        if value.tzinfo is not None:
            return value.replace(tzinfo=None)
        return value
    if not isinstance(value, str) or not value.strip():
        return value
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1]
    if len(text) > 6 and text[-6] in "+-" and text[-3] == ":":
        text = text[:-6]
    text = text.replace(" ", "T")
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.datetime.strptime(text, fmt)
        except ValueError:
            continue
    return value


def only_ignored_fields_changed(original_pkg, new_pkg):
    ignore_fields = {
        'approval_status',
        'metadata_modified',
        'schema'
    }
    differences = find_differences(original_pkg, new_pkg)
    # Filter out ignored fields (by field path suffix)
    differences = [
        d for d in differences if not any(d[0].endswith(field) for field in ignore_fields)
    ]
    if len(differences) > 0:
        log.info(f"Differences: {differences[0]}")
    if len(differences) == 0:
        return True
    for difference in differences:
        log.info(f"Dataset {new_pkg['name']} has changed field {difference[0]} from {difference[1]} to {difference[2]}")
    return False

# IMPORTANT: This function includes an override/change for authors/maintainers (the call to stringify_actor_objects).
# This is not a 1:1 match with the original function, though all other logic is the same.
# Besides that, it also includes a check to see if only the approval_status field was changed
def old_package_update(context: Context, data_dict: DataDict) -> ActionResult.PackageUpdate:
    """Update a dataset (package).

    You must be authorized to edit the dataset and the groups that it belongs
    to.

    .. note:: Update methods may delete parameters not explicitly provided in the
        data_dict. If you want to edit only a specific attribute use `package_patch`
        instead.

    It is recommended to call
    :py:func:`ckan.logic.action.get.package_show`, make the desired changes to
    the result, and then call ``package_update()`` with it.

    Plugins may change the parameters of this function depending on the value
    of the dataset's ``type`` attribute, see the
    :py:class:`~ckan.plugins.interfaces.IDatasetForm` plugin interface.

    For further parameters see
    :py:func:`~ckan.logic.action.create.package_create`.

    :param id: the name or id of the dataset to update
    :type id: string

    :returns: the updated dataset (if ``'return_id_only'`` is ``False`` in
              the context, which is the default. Otherwise returns just the
              dataset id)
    :rtype: dictionary

    """
    context["for_update"] = True
    # Read this before package_show. Showing a dataset with applications
    # clears other context flags, and validation must not store the marker.
    advance_approval_revision = _consume_approval_revision_marker(context, data_dict)
    pending_row_sent, pending_row_present = _pop_request_marker(
        data_dict, context, PENDING_ROW_PRESENT_KEY
    )
    pending_stamp_sent, pending_last_modified = _pop_request_marker(
        data_dict, context, PENDING_LAST_MODIFIED_KEY
    )
    _, reservation_token = _pop_request_marker(
        data_dict, context, APPROVAL_RESERVATION_TOKEN_KEY
    )
    model = context["model"]
    name_or_id = data_dict.get("id") or data_dict.get("name")
    if name_or_id is None:
        raise ValidationError({"id": _("Missing value")})

    pkg = model.Package.get(name_or_id)
    old_pkg = tk.get_action("package_show")(context, {"id": name_or_id})
    if pkg is None:
        raise NotFound(_("Package was not found."))
    # Same lock package_patch holds while it decides whether to change live
    # visibility and approval status, so an approval cannot land between that
    # check and its write.
    _lock_dataset_row(pkg.id)
    context["package"] = pkg
    if (
        advance_approval_revision
        and isinstance(reservation_token, str)
        and reservation_token
    ):
        _require_owned_approval_reservation(pkg.id, reservation_token)
    # The row approval read has to still be the one about to be applied.
    # A save in between changed last_modified; applying this payload and
    # deleting the row would drop that save after it had already succeeded.
    if advance_approval_revision and (pending_row_sent or pending_stamp_sent):
        row_was_present = (
            bool(pending_row_present) if pending_row_sent else True
        )
        _reject_stale_approval(pkg.id, row_was_present, pending_last_modified)
    else:
        row_was_present = False

    wri_validators.validate_approved_tags(context, data_dict)

    # Override for authors/maintainers validation/formatting
    data_dict = stringify_actor_objects(data_dict)

    # immutable fields
    data_dict["id"] = pkg.id
    data_dict["type"] = pkg.type

    _check_access("package_update", context, data_dict)

    user = context["user"]
    # get the schema

    package_plugin = lib_plugins.lookup_package_plugin(pkg.type)
    schema = context.get("schema") or package_plugin.update_package_schema()
    if "api_version" not in context:
        # check_data_dict() is deprecated. If the package_plugin has a
        # check_data_dict() we'll call it, if it doesn't have the method we'll
        # do nothing.
        check_data_dict = getattr(package_plugin, "check_data_dict", None)
        if check_data_dict:
            try:
                package_plugin.check_data_dict(data_dict, schema)
            except TypeError:
                # Old plugins do not support passing the schema so we need
                # to ensure they still work.
                package_plugin.check_data_dict(data_dict)

    resource_uploads = []
    for resource in data_dict.get("resources", []):
        # file uploads/clearing
        upload = uploader.get_resource_uploader(resource)

        if "mimetype" not in resource:
            if hasattr(upload, "mimetype"):
                resource["mimetype"] = upload.mimetype

        if "url_type" in resource:
            if hasattr(upload, "filesize"):
                resource["size"] = upload.filesize

        resource_uploads.append(upload)

    data, errors = lib_plugins.plugin_validate(
        package_plugin, context, data_dict, schema, "package_update"
    )
    log.debug(
        "package_update validate_errs=%r user=%s package=%s data=%r",
        errors,
        user,
        context["package"].name,
        data,
    )

    if errors:
        model.Session.rollback()
        raise ValidationError(errors)

    # avoid revisioning by updating directly
    model.Session.query(model.Package).filter_by(id=pkg.id).update(
        {"metadata_modified": datetime.datetime.utcnow()}
    )
    model.Session.refresh(pkg)

    include_plugin_data = False
    user_obj = context.get("auth_user_obj")
    if user_obj:
        plugin_data = data.get("plugin_data", False)
        include_plugin_data = user_obj.sysadmin and plugin_data

    pkg = model_save.package_dict_save(data, context, include_plugin_data)

    context_org_update = context.copy()
    context_org_update["ignore_auth"] = True
    context_org_update["defer_commit"] = True
    _get_action("package_owner_org_update")(
        context_org_update, {"id": pkg.id, "organization_id": pkg.owner_org}
    )

    # Needed to let extensions know the new resources ids
    model.Session.flush()
    for index, (resource, upload) in enumerate(
        zip(data.get("resources", []), resource_uploads)
    ):
        resource["id"] = pkg.resources[index].id

        upload.upload(resource["id"], uploader.get_max_resource_size())

    for item in plugins.PluginImplementations(plugins.IPackageController):
        item.edit(pkg)

        item.after_dataset_update(context, data)

    # Advance this after the package save. A later pending edit read the old
    # value and must not mark the dataset pending once this approval commits,
    # including when status and visibility stay the same.
    if advance_approval_revision:
        _bump_approval_revision(pkg)
        if pending_row_sent or pending_stamp_sent:
            _delete_approved_pending_row(
                pkg.id, row_was_present, pending_last_modified
            )

    if not context.get("defer_commit"):
        model.repo.commit()

    log.debug("Updated object %s" % pkg.name)

    return_id_only = context.get("return_id_only", False)

    # Make sure that a user provided schema is not used on package_show
    context.pop("schema", None)

    # we could update the dataset so we should still be able to read it.
    context["ignore_auth"] = True
    output = (
        data_dict["id"]
        if return_id_only
        else _get_action("package_show")(
            context, {"id": data_dict["id"], "include_plugin_data": include_plugin_data}
        )
    )
    new_pkg = tk.get_action("package_show")(context, {"id": data_dict["id"]})
    if only_ignored_fields_changed(old_pkg, new_pkg):
        log.info("Only ignored fields changed, making sure metadata_modified is not updated")
        restored_metadata_modified = _metadata_modified_datetime(
            old_pkg["metadata_modified"]
        )
        context["original_metadata_modified"] = restored_metadata_modified
        model.Session.query(model.Package).filter_by(id=pkg.id).update(
            {"metadata_modified": restored_metadata_modified}
        )
        model.Session.commit()
        model.Session.refresh(pkg)
        output["metadata_modified"] = old_pkg["metadata_modified"]
        try:
            package_index = index_for('package')
            package_index.index_package(output)
        except Exception as e:
            log.error(f"Failed to index package {output['id']}: {e}")
    if advance_approval_revision and isinstance(reservation_token, str):
        # The dataset update is already committed. A failed release only
        # leaves the reservation until it expires, so approval still succeeds.
        # A token from another attempt does not clear the reservation still
        # held by the approval that is writing layers.
        try:
            _clear_approval_reservation(pkg.id, reservation_token)
        except Exception as e:
            log.error(e)
    return output


# IMPORTANT: This function includes an override/change for authors/maintainers (the call to stringify_actor_objects).
# This is not a 1:1 match with the original function, though all other logic is the same.
def old_package_patch(context: Context, data_dict: DataDict) -> ActionResult.PackagePatch:
    """Patch a dataset (package).

    :param id: the id or name of the dataset
    :type id: string

    The difference between the update and patch methods is that the patch will
    perform an update of the provided parameters, while leaving all other
    parameters unchanged, whereas the update methods deletes all parameters
    not explicitly provided in the data_dict.

    You are able to partially update and/or create resources with
    package_patch. If you are updating existing resources be sure to provide
    the resource id. Existing resources excluded from the package_patch
    data_dict will be removed. Resources in the package data_dict without
    an id will be treated as new resources and will be added. New resources
    added with the patch method do not create the default views.

    You must be authorized to edit the dataset and the groups that it belongs
    to.
    """
    validate_visibility(context, data_dict)
    _before_dataset_create_or_update(context, data_dict)
    _check_access("package_patch", context, data_dict)

    show_context: Context = {
        "model": context["model"],
        "session": context["session"],
        "user": context["user"],
        "auth_user_obj": context["auth_user_obj"],
        "ignore_auth": context.get("ignore_auth", False),
        "for_update": True,
    }

    package_dict = _get_action("package_show")(
        show_context, {"id": _get_or_bust(data_dict, "id")}
    )

    patched = dict(package_dict)
    patched.update(data_dict)
    patched["id"] = package_dict["id"]

    # Override for authors/maintainers validation/formatting
    patched = stringify_actor_objects(patched)

    return _get_action("old_package_update")(context, patched)


def reserve_pending_approval(context: Context, data_dict: DataDict):
    """Hold the reviewed pending revision before external approval writes.

    Resource Watch changes happen before old_package_update can reject a
    newer pending row. Reserving first fails that review without those
    writes, and pending_dataset_update will not commit while it is held.
    """
    dataset_id = data_dict.get("dataset_id") or data_dict.get("id")
    if not dataset_id:
        raise tk.ValidationError(_("dataset_id is required"))
    package = model.Package.get(dataset_id)
    if package is None:
        raise NotFound(_("Package was not found."))
    from ckanext.wri.logic.auth.auth import _authorize_package_update

    _authorize_package_update(context, package)
    if "pending_row_present" in data_dict:
        row_present = bool(data_dict.get("pending_row_present"))
    else:
        row_present = True
    token = _reserve_pending_approval(
        package.id, row_present, data_dict.get("pending_last_modified")
    )
    return {"dataset_id": package.id, "token": token}


def release_pending_approval(context: Context, data_dict: DataDict):
    """Drop an approval reservation after the attempt stops."""
    dataset_id = data_dict.get("dataset_id") or data_dict.get("id")
    if not dataset_id:
        raise tk.ValidationError(_("dataset_id is required"))
    token = data_dict.get(APPROVAL_RESERVATION_TOKEN_KEY)
    if not isinstance(token, str) or not token:
        raise tk.ValidationError(_("approval_reservation_token is required"))
    package = model.Package.get(dataset_id)
    if package is None:
        raise NotFound(_("Package was not found."))
    from ckanext.wri.logic.auth.auth import _authorize_package_update

    _authorize_package_update(context, package)
    _clear_approval_reservation(package.id, token)
    return {"dataset_id": package.id}


def approve_pending_dataset(context: Context, data_dict: DataDict):
    dataset_id = data_dict.get("dataset_id")
    context["for_approval"] = True
    # Fetch Pending Dataset Information. last_modified is the row this
    # approval read. package_update refuses to apply or delete a different row.
    pending_last_modified = None
    pending_row_present = False
    try:
        pending_shown = tk.get_action("pending_dataset_show")(
            context, {"package_id": dataset_id}
        )
        pending_dataset_dict = pending_shown.get("package_data")
        if pending_dataset_dict:
            pending_last_modified = pending_shown.get("last_modified")
            pending_row_present = True
        else:
            pending_dataset_dict = None
    except Exception:
        pending_dataset_dict = None

    if pending_dataset_dict:
        pending_dataset = pending_dataset_dict
    else:
        # Fetch dataset from package_show
        try:
            dataset_dict = tk.get_action("package_show")(context, {"id": dataset_id})
        except Exception as err:
            raise err
        if dataset_dict:
            pending_dataset = dataset_dict
    # Pretty print pending_dataset

    # The pending row is keyed by dataset_id. Reject a payload that names
    # another dataset before package_update applies it with auth ignored.
    package = _require_pending_payload_targets_package(
        context, dataset_id, pending_dataset
    )
    dataset_id = package.id

    # Update Dataset Information
    pending_dataset["approval_status"] = "approved"
    pending_dataset["draft"] = False
    pending_dataset["is_approved"] = True
    # approval_status is already "approved" on a dataset that is being
    # approved again. This marker is what distinguishes that call from a
    # resource edit, which forwards the same status.
    pending_dataset[ADVANCE_APPROVAL_REVISION_KEY] = True
    pending_dataset[PENDING_ROW_PRESENT_KEY] = pending_row_present
    pending_dataset[PENDING_LAST_MODIFIED_KEY] = pending_last_modified

    initial_dataset = tk.get_action("package_show")(context, {"id": dataset_id})
    initial_resources_without_layer = [
        r
        for r in initial_dataset["resources"]
        if not r.get("layerObj") and not r.get("layerObjRaw")
    ]
    resources_without_layer = [
        r
        for r in pending_dataset["resources"]
        if not r.get("layerObj") and not r.get("layerObjRaw")
    ]
    for resource in resources_without_layer:
        default_resource = next(
            (x for x in initial_resources_without_layer if x["id"] == resource["id"]),
            None,
        )
        if default_resource:
            resource["datastore_active"] = default_resource.get("datastore_active")
            resource["hash"] = default_resource.get("hash")
            resource["total_record_count"] = default_resource.get("total_record_count")
            resource["size"] = default_resource.get("size")

    # Validate this revision before Resource Watch writes, and keep a pending
    # save from committing until the approval finishes or gives up.
    reservation_token = _reserve_pending_approval(
        dataset_id, pending_row_present, pending_last_modified
    )
    pending_dataset[APPROVAL_RESERVATION_TOKEN_KEY] = reservation_token
    created_rw_dataset_id = None
    created_layers = []
    try:
        revision_before = _approval_revision_from_db(dataset_id)
    except Exception:
        revision_before = None
    try:
        rw_id = pending_dataset.get("rw_id", None)
        is_layer = any(r.get("format") == "Layer" for r in pending_dataset["resources"])
        layer_filter = [r for r in pending_dataset["resources"] if r.get("connectorUrl")]
        layer = layer_filter[0] if layer_filter else None

        if not rw_id and is_layer and layer:
            rw_dataset = {
                "title": pending_dataset.get("title", ""),
                "connectorType": layer.get("connectorType", ""),
                "connectorUrl": layer.get("connectorUrl", ""),
                "provider": layer.get("provider", ""),
                "tableName": layer.get("tableName", ""),
            }
            dataset_rw = create_dataset_rw(rw_dataset)
            rw_id = dataset_rw.get("id")
            created_rw_dataset_id = rw_id

        resources_to_edit_layer = []
        resources_to_create_layer = []

        for resource in pending_dataset["resources"]:
            if (
                ((resource.get("layerObjRaw")) or resource.get("layerObj"))
                and resource.get("rw_id")
                and resource.get("url")
            ):
                resources_to_edit_layer.append(edit_layer_rw(resource))
            if (
                (resource.get("layerObjRaw") or resource.get("layerObjRaw"))
            ) and not resource.get("url"):
                created = create_layer_rw(resource, rw_id)
                created_layers.append(created)
                resources_to_create_layer.append(created)

        resources = (
            resources_without_layer
            + resources_to_create_layer
            + resources_to_edit_layer
        )

        pending_dataset["rw_id"] = rw_id

        for resource in resources:
            schema = (
                resource.get("schema", {}).get("value")
                if (
                    resource.get("schema")
                    and isinstance(resource.get("schema"), str) is not True
                )
                else {}
            )
            resource["format"] = resource.get("format", "")
            resource["new"] = False
            resource["layerObjRaw"] = None
            resource["layerObj"] = None
            resource["layer"] = None
            resource["url_type"] = resource.get("type")
            resource["schema"] = {"value": schema} if schema else "{}"
            resource["url"] = resource.get("url", resource.get("name"))

        pending_dataset = stringify_actor_objects(pending_dataset)
        dataset = tk.get_action("package_update")(
            {
                "ignore_auth": True,
                "for_approval": True,
                ADVANCE_APPROVAL_REVISION_KEY: True,
            },
            pending_dataset,
        )
    except Exception:
        # package_update may have flushed resources or plugin hooks without
        # committing. Clearing the reservation commits this session, so roll
        # the failed approval back before that cleanup.
        model.Session.rollback()
        # A post-commit package_show failure raises after the dataset already
        # references the new Resource Watch objects. Delete those only when a
        # fresh read shows this approval did not commit. A failed read is not
        # that proof.
        committed = None
        try:
            model.Session.expire_all()
            revision_after = _approval_revision_from_db(dataset_id)
            if revision_before is None or revision_after is None:
                committed = None
            else:
                committed = revision_after > revision_before
        except Exception as read_error:
            log.error(read_error)
            committed = None
        if committed is False:
            for created in created_layers:
                try:
                    delete_layer_rw(created)
                except Exception as cleanup_error:
                    log.error(cleanup_error)
            if created_rw_dataset_id:
                try:
                    delete_dataset_rw(created_rw_dataset_id)
                except Exception as cleanup_error:
                    log.error(cleanup_error)
        try:
            _clear_approval_reservation(dataset_id, reservation_token)
        except Exception as cleanup_error:
            log.error(cleanup_error)
        raise

    # Close Associated Issues
    try:
        issues = tk.get_action("issue_search")(context, {"dataset_id": dataset["id"]})
    except:
        issues = {"count": 0}

    if issues.get("count") > 0:
        for issue in issues:
            input_data = {
                "issue_number": issue["number"],
                "dataset_id": dataset["id"],
                "status": "closed",
            }
            tk.get_action("issue_update")(context, input_data)

    # Send Notifications
    if dataset.get("visibility_type") not in ["private", "draft"]:
        try:
            collab = tk.get_action("package_collaborator_list")(
                {"ignore_auth": True}, {"id": dataset["id"]}
            ) if ckan.authz.check_config_permission('allow_dataset_collaborators') else []
            send_group_notification(
                context,
                {
                    "owner_org": dataset.get("owner_org"),
                    "creator_id": dataset.get("creator_user_id"),
                    "collaborator_id": collab,
                    "dataset_id": dataset["id"],
                    "action": "approved_dataset",
                },
            )
        except Exception as e:
            print(f"Error in sending issue/comment notification: {e}")
            raise Exception("Error in sending issue/comment notification")

    # Delete Pending Dataset
    # package_update already deleted the row it applied. This call is the
    # gap after that commit: it deletes only that same row, so a save that
    # landed in the gap is left in place.
    delete_data = tk.get_action("pending_dataset_delete")(
        {"ignore_auth": True},
        {
            "package_id": dataset_id,
            "last_modified": pending_last_modified,
            "pending_row_present": pending_row_present,
        },
    )

    if delete_data:
        return dataset


# IMPORTANT: This function includes an override/change for authors/maintainers (using old_package_update instead of package_update).
# It also includes an override/change for multiple application support (adds "for_update": True to the context).
# This is not a 1:1 match with the original function, though all other logic is the same.
def resource_update(
    context: Context, data_dict: DataDict
) -> ActionResult.ResourceUpdate:
    """Update a resource.

    To update a resource you must be authorized to update the dataset that the
    resource belongs to.

    .. note:: Update methods may delete parameters not explicitly provided in the
        data_dict. If you want to edit only a specific attribute use `resource_patch`
        instead.

    For further parameters see
    :py:func:`~ckan.logic.action.create.resource_create`.

    :param id: the id of the resource to update
    :type id: string

    :returns: the updated resource
    :rtype: string

    """
    context["for_update"] = True
    model = context["model"]
    id: str = _get_or_bust(data_dict, "id")

    # if not data_dict.get("url"):
    #     data_dict["url"] = ""

    try:
        wri_validators.resource_cross_fields(context, data_dict)
    except tk.ValidationError:
        raise
    except Exception as e:
        raise tk.ValidationError(str(e))
    
    resource = model.Resource.get(id)
    if resource is None:
        raise NotFound("Resource was not found.")
    context["resource"] = resource
    old_resource_format = resource.format

    if not resource:
        log.debug("Could not find resource %s", id)
        raise NotFound(_("Resource was not found."))

    _check_access("resource_update", context, data_dict)
    del context["resource"]

    package_id = resource.package.id
    package_show_context: Union[Context, Any] = dict(context, for_update=True)
    pkg_dict = _get_action("package_show")(package_show_context, {"id": package_id})

    resources = cast("list[dict[str, Any]]", pkg_dict["resources"])
    for n, p in enumerate(resources):
        if p["id"] == id:
            break
    else:
        log.error("Could not find resource %s after all", id)
        raise NotFound(_("Resource was not found."))

    # Persist the datastore_active extra if already present and not provided
    if "datastore_active" in resource.extras and "datastore_active" not in data_dict:
        data_dict["datastore_active"] = resource.extras["datastore_active"]

    for plugin in plugins.PluginImplementations(plugins.IResourceController):
        plugin.before_resource_update(context, pkg_dict["resources"][n], data_dict)

    resources[n] = data_dict

    try:
        context["use_cache"] = False
        # Override for authors/maintainers validation/formatting
        updated_pkg_dict = _get_action("old_package_update")(context, pkg_dict)
    except ValidationError as e:
        try:
            error_dict = cast("list[ErrorDict]", e.error_dict["resources"])[n]
        except (KeyError, IndexError):
            error_dict = e.error_dict
        raise ValidationError(error_dict)

    resource = _get_action("resource_show")(context, {"id": id})

    if old_resource_format != resource["format"]:
        _get_action("resource_create_default_resource_views")(
            {"model": context["model"], "user": context["user"], "ignore_auth": True},
            {"package": updated_pkg_dict, "resource": resource},
        )

    for plugin in plugins.PluginImplementations(plugins.IResourceController):
        plugin.after_resource_update(context, resource)

    return resource


# IMPORTANT: This function includes an override/change to support multiple applications
# We need to move the applications back to the groups field before calling the original package_update function
def package_update(context: Context, data_dict: DataDict) -> ActionResult.PackageUpdate:
    applications = data_dict.get("applications", [])

    try:
        wri_validators.dataset_cross_fields(context, data_dict)
    except tk.ValidationError:
        raise
    except Exception as e:
        raise tk.ValidationError(str(e))

    if applications:
        if isinstance(applications, list) and all(
            isinstance(app, dict) for app in applications
        ):
            data_dict["groups"] = data_dict.get("groups", []) + applications
        else:
            raise ValidationError(
                {"applications": _("Applications must be a list of dictionaries")}
            )

    return old_package_update(context, data_dict)


def _validate_group_title_in_payload(data_dict, context):
    try:
        wri_validators.title_validator(data_dict.get("title", ""),context)
    except Exception as e:
        if isinstance(e, tk.ValidationError):
            raise
        raise tk.ValidationError(str(e))

@logic.side_effect_free
def group_update(context: Context, data_dict: DataDict):
    _validate_group_title_in_payload(data_dict, context)
    return old_group_update(context, data_dict)

@logic.side_effect_free
def group_patch(context: Context, data_dict: DataDict):
    _validate_group_title_in_payload(data_dict, context)
    return old_group_patch(context, data_dict)
