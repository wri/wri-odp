import { useMemo, useState } from 'react';
import dynamic from 'next/dynamic';
import { useForm } from 'react-hook-form';
import {
    Button,
    getThemedColor,
    getThemedFontSize,
    getThemedRadius,
    getThemedSpacing,
    InlineMessage,
    TabBar,
    TextInput,
} from '@worldresources/wri-design-systems';
import { ChevronDownIcon, ClipboardDocumentIcon } from '@heroicons/react/24/outline';
import { type Resource } from '@/interfaces/dataset.interface';
import { formatDate, tileToBbox } from '../download-utils';
import FileCard from './FileCard';
import { getTileEndpoint, getTileSnippet } from './dataApiEndpoint.utils';
import { type CodeTab } from './selectEndpoints.utils';
import { type LocationSearchFormType, type TileGeojson } from './SelectFilesMap';

const SelectFilesMap = dynamic(() => import('./SelectFilesMap'), { ssr: false });

export default function DataApiEndpointCard({
    resource,
    tiles,
    loading,
    failed,
}: {
    resource: Resource;
    tiles: string[];
    loading: boolean;
    failed: boolean;
}) {
    const [open, setOpen] = useState(false);
    const [selectedTile, setSelectedTile] = useState<string>();
    const [tab, setTab] = useState<CodeTab>('javascript');
    const formObj = useForm<LocationSearchFormType>({
        defaultValues: { bbox: null, point: null, location: '' },
    });
    const geojsons = useMemo<TileGeojson[]>(
        () =>
            tiles.map((tile, index) => {
                const bbox = tileToBbox(tile);
                return {
                    type: 'Feature',
                    id: `${resource.id}:${index}`,
                    datafile: resource,
                    name: tile.split('/').pop() ?? tile,
                    selected: selectedTile === tile,
                    geometry: bbox
                        ? {
                              type: 'Polygon',
                              coordinates: [
                                  [
                                      [bbox[0], bbox[1]],
                                      [bbox[2], bbox[1]],
                                      [bbox[2], bbox[3]],
                                      [bbox[0], bbox[3]],
                                      [bbox[0], bbox[1]],
                                  ],
                              ],
                          }
                        : null,
                };
            }),
        [resource, tiles, selectedTile]
    );
    const url = selectedTile ? getTileEndpoint(resource, selectedTile) : undefined;

    return (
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
            <FileCard
                title={resource.title ?? resource.name ?? resource.id}
                titleFontSize={getThemedFontSize(500)}
                badge="GeoTIFF tile set"
                description={resource.description ?? resource.name ?? ''}
                createdAt={formatDate(resource.created)}
                updatedAt={formatDate(resource.metadata_modified ?? resource.last_modified)}
                borderless
                rightContent={
                    <Button
                        variant="secondary"
                        size="default"
                        rightIcon={<ChevronDownIcon />}
                        onClick={() => setOpen(!open)}
                    >
                        {open ? 'Hide endpoint' : 'Show endpoint'}
                    </Button>
                }
            />
            {open && (
                <>
                    <InlineMessage
                        variant="warning"
                        size="full-width"
                        actionButtonVariant="primary"
                        label="Global Forest Watch API key required"
                        caption="A Global Forest Watch API key is required to access this endpoint."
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
                    {loading ? (
                        <p>Loading tiles…</p>
                    ) : failed || tiles.length === 0 ? (
                        <p>Tiles could not be loaded from the GFW Data API for this resource.</p>
                    ) : (
                        <>
                            <SelectFilesMap
                                geojsons={geojsons}
                                formObj={formObj}
                                onToggleResource={() => undefined}
                                onToggleTile={(geojson) => {
                                    const index = Number(geojson.id.slice(resource.id.length + 1));
                                    const tile = tiles[index];
                                    if (tile)
                                        setSelectedTile((current) =>
                                            current === tile ? undefined : tile
                                        );
                                }}
                                onClearAllTiles={() => setSelectedTile(undefined)}
                                emptySelectionMessage="Select a tile to generate an endpoint"
                                singleSelect
                            />
                            {selectedTile && !url && (
                                <p>
                                    Unable to generate an endpoint for this tile: dataset, version,
                                    or tile path is missing or invalid.
                                </p>
                            )}
                            {selectedTile && url && (
                                <>
                                    <div
                                        style={{
                                            display: 'flex',
                                            alignItems: 'center',
                                            gap: getThemedSpacing(200),
                                        }}
                                    >
                                        <div style={{ flex: 1, minWidth: 0 }} title={url}>
                                            <TextInput
                                                value={url}
                                                onChange={() => undefined}
                                                noMarginBottom
                                                disabled
                                            />
                                        </div>
                                        <Button
                                            variant="secondary"
                                            size="default"
                                            leftIcon={<ClipboardDocumentIcon />}
                                            onClick={() => navigator.clipboard.writeText(url)}
                                        >
                                            Copy
                                        </Button>
                                    </div>
                                    <TabBar
                                        variant="transparent"
                                        tabs={[
                                            { label: 'Javascript', value: 'javascript' },
                                            { label: 'Python', value: 'python' },
                                            { label: 'R', value: 'r' },
                                        ]}
                                        onTabClick={(value) => setTab(value as CodeTab)}
                                    />
                                    <pre
                                        style={{
                                            background: getThemedColor('neutral', 200),
                                            borderRadius: getThemedRadius(300),
                                            padding: getThemedSpacing(400),
                                            whiteSpace: 'pre-wrap',
                                            overflowWrap: 'anywhere',
                                        }}
                                    >
                                        {getTileSnippet(url, selectedTile, tab)}
                                    </pre>
                                </>
                            )}
                        </>
                    )}
                </>
            )}
        </div>
    );
}
