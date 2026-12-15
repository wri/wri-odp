import { describe, expect, it } from 'vitest';
import { type WriDataset } from '../src/schema/ckan.schema';
import { getMetadataRows } from '../src/components/datasets/utils/metadata';

function dataset(overrides: Partial<WriDataset> = {}): WriDataset {
    return {
        update_frequency: 'annually',
        visibility_type: 'public',
        creator_user_id: 'user-1',
        resources: [],
        release_notes: '',
        open_in: [],
        ...overrides,
    } as WriDataset;
}

function row(datasetValue: WriDataset, label: string) {
    return getMetadataRows(datasetValue).find((r) => r.label === label);
}

describe('getMetadataRows', () => {
    it('links topics to their landing page', () => {
        const topics = row(
            dataset({
                groups: [
                    {
                        name: 'water',
                        title: 'Water',
                        display_name: 'Water',
                        type: 'group',
                    },
                ] as WriDataset['groups'],
            }),
            'Topic(s):'
        );

        expect(topics?.links).toEqual([{ label: 'Water', href: '/topics/water' }]);
    });

    it('links applications to their landing page', () => {
        const applications = row(
            dataset({
                applications: [
                    {
                        name: 'sample-app',
                        title: 'Sample App',
                        display_name: 'Sample App',
                    },
                ] as WriDataset['applications'],
            }),
            'Application:'
        );

        expect(applications?.links).toEqual([
            { label: 'Sample App', href: '/applications/sample-app' },
        ]);
    });

    it('links keywords to search results filtered by tag', () => {
        const keywords = row(
            dataset({
                tags: [{ name: 'water quality' } as NonNullable<WriDataset['tags']>[number]],
            }),
            'Keywords:'
        );

        expect(keywords?.links).toEqual([
            {
                label: 'Water Quality',
                href: {
                    pathname: '/search',
                    query: {
                        search: JSON.stringify([
                            {
                                title: 'Tags',
                                key: 'tags',
                                label: 'Water Quality',
                                value: 'water quality',
                            },
                        ]),
                    },
                },
            },
        ]);
    });

    it('links authors to pre-filled search results', () => {
        const authors = row(
            dataset({ authors: [{ name: 'WRI Research Team', email: '' }] }),
            'Authors:'
        );

        expect(authors?.links).toEqual([
            {
                label: 'WRI Research Team',
                href: {
                    pathname: '/search',
                    query: {
                        search: JSON.stringify([
                            {
                                title: 'Search',
                                key: 'search',
                                label: 'WRI Research Team',
                                value: 'WRI Research Team',
                            },
                        ]),
                    },
                },
            },
        ]);
    });

    it('links project to search results filtered by project', () => {
        const project = row(dataset({ project: 'Climate Initiative' }), 'Project:');

        expect(project?.links).toEqual([
            {
                label: 'Climate Initiative',
                href: {
                    pathname: '/search',
                    query: {
                        search: JSON.stringify([
                            {
                                title: 'Project',
                                key: 'project',
                                label: 'Climate Initiative',
                                value: 'Climate Initiative',
                            },
                        ]),
                    },
                },
            },
        ]);
    });

    it('does not link update frequency or language', () => {
        const rows = getMetadataRows(dataset({ update_frequency: 'monthly', language: 'en' }));

        expect(rows.find((r) => r.label === 'Update frequency:')?.links).toBeUndefined();
        expect(rows.find((r) => r.label === 'Language:')?.links).toBeUndefined();
        expect(rows.find((r) => r.label === 'Update frequency:')?.values).toEqual(['Monthly']);
        expect(rows.find((r) => r.label === 'Language:')?.values).toEqual(['English']);
    });

    it('leaves rows without values empty so they are not rendered', () => {
        const rows = getMetadataRows(dataset());

        expect(rows.find((r) => r.label === 'Topic(s):')?.values).toEqual([]);
        expect(rows.find((r) => r.label === 'Project:')).toBeUndefined();
        expect(rows.find((r) => r.label === 'Update frequency:')?.values).toEqual(['Annually']);
    });
});
