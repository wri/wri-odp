import { describe, expect, it, vi } from 'vitest';
import { type Resource } from '../src/interfaces/dataset.interface';
import { type WriDataset } from '../src/schema/ckan.schema';
import {
    getTileEndpoint,
    getTileSnippet,
} from '../src/components/datasets/DatasetDetailsHeader/ApiAndDownloadModalSteps/dataApiEndpoint.utils';
import {
    buildEndpoints,
    getSnippetByEndpoint,
} from '../src/components/datasets/DatasetDetailsHeader/ApiAndDownloadModalSteps/selectEndpoints.utils';
import { getJsSnippet } from '@/components/datasets-v1/sections/APIEndpoint';

vi.mock('@/components/datasets-v1/sections/APIEndpoint', () => ({
    getJsSnippet: vi.fn(),
    getPythonSnippet: vi.fn(),
    getRSnippet: vi.fn(),
}));

const tile =
    '/vsis3/gfw-data-lake/example/v20201215/raster/epsg-4326/10/40000/is/geotiff/20N_110E.tif';
const resource: Resource = {
    id: 'resource-id',
    title: 'Raster',
    type: 'data-api-dataset',
    layerObj: null,
    layerObjRaw: null,
    data_api_dataset_id: 'example',
};

describe('tile API examples', () => {
    it('uses the selected tile and the version in its path for the real GFW endpoint', () => {
        const url = getTileEndpoint(resource, tile);
        expect(url).toBe(
            'https://data-api.globalforestwatch.org/dataset/example/v20201215/download/geotiff?grid=10/40000&tile_id=20N_110E&pixel_meaning=is'
        );
        expect(
            getTileEndpoint({ ...resource, data_api_dataset_id: undefined }, tile)
        ).toBeUndefined();
    });

    describe('API endpoints', () => {
        it.each([
            ['https://data-api.globalforestwatch.org/dataset/example', true],
            ['https://DATA-API.GLOBALFORESTWATCH.ORG/dataset/example', true],
            ['https://data-api.globalforestwatch.org.example.com/', false],
            ['https://other.data-api.globalforestwatch.org/', false],
            ['https://data-api.globalforestwatch.org@example.com/', false],
            ['https://example.com/data-api.globalforestwatch.org', false],
            ['https://example.com/?host=data-api.globalforestwatch.org', false],
            ['/api/3/action/package_show?id=example', false],
        ])('identifies the GFW API host in %s', (url, isGfw) => {
            getSnippetByEndpoint({
                endpoint: { title: '', description: '', url },
                tab: 'javascript',
                ckanBaseUrl: '/api/3/action',
            });
            expect(getJsSnippet).toHaveBeenLastCalledWith(url, 'GET', '', isGfw);
        });

        it('excludes reference layers while keeping dataset metadata and data files', () => {
            const dataset: WriDataset = {
                id: 'dataset-id',
                name: 'dataset',
                num_resources: 4,
                num_tags: 0,
                temporal_coverage_start: '',
                temporal_coverage_end: '',
                update_frequency: 'not_planned',
                visibility_type: 'public',
                creator_user_id: '',
                open_in: [],
                release_notes: '',
                resources: [
                    resource,
                    { ...resource, id: 'file', title: 'File', type: 'upload' },
                    { ...resource, id: 'reference', type: 'reference-layer' },
                    {
                        ...resource,
                        id: 'legacy-reference',
                        type: 'link',
                        url_type: 'reference-layer',
                    },
                ],
            };
            const endpoints = buildEndpoints({
                dataset,
                ckanBaseUrl: 'https://ckan.example/api/3/action',
                rwBaseUrl: 'https://rw.example',
            });
            expect(endpoints.map((endpoint) => endpoint.url)).toEqual([
                'https://ckan.example/api/3/action/package_show?id=dataset',
                'https://ckan.example/api/3/action/resource_show?id=resource-id',
                'https://ckan.example/api/3/action/resource_show?id=file',
            ]);
        });
    });

    it.each(['javascript', 'python', 'r'] as const)(
        'includes the tile ID, polygon, endpoint and API key in %s',
        (tab) => {
            const url = getTileEndpoint(resource, tile)!;
            const snippet = getTileSnippet(url, tile, tab);
            expect(snippet).toContain('dataset/example/v20201215/download/geotiff');
            expect(snippet).toContain('20N_110E');
            expect(snippet).toContain('tile_id');
            expect(snippet).toContain('Polygon');
            expect(snippet).toContain('110');
            expect(snippet).toContain('120');
            expect(snippet).toContain('<GFW_API_KEY>');
            expect(snippet).toContain('x-api-key');
        }
    );

    it('does not fabricate geometry for an unrecognized tile name', () => {
        const snippet = getTileSnippet('https://example.com', '/path/unrecognized.tif', 'python');
        expect(snippet).toContain('geometry = None');
        expect(snippet).toContain('# Geometry is unavailable for this tile.');
    });

    it.each([
        ['javascript', '//'],
        ['python', '#'],
        ['r', '#'],
    ] as const)('explains the geometry in the %s script', (tab, prefix) => {
        const snippet = getTileSnippet(getTileEndpoint(resource, tile)!, tile, tab);
        expect(snippet).toContain(
            `${prefix} Tile boundaries are for reference only; the download uses the tile ID.`
        );
    });

    it('formats the geometry across lines without changing its coordinates', () => {
        const snippet = getTileSnippet(getTileEndpoint(resource, tile)!, tile, 'javascript');
        expect(snippet).toContain('"coordinates": [\n        [\n            [110, 10],');
        const geometry = JSON.parse(snippet.split('const geometry = ')[1]!.split(';\n')[0]!) as {
            coordinates: number[][][];
        };
        expect(geometry.coordinates[0]).toEqual([
            [110, 10],
            [120, 10],
            [120, 20],
            [110, 20],
            [110, 10],
        ]);
    });
});
