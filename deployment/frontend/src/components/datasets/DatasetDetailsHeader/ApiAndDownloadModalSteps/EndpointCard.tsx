import {
    Button,
    getThemedColor,
    getThemedFontSize,
    getThemedRadius,
    getThemedSpacing,
    InlineMessage,
    TabBar,
} from '@worldresources/wri-design-systems';
import {
    ChevronDownIcon,
    ClipboardDocumentIcon,
    ArrowTopRightOnSquareIcon,
} from '@heroicons/react/24/outline';
import { type WriDataset } from '@/schema/ckan.schema';
import { formatDate, isDataApiResource } from '../download-utils';
import { getSnippetByEndpoint, type CodeTab, type EndpointItem } from './selectEndpoints.utils';

export default function EndpointCard({
    dataset,
    endpoint,
    ckanBaseUrl,
    isExpanded,
    selectedTab,
    onToggle,
    onTabChange,
}: {
    dataset: WriDataset;
    endpoint: EndpointItem;
    ckanBaseUrl: string;
    isExpanded: boolean;
    selectedTab: CodeTab;
    onToggle: () => void;
    onTabChange: (tab: CodeTab) => void;
}) {
    const copyEndpoint = async (url: string) => {
        await navigator.clipboard.writeText(url);
    };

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
                            {endpoint.resource?.title ?? endpoint.title}
                        </span>
                    </div>
                    <p
                        style={{
                            fontSize: getThemedFontSize(400),
                            color: getThemedColor('neutral', 800),
                            marginBottom: getThemedSpacing(300),
                        }}
                    >
                        {endpoint.description}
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
                    onClick={onToggle}
                >
                    {isExpanded ? 'Hide endpoint' : 'Show endpoint'}
                </Button>
            </div>

            {isExpanded && (
                <>
                    {endpoint.resource && isDataApiResource(endpoint.resource) && (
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
                    )}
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

                    <div>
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
                            onTabClick={(value) => onTabChange(value as CodeTab)}
                        />

                        <div
                            style={{
                                background: getThemedColor('neutral', 200),
                                borderRadius: getThemedRadius(300),
                                padding: getThemedSpacing(400),
                                fontSize: getThemedFontSize(400),
                                color: getThemedColor('neutral', 800),
                                lineHeight: '1.55',
                                whiteSpace: 'pre-wrap',
                                marginBottom: getThemedSpacing(400),
                            }}
                        >
                            {getSnippetByEndpoint({
                                endpoint,
                                tab: selectedTab,
                                ckanBaseUrl,
                            })}
                        </div>

                        <div
                            style={{
                                display: 'flex',
                                gap: getThemedSpacing(200),
                            }}
                        >
                            <Button
                                variant="secondary"
                                size="default"
                                rightIcon={<ArrowTopRightOnSquareIcon />}
                                onClick={() =>
                                    window.open(
                                        'https://docs.ckan.org/en/2.10/api/index.html',
                                        '_blank'
                                    )
                                }
                            >
                                CKAN auth docs
                            </Button>
                            <Button
                                variant="secondary"
                                size="default"
                                rightIcon={<ArrowTopRightOnSquareIcon />}
                                onClick={() =>
                                    window.open(
                                        'https://docs.ckan.org/en/2.10/maintaining/datastore.html',
                                        '_blank'
                                    )
                                }
                            >
                                Datastore API docs
                            </Button>
                        </div>
                    </div>
                </>
            )}
        </div>
    );
}
