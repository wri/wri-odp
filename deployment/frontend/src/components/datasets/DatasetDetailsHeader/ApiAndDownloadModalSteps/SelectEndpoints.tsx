import {
    Button,
    getThemedColor,
    getThemedFontSize,
    getThemedSpacing,
} from '@worldresources/wri-design-systems';
import { Fragment, useMemo, useState } from 'react';
import { env } from '@/env.mjs';
import { type WriDataset } from '@/schema/ckan.schema';
import {
    getStoredDataApiTiles,
    isDataApiResource,
    isReferenceLayerResource,
} from '../download-utils';
import { useFields } from '@/components/data-explorer/queryHooks';
import { buildEndpoints, normalizeBaseUrl, type CodeTab } from './selectEndpoints.utils';
import DataApiEndpointCard from './DataApiEndpointCard';
import EndpointCard from './EndpointCard';
import SpatialEndpointCard from './SpatialEndpointCard';
import { useDataApiTiles } from './useDataApiTiles';

type SelectEndpointsProps = {
    dataset: WriDataset;
    onBack: () => void;
    onClose: () => void;
};

function SelectEndpoints({ dataset, onBack, onClose }: SelectEndpointsProps) {
    const [expandedByIndex, setExpandedByIndex] = useState<Record<number, boolean>>({});
    const [selectedTabByIndex, setSelectedTabByIndex] = useState<Record<number, CodeTab>>({});

    const { data } = useFields({
        id: dataset.rw_id ?? '',
        provider: dataset.provider ?? '',
    });

    const publicCkanUrl = normalizeBaseUrl(env.NEXT_PUBLIC_CKAN_URL);
    const ckanBaseUrl = `${publicCkanUrl}/api/3/action`;
    const rwBaseUrl = 'https://api.resourcewatch.org/v1';
    const dataApiResources = useMemo(
        () =>
            dataset.resources.filter(
                (resource) => isDataApiResource(resource) && !isReferenceLayerResource(resource)
            ),
        [dataset.resources]
    );
    const { tilesByResourceId, loadingResourceIds, failedResourceIds } = useDataApiTiles(
        dataApiResources,
        { includeSizes: false }
    );

    const endpoints = buildEndpoints({
        dataset,
        ckanBaseUrl,
        rwBaseUrl,
        tableName: data?.tableName,
    });

    const geoSpatialResources = useMemo(
        () =>
            dataset.resources
                .filter((resource) => !isDataApiResource(resource))
                .filter((resource) => !isReferenceLayerResource(resource))
                .filter((resource) => resource.spatial_type !== 'global')
                .filter((resource) => (resource.spatial_address ?? resource.spatial_geom) != null),
        [dataset.resources]
    );

    const showMapCard = Boolean(dataset.is_approved && geoSpatialResources.length > 0);

    return (
        <div
            style={{
                display: 'flex',
                flexDirection: 'column',
                gap: getThemedSpacing(500),
            }}
        >
            <div
                style={{
                    display: 'flex',
                    flexDirection: 'column',
                    gap: getThemedSpacing(200),
                }}
            >
                <h1
                    style={{
                        fontSize: getThemedFontSize(700),
                        fontWeight: 700,
                        color: getThemedColor('neutral', 900),
                    }}
                >
                    Select endpoints
                </h1>
                <p
                    style={{
                        fontSize: getThemedFontSize(400),
                        color: getThemedColor('neutral', 800),
                    }}
                >
                    Choose one or more API end points to connect to.
                </p>
            </div>

            {(['metadata', 'resources'] as const).map((section) => (
                <Fragment key={section}>
                    {section === 'resources' && (
                        <SpatialEndpointCard
                            dataset={dataset}
                            endpoints={endpoints}
                            ckanBaseUrl={ckanBaseUrl}
                            geoSpatialResources={geoSpatialResources}
                        />
                    )}

                    {section === 'resources' &&
                        dataApiResources.map((resource) => (
                            <DataApiEndpointCard
                                key={resource.id}
                                resource={resource}
                                tiles={
                                    tilesByResourceId[resource.id] ??
                                    getStoredDataApiTiles(resource)
                                }
                                loading={loadingResourceIds.includes(resource.id)}
                                failed={failedResourceIds.includes(resource.id)}
                            />
                        ))}

                    {endpoints
                        .filter(
                            (endpoint) =>
                                !endpoint.resource ||
                                (!isDataApiResource(endpoint.resource) &&
                                    (!showMapCard ||
                                        !geoSpatialResources.some(
                                            (r) => r.id === endpoint.resource?.id
                                        )))
                        )
                        .map((endpoint, index) => {
                            if ((index === 0) !== (section === 'metadata')) return null;
                            const isExpanded = expandedByIndex[index] ?? false;
                            const selectedTab = selectedTabByIndex[index] ?? 'javascript';

                            return (
                                <EndpointCard
                                    key={endpoint.url}
                                    dataset={dataset}
                                    endpoint={endpoint}
                                    ckanBaseUrl={ckanBaseUrl}
                                    isExpanded={isExpanded}
                                    selectedTab={selectedTab}
                                    onToggle={() =>
                                        setExpandedByIndex((current) => ({
                                            ...current,
                                            [index]: !isExpanded,
                                        }))
                                    }
                                    onTabChange={(value) =>
                                        setSelectedTabByIndex((current) => ({
                                            ...current,
                                            [index]: value,
                                        }))
                                    }
                                />
                            );
                        })}
                </Fragment>
            ))}

            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <Button variant="secondary" size="default" onClick={onBack}>
                    Back
                </Button>
                <Button variant="primary" size="default" onClick={onClose}>
                    Close
                </Button>
            </div>
        </div>
    );
}

export default SelectEndpoints;
