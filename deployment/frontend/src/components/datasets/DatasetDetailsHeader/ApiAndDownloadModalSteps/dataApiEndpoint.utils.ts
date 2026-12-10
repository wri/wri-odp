import { getDataApiTileGfwUrls, tileToBbox } from '../download-utils';
import { type Resource } from '@/interfaces/dataset.interface';
import { type CodeTab } from './selectEndpoints.utils';

export function getTileEndpoint(resource: Resource, tile: string): string | undefined {
    return getDataApiTileGfwUrls({ ...resource, data_api_tiles: [tile] })[0];
}

export function getTileSnippet(url: string, tile: string, tab: CodeTab): string {
    const bbox = tileToBbox(tile);
    const filename = tile.split('/').pop() ?? 'tile.tif';
    const tileId = filename.replace(/\.[^.]+$/, '');
    const baseUrl = new URL(url);
    baseUrl.searchParams.delete('tile_id');
    const coordinates = bbox
        ? [
              [
                  [bbox[0], bbox[1]],
                  [bbox[2], bbox[1]],
                  [bbox[2], bbox[3]],
                  [bbox[0], bbox[3]],
                  [bbox[0], bbox[1]],
              ],
          ]
        : null;
    const formattedGeometry = coordinates
        ? `{
    "type": "Polygon",
    "coordinates": [
        [
${coordinates[0]!.map((point) => `            [${point.join(', ')}]`).join(',\n')}
        ]
    ]
}`
        : null;
    const geometryComment = coordinates
        ? 'Tile boundaries are for reference only; the download uses the tile ID.'
        : 'Geometry is unavailable for this tile.';

    if (tab === 'python') {
        return `import requests

tile_id = ${JSON.stringify(tileId)}
# ${geometryComment}
geometry = ${formattedGeometry ?? 'None'}

url = ${JSON.stringify(baseUrl.toString())}
response = requests.get(
    url,
    params={
        "tile_id": tile_id,
        "x-api-key": "<GFW_API_KEY>"
    }
)
response.raise_for_status()

with open(${JSON.stringify(filename)}, "wb") as file:
    file.write(response.content)`;
    }

    if (tab === 'r') {
        const ring = coordinates?.[0]
            ?.map((point) => `            c(${point.join(', ')})`)
            .join(',\n');
        return `library(httr)

tile_id <- ${JSON.stringify(tileId)}
# ${geometryComment}
geometry <- ${
            ring
                ? `list(
    type = "Polygon",
    coordinates = list(
        list(
${ring}
        )
    )
)`
                : 'NULL'
        }

url <- ${JSON.stringify(baseUrl.toString())}
request_url <- paste0(
    url,
    "&tile_id=", URLencode(tile_id, reserved = TRUE),
    "&x-api-key=", URLencode("<GFW_API_KEY>", reserved = TRUE)
)

response <- GET(request_url)
stop_for_status(response)
writeBin(content(response, "raw"), ${JSON.stringify(filename)})`;
    }

    return `const tileId = ${JSON.stringify(tileId)};
// ${geometryComment}
const geometry = ${formattedGeometry};

const url = new URL(
    ${JSON.stringify(baseUrl.toString())}
);
url.searchParams.set("tile_id", tileId);
url.searchParams.set("x-api-key", "<GFW_API_KEY>");

const response = await fetch(url);
if (!response.ok)
    throw new Error(\`Request failed: \${response.status}\`);

const tile = await response.blob();
console.log({ tileId, geometry, tile });`;
}
