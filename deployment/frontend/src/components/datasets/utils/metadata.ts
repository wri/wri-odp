import { type WriDataset } from '@/schema/ckan.schema';
import { updateFrequencyLabels } from '@/utils/constants';
import { getApprovedKeywordEntries } from './keywords';
import { hasValue, toDisplay } from './text';

export type SearchFilter = {
    title: string;
    key: string;
    label: string;
    value: string;
};

export type MetadataHref = string | { pathname: string; query: { search: string } };

export type MetadataLink = {
    label: string;
    href: MetadataHref;
};

export type MetadataRowData = {
    label: string;
    values: string[];
    links?: MetadataLink[];
};

export type MetadataItem = {
    label: string;
    value: string;
    href?: MetadataHref;
};

const languageLabels: Record<string, string> = {
    en: 'English',
    fr: 'French',
    pt: 'Portuguese',
};

export function searchHref(filters: SearchFilter[]): MetadataHref {
    return {
        pathname: '/search',
        query: { search: JSON.stringify(filters) },
    };
}

export function topicHref(name: string): string {
    return `/topics/${name}`;
}

export function applicationHref(name: string): string {
    return `/applications/${name}`;
}

export function projectHref(project: string): MetadataHref {
    return searchHref([
        {
            title: 'Project',
            key: 'project',
            label: project,
            value: project,
        },
    ]);
}

export function formatUpdateFrequency(value?: string | null): string | undefined {
    if (!hasValue(value)) {
        return undefined;
    }

    const label = (updateFrequencyLabels as Record<string, string>)[value];
    return label ?? value.replace(/_/g, ' ');
}

function groupLabel(group: { display_name?: string; title?: string; name: string }): string {
    return toDisplay(group.display_name ?? group.title ?? group.name) ?? group.name;
}

export function getTopicEntries(dataset: WriDataset): MetadataLink[] {
    const seen = new Set<string>();
    const entries: MetadataLink[] = [];

    for (const group of dataset.groups ?? []) {
        if (group.type !== 'group') continue;

        const name = group.name;
        if (!hasValue(name) || seen.has(name)) continue;

        seen.add(name);
        entries.push({ label: groupLabel(group), href: topicHref(name) });
    }

    return entries;
}

export function getApplicationEntries(dataset: WriDataset): MetadataLink[] {
    const seen = new Set<string>();
    const entries: MetadataLink[] = [];

    const candidates = [
        ...(dataset.applications ?? []),
        ...(dataset.groups ?? []).filter((group) => group.type === 'application'),
    ];

    for (const application of candidates) {
        const name = application.name;
        if (!hasValue(name) || seen.has(name)) continue;

        seen.add(name);
        entries.push({ label: groupLabel(application), href: applicationHref(name) });
    }

    return entries;
}

export function getAuthorEntries(dataset: WriDataset): MetadataLink[] {
    const authorEntries = [
        ...(dataset.authors ?? []).map((author) => ({
            name: author.name,
            email: author.email,
        })),
        ...(dataset.author || dataset.author_email
            ? [
                  {
                      name: dataset.author,
                      email: dataset.author_email,
                  },
              ]
            : []),
    ].filter((entry) => hasValue(entry.name) || hasValue(entry.email));

    const seen = new Set<string>();
    const entries: MetadataLink[] = [];

    for (const entry of authorEntries) {
        const name = entry.name;
        if (!hasValue(name) || seen.has(name)) continue;

        seen.add(name);
        entries.push({
            label: toDisplay(name) ?? name,
            href: searchHref([
                {
                    title: 'Search',
                    key: 'search',
                    label: name,
                    value: name,
                },
            ]),
        });
    }

    return entries;
}

export function getKeywordEntries(dataset: WriDataset): MetadataLink[] {
    return getApprovedKeywordEntries(dataset.tags).map((entry) => ({
        label: entry.label,
        href: searchHref([
            {
                title: 'Tags',
                key: 'tags',
                label: entry.label,
                value: entry.value,
            },
        ]),
    }));
}

export function getAdditionalMetadataItems(dataset: WriDataset): MetadataItem[] {
    return [
        {
            label: 'Project',
            value: dataset.project,
            href: hasValue(dataset.project) ? projectHref(dataset.project) : undefined,
        },
        {
            label: 'Update frequency',
            value: formatUpdateFrequency(dataset.update_frequency),
        },
        {
            label: 'Language',
            value: dataset.language
                ? (languageLabels[dataset.language] ?? dataset.language)
                : undefined,
        },
        { label: 'Spatial address', value: dataset.spatial_address },
        { label: 'Provider', value: dataset.provider },
        { label: 'Connector type', value: dataset.connectorType },
        { label: 'Table name', value: dataset.tableName },
    ].filter((item): item is typeof item & MetadataItem => hasValue(item.value));
}

export function getMetadataRows(dataset: WriDataset): MetadataRowData[] {
    const topicEntries = getTopicEntries(dataset);
    const applicationEntries = getApplicationEntries(dataset);
    const keywordEntries = getKeywordEntries(dataset);
    const authorEntries = getAuthorEntries(dataset);

    return [
        {
            label: 'Topic(s):',
            values: topicEntries.map((entry) => entry.label),
            links: topicEntries,
        },
        {
            label: 'Application:',
            values: applicationEntries.map((entry) => entry.label),
            links: applicationEntries,
        },
        {
            label: 'Keywords:',
            values: keywordEntries.map((entry) => entry.label),
            links: keywordEntries,
        },
        {
            label: 'Authors:',
            values: authorEntries.map((entry) => entry.label),
            links: authorEntries,
        },
        ...getAdditionalMetadataItems(dataset).map((item) => ({
            label: `${item.label}:`,
            values: [item.value],
            links: item.href ? [{ label: item.value, href: item.href }] : undefined,
        })),
    ];
}
