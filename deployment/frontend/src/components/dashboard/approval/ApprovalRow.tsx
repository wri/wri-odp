import React from 'react';
import Row from '../_shared/Row';
import { RowProfilev2 } from '../_shared/RowProfile';
import type { IRowProfile } from '../_shared/RowProfile';
import { api } from '@/utils/api';
import {
    CheckIcon,
    InformationCircleIcon,
    XMarkIcon,
} from '@heroicons/react/24/outline';
import {
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from '@/components/_shared/Table';
import { type WriDataset } from '@/schema/ckan.schema';
import { formatDate, formatDiff } from '@/utils/general';
import { sanitizeRichText } from '@/utils/sanitizeRichText';
import Spinner from '@/components/_shared/Spinner';

import { match, P } from 'ts-pattern';
import {
    Popover,
    PopoverContent,
    PopoverTrigger,
} from '@/components/_shared/Popover';
import { ScrollArea } from '@/components/_shared/ScrollArea';

type IApprovalRow = {
    dataset: string;
    rowId: string;
    user: IRowProfile;
    date: string;
    status: boolean;
};

// Define an array of patterns
const patterns: RegExp[] = [
    /metadata_modified/,
    /resource\[\d+\]\.connector/,
    /modified/,
    /datastore_active/,
    /rw_id/,
    /new/,
    /preview/,
    /hash/,
    /total_record_count/,
];

// Function to test if any pattern matches the string
function matchesAnyPattern(item: string): boolean {
    return patterns.some((pattern) => pattern.test(item));
}

// Display labels and raw keys for fields the editor stores as HTML.
// Every other diff string, including an invented field name, is text.
const RICH_TEXT_DIFF_KEYS = new Set([
    'notes',
    'Description',
    'cautions',
    'Cautions',
    'methodology',
    'Methodology',
    'usecases',
    'Advanced API Usage',
    'restrictions',
    'Restrictions',
    'reason_for_adding',
    'Reason for adding',
    'release_notes',
    'release notes',
    'Release Notes',
]);

function renderDiffString(value: string, key: string) {
    if (key === 'spatial_type' || key === 'Update Frequency') {
        return <span className="capitalize">{value}</span>;
    }
    if (RICH_TEXT_DIFF_KEYS.has(key)) {
        return (
            <div
                className="prose max-w-none prose-sm prose-a:text-wri-green"
                dangerouslySetInnerHTML={{ __html: sanitizeRichText(value) }}
            />
        );
    }
    return <div className="whitespace-pre-wrap break-words">{value}</div>;
}

// a function that will return this following keys and value from Wridataset object
function filteredDataset(dataset: WriDataset) {
    return [
        {
            title: 'Title',
            description: dataset.title,
        },
        {
            title: 'Short description',
            description: dataset?.short_description ?? '',
        },
        {
            title: 'Technical Notes',
            description: dataset?.technical_notes ?? '',
        },
        {
            title: 'Update Frequency',
            description: dataset?.update_frequency ?? '',
        },
        {
            title: 'Release Notes',
            description: dataset?.release_notes ?? '',
            isHtml: true,
        },
    ];
}

function Card({ approvalInfo }: { approvalInfo: WriDataset }) {
    const user = approvalInfo.user! ?? { email: '', name: '' };
    user.name = user?.email ?? user?.name ?? 'Unknown';
    user.image_display_url = user?.image_display_url
        ? user?.image_display_url
        : `https://gravatar.com/avatar/${user?.email_hash}?s=270&d=identicon`;

    // the orange indicator should stand for if nay issue has being created or not
    return (
        <div className="flex flex-col sm:flex-row gap-y-3 sm:items-center  py-2 pt-4 sm:pt-2 sm:pl-6 w-full  font-normal text-[15px]">
            <div className="w-2 h-2 rounded-full  my-auto hidden sm:block"></div>
            <div className="flex items-center sm:w-[30%]  gap-x-8 ml-2 ">
                {/* <div className="flex gap-x-2">
                    {approvalInfo.status && (
                        <div className="w-2 h-2 rounded-full bg-wri-gold my-auto sm:hidden"></div>
                    )}
                    <div>{approvalInfo.rowId}</div>
                </div> */}
                <div className=" line-clamp-1"> {approvalInfo.title}</div>
            </div>
            <div className=" flex flex-col sm:flex-row ml-4 gap-y-2 sm:ml-0 sm:items-center gap-x-8 sm:w-[60%]  lg:w-1/2 sm:gap-x-6 lg:gap-x-12">
                <div className="order-last sm:order-first">
                    {' '}
                    {formatDate(approvalInfo.metadata_modified!)}
                </div>
                <div className="lg:max-w-[200px] lg:w-fit xl:max-w-fit xl:w-fit">
                    <RowProfilev2
                        profile={user}
                        imgStyle="w-8 h-8 mt-2"
                        isPad
                    />
                </div>
            </div>
        </div>
    );
}

function FormatNewValue(
    value:
        | string
        | Array<string>
        | Record<string, string | number | unknown>
        | number
        | null,
    key: string
) {
    if (key === 'Open In') {
        const open_in_array = JSON.parse(value as string);
        if (!Array.isArray(open_in_array)) return <span>Not specified</span>;
        if (open_in_array.length === 0) return <span>Not specified</span>;
        return (
            <span className="flex gap-x-2 items-center">
                {(open_in_array as Array<{ title: string; url: string }>).map(
                    (i) => {
                        return (
                            <a
                                className="text-blue-800"
                                href={i.url}
                                target="_blank"
                                rel="noreferrer"
                            >
                                {i.title}
                            </a>
                        );
                    }
                )}
            </span>
        );
    }
    return match(value)
        .with(
            {
                type: 'organization',
                title: P.select('title', P.string),
                name: P.select('name', P.string),
            },
            ({ title, name }) => <span>{title ?? name}</span>
        )
        .with('notspecified', () => <span>Not specified</span>)
        .with(P.union('null', '', 'none'), () => <span>Not specified</span>)
        .with(P.boolean, (v) => <span>{v ? 'True' : 'False'}</span>)
        .with(P.string, (value) => renderDiffString(value, key))
        .with(null, () => <span>Not specified</span>)
        .with(P.array(P.nullish), () => <span>Not specified</span>)
        .with(P.number, (value) => <span>{value}</span>)
        .with(P.array(P.string), (value) => {
            if (
                key.includes('resources') &&
                JSON.stringify(value).length > 124
            ) {
                return (
                    <Popover>
                        <PopoverTrigger className="cursor-pointer">
                            <span className="flex items-center gap-x-2">
                                <InformationCircleIcon className="h-5 w-5 text-gray-500" />{' '}
                                <span className="mt-1">
                                    Click to see large change
                                </span>
                            </span>
                            <PopoverContent className="p-4 bg-white shadow-lg rounded-lg lg:max-w-lg max-w-sm w-full">
                                <ScrollArea className="h-[300px]">
                                    <div className="flex flex-col gap-y-4">
                                        <pre className="whitespace-pre-wrap text-sm font-mono bg-gray-50 p-3 rounded-md overflow-auto">
                                            {value.map((v) => v)}
                                        </pre>
                                    </div>
                                </ScrollArea>
                            </PopoverContent>
                        </PopoverTrigger>
                    </Popover>
                );
            }
            return match(key)
                .with('Tags', () => <span>{value.join(', ')}</span>)
                .with('Topics', () => <span>{value.join(', ')}</span>)
                .otherwise(() => <span>{value.join(', ')}</span>);
        })
        .otherwise(() => {
            if (
                key.includes('resources') &&
                JSON.stringify(value).length > 124
            ) {
                return (
                    <Popover>
                        <PopoverTrigger className="cursor-pointer">
                            <span className="flex items-center gap-x-2">
                                <InformationCircleIcon className="h-5 w-5 text-gray-500" />{' '}
                                <span className="mt-1">
                                    Click to see large change
                                </span>
                            </span>
                            <PopoverContent className="p-4 bg-white shadow-lg rounded-lg lg:max-w-lg max-w-sm w-full">
                                <ScrollArea className="h-[300px]">
                                    <pre>{value as string}</pre>
                                </ScrollArea>
                            </PopoverContent>
                        </PopoverTrigger>
                    </Popover>
                );
            }
            return JSON.stringify(value);
        });
}

function SubCardProfile({
    isLoading,
    diff,
    data,
}: {
    isLoading: boolean;
    diff: {
        diff: Record<string, { old_value: string; new_value: string }>;
        old_dataset: WriDataset | null;
        new_dataset: WriDataset | null;
    };
    data: WriDataset;
}) {
    if (isLoading) return <Spinner className="mx-auto my-2" />;
    let diff2 = formatDiff(diff ? diff.diff : null);
    // if the diff has tags or topics, instead of showing the diff we show the whole old and new values
    if (diff2 && Object.keys(diff2).some((x) => x.includes('tags'))) {
        diff2 = Object.fromEntries(
            Object.entries(diff2).filter(([key]) => !key.includes('tags'))
        );
        diff2 = {
            ...diff2,
            Tags: {
                old_value:
                    diff.old_dataset?.tags?.map(
                        (t) => t.display_name ?? t.name
                    ) ?? [],
                new_value:
                    diff.new_dataset?.tags?.map(
                        (t) => t.display_name ?? t.name
                    ) ?? [],
            },
        };
    }
    if (diff2 && Object.keys(diff2).some((x) => x.includes('Topics'))) {
        diff2 = Object.fromEntries(
            Object.entries(diff2).filter(([key]) => !key.includes('Topics'))
        );
        diff2 = {
            ...diff2,
            Topics: {
                old_value:
                    diff.old_dataset?.groups?.map(
                        (t) => t.display_name ?? t.name
                    ) ?? [],
                new_value:
                    diff.new_dataset?.groups?.map(
                        (t) => t.display_name ?? t.name
                    ) ?? [],
            },
        };
    }

    if (diff2 && Object.keys(diff2).some((x) => x.includes('Authors'))) {
        diff2 = Object.fromEntries(
            Object.entries(diff2).filter(([key]) => !key.includes('Authors'))
        );
        const oldAuthors =
            diff.old_dataset?.authors &&
            typeof diff.old_dataset?.authors === 'string'
                ? JSON.parse(diff.old_dataset?.authors)
                : (diff.old_dataset?.authors ?? []);
        const newAuthors =
            diff.new_dataset?.authors &&
            typeof diff.new_dataset?.authors === 'string'
                ? JSON.parse(diff.new_dataset?.authors)
                : (diff.new_dataset?.authors ?? []);
        diff2 = {
            ...diff2,
            Authors: {
                old_value:
                    oldAuthors?.map((a: any) => `${a.name} (${a.email})`) ?? [],
                new_value:
                    newAuthors?.map((a: any) => `${a.name} (${a.email})`) ?? [],
            },
        };
    }

    if (diff2 && Object.keys(diff2).some((x) => x.includes('Maintainers'))) {
        diff2 = Object.fromEntries(
            Object.entries(diff2).filter(
                ([key]) => !key.includes('Maintainers')
            )
        );
        const oldMaintainers =
            diff.old_dataset?.maintainers &&
            typeof diff.old_dataset?.maintainers === 'string'
                ? JSON.parse(diff.old_dataset?.maintainers)
                : (diff.old_dataset?.maintainers ?? []);
        const newMaintainers =
            diff.new_dataset?.maintainers &&
            typeof diff.new_dataset?.maintainers === 'string'
                ? JSON.parse(diff.new_dataset?.maintainers)
                : (diff.new_dataset?.maintainers ?? []);
        diff2 = {
            ...diff2,
            Maintainers: {
                old_value:
                    oldMaintainers?.map((a: any) => `${a.name} (${a.email})`) ??
                    [],
                new_value:
                    newMaintainers?.map((a: any) => `${a.name} (${a.email})`) ??
                    [],
            },
        };
    }

    return (
        <div className="pr-4 pl-2 sm:pl-10 mx-auto my-4 overflow-auto">
            {diff &&
            Object.keys(diff).filter((x) => !matchesAnyPattern(x)).length >
                0 ? (
                <>
                    <p className="mb-3">Version Table:</p>
                    <Table>
                        <TableHeader>
                            <TableRow className="bg-neutral-50">
                                <TableHead className="font-acumin text-xs font-semibold text-black">
                                    Field Name
                                </TableHead>
                                <TableHead className="font-acumin text-xs font-semibold text-black">
                                    New value
                                </TableHead>
                                <TableHead className="font-acumin text-xs font-semibold text-black">
                                    Old value
                                </TableHead>
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {Object.keys(diff).filter(
                                (x) => !matchesAnyPattern(x)
                            ).length > 0 &&
                                diff2 &&
                                Object.keys(diff2).map((key) => {
                                    return (
                                        <TableRow
                                            key={key}
                                            className="border-0"
                                        >
                                            <TableCell className="capitalize font-acumin text-xs font-normal text-black">
                                                {match(key)
                                                    .with(
                                                        'organization',
                                                        () => 'Team'
                                                    )
                                                    .otherwise(() =>
                                                        key.includes(
                                                            'resources'
                                                        )
                                                            ? key.replace(
                                                                  'resources',
                                                                  'data files'
                                                              )
                                                            : key
                                                    )}
                                            </TableCell>
                                            <TableCell className="font-acumin text-xs font-normal text-black">
                                                <pre>
                                                    {FormatNewValue(
                                                        diff2[key]
                                                            ?.new_value as any,
                                                        key
                                                    )}
                                                </pre>
                                            </TableCell>
                                            <TableCell className="font-acumin text-xs font-normal text-black">
                                                <pre>
                                                    {FormatNewValue(
                                                        diff2[key]
                                                            ?.old_value as any,
                                                        key
                                                    )}
                                                </pre>
                                            </TableCell>
                                        </TableRow>
                                    );
                                })}
                        </TableBody>
                    </Table>
                </>
            ) : (
                <>
                    <p className="mb-3">
                        This is a new Dataset, a previous version does not
                        exist. Table shows the current values.
                    </p>
                    <Table>
                        <TableHeader>
                            <TableRow className="bg-neutral-50">
                                <TableHead className="font-acumin text-xs font-semibold text-black">
                                    Field Name
                                </TableHead>
                                <TableHead className="font-acumin text-xs font-semibold text-black">
                                    value
                                </TableHead>
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {filteredDataset(data)
                                .filter((d) => d.description !== '')
                                .map((key, index) => {
                                    return (
                                        <TableRow
                                            key={index}
                                            className="border-0"
                                        >
                                            <TableCell className="font-acumin text-xs font-normal text-black">
                                                {key.title}
                                            </TableCell>
                                            <TableCell className="font-acumin text-xs font-normal text-black">
                                                {!key.isHtml ? (
                                                    key.description
                                                ) : (
                                                    <div
                                                        className="prose max-w-none prose-sm pr-8 text-justify prose-a:text-wri-green"
                                                        dangerouslySetInnerHTML={{
                                                            __html: sanitizeRichText(
                                                                key?.description ??
                                                                    ''
                                                            ),
                                                        }}
                                                    ></div>
                                                )}
                                            </TableCell>
                                        </TableRow>
                                    );
                                })}
                        </TableBody>
                    </Table>
                </>
            )}
        </div>
    );
}

export default function ApprovalRow({
    approvalInfo,
    className,
    handleOpenModal,
}: {
    approvalInfo: WriDataset;
    className: string;
    handleOpenModal: (
        dataset: WriDataset,
        approvalType: 'approve' | 'reject'
    ) => void;
}) {
    const { data, isLoading } = api.dataset.showPendingDiff.useQuery({
        id: approvalInfo.id,
    });

    return (
        <Row
            className={`sm:pr-4 ${className ? className : ''}`}
            rowMain={<Card approvalInfo={approvalInfo} />}
            authorized={true}
            controlButtons={[
                {
                    label: 'Approve',
                    color: 'bg-wri-green hover:bg-green-500',
                    icon: <CheckIcon className="w-4 h-4 text-white" />,
                    tooltip: {
                        id: `approve-tooltip-${approvalInfo.name}`,
                        content: 'Approve Dataset',
                    },
                    onClick: () => handleOpenModal(approvalInfo, 'approve'),
                },
                {
                    label: 'Reject',
                    color: 'bg-red-600 hover:bg-red-500',
                    icon: <XMarkIcon className="w-4 h-4 text-white" />,
                    tooltip: {
                        id: `delete-tooltip-${approvalInfo.name}`,
                        content: 'Reject Dataset',
                    },
                    onClick: () => handleOpenModal(approvalInfo, 'reject'),
                },
            ]}
            linkButton={{
                label: 'Review',
                link: `/datasets/${approvalInfo.name}?approval=true`,
            }}
            rowSub={
                <SubCardProfile
                    isLoading={isLoading}
                    diff={data}
                    data={approvalInfo}
                />
            }
            isDropDown
        />
    );
}
