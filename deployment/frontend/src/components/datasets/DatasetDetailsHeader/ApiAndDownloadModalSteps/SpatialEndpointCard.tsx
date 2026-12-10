import {
    Button,
    getThemedColor,
    getThemedFontSize,
    getThemedRadius,
    getThemedSpacing,
    InlineMessage,
    TabBar,
    Tag,
} from '@worldresources/wri-design-systems';
import {
    ChevronDownIcon,
    ClipboardDocumentIcon,
    ArrowTopRightOnSquareIcon,
    Squares2X2Icon,
} from '@heroicons/react/24/outline';
import dynamic from 'next/dynamic';
import { useMemo, useState } from 'react';
import { useForm } from 'react-hook-form';
import { api } from '@/utils/api';
import { type WriDataset } from '@/schema/ckan.schema';
import { type Resource } from '@/interfaces/dataset.interface';
import { formatDate } from '../download-utils';
import { getSnippetByEndpoint, type CodeTab, type EndpointItem } from './selectEndpoints.utils';
import { type LocationSearchFormType, type TileGeojson } from './SelectFilesMap';

const SelectFilesMap = dynamic(() => import('./SelectFilesMap'), { ssr: false });

export default function SpatialEndpointCard({
    dataset,
    endpoints,
    ckanBaseUrl,
    geoSpatialResources,
}: {
    dataset: WriDataset;
    endpoints: EndpointItem[];
    ckanBaseUrl: string;
    geoSpatialResources: Resource[];
}) {
    const [isMapOpen, setIsMapOpen] = useState(false);
    const [selectedMapResourceIds, setSelectedMapResourceIds] = useState<string[]>([]);
    const [selectedMapTab, setSelectedMapTab] = useState<CodeTab>('javascript');

    const formObj = useForm<LocationSearchFormType>({
        defaultValues: {
            bbox: null,
            point: null,
            location: '',
        },
    });

    const watchedBbox = formObj.watch('bbox');
    const watchedPoint = formObj.watch('point');
    const watchedLocation = formObj.watch('location');

    const geojsons = useMemo<TileGeojson[]>(() => {
        return geoSpatialResources.map((resource) => {
            const spatialGeom = (resource.spatial_geom ?? {}) as Record<string, unknown>;

            return {
                ...spatialGeom,
                address: resource.spatial_address,
                selected: selectedMapResourceIds.includes(resource.id),
                id: resource.id,
                datafile: resource,
            };
        });
    }, [geoSpatialResources, selectedMapResourceIds]);

    const showMapCard = Boolean(dataset.is_approved && geojsons.length > 0);
    const hasLocationFilter =
        Boolean(watchedLocation?.trim()) ||
        Boolean(watchedPoint && watchedPoint.length > 0) ||
        Boolean(watchedBbox && watchedBbox.length > 0);

    api.dataset.resourceLocationSearch.useQuery(
        {
            bbox: watchedBbox,
            point: watchedPoint,
            location: watchedLocation,
            package_id: dataset.name,
            is_pending: false,
        },
        {
            enabled: showMapCard && hasLocationFilter,
            onSuccess: (resources) => {
                const resultIds = (resources ?? []).map((resource) => resource.id);
                if (resultIds.length > 0) {
                    setSelectedMapResourceIds(resultIds);
                }
                formObj.reset();
            },
        }
    );

    const toggleResourceByMap = (resource: Resource) => {
        setSelectedMapResourceIds((current) =>
            current.includes(resource.id) ? [] : [resource.id]
        );
    };

    const selectedMapEndpoints = endpoints.filter(
        (endpoint) =>
            endpoint.resource != null && selectedMapResourceIds.includes(endpoint.resource.id)
    );
    // Prefer the layer endpoint for the general spatial map.
    const mapCardEndpoint =
        endpoints.find(
            (endpoint) => endpoint.resource != null && endpoint.resource.format === 'Layer'
        ) ??
        endpoints.find(
            (endpoint) =>
                endpoint.resource != null &&
                geoSpatialResources.some((r) => r.id === endpoint.resource!.id)
        );

    const mapCardDescription =
        ('function' in dataset ? (dataset as { function?: string }).function : undefined) ??
        dataset.short_description ??
        '';

    const copyEndpoint = async (url: string) => {
        await navigator.clipboard.writeText(url);
    };

    return showMapCard ? (
        <div
            style={{
                border: `1px solid ${getThemedColor('neutral', 300)}`,
                borderRadius: getThemedRadius(300),
                padding: getThemedSpacing(400),
                display: 'flex',
                flexDirection: 'column',
                gap: getThemedSpacing(400),
            }}
        >
            <div
                style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    gap: getThemedSpacing(400),
                }}
            >
                <div style={{ flex: 1 }}>
                    <div
                        style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: getThemedSpacing(200),
                            marginBottom: getThemedSpacing(100),
                            flexWrap: 'wrap',
                        }}
                    >
                        <span
                            style={{
                                fontSize: getThemedFontSize(200),
                                fontWeight: 700,
                                color: getThemedColor('secondary', 900),
                                background: getThemedColor('secondary', 200),
                                borderRadius: getThemedRadius(100),
                                padding: `2px ${getThemedSpacing(100)}`,
                            }}
                        >
                            GET
                        </span>
                        <span
                            style={{
                                fontSize: getThemedFontSize(500),
                                fontWeight: 700,
                                color: getThemedColor('neutral', 800),
                            }}
                        >
                            {(dataset.title ?? dataset.name) + ' GeoTIFF tiles'}
                        </span>
                        <Tag label="GeoTIFF tile set" variant="success" />
                    </div>
                    <p
                        style={{
                            fontSize: getThemedFontSize(400),
                            color: getThemedColor('neutral', 800),
                            marginBottom: getThemedSpacing(300),
                        }}
                    >
                        {mapCardDescription}
                    </p>
                    <div
                        style={{
                            display: 'flex',
                            gap: getThemedSpacing(300),
                            fontSize: getThemedFontSize(300),
                            color: getThemedColor('neutral', 700),
                        }}
                    >
                        <span>Created: {formatDate(dataset.metadata_modified)}</span>
                        <span>Last updated: {formatDate(dataset.metadata_modified)}</span>
                    </div>
                </div>
                <Button
                    variant="secondary"
                    size="default"
                    rightIcon={<ChevronDownIcon />}
                    onClick={() => setIsMapOpen((current) => !current)}
                >
                    {isMapOpen ? 'Hide endpoint' : 'Show endpoint'}
                </Button>
            </div>

            {isMapOpen && (
                <>
                    <div>
                        <InlineMessage
                            variant="warning"
                            size="full-width"
                            actionButtonVariant="primary"
                            label="Global Forest Watch API token required"
                            caption="A Global Forest Watch API token is required to access this endpoint. Create a free token to continue."
                            actionLabel="Create access token"
                            isButtonRight
                            onActionClick={() =>
                                window.open(
                                    'https://data-api.globalforestwatch.org/',
                                    '_blank',
                                    'noopener,noreferrer'
                                )
                            }
                        />
                    </div>

                    <SelectFilesMap
                        geojsons={geojsons}
                        formObj={formObj}
                        onToggleResource={toggleResourceByMap}
                        onClearAllTiles={() => setSelectedMapResourceIds([])}
                        emptySelectionMessage="Select at least one tile to generate an endpoint"
                        singleSelect
                    />

                    <div
                        style={{
                            display: 'flex',
                            flexDirection: 'column',
                            gap: getThemedSpacing(400),
                        }}
                    >
                        <div
                            style={{
                                fontSize: getThemedFontSize(400),
                                color: getThemedColor('neutral', 900),
                                fontWeight: 700,
                                display: 'flex',
                                alignItems: 'center',
                                gap: getThemedSpacing(200),
                            }}
                        >
                            <Squares2X2Icon width={16} height={16} />
                            {selectedMapEndpoints.length > 0
                                ? `${selectedMapEndpoints.length} ${
                                      selectedMapEndpoints.length === 1 ? 'tile' : 'tiles'
                                  } selected`
                                : 'No tiles selected'}
                        </div>
                        {selectedMapEndpoints.length === 0 && mapCardEndpoint && (
                            <div
                                style={{
                                    display: 'flex',
                                    flexDirection: 'column',
                                    gap: getThemedSpacing(200),
                                }}
                            >
                                <div
                                    style={{
                                        fontSize: getThemedFontSize(400),
                                        fontWeight: 700,
                                        color: getThemedColor('neutral', 900),
                                    }}
                                >
                                    {mapCardEndpoint.resource?.name ??
                                        mapCardEndpoint.resource?.title ??
                                        mapCardEndpoint.resource?.id ??
                                        ''}
                                </div>
                                <div
                                    style={{
                                        display: 'flex',
                                        alignItems: 'center',
                                        gap: getThemedSpacing(200),
                                    }}
                                >
                                    <div
                                        style={{
                                            flex: 1,
                                            border: `1px solid ${getThemedColor('neutral', 300)}`,
                                            borderRadius: getThemedRadius(200),
                                            background: getThemedColor('neutral', 100),
                                            padding: `${getThemedSpacing(200)} ${getThemedSpacing(300)}`,
                                            fontSize: getThemedFontSize(400),
                                            color: getThemedColor('neutral', 600),
                                            overflow: 'hidden',
                                            whiteSpace: 'nowrap',
                                            textOverflow: 'ellipsis',
                                        }}
                                    >
                                        {mapCardEndpoint.url}
                                    </div>
                                    <Button
                                        variant="secondary"
                                        size="default"
                                        leftIcon={<ClipboardDocumentIcon />}
                                        onClick={() => copyEndpoint(mapCardEndpoint.url)}
                                    >
                                        Copy
                                    </Button>
                                </div>
                                <div
                                    style={{
                                        background: getThemedColor('neutral', 200),
                                        borderRadius: getThemedRadius(300),
                                        padding: getThemedSpacing(400),
                                        fontSize: getThemedFontSize(400),
                                        color: getThemedColor('neutral', 800),
                                        lineHeight: '1.55',
                                        whiteSpace: 'pre-wrap',
                                    }}
                                >
                                    {getSnippetByEndpoint({
                                        endpoint: mapCardEndpoint,
                                        tab: selectedMapTab,
                                        ckanBaseUrl,
                                    })}
                                </div>
                            </div>
                        )}
                        {selectedMapEndpoints.length > 0 && (
                            <>
                                <TabBar
                                    variant="transparent"
                                    tabs={[
                                        {
                                            label: 'Javascript',
                                            value: 'javascript',
                                        },
                                        { label: 'Python', value: 'python' },
                                        { label: 'R', value: 'r' },
                                    ]}
                                    onTabClick={(value) => setSelectedMapTab(value as CodeTab)}
                                />

                                {selectedMapEndpoints.map((endpoint) => (
                                    <div
                                        key={endpoint.url}
                                        style={{
                                            display: 'flex',
                                            flexDirection: 'column',
                                            gap: getThemedSpacing(200),
                                        }}
                                    >
                                        <div
                                            style={{
                                                fontSize: getThemedFontSize(400),
                                                fontWeight: 700,
                                                color: getThemedColor('neutral', 900),
                                            }}
                                        >
                                            {endpoint.resource?.name ??
                                                endpoint.resource?.title ??
                                                endpoint.resource?.id ??
                                                ''}
                                        </div>
                                        <div
                                            style={{
                                                display: 'flex',
                                                alignItems: 'center',
                                                gap: getThemedSpacing(200),
                                            }}
                                        >
                                            <div
                                                style={{
                                                    flex: 1,
                                                    border: `1px solid ${getThemedColor('neutral', 300)}`,
                                                    borderRadius: getThemedRadius(200),
                                                    background: getThemedColor('neutral', 100),
                                                    padding: `${getThemedSpacing(200)} ${getThemedSpacing(300)}`,
                                                    fontSize: getThemedFontSize(400),
                                                    color: getThemedColor('neutral', 600),
                                                    overflow: 'hidden',
                                                    whiteSpace: 'nowrap',
                                                    textOverflow: 'ellipsis',
                                                }}
                                            >
                                                {endpoint.url}
                                            </div>
                                            <Button
                                                variant="secondary"
                                                size="default"
                                                leftIcon={<ClipboardDocumentIcon />}
                                                onClick={() => copyEndpoint(endpoint.url)}
                                            >
                                                Copy
                                            </Button>
                                        </div>

                                        <div
                                            style={{
                                                background: getThemedColor('neutral', 200),
                                                borderRadius: getThemedRadius(300),
                                                padding: getThemedSpacing(400),
                                                fontSize: getThemedFontSize(400),
                                                color: getThemedColor('neutral', 800),
                                                lineHeight: '1.55',
                                                whiteSpace: 'pre-wrap',
                                            }}
                                        >
                                            {getSnippetByEndpoint({
                                                endpoint,
                                                tab: selectedMapTab,
                                                ckanBaseUrl,
                                            })}
                                        </div>
                                    </div>
                                ))}

                                <div>
                                    <Button
                                        variant="secondary"
                                        size="default"
                                        rightIcon={<ArrowTopRightOnSquareIcon />}
                                        onClick={() =>
                                            window.open(
                                                'https://www.globalforestwatch.org/help/developers/guides/create-and-use-an-api-key/',
                                                '_blank'
                                            )
                                        }
                                    >
                                        Global Forest Watch API docs
                                    </Button>
                                </div>
                            </>
                        )}
                    </div>
                </>
            )}
        </div>
    ) : null;
}
