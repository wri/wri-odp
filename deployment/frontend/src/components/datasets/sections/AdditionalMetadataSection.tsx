import {
    getThemedColor,
    getThemedFontSize,
    getThemedSpacing,
} from '@worldresources/wri-design-systems';
import Link from 'next/link';
import { type WriDataset } from '@/schema/ckan.schema';
import { getMetadataRows, type MetadataRowData } from '../utils/metadata';

type Props = {
    dataset: WriDataset;
    cmsContentClassName: string;
};

export function hasAdditionalMetadata(dataset: WriDataset): boolean {
    return getMetadataRows(dataset).some((row) => row.values.length > 0);
}

function MetadataRow({ label, values, links }: MetadataRowData) {
    if (!values.length) {
        return null;
    }

    return (
        <div
            style={{
                display: 'flex',
                gap: getThemedSpacing(200),
                alignItems: 'flex-start',
                padding: `${getThemedSpacing(100)} 0`,
            }}
        >
            <p
                style={{
                    color: getThemedColor('neutral', 700),
                    fontSize: getThemedFontSize(400),
                    lineHeight: '24px',
                    width: '150px',
                    flexShrink: 0,
                }}
            >
                {label}
            </p>
            <p
                style={{
                    color: getThemedColor('secondary', 800),
                    fontSize: getThemedFontSize(400),
                    lineHeight: '24px',
                    ...(links
                        ? {
                              textDecorationLine: 'underline',
                              textDecorationStyle: 'dotted',
                          }
                        : {}),
                }}
            >
                {links
                    ? links.map((link, index) => (
                          <span key={`${link.label}-${index}`}>
                              {index > 0 && ', '}
                              <Link href={link.href}>{link.label}</Link>
                          </span>
                      ))
                    : values.join(', ')}
            </p>
        </div>
    );
}

export default function AdditionalMetadataSection({ dataset }: Props) {
    const metadataRows = getMetadataRows(dataset);

    return (
        <section id="additional-metadata" style={{ marginBottom: getThemedSpacing(1200) }}>
            <h2
                style={{
                    fontSize: getThemedFontSize(700),
                    fontWeight: 700,
                    paddingBottom: getThemedSpacing(300),
                }}
            >
                Additional metadata
            </h2>

            <div>
                {metadataRows.map((row) => (
                    <MetadataRow
                        key={row.label}
                        label={row.label}
                        values={row.values}
                        links={row.links}
                    />
                ))}
            </div>
        </section>
    );
}
