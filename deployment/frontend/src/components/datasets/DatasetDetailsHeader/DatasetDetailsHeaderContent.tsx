import { useState } from 'react';
import {
    Button,
    getThemedColor,
    getThemedFontSize,
    getThemedSpacing,
    Menu,
} from '@worldresources/wri-design-systems';
import { ChevronDownIcon, ArrowTopRightOnSquareIcon } from '@heroicons/react/20/solid';
import type { DatasetDetailsHeaderContentProps } from './types';
export type { DatasetDetailsHeaderContentProps } from './types';
import DatasetDownloadButton from './DatasetDownloadButton';
import AccessApiButton from './AccessApiButton';
import { formatDate, hasDownloadableResources } from './download-utils';

// Used when the dataset has no map so the content is capped and centered while
// the header background keeps spanning the full width.
export const constrainedHeaderContainerClassName = 'mx-auto w-full max-w-4xl';

export default function DatasetDetailsHeaderContent({
    dataset,
    datasetTitle,
    datasetDescription,
    openInItems,
    hasMap = true,
}: DatasetDetailsHeaderContentProps) {
    const hasSingleOpenInOption = openInItems.length === 1;
    const singleOpenInItem = hasSingleOpenInOption ? openInItems[0] : undefined;
    const [activeModal, setActiveModal] = useState<'download' | 'api' | null>(null);
    const openInTriggerLabel = hasSingleOpenInOption
        ? `Open in (${singleOpenInItem?.label ?? 'app'})`
        : 'Open in app';

    const onOpenInSelect = (value: string) => {
        window.open(value, '_blank', 'noopener,noreferrer');
    };

    const content = (
        <>
            <h1
                style={{
                    fontSize: getThemedFontSize(900),
                    color: getThemedColor('secondary', 900),
                    fontWeight: 700,
                }}
            >
                {datasetTitle}
            </h1>

            <p className="mt-4 text-lg text-stone-600">{datasetDescription ?? 'No description.'}</p>

            <div
                className="flex flex-col md:flex-row md:items-center"
                style={{
                    gap: getThemedSpacing(400),
                    marginTop: getThemedSpacing(400),
                    fontSize: getThemedFontSize(300),
                    color: getThemedColor('neutral', 800),
                    lineHeight: getThemedSpacing(500),
                }}
            >
                {dataset?.metadata_created && (
                    <span>Created: {formatDate(dataset.metadata_created)}</span>
                )}
                {dataset?.metadata_modified && (
                    <span>Last updated: {formatDate(dataset.metadata_modified)}</span>
                )}
                {dataset?.doi ? <span>DOI: {dataset.doi}</span> : <span>DOI: Unavailable</span>}
            </div>
            <div
                className="flex flex-col md:flex-row md:items-center"
                style={{
                    gap: getThemedSpacing(400),
                    marginTop: getThemedSpacing(400),
                }}
            >
                {dataset?.resources && hasDownloadableResources(dataset.resources) && (
                    <DatasetDownloadButton
                        dataset={dataset}
                        size="default"
                        isOpen={activeModal === 'download'}
                        onClose={() =>
                            setActiveModal((current) => (current === 'download' ? null : current))
                        }
                        onOpen={() => setActiveModal('download')}
                    />
                )}
                <AccessApiButton
                    dataset={dataset}
                    isOpen={activeModal === 'api'}
                    onClose={() =>
                        setActiveModal((current) => (current === 'api' ? null : current))
                    }
                    onOpen={() => setActiveModal('api')}
                />

                {hasSingleOpenInOption && singleOpenInItem?.value ? (
                    <Button
                        variant="secondary"
                        size="default"
                        leftIcon={<ArrowTopRightOnSquareIcon />}
                        onClick={() => {
                            if (singleOpenInItem?.value) {
                                onOpenInSelect(singleOpenInItem.value);
                            }
                        }}
                    >
                        {openInTriggerLabel}
                    </Button>
                ) : openInItems.length > 0 ? (
                    <Menu
                        label="Open in"
                        items={openInItems}
                        onSelect={onOpenInSelect}
                        hideArrow
                        customTrigger={
                            <Button
                                variant="secondary"
                                size="default"
                                leftIcon={<ArrowTopRightOnSquareIcon />}
                                rightIcon={<ChevronDownIcon />}
                            >
                                {openInTriggerLabel}
                            </Button>
                        }
                    />
                ) : null}
            </div>
        </>
    );

    return (
        <div className="w-full" style={{ backgroundColor: getThemedColor('secondary', 100) }}>
            <div
                className="font-acumin"
                style={{
                    padding: hasMap
                        ? `${getThemedSpacing(800)} ${getThemedSpacing(600)} ${getThemedSpacing(900)} ${getThemedSpacing(600)}`
                        : `${getThemedSpacing(800)} 0 ${getThemedSpacing(900)} 0`,
                    borderBottom: `1px solid ${getThemedColor('neutral', 300)}`,
                }}
            >
                {hasMap ? (
                    content
                ) : (
                    <div
                        className={constrainedHeaderContainerClassName}
                        style={{ padding: `0 ${getThemedSpacing(700)}` }}
                    >
                        {content}
                    </div>
                )}
            </div>
        </div>
    );
}
