import { env } from '@/env.mjs';
import type {
    Activity,
    ActivityDisplay,
    CkanResponse,
    User,
    WriDataset,
    WriOrganization,
    GroupTree,
    Collaborator,
    GroupsmDetails,
    WriUser,
    PendingDataset,
    OpenIn,
    Issue,
} from '@/schema/ckan.schema';
import type { Group } from '@portaljs/ckan';
import type { SearchInput } from '@/schema/search.schema';
import { type Facets, type FacetsCount, type Filter } from '@/interfaces/search.interface';
import { replaceNames } from '@/utils/replaceNames';
import { type Session } from 'next-auth';
import nodemailer from 'nodemailer';
import { randomBytes } from 'crypto';
import { type RwDatasetResp, type RwErrorResponse, isRwError } from '@/interfaces/rw.interface';
import type Team from '@/interfaces/team.interface';
import type Topic from '@/interfaces/topic.interface';
import type { NewNotificationInputType, NotificationType } from '@/schema/notification.schema';
import { type Resource, type View } from '@/interfaces/dataset.interface';
import { type CreateViewFormSchema, type EditViewFormSchema } from '@/schema/view.schema';
import { getLayerRw } from '@/server/api/routers/dataset';
import {
    convertLayerObjToForm,
    getRawObjFromApiSpec,
} from '@/components/dashboard/datasets/admin/datafiles/sections/BuildALayer/convertObjects';
import { type DatasetFormType, type ResourceFormType } from '@/schema/dataset.schema';
import { TRPCError } from '@trpc/server';
import {
    editLayerRw,
    createLayerRw,
    createDatasetRw,
    deleteLayerRw,
    deleteDatasetRw,
    assertFullfilled,
} from './rwUtils';
import { getAdditionalReadingFromDataset } from './additionalReading';

export async function searchHierarchy({
    isSysadmin,
    apiKey,
    q,
    group_type,
}: {
    isSysadmin: boolean;
    apiKey: string;
    q?: string;
    group_type: string;
}): Promise<GroupTree[]> {
    try {
        let response: Response;
        let groups: GroupTree[] | [] = [];
        if (isSysadmin) {
            let urLink = '';
            if (q) {
                urLink = `${env.CKAN_URL}/api/3/action/${
                    group_type == 'group' ? 'group_list_wri' : 'organization_list_wri'
                }?include_extras=true&all_fields=true&q=${q}`;
            } else {
                urLink = `${env.CKAN_URL}/api/3/action/${
                    group_type == 'group' ? 'group_list_wri' : 'organization_list_wri'
                }?include_extras=true&all_fields=true`;
            }

            response = await fetch(urLink, {
                headers: {
                    Authorization: apiKey,
                },
            });

            const data = (await response.json()) as CkanResponse<GroupTree[]>;
            groups = data.success === true ? data.result : [];
        } else {
            response = await fetch(
                `${env.CKAN_URL}/api/3/action/${
                    group_type == 'group'
                        ? `group_list_authz_wri?include_extras=true&all_fields=true${q ? `&q=${q}` : ''}`
                        : `organization_list_for_user_wri?include_extras=true&all_fields=true${q ? `&q=${q}` : ''}`
                }`,
                {
                    headers: {
                        Authorization: apiKey,
                    },
                }
            );

            const data = (await response.json()) as CkanResponse<GroupTree[]>;
            groups = data.success === true ? data.result : [];
        }

        return groups;
    } catch (e) {
        throw new Error(e as string);
    }
}

export async function getGroups({
    apiKey,
    group_type = 'group',
}: {
    apiKey: string;
    group_type?: string;
    isSysadmin?: boolean;
}): Promise<GroupTree[]> {
    try {
        const response = await fetch(
            `${env.CKAN_URL}/api/3/action/group_tree?include_extras=true&all_fields=true&type=${group_type}`,
            {
                headers: {
                    Authorization: apiKey,
                },
            }
        );
        const data = (await response.json()) as CkanResponse<GroupTree[]>;
        const groups: GroupTree[] = data.success === true ? data.result : [];
        return groups;
    } catch (e) {
        console.error(e);
        return [];
    }
}

export async function groupList({ apiKey }: { apiKey: string | null }) {
    const topicRes = await fetch(
        `${env.CKAN_URL}/api/action/group_list?include_extras=true&all_fields=true`,
        {
            headers: {
                'Content-Type': 'application/json',
                Authorization: `${apiKey ?? ''}`,
            },
        }
    );
    const topics: CkanResponse<Group[]> = await topicRes.json();
    if (!topics.success && topics.error) throw Error(replaceNames(topics.error.message));
    return topics.result.filter((topic) => topic.state === 'active');
}

export async function getGroup({
    apiKey,
    id,
}: {
    apiKey: string;
    id: string;
}): Promise<Group | Record<string, string>> {
    try {
        const response = await fetch(`${env.CKAN_URL}/api/3/action/group_show?id=${id}`, {
            headers: {
                Authorization: apiKey,
            },
        });
        const data = (await response.json()) as CkanResponse<Group>;
        const groups: Group | Record<string, string> = data.success === true ? data.result : {};
        return groups;
    } catch (e) {
        console.error(e);
        return {};
    }
}

export async function getAllUsers({ apiKey }: { apiKey: string }): Promise<User[]> {
    try {
        const response = await fetch(`${env.CKAN_URL}/api/3/action/user_list?all_fields=True`, {
            headers: {
                Authorization: apiKey,
            },
        });
        const data = (await response.json()) as CkanResponse<User[]>;
        const users: User[] | null = data.success === true ? data.result : [];
        return users;
    } catch (e) {
        console.error(e);
        return [];
    }
}

const ORG_PAGE_SIZE = 25;
const TEAM_VISIBILITY_TTL_MS = 10 * 60 * 1000;

type TeamVisibilityCacheEntry = {
    expiresAt: number;
    map: Record<string, string>;
};

const teamVisibilityCache = new Map<string, TeamVisibilityCacheEntry>();

export async function getAllOrganizations({
    apiKey,
}: {
    apiKey: string;
}): Promise<WriOrganization[]> {
    try {
        const organizations: WriOrganization[] = [];
        let offset = 0;

        while (true) {
            const response = await fetch(
                `${env.CKAN_URL}/api/3/action/organization_list?include_extras=true&all_fields=true&limit=${ORG_PAGE_SIZE}&offset=${offset}`,
                {
                    headers: {
                        Authorization: apiKey,
                    },
                }
            );
            const data = (await response.json()) as CkanResponse<WriOrganization[]>;
            if (!data.success && data.error) {
                if (data.error.message) throw Error(replaceNames(data.error.message, true));
                throw Error(replaceNames(JSON.stringify(data.error), true));
            }
            const page: WriOrganization[] = data.success === true ? data.result : [];
            organizations.push(...page);
            if (page.length < ORG_PAGE_SIZE) break;
            offset += ORG_PAGE_SIZE;
            if (offset > 10000) {
                console.warn(
                    '[getAllOrganizations] Aborting pagination after offset > 10000; returning partial results'
                );
                break;
            }
        }

        return organizations;
    } catch (e) {
        console.error(e);
        return [];
    }
}

/** Cached org name → visibility map for search facet lock icons. */
export async function getTeamVisibilityMap({
    apiKey,
}: {
    apiKey: string;
}): Promise<Record<string, string>> {
    const now = Date.now();
    for (const [key, entry] of teamVisibilityCache) {
        if (entry.expiresAt <= now) teamVisibilityCache.delete(key);
    }
    // Key by API key so private org membership does not leak across users.
    const cacheKey = apiKey || 'anon';
    const cached = teamVisibilityCache.get(cacheKey);
    if (cached && cached.expiresAt > now) {
        return cached.map;
    }

    const allOrgs = await getAllOrganizations({ apiKey });
    const map = Object.fromEntries(allOrgs.map((org) => [org.name, org.visibility || 'public']));
    teamVisibilityCache.set(cacheKey, {
        expiresAt: now + TEAM_VISIBILITY_TTL_MS,
        map,
    });
    return map;
}

/** Card-sized dataset fields for /search — drops spatial, extras, full resources, etc. */
export function toSlimSearchDataset(dataset: WriDataset): WriDataset {
    return {
        id: dataset.id,
        name: dataset.name,
        title: dataset.title,
        short_description: dataset.short_description,
        organization: dataset.organization
            ? {
                  id: dataset.organization.id,
                  name: dataset.organization.name,
                  title: dataset.organization.title,
              }
            : dataset.organization,
        visibility_type: dataset.visibility_type,
        metadata_modified: dataset.metadata_modified,
        temporal_coverage_start: dataset.temporal_coverage_start,
        temporal_coverage_end: dataset.temporal_coverage_end,
        rw_id: dataset.rw_id,
        approval_status: dataset.approval_status,
        creator_user_id: dataset.creator_user_id,
        owner_org: dataset.owner_org,
        is_authorized: dataset.is_authorized,
        resources: (dataset.resources ?? []).map((r) => ({
            datastore_active: r.datastore_active,
            format: r.format,
        })),
    } as unknown as WriDataset;
}

export async function getUserGroups({
    apiKey,
}: {
    userId: string;
    apiKey: string;
}): Promise<Group[] | null> {
    try {
        const response = await fetch(
            `${env.CKAN_URL}/api/3/action/group_list?include_extras=true&all_fields=true`,
            {
                headers: {
                    Authorization: apiKey,
                    'Content-Type': 'application/json',
                },
            }
        );
        const data = (await response.json()) as CkanResponse<Group[] | null>;
        const groups: Group[] | null = data.success === true ? data.result : null;
        return groups;
    } catch (e) {
        console.error(e);
        return null;
    }
}

export async function getOrgDetails({
    orgId,
    apiKey,
}: {
    orgId: string;
    apiKey: string;
}): Promise<WriOrganization | null> {
    try {
        const response = await fetch(`${env.CKAN_URL}/api/3/action/organization_show?id=${orgId}`, {
            headers: {
                Authorization: apiKey,
            },
        });
        const data = (await response.json()) as CkanResponse<WriOrganization | null>;
        const organization: WriOrganization | null = data.success === true ? data.result : null;
        return organization;
    } catch (e) {
        console.error(e);
        return null;
    }
}

export async function getAllDatasetFq({
    apiKey,
    fq,
    query,
    facetFields = [],
    sortBy = '',
    extLocationQ = '',
    extAddressQ = '',
    extGlobalQ = 'include',
    user = null,
    includeGroupTypes = true,
}: {
    apiKey: string;
    fq: string;
    query: SearchInput;
    facetFields?: string[];
    sortBy?: string;
    extLocationQ?: string;
    extAddressQ?: string;
    extGlobalQ?: string;
    user?: boolean | null;
    /** When false, CKAN skips per-result group_show (faster list/search). */
    includeGroupTypes?: boolean;
}): Promise<{
    datasets: WriDataset[];
    count: number;
    searchFacets: Facets;
    facets: FacetsCount;
}> {
    try {
        const params = new URLSearchParams();
        params.set('q', query.search ?? '');

        if (fq) {
            // Callers join Solr clauses with "+". URLSearchParams would encode
            // those as "%2B" (literal "+"), which breaks fq parsing. Normalize to
            // spaces so toString() emits "+" again (form-urlencoded space).
            params.set('fq', `(${fq.replace(/\+/g, ' ')})`);
        }

        const _facetFields = (facetFields ?? []).filter((f) => f !== 'metadata_modified');
        if (_facetFields.length > 0) {
            params.set('facet.field', `["${_facetFields.join('","')}"]`);
            // CKAN defaults to 50 facet values per field, which silently drops
            // valid options (e.g. approved keywords). Ask for all of them.
            params.set('facet.limit', '-1');
        }

        if (sortBy) {
            params.set('sort', sortBy);
        }

        if (extAddressQ) {
            params.set('ext_address_q', extAddressQ);
        }

        if (extLocationQ) {
            params.set('ext_location_q', extLocationQ);
        }

        if (extGlobalQ) {
            params.set('ext_global_q', extGlobalQ);
        }

        if (user) {
            params.set('user', 'true');
        }

        if (!includeGroupTypes) {
            params.set('include_group_types', 'false');
        }

        if (query.page?.start !== undefined) {
            params.set('start', String(query.page.start));
        }

        if (query.page?.rows !== undefined) {
            params.set('rows', String(query.page.rows));
        }

        const response = await fetch(
            `${env.CKAN_URL}/api/3/action/package_search?${params.toString()}`,
            {
                headers: {
                    Authorization: apiKey,
                },
            }
        );

        const data = (await response.json()) as CkanResponse<{
            results: WriDataset[];
            count: number;
            search_facets: Facets;
            facets: FacetsCount;
        }>;

        if (data.error) {
            throw data.error;
        }

        const datasets = data.success === true ? data.result.results : [];

        const count = data.success === true ? data.result.count : 0;
        const facets = data.success === true ? data.result.facets : {};
        const searchFacets = data.success === true ? data.result?.search_facets : {};

        return { datasets, count, searchFacets, facets };
    } catch (e) {
        console.error(e);
        throw new Error('Failed to fetch Datasets');
    }
}

export async function getUserOrganizations({
    apiKey,
}: {
    userId: string;
    apiKey: string;
}): Promise<WriOrganization[]> {
    try {
        const response = await fetch(
            `${env.CKAN_URL}/api/3/action/organization_list_for_user?include_extras=true&all_fields=true`,
            {
                headers: {
                    Authorization: `${apiKey}`,
                    'Content-Type': 'application/json',
                },
            }
        );
        const data = (await response.json()) as CkanResponse<WriOrganization[]>;
        const organizations: WriOrganization[] | [] = data.success === true ? data.result : [];
        return organizations;
    } catch (e) {
        console.error(e);
        return [];
    }
}

export async function getCollaboratorPackages({
    userId,
    apiKey,
}: {
    userId: string;
    apiKey: string;
}): Promise<Collaborator[]> {
    try {
        const response = await fetch(
            `${env.CKAN_URL}/api/3/action/package_collaborator_list_for_user?id=${userId}`,
            {
                headers: {
                    Authorization: `${apiKey}`,
                    'Content-Type': 'application/json',
                },
            }
        );

        const data = (await response.json()) as CkanResponse<Collaborator[]>;
        const collab: Collaborator[] = data.success === true ? data.result : [];
        return collab;
    } catch (e) {
        console.error(e);
        return [];
    }
}

export async function getUserDataset({
    userId,
    apiKey,
    countOnly = false,
}: {
    userId: string;
    apiKey: string;
    countOnly?: boolean;
}): Promise<{ datasets: WriDataset[]; count: number } | null> {
    try {
        const response = await fetch(
            `${env.CKAN_URL}/api/3/action/package_search?q=creator_user_id:${userId}${countOnly ? '&rows=0' : ''}`,
            {
                headers: {
                    Authorization: apiKey,
                },
            }
        );
        const data = (await response.json()) as CkanResponse<{
            results: WriDataset[];
            count: number;
        }>;
        const datasets = countOnly ? [] : data.result.results;
        const count = data.result.count;
        return { datasets, count };
    } catch (e) {
        console.error(e);
        return null;
    }
}

export async function getUser({
    userId,
    apiKey,
}: {
    userId: string;
    apiKey: string;
}): Promise<User | null> {
    try {
        const response = await fetch(`${env.CKAN_URL}/api/3/action/user_show?id=${userId}`, {
            headers: {
                Authorization: apiKey,
            },
        });
        const data = (await response.json()) as CkanResponse<User | null>;
        const user: User | null = data.success === true ? data.result : null;
        return user;
    } catch (e) {
        console.error(e);
        return null;
    }
}

export function activityDetails(activity: Activity): ActivityDisplay {
    const activitProperties: Record<string, string> = {
        new: 'created',
        changed: 'updated',
        deleted: 'deleted',
    };

    const activityType = activity.activity_type?.split(' ');
    const action = activityType[0]!;
    let object = activityType[1]!;
    const actionType = activityType.join('_');
    let title = '';
    const GroupObject: Record<string, string> = {
        group: 'topic',
        organization: 'team',
        application: 'application',
    };
    if (object === 'package') {
        title = activity.data?.package?.title ?? '';
    } else if (object === 'user') {
        if (action === 'new') {
            title = 'signed up';
        } else if (action === 'changed') {
            title = 'updated their profile';
        } else {
            title = 'deleted their profile';
        }
    } else {
        title = activity.data?.group?.title ?? '';
        object = GroupObject[object]!;
    }
    let description = `${activitProperties[action]} the ${object} ${title}`;
    if (object === 'user') description = title;
    const time = timeAgo(activity.timestamp);

    let orgId = '';
    let packageId = '';
    let groupId = '';
    let packageGroup: string[] = [];
    if (object === 'package') {
        orgId = activity.data?.package?.owner_org!;
        packageId = activity.object_id!;
        //get all groups id
        const groups = activity.data?.package?.groups as { id: string }[];
        packageGroup = groups.map((group) => group.id);
    } else if (object === 'team') {
        orgId = activity.object_id!;
    } else if (object === 'topic') {
        groupId = activity.object_id!;
    } else if (object === 'application') {
        groupId = activity.object_id!;
    }
    return {
        description,
        time,
        icon: action,
        action,
        timestamp: activity.timestamp,
        actionType: actionType,
        orgId: orgId ? orgId : undefined,
        packageId: packageId ? packageId : undefined,
        groupId: groupId ? groupId : undefined,
        packageGroup: packageGroup.length > 0 ? packageGroup : undefined,
    };
}

function getDatasetTypeInfoFromExtras(dataset: WriDataset): WriDataset['dataset_type_info'] {
    if (dataset.dataset_type_info) return dataset.dataset_type_info;
    const extras = dataset.extras ?? [];
    const datasetTypeExtra = extras.find(
        (extra) => extra.key?.toLowerCase() === 'dataset_type_info'
    );

    const value = datasetTypeExtra?.value;
    if (!value) return undefined;

    const allowed = new Set([
        'raster_data',
        'vector_data',
        'tabular_data',
        'data_package',
        'other',
    ]);

    return allowed.has(value) ? (value as WriDataset['dataset_type_info']) : undefined;
}

function getDatasetFormatInfoFromExtras(dataset: WriDataset): WriDataset['dataset_format_info'] {
    if (dataset.dataset_format_info) return dataset.dataset_format_info;
    const extras = dataset.extras ?? [];
    const datasetFormatExtra = extras.find(
        (extra) => extra.key?.toLowerCase() === 'dataset_format_info'
    );

    const value = datasetFormatExtra?.value;
    if (!value) return undefined;

    const allowed = new Set([
        'geotiff_tif',
        'cloud_optimized_geotiff',
        'zarr',
        'gis_raster',
        'shapefile_shp',
        'geojson_geojson',
        'geopackage',
        'file_geodatabase',
        'geoparquet',
        'gis_vector',
        'csv_csv',
        'excel_xlsx',
        'parquet',
        'json_json',
        'pdf_pdf',
        'other',
    ]);

    return allowed.has(value) ? (value as WriDataset['dataset_format_info']) : undefined;
}

function getReleaseNotesItemsFromDataset(
    dataset: WriDataset
): NonNullable<WriDataset['release_notes_items']> {
    const raw = (dataset as unknown as Record<string, unknown>).release_notes_items;

    const parseItems = (value: unknown): NonNullable<WriDataset['release_notes_items']> => {
        if (!Array.isArray(value)) return [];

        return value
            .map((item) => {
                const note = item as { date?: unknown; note?: unknown };
                if (typeof note.date !== 'string' || typeof note.note !== 'string') return null;

                const date = note.date.trim();
                const text = note.note.trim();
                if (!date || !text) return null;

                return { date, note: text };
            })
            .filter((item): item is { date: string; note: string } => item !== null);
    };

    if (Array.isArray(raw)) return parseItems(raw);
    if (typeof raw === 'string' && raw.trim()) {
        try {
            return parseItems(JSON.parse(raw));
        } catch {
            return [];
        }
    }

    return [];
}

export async function getOneDataset(
    datasetName: string,
    session: Session | null,
    noLayer?: boolean
) {
    const datasetRes = await fetch(`${env.CKAN_URL}/api/action/package_show?id=${datasetName}`, {
        headers: {
            'Content-Type': 'application/json',
            Authorization: session?.user.apikey ?? '',
        },
    });

    const dataset: CkanResponse<WriDataset> = await datasetRes.json();
    if (!dataset.success && dataset.error) {
        if (dataset.error.message) throw Error(dataset.error.message);
        throw Error(JSON.stringify(dataset.error));
    }

    if (dataset.result.owner_org) {
        const org = await getOrgDetails({
            orgId: dataset.result.owner_org,
            apiKey: session?.user.apikey ?? '',
        });

        const visibility = org?.visibility || 'public';

        const organization = dataset.result.organization!;
        organization.visibility = visibility;
        dataset.result = { ...dataset.result, organization };
    }

    if (dataset.result.rw_id && dataset.result.approval_status !== 'pending') {
        const rwRes = await fetch(
            `https://api.resourcewatch.org/v1/dataset/${dataset.result.rw_id}`,
            {
                headers: {
                    'Content-Type': 'application/json',
                },
            }
        );
        const datasetRw: RwDatasetResp | RwErrorResponse = await rwRes.json();
        if (isRwError(datasetRw))
            throw Error(
                `Error resource at the Resource Watch API - (${JSON.stringify(datasetRw.errors)})`
            );
        dataset.result.connectorType = datasetRw.data.attributes.connectorType;
        dataset.result.connectorUrl = datasetRw.data.attributes.connectorUrl;
        dataset.result.provider = datasetRw.data.attributes.provider;
        dataset.result.tableName = datasetRw.data.attributes.tableName;
    } else {
        const resource = dataset.result.resources.filter(
            (x) => x.format?.toLowerCase() === 'layer'
        );

        if (resource.length) {
            const layer = resource[0]!;
            dataset.result.connectorType = layer.connectorType;
            dataset.result.connectorUrl = layer.connectorUrl;
            dataset.result.provider = layer.provider;
            dataset.result.tableName = layer.tableName;
        }
    }

    let spatial = null;
    if (dataset.result.spatial) {
        try {
            spatial = JSON.parse(dataset.result.spatial);
        } catch (e) {
            console.error(e);
        }
    }

    const resources = await Promise.all(
        dataset.result.resources.map(async (r) => {
            if (r.url_type === 'upload' || r.url_type === 'link') {
                let _views: View[] = [];
                if (r.datastore_active) {
                    try {
                        _views = await getResourceViews({
                            id: r.id,
                            session: session,
                        });
                    } catch {
                        _views = [];
                    }
                }
                const resourceHasChartView =
                    r.datastore_active &&
                    _views.some((v) => v.view_type == 'custom' && v.config_obj.type == 'chart');

                r._hasChartView = resourceHasChartView!;

                const _r = { ...r, _views };
                return _r;
            }

            if (
                (!r.url && !r.layerObj && !r.layerObjRaw) ||
                (r.url_type && !['layer', 'layer-raw'].includes(r.url_type))
            )
                return r;
            if (!r.layerObj && !r.layerObjRaw) {
                const layerObj = await getLayerRw(r.url!);
                if (r.url_type === 'layer-raw')
                    return {
                        ...r,
                        layerObjRaw: !noLayer ? getRawObjFromApiSpec(layerObj) : true,
                    };
                if (r.url_type === 'layer')
                    return {
                        ...r,
                        layerObj: !noLayer ? convertLayerObjToForm(layerObj) : true,
                    };
            }

            if (r.layerObj || r.layerObjRaw) {
                if (r.layerObjRaw) {
                    return {
                        ...r,
                        layerObjRaw: !noLayer ? getRawObjFromApiSpec(r.layerObjRaw) : true,
                        rw_id: r.id,
                    };
                }
                if (r.layerObj) {
                    return {
                        ...r,
                        layerObj: !noLayer ? convertLayerObjToForm(r.layerObj) : true,
                        rw_id: r.id,
                    };
                }
            }
            return r;
        })
    );
    return {
        ...dataset.result,
        dataset_type_info: getDatasetTypeInfoFromExtras(dataset.result),
        dataset_format_info: getDatasetFormatInfoFromExtras(dataset.result),
        additional_reading: getAdditionalReadingFromDataset(dataset.result),
        release_notes_items: getReleaseNotesItemsFromDataset(dataset.result),
        resources,
        open_in: dataset.result.open_in
            ? (JSON.parse(dataset.result.open_in as unknown as string) as OpenIn[])
            : [],
        spatial,
    };
}

export async function getOnePendingDataset(
    datasetName: string,
    session: Session | null,
    noLayer?: boolean
) {
    const response = await fetch(
        `${env.CKAN_URL}/api/3/action/pending_dataset_show?package_name=${datasetName}`,
        {
            headers: {
                Authorization: session?.user.apikey ?? '',
                'Content-Type': 'application/json',
            },
        }
    );
    const data = (await response.json()) as CkanResponse<PendingDataset>;
    if (!data.success && data.error) {
        const erroInfo = JSON.stringify(data.error).toLowerCase();
        if (erroInfo.includes('not found')) {
            return null;
        }
        throw Error(JSON.stringify(data.error));
    }
    let dataset = data.result.package_data;

    if (dataset.owner_org) {
        const org = await getOrgDetails({
            orgId: dataset.owner_org,
            apiKey: session?.user.apikey ?? '',
        });

        const visibility = org?.visibility || 'public';

        const organization = dataset.organization!;
        organization.visibility = visibility;
        dataset = { ...dataset, organization };
    }

    // if (dataset.rw_id) {
    const resourceLayer = dataset.resources.filter((x) => x.format?.toLowerCase() === 'layer');
    if (resourceLayer.length) {
        const layer = resourceLayer[0]!;
        dataset.connectorType = layer.connectorType;
        dataset.connectorUrl = layer.connectorUrl;
        dataset.provider = layer.provider;
        dataset.tableName = layer.tableName;
    }
    // }

    let hasLayer = false;
    const resources = await Promise.all(
        dataset.resources.map(async (r) => {
            if (r.url_type === 'upload' || r.url_type === 'link') return r;
            if (
                (!r.url && !r.layerObj && !r.layerObjRaw) ||
                (r.url_type && !['layer', 'layer-raw'].includes(r.url_type))
            )
                return r;
            if (!r.layerObj && !r.layerObjRaw) {
                const layerObj = await getLayerRw(r.url!);
                if (r.url_type === 'layer')
                    return {
                        ...r,
                        layerObj: !noLayer ? convertLayerObjToForm(layerObj) : true,
                    };
                if (r.url_type === 'layer-raw')
                    return {
                        ...r,
                        layerObjRaw: !noLayer ? getRawObjFromApiSpec(layerObj) : true,
                    };
            }

            if (r.layerObj || r.layerObjRaw) {
                hasLayer = true;
                if (r.layerObj) {
                    return {
                        ...r,
                        layerObj: !noLayer ? convertLayerObjToForm(r.layerObj) : true,
                        rw_id: r.url ? r.rw_id : r.id,
                    };
                }
                if (r.layerObjRaw) {
                    return {
                        ...r,
                        layerObjRaw: !noLayer ? getRawObjFromApiSpec(r.layerObjRaw) : true,
                        rw_id: r.url ? r.rw_id : r.id,
                    };
                }
            }
            return r;
        })
    );

    let spatial = null;
    if (dataset.spatial) {
        try {
            spatial = JSON.parse(dataset.spatial);
        } catch (e) {
            console.error(e);
        }
    }

    if (!dataset.spatial || !dataset.spatial_address) {
        delete dataset.spatial;
        delete dataset.spatial_address;
    }

    if (!dataset.metadata_modified) {
        dataset.metadata_modified = data.result.last_modified;
    }

    if (hasLayer) {
        dataset.rw_dataset = true;
    }

    return {
        ...dataset,
        dataset_type_info: getDatasetTypeInfoFromExtras(dataset),
        dataset_format_info: getDatasetFormatInfoFromExtras(dataset),
        additional_reading: getAdditionalReadingFromDataset(dataset),
        release_notes_items: getReleaseNotesItemsFromDataset(dataset),
        resources,
        open_in: dataset.open_in
            ? (JSON.parse(dataset.open_in as unknown as string) as OpenIn[])
            : [],
        spatial,
    };
}

export async function upsertCollaborator(
    _collaborator: { package_id: string; user_id: string; capacity: string },
    session: Session
) {
    const user = session.user;
    const collaboratorRes = await fetch(`${env.CKAN_URL}/api/action/package_collaborator_create`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            Authorization: `${user?.apikey ?? ''}`,
        },
        body: JSON.stringify({
            ..._collaborator,
            id: _collaborator.package_id,
        }),
    });
    const collaborator: CkanResponse<Collaborator> = await collaboratorRes.json();
    if (!collaborator.success && collaborator.error) {
        if (collaborator.error.message) throw Error(collaborator.error.message);
        throw Error(JSON.stringify(collaborator.error));
    }
    return collaborator.result;
}

export async function deleteCollaborator(
    _collaborator: { package_id: string; user_id: string },
    session: Session
) {
    const user = session.user;
    const collaboratorRes = await fetch(`${env.CKAN_URL}/api/action/package_collaborator_delete`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            Authorization: `${user?.apikey ?? ''}`,
        },
        body: JSON.stringify({
            ..._collaborator,
            id: _collaborator.package_id,
        }),
    });
    const collaborator: CkanResponse<Collaborator> = await collaboratorRes.json();
    if (!collaborator.success && collaborator.error) {
        if (collaborator.error.message) throw Error(collaborator.error.message);
        throw Error(JSON.stringify(collaborator.error));
    }
    return collaborator.result;
}

export function timeAgo(timestamp: string): string {
    const currentDate = new Date();
    const date = new Date(timestamp);
    const timeDifference = currentDate.getTime() - date.getTime();

    const seconds = Math.floor(timeDifference / 1000);
    const minutes = Math.floor(seconds / 60);
    const hours = Math.floor(minutes / 60);
    const days = Math.floor(hours / 24);

    if (days > 1) {
        return `${days} days ago`;
    } else if (hours > 1) {
        return `${hours} hours ago`;
    } else if (minutes > 1) {
        return `${minutes} minutes ago`;
    } else {
        return `${seconds} seconds ago`;
    }
}

export function findNameInTree(tree: GroupTree, targetName: string): GroupTree | null {
    // Base case: if the current node's name matches the target, return the node
    if (tree.name === targetName) {
        return tree;
    }

    // Recursive case: search through children
    if (tree.children && tree.children.length > 0) {
        for (const child of tree.children) {
            child.parent_name = tree.name;
            const result = findNameInTree(child, targetName);
            if (result) {
                return result; // If found in child, return the result
            }
        }
    }
    // If not found in the current node or its children, return null
    return null;
}

export function findAllNameInTree(tree: GroupTree, targetName: string): GroupTree[] {
    const result: GroupTree[] = [];

    // Check if the targetName is a substring of the current node's name
    if (
        tree.name.toLowerCase().includes(targetName) ||
        tree.title?.toLowerCase().includes(targetName)
    ) {
        result.push(tree);
    }

    // Recursive case: search through children
    if (tree.children && tree.children.length > 0) {
        for (const child of tree.children) {
            const childResults = findAllNameInTree(child, targetName);
            result.push(...childResults); // Add child results to the overall result
        }
    }

    return result;
}

export async function getOrganizationTreeDetails({
    input,
    session,
}: {
    input: SearchInput;
    session: Session | null;
}) {
    let groupTree: GroupTree[] = [];

    if (input.search) {
        groupTree = await searchHierarchy({
            isSysadmin: true,
            apiKey: session?.user.apikey ?? '',
            q: input.search,
            group_type: 'organization',
        });

        if (input.tree) {
            for (const gtree of groupTree) {
                const findtree = findNameInTree(gtree, input.search);
                if (findtree) {
                    if (findtree.private) {
                        groupTree = [];
                        break;
                    }
                    groupTree = [findtree];
                    break;
                }
            }
        }
    } else {
        groupTree = await searchHierarchy({
            isSysadmin: true,
            apiKey: session?.user.apikey ?? '',
            q: '',
            group_type: 'organization',
        });
    }

    if (groupTree.length === 0) {
        return {
            teams: groupTree,
            teamsDetails: {} as Record<string, GroupsmDetails>,
            count: 0,
        };
    }
    const allGroups = await getAllOrganizations({
        apiKey: session?.user.apikey ?? '',
    });

    const teamDetails = allGroups.reduce(
        (acc, org) => {
            acc[org.id] = {
                img_url: org.image_display_url ?? '',
                description: org.description ?? '',
                package_count: org.package_count!,
                name: org.name,
                visibility: org.visibility,
            };
            return acc;
        },
        {} as Record<string, GroupsmDetails>
    );

    const facets = await fetchFacets(teamDetails, 'organization', session?.user.apikey ?? '');
    for (const group in teamDetails) {
        const team = teamDetails[group]!;
        team.package_count = facets[team.name] ?? 0;
    }

    const result = groupTree;
    return {
        teams: result,
        teamsDetails: teamDetails,
        count: result.length,
    };
}

export async function fetchFacets(
    teamDetails: Record<string, { name: string }>,
    groupType: 'organization' | 'groups',
    apiKey: string
): Promise<Record<string, number>> {
    const fq = `(${Object.values(teamDetails)
        .map((item) => item.name)
        .join(' OR ')})`;

    const facetsQuery = await getAllDatasetFq({
        apiKey: apiKey,
        fq: `${groupType}:${fq}+is_approved:true`,
        facetFields: [groupType],
        query: { search: '', page: { start: 0, rows: 0 } },
    });

    return facetsQuery.facets[groupType] ?? {};
}

export async function getTopicTreeDetails({
    input,
    session,
}: {
    input: SearchInput;
    session: Session | null;
}) {
    let groupTree: GroupTree[] = [];

    if (input.search) {
        groupTree = await searchHierarchy({
            isSysadmin: true,
            apiKey: session?.user.apikey ?? '',
            q: input.search,
            group_type: 'group',
        });

        if (input.tree) {
            for (const gtree of groupTree) {
                const findtree = findNameInTree(gtree, input.search);
                if (findtree) {
                    groupTree = [findtree];
                    break;
                }
            }
        }
    } else {
        groupTree = await searchHierarchy({
            isSysadmin: true,
            apiKey: session?.user.apikey ?? '',
            q: '',
            group_type: 'group',
        });
    }

    if (groupTree.length === 0) {
        return {
            topics: groupTree,
            topicDetails: {} as Record<string, GroupsmDetails>,
            count: 0,
        };
    }
    const allGroups = (await getUserGroups({
        apiKey: session?.user.apikey ?? '',
        userId: '',
    }))!;
    const topicDetails = allGroups.reduce(
        (acc, org) => {
            acc[org.id] = {
                img_url: org.image_display_url,
                description: org.description,
                package_count: org.package_count,
                name: org.name,
            };
            return acc;
        },
        {} as Record<string, GroupsmDetails>
    );

    const facets = await fetchFacets(topicDetails, 'groups', session?.user.apikey ?? '');

    for (const group in topicDetails) {
        const topic = topicDetails[group]!;
        topic.package_count = facets[topic.name] ?? 0;
    }

    const result = groupTree;

    return {
        topics: result,
        topicDetails: topicDetails,
        count: result.length,
    };
}

export async function getDatasetDetails({ id, session }: { id: string; session: Session | null }) {
    try {
        const user = session?.user;
        let datasetRes = await fetch(`${env.CKAN_URL}/api/action/package_show?id=${id}`, {
            headers: {
                'Content-Type': 'application/json',
                Authorization: `${user?.apikey ?? ''}`,
            },
        });
        if (datasetRes.status !== 200) {
            datasetRes = await fetch(`${env.CKAN_URL}/api/action/package_show?id=${id}`, {
                headers: {
                    'Content-Type': 'application/json',
                    Authorization: `${user?.apikey ?? ''}`,
                },
            });
        }
        const dataset: CkanResponse<WriDataset> = await datasetRes.json();
        if (!dataset.success && dataset.error) {
            if (dataset.error.message) throw Error(dataset.error.message);
            throw Error(JSON.stringify(dataset.error));
        }
        return dataset.result;
    } catch {
        return {
            id,
            name: id,
            title: id,
            temporal_coverage_start: 1970,
            temporal_coverage_end: 1970,
            visibility_type: 'private',
        } as unknown as WriDataset;
    }
}

function cryptoRandomFloat(): number {
    return randomBytes(4).readUInt32BE(0) / 0xffffffff;
}

export async function getRandomUsernameFromEmail(email: string): Promise<string> {
    const localpart = email.split('@')[0]!;
    const cleanedLocalpart = localpart.replace(/[^\w]/g, '-').toLowerCase();

    const maxNameCreationAttempts = 100;

    const checkUsernameExists = async (username: string): Promise<boolean> => {
        const response = await fetch(`${env.CKAN_URL}/api/3/action/user_show?q=${username}`);
        const userData = (await response.json()) as CkanResponse<User>;
        return !!userData.result;
    };

    for (let i = 0; i < maxNameCreationAttempts; i++) {
        const randomNumber = cryptoRandomFloat();
        const randomSuffix = Math.floor(randomNumber * 10000);
        const randomName = `${cleanedLocalpart}-${randomSuffix}`;

        const userExists = await checkUsernameExists(randomName);

        if (!userExists) {
            return randomName;
        }
    }

    return cleanedLocalpart;
}

export function generateRandomPassword(length: number): string {
    const charset = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%^&*()-_=+';
    const size = Math.max(length, 12);
    let password = '';

    for (let i = 0; i < size; i++) {
        const randomNumber = cryptoRandomFloat();
        const randomIndex = Math.floor(randomNumber * charset.length);
        password += charset.charAt(randomIndex);
    }

    return password;
}

export async function sendEmail(to: string, subject: string, html: string): Promise<void> {
    // eslint-disable-next-line @typescript-eslint/no-unsafe-assignment, @typescript-eslint/no-unsafe-call, @typescript-eslint/no-unsafe-member-access
    const transporter = nodemailer.createTransport({
        host: env.SMTP_SERVER,
        port: Number(env.SMTP_PORT) || 0,
        secure: false,
        auth: {
            user: env.SMTP_USER,
            pass: env.SMTP_PASSWORD,
        },
        connectionTimeout: 100 * 1000,
    });

    try {
        // eslint-disable-next-line @typescript-eslint/no-unsafe-call, @typescript-eslint/no-unsafe-member-access
        await transporter.sendMail({
            from: env.SMTP_FROM,
            to,
            subject,
            html,
        });
    } catch (error) {
        console.error(error);
        throw error;
    }
}

export function generateEmail(email: string, password: string, username: string): string {
    return `
        <p>Hi there,</p>
        <p>You have been invited to join the WRI OpenData Platform. Please use the following credentials to log in to ${env.NEXTAUTH_URL}:</p>
        <p>Username: ${username}</p>
        <p>Email: ${email}</p>
        <p>Password: ${password}</p>
        <p>Once you log in, remember to change your password</p>
        <p>Thanks!</p>
    `;
}

export function generateInviteEmail(
    email: string,
    password: string,
    username: string,
    orgName: string,
    role: string
): string {
    return `
        <p>Hi there,</p>
        <p>You have been invited to join the WRI OpenData Platform and you have been added to the team ${orgName} 
        with the following role: ${role}.</p>
        <p>Please use the following credentials to log in to ${env.NEXTAUTH_URL}:</p>
        <p>Username: ${username}</p>
        <p>Email: ${email}</p>
        <p>Password: ${password}</p>
        <p>Once you log in, remember to change your password</p>
        <p>Thanks!</p>
    `;
}

async function generateMemberEmail(
    senderUser: User,
    recipientUser: User,
    notification: NotificationType
): Promise<{ subject: string; body: string }> {
    const actionType = notification.activity_type.split('_');
    const senderUsername = senderUser.fullname ? senderUser.fullname : senderUser.name;
    const recipientUsername = recipientUser.fullname ? recipientUser.fullname : recipientUser.name;

    let msg = '';
    let subject = '';
    let subMsg = '';
    let portalUrl = env.NEXTAUTH_URL ?? '';
    if (portalUrl.endsWith('/')) {
        portalUrl = portalUrl.slice(0, -1);
    }

    const senderUserLink = `<a href="${portalUrl}/dashboard/users?q=${senderUser.name}">${senderUsername}</a>`;

    if (notification.object_type === 'dataset') {
        const dataset = await fetch(
            `${env.CKAN_URL}/api/3/action/package_show?id=${notification.object_id}`,
            {
                headers: {
                    Authorization: env.SYS_ADMIN_API_KEY,
                },
            }
        );
        const datasetData = (await dataset.json()) as CkanResponse<WriDataset>;
        const datasetName = datasetData.result.name;
        const datasetTitle = datasetData.result.title ?? datasetName;
        const datasetLink = `<a href="${portalUrl}/datasets/${datasetName}">${datasetTitle}</a>`;

        if (actionType[0] === 'collaborator') {
            const role = actionType[2];
            const action = actionType[1];
            if (action === 'removed') {
                subMsg = `${action} you as a collaborator (${role}) from the Dataset`;
                subject = `Collaborator role ${action} from Dataset ${datasetTitle}`;
                msg = `${senderUserLink} ${subMsg} ${datasetLink}`;
            } else if (action === 'added') {
                subMsg = `${action} you as a collaborator (${role}) for the Dataset`;
                subject = `Collaborator role ${action} for Dataset ${datasetTitle}`;
                msg = `${senderUserLink} ${action} ${subMsg} ${datasetLink}`;
            } else if (action === 'updated') {
                subMsg = `${action} your collaborator role to "${role}" for the Dataset`;
                subject = `Collaborator role ${action} for Dataset ${datasetTitle}`;
                msg = `${senderUserLink} ${action} ${subMsg} ${datasetLink}`;
            }
        }
    } else if (notification.object_type === 'team' || notification.object_type === 'topic') {
        const actionType = notification.activity_type.split('_');
        let teamOrTopic;

        if (notification.object_type === 'team') {
            teamOrTopic = await fetch(
                `${env.CKAN_URL}/api/3/action/organization_show?id=${notification.object_id}`,
                {
                    headers: {
                        Authorization: env.SYS_ADMIN_API_KEY,
                    },
                }
            );
        } else if (notification.object_type === 'topic') {
            teamOrTopic = await fetch(
                `${env.CKAN_URL}/api/3/action/group_show?id=${notification.object_id}`,
                {
                    headers: {
                        Authorization: env.SYS_ADMIN_API_KEY,
                    },
                }
            );
        }

        if (!teamOrTopic) {
            throw new Error(`Could not find Team or Topic with id ${notification.object_id}`);
        }

        const teamOrTopicData = (await teamOrTopic.json()) as CkanResponse<Team | Topic>;
        const teamOrTopicName = teamOrTopicData.result.name;
        const teamOrTopicTitle = teamOrTopicData.result.title ?? teamOrTopicName;
        const objectLink = `<a href="${portalUrl}/${
            notification.object_type === 'team' ? 'teams' : 'topics'
        }/${teamOrTopicData.result.name}">${teamOrTopicTitle}</a>`;

        if (actionType[0] === 'member') {
            const role = actionType[2];
            const action = actionType[1];
            if (action === 'removed') {
                subMsg = `${action} you as a member${
                    role !== 'member' ? ` (${role})` : ''
                } from the ${notification.object_type}`;
                subject = `Membership role ${action} from ${notification.object_type} ${teamOrTopicTitle}`;
                msg = `${senderUserLink} ${subMsg} ${objectLink}`;
            } else if (action === 'added') {
                subMsg = `${action} you as a member${
                    role !== 'member' ? ` (${role})` : ''
                } in the ${notification.object_type}`;
                subject = `Membership role ${action} to ${notification.object_type} ${teamOrTopicTitle}`;
                msg = `${senderUserLink} ${subMsg} ${objectLink}`;
            } else if (action === 'updated') {
                subMsg = `${action} your member role to "${role}" in the ${notification.object_type}`;
                subject = `Membership role ${action} in ${notification.object_type} ${teamOrTopicTitle}`;
                msg = `${senderUserLink} ${subMsg} ${objectLink}`;
            }
        }
    }

    const body = `
        <p>Hi ${recipientUsername},</p>
        <p>${msg}.</p>
        <p>Have a great day!</p>
        <p>Sent by the <a href="${portalUrl}">WRI OpenData Platform</a></p>
    `;

    return {
        subject: subject,
        body: body,
    };
}

export async function sendMemberNotifications(
    currentUserId: string,
    newMembers: User[],
    existingMembers: User[],
    teamOrTopicId: any,
    objectType: string
): Promise<void> {
    const addedMembers = findAddedMembers(newMembers, existingMembers);
    const removedMembers = findRemovedMembers(newMembers, existingMembers);
    const updatedMembers = findUpdatedMembers(newMembers, existingMembers);
    const sendType = ['team', 'topic'].includes(objectType) ? 'member' : 'collaborator';

    for (const user of addedMembers) {
        await sendNotification(
            user,
            `${sendType}_added_${user.capacity}`,
            objectType,
            teamOrTopicId,
            currentUserId
        );
    }

    for (const user of removedMembers) {
        await sendNotification(
            user,
            `${sendType}_removed_${user.capacity}`,
            objectType,
            teamOrTopicId,
            currentUserId
        );
    }

    for (const user of updatedMembers) {
        await sendNotification(
            user,
            `${sendType}_updated_${user.capacity}`,
            objectType,
            teamOrTopicId,
            currentUserId
        );
    }
}

async function sendNotification(
    user: User,
    changeType: string,
    objectType: string,
    teamOrTopicId: string,
    currentUserId: string,
    includeEmail = true
) {
    if (user.name !== undefined) {
        const userObj = await getUser({
            userId: user.name,
            apiKey: env.SYS_ADMIN_API_KEY,
        });
        if (userObj?.id !== undefined) {
            const notification = await createNotification(
                userObj.id,
                currentUserId,
                changeType,
                objectType,
                teamOrTopicId,
                true
            );
            if (includeEmail) {
                const senderUserObj = await getUser({
                    userId: currentUserId,
                    apiKey: env.SYS_ADMIN_API_KEY,
                });
                if (senderUserObj) {
                    const email = await generateMemberEmail(
                        senderUserObj,
                        userObj,
                        notification as NotificationType
                    );
                    await sendEmail(userObj.email ?? '', email.subject, email.body);
                }
            }
        }
    }
}

function findAddedMembers(newMembers: User[], existingMembers: User[]): User[] {
    const existingIds = new Set(existingMembers.map((user) => user.name));
    return newMembers.filter((user) => !existingIds.has(user.name));
}

function findRemovedMembers(newMembers: User[], existingMembers: User[]): User[] {
    const newIds = new Set(newMembers.map((user) => user.name));
    return existingMembers.filter((user) => !newIds.has(user.name));
}

function findUpdatedMembers(newMembers: User[], existingMembers: User[]): User[] {
    const existingIdMap = new Map(existingMembers.map((user) => [user.name, user]));
    return newMembers.filter((user) => {
        const existingUser = existingIdMap.get(user.name);
        return existingUser && user.capacity !== existingUser.capacity;
    });
}

async function createNotification(
    recipient_id: string,
    sender_id: string,
    activity_type: string,
    object_type: string,
    object_id: string,
    is_unread: boolean
) {
    try {
        const response = await fetch(`${env.CKAN_URL}/api/3/action/notification_create`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                Authorization: `${env.SYS_ADMIN_API_KEY}`,
            },
            body: JSON.stringify({
                recipient_id,
                sender_id,
                activity_type,
                object_type,
                object_id,
                is_unread,
            }),
        });
        const data = (await response.json()) as CkanResponse<NewNotificationInputType>;
        if (!data.success && data.error) {
            if (data.error.message) throw Error(data.error.message);
            throw Error(JSON.stringify(data.error));
        }
        return data.result;
    } catch (e) {
        console.error(e);
        return null;
    }
}

export async function getRecipient({ owner_org }: { owner_org: string }): Promise<WriUser[]> {
    try {
        const response = await fetch(
            `${env.CKAN_URL}/api/3/action/organization_show?id=${owner_org}&include_users=true`,
            {
                headers: {
                    Authorization: env.SYS_ADMIN_API_KEY,
                    'Content-Type': 'application/json',
                },
            }
        );

        if (!response.ok) {
            throw new Error(`Failed to fetch organization information: ${response.statusText}`);
        }

        const responseData = (await response.json()) as CkanResponse<WriOrganization | null>;
        const organization: WriOrganization | null =
            responseData.success === true ? responseData.result : null;

        if (organization) {
            const members = organization.users!;

            // Filter members to include only admins and editors
            const adminAndEditorMembers = members.filter(
                (member) => member.capacity === 'admin' || member.capacity === 'editor'
            );

            // Extract member IDs into an array
            // const memberIds = adminAndEditorMembers.map((member) => member.id!)

            return adminAndEditorMembers;
        } else {
            throw new Error(
                `Failed to fetch organization information: ${responseData.error?.message}`
            );
        }
    } catch (error) {
        console.error(`Error in getRecipient function`);
        throw error;
    }
}

export async function sendIssueOrCommentNotigication({
    owner_org,
    creator_id,
    collaborator_id,
    dataset_id,
    session,
    title,
    action,
}: {
    owner_org: string | null;
    creator_id: string | null;
    collaborator_id: string[] | null;
    dataset_id: string;
    session: Session;
    title: string;
    action: string;
}) {
    try {
        let recipientIds: string[] = [];
        let recipientUsers: WriUser[] | null = null;

        if (owner_org) {
            recipientUsers = (await getRecipient({
                owner_org: owner_org,
            }))!;
            recipientIds = recipientUsers.map((user) => user.id!);
        } else if (creator_id) {
            recipientIds = [creator_id];
            const creatorUser = await getUser({
                userId: creator_id,
                apiKey: session.user.apikey,
            });
            recipientUsers = [creatorUser as WriUser];
        }

        if (collaborator_id) {
            recipientIds = recipientIds.concat(collaborator_id);
            const collaboratorUsers = await Promise.all(
                collaborator_id.map(async (id) => {
                    return await getUser({
                        userId: id,
                        apiKey: session.user.apikey,
                    });
                })
            );

            const collaboratorUsersw = collaboratorUsers as WriUser[];

            if (recipientUsers) {
                recipientUsers = recipientUsers.concat(collaboratorUsersw);
            } else {
                recipientUsers = collaboratorUsersw;
            }
        }

        const dataset = await getDatasetDetails({
            id: dataset_id,
            session: session,
        });

        if (recipientIds.length > 0) {
            const titleNotification = title.split(' ').join('nbsp;');
            const notificationPromises = recipientIds.map((recipientId) => {
                return createNotification(
                    recipientId,
                    session.user.id,
                    `issue_${action}_${titleNotification}`,
                    'dataset',
                    dataset_id,
                    true
                );
            });

            await Promise.all(notificationPromises);

            if (recipientUsers) {
                await Promise.all(
                    recipientUsers
                        .filter((user) => user.email)
                        .map(async (user) => {
                            const subject = `Issue ${action} on Dataset ${dataset.title}`;
                            const body = `<p>Hi ${user.name ?? user.display_name ?? 'There'}</p>
                        <p>There has been an issue ${action} on the Dataset ${dataset.title}.</p>`;
                            const email = user.email!;
                            return await sendEmail(email, subject, body);
                        })
                );
            }
        }
    } catch (error) {
        console.error(error);
        throw Error('Error in sending issue /comment notification');
    }
}

export async function getResourceViews({ id, session }: { id: string; session: Session | null }) {
    const headers = {
        'Content-Type': 'application/json',
    } as any;

    if (session) {
        headers.Authorization = session.user.apikey;
    }

    const url = `${env.CKAN_URL}/api/action/resource_view_list?id=${id}`;
    const viewsRes = await fetch(url, { headers });

    const views: CkanResponse<View[]> = await viewsRes.json();

    if (!views.success && views.error) {
        if (views.error.message) throw Error(views.error.message);
        throw Error(JSON.stringify(views.error));
    }

    return views.result;
}

export async function getResourceView({ id, session }: { id: string; session: Session | null }) {
    const headers = {
        'Content-Type': 'application/json',
    } as any;

    if (session) {
        headers.Authorization = session.user.apikey;
    }

    const viewsRes = await fetch(`${env.CKAN_URL}/api/action/resource_view_show?id=${id}`, {
        headers,
    });
    const views: CkanResponse<View> = await viewsRes.json();

    if (!views.success && views.error) {
        if (views.error.message) throw Error(views.error.message);
        throw Error(JSON.stringify(views.error));
    }

    return views.result;
}

export async function createResourceView({
    view,
    session,
}: {
    view: CreateViewFormSchema;
    session: Session | null;
}) {
    const headers = {
        'Content-Type': 'application/json',
    } as any;

    if (session) {
        headers.Authorization = session.user.apikey;
    }

    const viewsRes = await fetch(`${env.CKAN_URL}/api/action/resource_view_create`, {
        method: 'POST',
        headers,
        body: JSON.stringify(view),
    });
    const views: CkanResponse<View[]> = await viewsRes.json();

    if (!views.success && views.error) {
        if (views.error.message) throw Error(views.error.message);
        throw Error(JSON.stringify(views.error));
    }

    return views.result;
}

export async function updateResourceView({
    view,
    session,
}: {
    view: EditViewFormSchema;
    session: Session | null;
}) {
    const headers = {
        'Content-Type': 'application/json',
    } as any;

    if (session) {
        headers.Authorization = session.user.apikey;
    }

    const viewsRes = await fetch(`${env.CKAN_URL}/api/action/resource_view_update`, {
        method: 'POST',
        headers,
        body: JSON.stringify(view),
    });
    const views: CkanResponse<View[]> = await viewsRes.json();

    if (!views.success && views.error) {
        if (views.error.message) throw Error(views.error.message);
        throw Error(JSON.stringify(views.error));
    }

    return views.result;
}

export async function deleteResourceView({ id, session }: { id: string; session: Session | null }) {
    const headers = {
        'Content-Type': 'application/json',
    } as any;

    if (session) {
        headers.Authorization = session.user.apikey;
    }

    const viewsRes = await fetch(`${env.CKAN_URL}/api/action/resource_view_delete`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ id }),
    });
    const views: CkanResponse<View[]> = await viewsRes.json();

    if (!views.success && views.error) {
        if (views.error.message) throw Error(views.error.message);
        throw Error(JSON.stringify(views.error));
    }

    return views.result;
}

export async function sendGroupNotification({
    owner_org,
    creator_id,
    collaborator_id,
    dataset_id,
    session,
    action,
}: {
    owner_org: string | null;
    creator_id: string | null;
    collaborator_id: string[] | null;
    dataset_id: string;
    session: Session;
    action: string;
}) {
    try {
        let recipientIds: string[] = [];
        let recipientUsers: WriUser[] | null = null;
        if (owner_org) {
            recipientUsers = (await getRecipient({
                owner_org: owner_org,
            }))!;
            recipientIds = recipientUsers.map((user) => user.id!);
        }
        if (!recipientUsers?.some((x) => x.id === creator_id) && creator_id) {
            recipientIds = recipientIds.concat([creator_id]);
            const creatorUser = await getUser({
                userId: creator_id,
                apiKey: session.user.apikey,
            });

            if (recipientUsers) {
                recipientUsers = recipientUsers.concat([creatorUser as WriUser]);
            } else {
                recipientUsers = [creatorUser as WriUser];
            }
        }

        if (collaborator_id) {
            recipientIds = recipientIds.concat(collaborator_id);
            const collaboratorUsers = await Promise.all(
                collaborator_id.map(async (id) => {
                    return await getUser({
                        userId: id,
                        apiKey: session.user.apikey,
                    });
                })
            );

            const collaboratorUsersw = collaboratorUsers as WriUser[];

            if (recipientUsers) {
                recipientUsers = recipientUsers.concat(collaboratorUsersw);
            } else {
                recipientUsers = collaboratorUsersw;
            }
        }

        // get all admin users
        let allUsers = await getAllUsers({ apiKey: env.SYS_ADMIN_API_KEY });
        allUsers = allUsers.filter(
            (x) => !recipientUsers?.find((s) => s.id === x.id) && x.sysadmin
        );
        const allUserIds = allUsers.map((x) => x.id) as string[];
        recipientIds = recipientIds.concat(allUserIds);
        if (recipientUsers) {
            recipientUsers = recipientUsers.concat(allUsers);
        } else {
            recipientUsers = allUsers;
        }

        const dataset = await getDatasetDetails({
            id: dataset_id,
            session: session,
        });

        if (recipientIds.length > 0) {
            const notificationPromises = recipientIds.map((recipientId) => {
                return createNotification(
                    recipientId,
                    session.user.id,
                    action,
                    'dataset',
                    dataset_id,
                    true
                );
            });

            await Promise.all(notificationPromises);

            if (recipientUsers) {
                await Promise.all(
                    recipientUsers
                        .filter((user) => user.email)
                        .map(async (user) => {
                            const mainAction = action.split('_')[0];
                            const subject = `Approval status on Dataset ${dataset.title}`;
                            const body = `<p>Hi ${user.name ?? user.display_name ?? 'There'}</p>
                        <p>The approval status for the Dataset <a href="${
                            env.NEXTAUTH_URL
                        }/datasets/${dataset.name}">${
                            dataset.title
                        }</a> is now <b><strong>${mainAction}</strong><b></p>`;
                            const email = user.email!;
                            return await sendEmail(email, subject, body);
                        })
                );
            }
        }
    } catch (error) {
        console.error(error);
        throw Error('Error in sending issue/comment notification');
    }
}

export async function getDatasetViews({ rwDatasetId }: { rwDatasetId: string }) {
    const viewsRes = await fetch(`https://api.resourcewatch.org/v1/dataset/${rwDatasetId}/widget`, {
        method: 'GET',
        headers: {
            Authorization: `Bearer ${env.RW_API_KEY}`,
            'Content-Type': 'application/json',
        },
    });
    const result = await viewsRes.json();
    return result.data.map((d: any) => ({
        id: d.id,
        ...d.attributes.widgetConfig,
    })) as View[];
}

export async function getDatasetView({ id }: { id: string }) {
    const viewsRes = await fetch(`https://api.resourcewatch.org/v1/widget/${id}`, {
        method: 'GET',
        headers: {
            Authorization: `Bearer ${env.RW_API_KEY}`,
            'Content-Type': 'application/json',
        },
    });
    const result = await viewsRes.json();
    return {
        id: result.data.id,
        ...result.data.attributes.widgetConfig,
    };
}

export async function patchDataset({
    dataset,
    session,
}: {
    dataset: Partial<WriDataset>;
    session: Session;
}) {
    const datasetRes = await fetch(`${env.CKAN_URL}/api/action/old_package_patch`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            Authorization: `${session.user.apikey}`,
        },
        body: JSON.stringify(dataset),
    });

    const datasetObj: CkanResponse<WriDataset> = await datasetRes.json();
    if (!datasetObj.success && datasetObj.error) {
        if (datasetObj.error.message) throw Error(datasetObj.error.message);
        throw Error(JSON.stringify(datasetObj.error));
    }
    return datasetObj;
}

export async function updateDatasetHasChartsFlag({
    ckanDatasetId,
    session,
}: {
    ckanDatasetId: string;
    session: Session;
}) {
    const ckanDataset = await getOneDataset(ckanDatasetId, session);
    const ckanViews = ckanDataset.resources?.map((r) => r._views).flat() ?? [];
    const ckanHasChartViews = ckanViews.some((v) => v?.config_obj?.type == 'chart');
    let hasChartViews = ckanHasChartViews;

    if (ckanDataset?.rw_id) {
        const rwDatasetViews = await getDatasetViews({
            rwDatasetId: ckanDataset.rw_id,
        });
        const rwHasChartViews = rwDatasetViews.some((v) => v?.config_obj?.type == 'chart');

        hasChartViews = hasChartViews || rwHasChartViews;
    }

    await patchDataset({
        session,
        dataset: {
            id: ckanDatasetId,
            has_chart_views: hasChartViews,
            visibility_type: ckanDataset.visibility_type,
        },
    });
}

export async function createDatasetView(input: CreateViewFormSchema) {
    const createRes = await fetch(
        `https://api.resourcewatch.org/v1/dataset/${input.resource_id}/widget`,
        {
            method: 'POST',
            headers: {
                Authorization: `Bearer ${env.RW_API_KEY}`,
                'Content-Type': 'application/json',
            },
            // TODO: should application be the same as on the dataset metadata?
            body: JSON.stringify({
                name: input.title,
                application: ['rw'],
                widgetConfig: input,
            }),
        }
    );
    const result = await createRes.json();
    return result;
}

export async function editDatasetView(input: EditViewFormSchema) {
    const createRes = await fetch(
        `https://api.resourcewatch.org/v1/dataset/${input.resource_id}/widget/${input.id}`,
        {
            method: 'PATCH',
            headers: {
                Authorization: `Bearer ${env.RW_API_KEY}`,
                'Content-Type': 'application/json',
            },
            // TODO: should application be the same as on the dataset metadata?
            body: JSON.stringify({
                name: input.title,
                application: ['rw'],
                widgetConfig: input,
            }),
        }
    );
    const result = await createRes.json();
    return result;
}

export async function deleteDatasetView(datasetId: string, id: string) {
    const createRes = await fetch(
        `https://api.resourcewatch.org/v1/dataset/${datasetId}/widget/${id}`,
        {
            method: 'DELETE',
            headers: {
                Authorization: `Bearer ${env.RW_API_KEY}`,
                'Content-Type': 'application/json',
            },
        }
    );
    const result = await createRes.json();
    return result;
}

async function reserveReviewedApproval(
    datasetId: string,
    session: Session,
    pendingLastModified: string | null,
    pendingRowPresent: boolean,
) {
    const response = await fetch(`${env.CKAN_URL}/api/3/action/reserve_pending_approval`, {
        method: 'POST',
        headers: {
            Authorization: session.user.apikey,
            'Content-Type': 'application/json',
        },
        body: JSON.stringify({
            dataset_id: datasetId,
            pending_last_modified: pendingLastModified,
            pending_row_present: pendingRowPresent,
        }),
    });
    const data = (await response.json()) as CkanResponse<{ token: string }>;
    if (!data.success && data.error) {
        throw Error(JSON.stringify(data.error).concat('reserve_pending_approval'));
    }
    if (!data.result?.token) {
        throw Error('reserve_pending_approval did not return a token');
    }
    return data.result.token;
}

async function approvalCommitted(
    datasetId: string,
    session: Session,
    createdRwDatasetId: string | null,
    createdLayers: ResourceFormType[],
    pendingRowPresent: boolean,
    pendingLastModified: string | null,
): Promise<boolean | null> {
    // True when this approval's commit is visible, false when it is not, and
    // null when a lost response leaves the outcome unread. Compensation must
    // not delete Resource Watch objects on null.
    try {
        if (pendingRowPresent) {
            const pendingRes = await fetch(
                `${env.CKAN_URL}/api/3/action/pending_dataset_show?package_id=${datasetId}`,
                {
                    headers: {
                        Authorization: session.user.apikey,
                        'Content-Type': 'application/json',
                    },
                },
            );
            const pending = (await pendingRes.json()) as CkanResponse<PendingDataset>;
            if (
                pending.success &&
                pending.result?.package_data &&
                Object.keys(pending.result.package_data).length > 0
            ) {
                if (
                    pendingLastModified &&
                    pending.result.last_modified !== pendingLastModified
                ) {
                    return null;
                }
                return false;
            }
            const pendingError = JSON.stringify(pending.error ?? '').toLowerCase();
            if (pendingError.includes('not found')) return true;
            return null;
        }

        const shown = await getOneDataset(datasetId, session);
        const referenced = new Set<string>();
        if (shown.rw_id) referenced.add(shown.rw_id);
        for (const resource of shown.resources ?? []) {
            if (resource.url) referenced.add(resource.url);
            if (resource.rw_id) referenced.add(resource.rw_id);
            if (resource.id) referenced.add(resource.id);
        }
        const createdRefs = [
            createdRwDatasetId,
            ...createdLayers.flatMap((layer) => [layer.url, layer.rw_id, layer.id]),
        ].filter((value): value is string => Boolean(value));
        if (createdRefs.length === 0) return null;
        return createdRefs.some((value) => referenced.has(value));
    } catch (readError) {
        console.error(readError);
        return null;
    }
}

async function releaseReviewedApproval(
    datasetId: string,
    session: Session,
    reservationToken: string,
) {
    const response = await fetch(`${env.CKAN_URL}/api/3/action/release_pending_approval`, {
        method: 'POST',
        headers: {
            Authorization: session.user.apikey,
            'Content-Type': 'application/json',
        },
        body: JSON.stringify({
            dataset_id: datasetId,
            approval_reservation_token: reservationToken,
        }),
    });
    const data = (await response.json()) as CkanResponse<null>;
    if (!data.success && data.error) {
        console.error(data.error);
    }
}

export async function approvePendingDataset(datasetId: string, session: Session) {
    const response = await fetch(
        `${env.CKAN_URL}/api/3/action/pending_dataset_show?package_id=${datasetId}`,
        {
            headers: {
                Authorization: session.user.apikey,
                'Content-Type': 'application/json',
            },
        }
    );
    const data = (await response.json()) as CkanResponse<PendingDataset>;
    if (!data.success && data.error)
        throw Error(JSON.stringify(data.error).concat('pending_dataset_show'));

    // The row this approval read. A save that lands before the update changes
    // last_modified, and the update then refuses to apply this older copy.
    let pendingLastModified: string | null = null;
    let pendingRowPresent = false;
    let submittedDataset: WriDataset;
    if (data.result && Object.keys(data.result.package_data).length > 0) {
        pendingLastModified = data.result.last_modified;
        pendingRowPresent = true;
        submittedDataset = data.result.package_data;
        submittedDataset.approval_status = 'approved';
        submittedDataset.draft = false;
        submittedDataset.is_approved = true;
    } else {
        // fetch dataset from package_show
        const datasetRes = await fetch(`${env.CKAN_URL}/api/action/package_show?id=${datasetId}`, {
            headers: {
                Authorization: session.user.apikey,
                'Content-Type': 'application/json',
            },
        });
        const dataset = (await datasetRes.json()) as CkanResponse<WriDataset>;
        if (!dataset.success && dataset.error)
            throw Error(JSON.stringify(dataset.error).concat('package_show'));
        submittedDataset = dataset.result;
        submittedDataset.approval_status = 'approved';
        submittedDataset.draft = false;
        submittedDataset.is_approved = true;
    }

    // fix datastore not working for initial csv
    const initialdataset = await getOneDataset(datasetId, session);
    // old_package_update writes whatever id is in this body. A legacy pending
    // row, or one created directly, can name a different dataset. Reject that
    // before layers are created, and approve the dataset that was reviewed.
    const payloadId = submittedDataset.id;
    const targetsReviewedDataset =
        payloadId === initialdataset.id ||
        payloadId === initialdataset.name ||
        payloadId === datasetId;
    if (!payloadId || !targetsReviewedDataset) {
        throw Error('package_data id must match the dataset being updated');
    }
    submittedDataset.id = initialdataset.id;
    // Reject a newer pending row before creating or editing Resource Watch
    // layers. The reservation also stops a save from landing during those calls.
    const reservationToken = await reserveReviewedApproval(
        datasetId,
        session,
        pendingLastModified,
        pendingRowPresent,
    );
    let createdRwDatasetId: string | null = null;
    const createdLayers: ResourceFormType[] = [];
    let dataset: CkanResponse<WriDataset>;
    let approvalRequestSent = false;
    let approvalRequestFinished = false;
    try {
    const InitialresourcesWithoutLayer = initialdataset.resources.filter(
        (r) => !r.layerObj && !r.layerObjRaw
    );
    const resourcesWithoutLayer = submittedDataset.resources
        .filter((r) => !r.layerObj && !r.layerObjRaw)
        .map((r) => {
            const defaultResource = InitialresourcesWithoutLayer.find((x) => x.id === r.id);
            if (defaultResource) {
                return {
                    ...r,
                    datastore_active: defaultResource.datastore_active,
                    hash: defaultResource.hash,
                    total_record_count: defaultResource.total_record_count,
                    size: defaultResource.size,
                };
            } else {
                return r;
            }
        });

    let rw_id = submittedDataset.rw_id ?? null;
    const isLayer = submittedDataset.resources.some((x) => x.format === 'Layer');

    const layerFilter = submittedDataset.resources.filter((x) => x.connectorUrl);
    const layer = layerFilter[0]!;

    if (!submittedDataset.rw_id && isLayer && layer) {
        const rwDataset = {
            title: submittedDataset.title! ?? '',
            connectorType: layer.connectorType!,
            connectorUrl: layer.connectorUrl!,
            provider: layer.provider!,
            tableName: layer.tableName!,
        };
        const datasetRw = await createDatasetRw(rwDataset as DatasetFormType);
        rw_id = datasetRw.data.id;
        createdRwDatasetId = rw_id;
    }

    const hasLayersToEdit = submittedDataset.resources.some((l) => l.rw_id && l.url);
    const resourcesToEditLayer = hasLayersToEdit
        ? await Promise.all(
              submittedDataset.resources
                  .filter(
                      (r) =>
                          (r.layerObj || r.layerObjRaw) &&
                          r.rw_id &&
                          r.url?.startsWith('https://api.resourcewatch.org')
                  )
                  .map(async (r) => {
                      const rr = r as ResourceFormType;
                      if (r.layerObj) {
                          const layerForm = convertLayerObjToForm(r.layerObj);

                          rr.layerObj = layerForm;
                          return await editLayerRw(rr);
                      }
                      const rawLayerForm = getRawObjFromApiSpec(r.layerObjRaw!);
                      rr.layerObjRaw = rawLayerForm;
                      return await editLayerRw(rr);
                  })
          )
        : [];

    const resourcesToCreateLayer =
        rw_id !== null
            ? await Promise.allSettled(
                  submittedDataset.resources
                      .filter(
                          (r) =>
                              (r.layerObj || r.layerObjRaw) &&
                              !r.url?.startsWith('https://api.resourcewatch.org')
                      )
                      .map(async (r) => {
                          const rr = r as ResourceFormType;
                          if (r.layerObj) {
                              const layerForm = convertLayerObjToForm(r.layerObj);

                              rr.layerObj = layerForm;
                              return await createLayerRw(rr, rw_id ?? '');
                          }
                          const rawLayerForm = getRawObjFromApiSpec(r.layerObjRaw!);
                          rr.layerObjRaw = rawLayerForm;
                          return await createLayerRw(rr, rw_id ?? '');
                      })
              )
            : [];

    // if there is some error, when creating layer, delete all layers and throw
    if (resourcesToCreateLayer.some((x) => x.status === 'rejected')) {
        const fulfilled = resourcesToCreateLayer.filter(assertFullfilled).map((lp) => lp.value);
        await Promise.all(fulfilled.map(async (l) => await deleteLayerRw(l)));
        const errorString = resourcesToCreateLayer.reduce((acc, cur) => {
            if (cur.status === 'rejected') {
                return acc + ' - ' + cur.reason;
            }
            return acc;
        }, '');
        throw Error(errorString);
    }

    // filter fulfillped promises so typescript doesnt complain
    const fulfilledLayers = resourcesToCreateLayer.filter(assertFullfilled).map((lp) => lp.value);
    createdLayers.push(...fulfilledLayers);
    const resources = [
        ...resourcesWithoutLayer,
        ...fulfilledLayers,
        ...resourcesToEditLayer,
    ];

    submittedDataset.rw_id = rw_id!;

    submittedDataset.resources = resources.map((resource) => {
        const schema = resource.schema as Resource['schema'];
        return {
            ...resource,
            format: resource.format ?? '',
            id: resource.id,
            new: false,
            layerObjRaw: null,
            layerObj: null,
            url_type: resource.type,
            schema: resource.schema
                ? {
                      value: schema?.value,
                  }
                : '{}',
            url: resource.url ?? resource.name,
        };
    }) as Resource[];

    approvalRequestSent = true;
    const datasetRes = await fetch(`${env.CKAN_URL}/api/action/old_package_update`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            Authorization: `${session.user.apikey}`,
        },
        // The dataset is often already approved. This marker is what tells
        // the action the call itself is the approval, so a resource edit of
        // that same status does not advance the approval revision.
        body: JSON.stringify({
            ...submittedDataset,
            advance_approval_revision: true,
            pending_last_modified: pendingLastModified,
            pending_row_present: pendingRowPresent,
            approval_reservation_token: reservationToken,
        }),
    });
    dataset = (await datasetRes.json()) as CkanResponse<WriDataset>;
    approvalRequestFinished = true;
    if (!dataset.success && dataset.error) {
        if (dataset.error.message)
            throw Error(JSON.stringify(dataset.error).concat('old_package_update'));
        throw Error(JSON.stringify(dataset.error).concat('old_package_update'));
    }
    } catch (error) {
        const outcome = approvalRequestSent
            ? await approvalCommitted(
                  datasetId,
                  session,
                  createdRwDatasetId,
                  createdLayers,
                  pendingRowPresent,
                  pendingLastModified,
              )
            : false;
        // The update was not sent, or CKAN finished and the commit is absent.
        // A lost response stays unknown until a read shows the commit, and
        // those Resource Watch objects stay in place.
        const deleteCreated =
            !approvalRequestSent || (approvalRequestFinished && outcome === false);
        if (deleteCreated) {
            await Promise.all(
                createdLayers.map(async (layer) => {
                    try {
                        await deleteLayerRw(layer);
                    } catch (cleanupError) {
                        console.error(cleanupError);
                    }
                }),
            );
            if (createdRwDatasetId) {
                try {
                    await deleteDatasetRw(createdRwDatasetId);
                } catch (cleanupError) {
                    console.error(cleanupError);
                }
            }
        }
        if (!approvalRequestSent || approvalRequestFinished || outcome === true) {
            await releaseReviewedApproval(datasetId, session, reservationToken);
        }
        throw error;
    }

    // get and close all dataset issues
    const issuesRes = await fetch(
        `${env.CKAN_URL}/api/action/issue_search?dataset_id=${dataset.result.id}`,
        {
            headers: {
                'Content-Type': 'application/json',
                Authorization: `${session.user.apikey}`,
            },
        }
    );
    const issues: CkanResponse<{ count: number; results: Issue[] }> = await issuesRes.json();
    if (!issues.success && issues.error) {
        if (issues.error.message) throw Error(issues.error.message);
        throw Error(JSON.stringify(issues.error));
    }

    // ckanext-issues requires a description when transitioning to closed.
    await Promise.all(
        issues.result.results
            .filter((issue) => issue.status !== 'closed')
            .map(async (issue) => {
                const inputData = {
                    issue_number: issue.number,
                    dataset_id: dataset.result.id,
                    status: 'closed',
                    description: issue.description || 'Closed automatically on dataset approval',
                };
                const response = await fetch(`${env.CKAN_URL}/api/3/action/issue_update`, {
                    method: 'POST',
                    body: JSON.stringify(inputData),
                    headers: {
                        Authorization: session.user.apikey,
                        'Content-Type': 'application/json',
                    },
                });

                const data = (await response.json()) as CkanResponse<null>;
                if (!data.success && data.error) throw Error(data.error.message);
                return issue;
            })
    );

    if (!['private', 'draft'].includes(dataset.result.visibility_type)) {
        // send notification to user
        try {
            // get dataset collaborators id
            const collab = await fetchDatasetCollabIds(dataset.result.id, session.user.apikey);
            await sendGroupNotification({
                owner_org: dataset.result.owner_org ? dataset.result.owner_org : null,
                creator_id: dataset.result.creator_user_id,
                collaborator_id: collab,
                dataset_id: dataset.result.id,
                session: session,
                action: 'approved_dataset',
            });
        } catch (error) {
            console.error(error);
            //throw Error('Error in sending issue /comment notification')
        }
    }

    // The update already deleted the row it applied. Passing the timestamp
    // it read means a save that landed after that update is not deleted.
    const deleteResponse = await fetch(`${env.CKAN_URL}/api/3/action/pending_dataset_delete`, {
        method: 'POST',
        body: JSON.stringify({
            package_id: datasetId,
            last_modified: pendingLastModified,
            pending_row_present: pendingRowPresent,
        }),
        headers: {
            Authorization: `${env.SYS_ADMIN_API_KEY}`,
            'Content-Type': 'application/json',
        },
    });

    const deleteData = (await deleteResponse.json()) as CkanResponse<null>;

    if (!deleteData.success && deleteData.error)
        throw Error(JSON.stringify(deleteData.error).concat('pending_delete'));
    return dataset.result;
}

const datasetFields = [
    'applications',
    'approval_status',
    'authors',
    'citation',
    'doi',
    'creator_user_id',
    'draft',
    'featured_dataset',
    'has_chart_views',
    'id',
    'isopen',
    'license_id',
    'license_title',
    'license_type_id',
    'language',
    'maintainers',
    'metadata_created',
    'metadata_modified',
    'name',
    'num_resources',
    'num_tags',
    'organization',
    'owner_org',
    'private',
    'project',
    'dataset_type_info',
    'dataset_format_info',
    'rw_dataset',
    'rw_id',
    'short_description',
    'state',
    'technical_notes',
    'title',
    'type',
    'update_frequency',
    'url',
    'version',
    'visibility_type',
    'wri_data',
    'groups',
    'resources',
    'tags',
    'relationships_as_subject',
    'relationships_as_object',
    'notes',
    'open_in',
    'extras',
    'temporal_coverage_start',
    'temporal_coverage_end',
    'topics',
    'citation',
    'notes',
    'featured_dataset',
    'featured_image',
    'function',
    'restrictions',
    'reason_for_adding',
    'learn_more',
    'additional_reading',
    'spatial',
    'spatial_address',
    'spatial_type',
    'methodology',
    'usecases',
    'cautions',
    'function',
    'release_notes',
    'release_notes_items',
];

export function filterDatasetFields(dataset: any) {
    const filteredDataset: any = {};
    for (const field of datasetFields) {
        if (field in dataset) {
            filteredDataset[field] = dataset[field];
        }
    }
    return filteredDataset;
}
export async function fetchDatasetCollabIds(datasetId: string, userApiKey: string) {
    const res = await fetch(
        `${env.CKAN_URL}/api/3/action/package_collaborator_list?id=${datasetId}`,
        {
            headers: {
                'Content-Type': 'application/json',
                Authorization: `${userApiKey ?? ''}`,
            },
        }
    );
    const collaborators = (await res.json()) as CkanResponse<Collaborator[]>;
    if (!collaborators.success && collaborators.error) {
        if (res.status === 403)
            throw new TRPCError({
                code: 'FORBIDDEN',
                message: 'You are not authorized to perform this action',
            });
        if (collaborators.error.message)
            throw new TRPCError({
                code: 'BAD_REQUEST',
                message: collaborators.error.message,
            });
        throw new TRPCError({
            code: 'BAD_REQUEST',
            message: JSON.stringify(collaborators.error),
        });
    }

    return collaborators.result.map((collaborator) => collaborator.user_id);
}

export async function getDatasetReleaseNotes({
    id,
    apiKey,
}: {
    id: string;
    apiKey?: string;
}) {
    const url = `${env.CKAN_URL}/api/3/action/dataset_release_notes?id=${id}`;
    const headers: Record<string, string> = {
        'Content-Type': 'application/json',
    };
    if (apiKey) {
        headers.Authorization = apiKey;
    }
    const response = await fetch(url, { headers });

    const releaseNotes: CkanResponse<{ release_notes: string; date: string }[]> =
        await response.json();

    return releaseNotes.result;
}

export async function generateDataSiteMap() {
    const packagedetails = await getAllDatasetFq({
        apiKey: '',
        fq: `is_approved:true`,
        query: { search: '', page: { start: 0, rows: 100000 } },
    });

    const getAllOrg = await getAllOrganizations({ apiKey: '' });
    const orgs = getAllOrg.map((org) => {
        return {
            loc: `${env.NEXTAUTH_URL}/teams/${org.name}`,
            lastmod: new Date().toISOString(),
        };
    });

    const getGroups = (await getUserGroups({ apiKey: '', userId: '' }))!;
    const groups = getGroups.map((group) => {
        return {
            loc: `${env.NEXTAUTH_URL}/topics/${group.name}`,
            lastmod: new Date().toISOString(),
        };
    });

    const sitemap = packagedetails.datasets.map((dataset) => {
        return {
            loc: `${env.NEXTAUTH_URL}/datasets/${dataset.name}`,
            lastmod: new Date().toISOString(),
        };
    });
    const general = [
        {
            loc: `${env.NEXTAUTH_URL}`,
            lastmod: new Date().toISOString(),
        },
        {
            loc: `${env.NEXTAUTH_URL}/topics`,
            lastmod: new Date().toISOString(),
        },
        {
            loc: `${env.NEXTAUTH_URL}/teams`,
            lastmod: new Date().toISOString(),
        },
        ...groups,
        ...orgs,
    ];
    sitemap.push(...general);
    return sitemap;
}

export function advance_search_query(filters: Filter[]) {
    const keys = [...new Set(filters.map((f) => f.key))].filter((key) => key != 'search');

    const fq: any = {};
    let extLocationQ = '';
    let extAddressQ = '';

    keys.forEach((key) => {
        let keyFq;

        const keyFilters = filters.filter((f) => f.key == key);
        if (key == 'temporal_coverage_start') {
            if (keyFilters.length > 0) {
                const temporalCoverageStart = keyFilters[0];
                const temporalCoverageEnd = filters.find(
                    (f) => f.key == 'temporal_coverage_end'
                )?.value;

                keyFq = `[${temporalCoverageStart?.value} TO *]`;

                if (temporalCoverageEnd) {
                    keyFq = `[* TO ${temporalCoverageEnd}]`;
                }
            }
        } else if (key == 'temporal_coverage_end') {
            if (keyFilters.length > 0) {
                const temporalCoverageEnd = keyFilters[0];
                const temporalCoverageStart = filters.find(
                    (f) => f.key == 'temporal_coverage_start'
                )?.value;

                keyFq = `[* TO ${temporalCoverageEnd?.value}]`;

                if (temporalCoverageStart) {
                    keyFq = `[${temporalCoverageStart} TO *]`;
                }
            }
        } else if (key === 'metadata_modified_since' || key === 'metadata_modified_before') {
            const metadataModifiedSinceFilter = filters.find(
                (f) => f.key === 'metadata_modified_since'
            );
            const metadataModifiedSince = metadataModifiedSinceFilter
                ? metadataModifiedSinceFilter.value + 'T00:00:00Z'
                : '*';

            const metadataModifiedBeforeFilter = filters.find(
                (f) => f.key === 'metadata_modified_before'
            );
            const metadataModifiedBefore = metadataModifiedBeforeFilter
                ? metadataModifiedBeforeFilter.value + 'T23:59:59Z'
                : '*';

            fq.metadata_modified = `[${metadataModifiedSince} TO ${metadataModifiedBefore}]`;
        } else if (key == 'spatial') {
            const coordinates = keyFilters[0]?.value;
            const address = keyFilters[0]?.label;

            // @ts-ignore
            if (coordinates) extLocationQ = coordinates.reverse().join(',');
            if (address) extAddressQ = address;
        } else {
            keyFq = keyFilters
                .flatMap((kf) => kf.variants ?? [kf.value])
                .map((v) => `"${v}"`)
                .join(' OR ');
        }

        if (keyFq) fq[key] = keyFq;
    });

    delete fq.metadata_modified_since;
    delete fq.metadata_modified_before;
    delete fq.spatial;
    return {
        fq,
        extLocationQ,
        extAddressQ,
        search: filters.find((e) => e?.key == 'search')?.value ?? '',
    };
}

export async function getTokenList(session: Session) {
    const response = await fetch(`${env.CKAN_URL}/api/3/action/api_token_list`, {
        method: 'POST',
        body: JSON.stringify({ user_id: session.user.id }),
        headers: {
            Authorization: session.user.apikey,
            'Content-Type': 'application/json',
        },
    });

    const json = await response.json();

    return json;
}
