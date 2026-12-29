import ckan.authz as authz
import ckan.plugins.toolkit as tk
from ckan.types import Context, DataDict, AuthResult
from ckan.logic.auth.create import _check_group_auth
from ckan.common import _
import ckan.logic.auth as logic_auth

import logging

log = logging.getLogger(__name__)


def _package_update(context: Context, data_dict: DataDict) -> AuthResult:
    model = context["model"]
    user = context.get("user")

    package = logic_auth.get_package_object(context, data_dict)
    if package.owner_org:
        # if there is an owner org then we must have update_dataset
        # permission for that organization
        check1 = authz.has_user_permission_for_group_or_org(
            package.owner_org, user, "update_dataset"
        )
    else:
        check1 = False
    #    # If dataset is not owned then we can edit if config permissions allow
    #    if authz.auth_is_anon_user(context):
    #        check1 = all(authz.check_config_permission(p) for p in (
    #            'anon_create_dataset',
    #            'create_dataset_if_not_in_organization',
    #            'create_unowned_dataset',
    #            ))
    #    else:
    #        check1 = all(authz.check_config_permission(p) for p in (
    #            'create_dataset_if_not_in_organization',
    #            'create_unowned_dataset',
    #            )) or authz.has_user_permission_for_some_org(
    #            user, 'create_dataset')

    if not check1:
        success = False
        if authz.check_config_permission("allow_dataset_collaborators"):
            # if org-level auth failed, check dataset-level auth
            # (ie if user is a collaborator)
            user_obj = model.User.get(user)
            if user_obj:
                if user_obj.id == package.creator_user_id:
                    return {"success": True}
                success = authz.user_is_collaborator_on_dataset(
                    user_obj.id, package.id, ["admin", "editor"]
                )
        if not success:
            return {
                "success": False,
                "msg": _("User %s not authorized to edit package %s")
                % (str(user), package.id),
            }
    else:
        check2 = _check_group_auth(context, data_dict)
        if not check2:
            return {
                "success": False,
                "msg": _("User %s not authorized to edit these groups") % (str(user)),
            }

    return {"success": True}


@tk.chained_auth_function
def package_create(up_func, context, data_dict):
    """
    Only allow the creation of packages if the approval status is set as pending and the is_approved flag is false
    """
    if data_dict and (
        data_dict.get("visibility_type") != "private"
        and data_dict.get("visibility_type") != "draft"
    ):
        if data_dict.get("approval_status") != "pending" or (
            data_dict.get("is_approved") != False
            and data_dict.get("is_approved") is not None
        ):
            return {
                "success": False,
                "msg": _(
                    "All packages must go thru the approval workflow to be created, please set the approval_status to 'pending' and is_approved to 'false'"
                ),
            }
    return up_func(context, data_dict)


@tk.chained_auth_function
def package_update(up_func, context, data_dict):
    """
    Only allow the updating directly of packages if the user is an admin in the org or in the package
    """
    user = context.get("user")
    model = context["model"]
    user_obj = model.User.get(user)
    package = logic_auth.get_package_object(context, data_dict)
    if (
        data_dict
        and data_dict.get("visibility_type") != "private"
        and data_dict.get("visibility_type") != "draft"
    ):
        if package.owner_org:
            # if there is an owner org then we must have update_dataset
            # permission for that organization
            if authz.users_role_for_group_or_org(package.owner_org, user) not in ["admin", "editor"]:
                 if not  (authz.has_user_permission_for_group_or_org(
                    package.owner_org, user, "admin"
                ) or authz.has_user_permission_for_group_or_org(
                    package.owner_org, user, "editor"
                )):
                    return {
                        "success": False,
                        "msg": _("User %s not authorized to edit package %s")
                        % (str(user), package.id),
                    }

        else:
            if authz.check_config_permission("allow_dataset_collaborators"):
                # if org-level auth failed, check dataset-level auth
                # (ie if user is a collaborator)
                if user_obj:
                    if user_obj.id == package.creator_user_id:
                        return {"success": True}
                    if (
                        authz.user_is_collaborator_on_dataset(
                            user_obj.id, package.id, ["admin"]
                        )
                        == False
                    ):
                        return {
                            "success": False,
                            "msg": _("User %s not authorized to edit package %s")
                            % (str(user), package.id),
                        }
    print(
        authz.user_is_collaborator_on_dataset(user_obj.id, package.id, ["admin"]),
        flush=True,
    )
    return _package_update(context, data_dict)


@tk.auth_allow_anonymous_access
def notification_get_all(context: Context, data_dict: DataDict) -> AuthResult:
    if context.get("user"):
        return {"success": True}
    else:
        return {
            "success": False,
            "msg": tk._("You must be logged in to access the notifications."),
        }


@tk.auth_allow_anonymous_access
def notification_create(context: Context, data_dict: DataDict) -> AuthResult:
    return tk.check_access("notification_get_all", context, data_dict)


def pending_dataset_create(context: Context, data_dict: DataDict) -> AuthResult:
    #print("PENDING DATASET UPDATE", flush=True)
    #print(data_dict, flush=True)
    return tk.check_access("package_create", context, data_dict)


def pending_dataset_show(context: Context, data_dict: DataDict) -> AuthResult:
    dataset_id = data_dict.get("dataset_id")
    if dataset_id:
        data_dict["id"] = dataset_id
    if tk.check_access("package_show", context, data_dict):
        return {"success": True}
    else:
        return {
            "success": False,
            "msg": tk._("Unauthorized to access pending dataset."),
        }


def _owner_org_change(context: Context, package, package_data):
    """Return an auth failure when package_data moves the dataset to another org.

    Same organization, whether referenced by id or name, is not a change. A
    real change has to pass the installed package_owner_org_update auth:
    approval later writes owner_org with auth ignored.
    """
    if not isinstance(package_data, dict) or "owner_org" not in package_data:
        return None
    owner_org = package_data.get("owner_org")
    if owner_org is None or owner_org == "":
        proposed_id = None
    elif not isinstance(owner_org, str):
        return {"success": False, "msg": tk._("owner_org is invalid")}
    else:
        org = context["model"].Group.get(owner_org)
        if org is None or not org.is_organization:
            return {"success": False, "msg": tk._("Organization was not found")}
        proposed_id = org.id
    if proposed_id == package.owner_org:
        return None
    tk.check_access(
        "package_owner_org_update",
        context,
        {"id": package.id, "organization_id": proposed_id},
    )
    return None


def _authorize_package_update(context: Context, package) -> None:
    """Run package_update auth with the visibility stored on the dataset.

    Passing only the id makes that check treat a private or draft dataset as
    public, so a creator or editor collaborator who can save the pending edit
    cannot reserve or release the approval.
    """
    auth_dict = {"id": package.id}
    visibility = package.extras.get("visibility_type") if package.extras is not None else None
    if isinstance(visibility, str) and visibility:
        auth_dict["visibility_type"] = visibility
    tk.check_access("package_update", dict(context, package=package), auth_dict)


def reserve_pending_approval(context: Context, data_dict: DataDict) -> AuthResult:
    dataset_id = data_dict.get("dataset_id") or data_dict.get("id")
    if not isinstance(dataset_id, str) or not dataset_id:
        return {"success": False, "msg": tk._("dataset_id is required")}
    package = context["model"].Package.get(dataset_id)
    if package is None:
        return {"success": False, "msg": tk._("Dataset not found")}
    _authorize_package_update(context, package)
    return {"success": True}


def release_pending_approval(context: Context, data_dict: DataDict) -> AuthResult:
    return reserve_pending_approval(context, data_dict)


def pending_dataset_update(context: Context, data_dict: DataDict) -> AuthResult:
    # Authorize the dataset being written, not a caller-supplied id. package_update
    # reads id, and package_data can contain any other package id.
    package_id = data_dict.get("package_id")
    if not isinstance(package_id, str) or not package_id:
        return {"success": False, "msg": tk._("package_id is required")}

    package = context["model"].Package.get(package_id)
    if package is None:
        return {"success": False, "msg": tk._("Dataset not found")}

    # Run the installed package_update chain for this dataset. That includes
    # this extension's visibility rules and any other plugin chained onto
    # package_update. The stored visibility is what that chain already uses;
    # package_data must not be able to choose a different one.
    # Approval later applies this payload with auth ignored. package_update
    # appends applications onto groups before that write, so both lists are
    # checked here. _check_group_auth rejects a group the editor cannot manage,
    # and skips the groups the dataset already has only when context carries
    # the package. A copy keeps that package out of the caller's context.
    # check_access returns True, and this auth function has to return a dict.
    auth_dict = {"id": package.id}
    package_data = data_dict.get("package_data")
    if isinstance(package_data, dict) and (
        "groups" in package_data or package_data.get("applications")
    ):
        groups = package_data.get("groups") or []
        applications = package_data.get("applications") or []
        applications_ok = isinstance(applications, list) and all(
            isinstance(item, dict) for item in applications
        )
        if not isinstance(groups, list) or not applications_ok:
            return {
                "success": False,
                "msg": tk._("User %s not authorized to edit these groups")
                % str(context.get("user")),
            }
        auth_dict["groups"] = groups + applications
        # _check_group_auth resolves id first, but pending_dataset_show and
        # approval load whatever name refers to, so both must be the same group.
        for group_ref in auth_dict["groups"]:
            if not isinstance(group_ref, dict):
                continue
            group_id = group_ref.get("id")
            group_name = group_ref.get("name")
            if group_id and group_name:
                by_id = context["model"].Group.get(group_id)
                by_name = context["model"].Group.get(group_name)
                if by_id is None or by_name is None or by_id.id != by_name.id:
                    return {
                        "success": False,
                        "msg": tk._("Group id and name must identify the same group"),
                    }
    visibility = package.extras.get("visibility_type") if package.extras is not None else None
    if isinstance(visibility, str) and visibility:
        auth_dict["visibility_type"] = visibility
    # _package_update returns before _check_group_auth for the dataset creator
    # and for an editor collaborator. Approval applies this payload with auth
    # ignored, so the merged groups have to be checked again once dataset
    # authorization has succeeded. The package lets groups the dataset already
    # has through, and stays out of the caller's context.
    auth_context = dict(context, package=package)
    tk.check_access("package_update", auth_context, auth_dict)
    if not _check_group_auth(auth_context, auth_dict):
        return {
            "success": False,
            "msg": tk._("User %s not authorized to edit these groups")
            % str(context.get("user")),
        }
    owner_org_error = _owner_org_change(context, package, package_data)
    if owner_org_error:
        return owner_org_error
    return {"success": True}

def pending_dataset_delete(context: Context, data_dict: DataDict) -> AuthResult:
    return tk.check_access("package_delete", context, data_dict)

def package_collaborator_list(context: Context, data_dict: DataDict) -> AuthResult:
    return tk.check_access("package_show", context, data_dict)


@tk.auth_allow_anonymous_access
def dataset_release_notes(context: Context, data_dict: DataDict) -> AuthResult:
    """Release notes use the same visibility rules as package_show."""
    tk.check_access("package_show", context, data_dict)
    return {"success": True}


@tk.auth_allow_anonymous_access
def prefect_download_from_store(context: Context, data_dict: DataDict) -> AuthResult:
    """Datastore downloads use the same visibility rules as resource_show.

    The worker executes the query with a sysadmin token, so an anonymous
    caller may only download a resource they are allowed to view.
    """
    resource_id = data_dict.get("resource_id")
    if not isinstance(resource_id, str) or not resource_id:
        return {"success": False, "msg": tk._("Missing resource_id")}
    tk.check_access("resource_show", context, {"id": resource_id})
    return {"success": True}


@tk.auth_allow_anonymous_access
def prefect_download_zipped(context: Context, data_dict: DataDict) -> AuthResult:
    """Zipped downloads use the same visibility rules as package_show.

    The worker fetches each object with the service credentials, so an
    anonymous caller may only archive a dataset they are allowed to view.
    """
    dataset_id = data_dict.get("dataset_id")
    if not isinstance(dataset_id, str) or not dataset_id:
        return {"success": False, "msg": tk._("Missing dataset_id")}
    tk.check_access("package_show", context, {"id": dataset_id})
    return {"success": True}


def download_event_create(context: Context, data_dict: DataDict):
    """ Only sysadmins can create download events """
    return tk.check_access("vocabulary_create", context, data_dict)


def user_session_validate(context: Context, data_dict: DataDict) -> AuthResult:
    if context.get("user"):
        return {"success": True}
    return {"success": False, "msg": tk._("Have to be logged in")}


def user_logout(context: Context, data_dict: DataDict) -> AuthResult:
    if context.get("user"):
        return {"success": True}
    return {"success": False, "msg": tk._("Have to be logged in")}


def _require_logged_in_user(context: Context) -> AuthResult:
    if context.get("user"):
        return {"success": True}
    return {
        "success": False,
        "msg": tk._("You must be logged in to list users."),
    }


@tk.chained_auth_function
def user_list(next_auth, context: Context, data_dict: DataDict) -> AuthResult:
    """Keep the account directory off the public internet.

    CKAN leaves user_list open when ckan.auth.public_user_details is true.
    Authenticated callers still need the list to add team and topic members.
    """
    logged_in = _require_logged_in_user(context)
    if not logged_in["success"]:
        return logged_in
    return next_auth(context, data_dict)


def user_list_wri(context: Context, data_dict: DataDict) -> AuthResult:
    """user_list_wri returns the same directory plus organization membership."""
    return _require_logged_in_user(context)
