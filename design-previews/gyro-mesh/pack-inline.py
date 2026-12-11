"""Refresh the offline receiver's self-contained, quantized gyro model bundle."""
import argparse
import base64
import gzip
import json
import struct
import subprocess
from pathlib import Path


HERE = Path(__file__).resolve().parent
MODELS = ('ds5', 'edge', 'joycon', 'pro')
BEGIN = '<!-- BEGIN GENERATED OFFLINE GYRO MESH -->'
END = '<!-- END GENERATED OFFLINE GYRO MESH -->'
NORMAL_SCALE = 127
# Read the GLBs through the production loader. This preserves scene hierarchy,
# node transforms, per-material colours and the housing-centred orbit pivot.
EXTRACT = """
const fs = require('node:fs'), path = require('node:path');
const source = process.argv[1], renderer = require(path.join(source, 'mesh-preview.js'));
const out = {};
for (const id of process.argv.slice(2)) {
  const file = fs.readFileSync(path.join(source, id + '.glb'));
  const model = renderer.open(file.buffer.slice(file.byteOffset, file.byteOffset + file.length));
  out[id] = {...model, parts: model.parts.map(part => ({...part,
    positions: Array.from(part.positions), directions: Array.from(part.directions),
    indices: Array.from(part.indices)}))};
}
process.stdout.write(JSON.stringify(out));
"""


def make_payload():
    models = json.loads(subprocess.check_output(['node', '-e', EXTRACT, str(HERE), *MODELS]))
    extent = max(abs(p) for model in models.values() for part in model['parts'] for p in part['positions'])
    scale = 32760 / extent
    record = bytearray()
    mesh_ids = {}
    entries = []
    profiles = {}
    for name, model in models.items():
        parts = []
        for part in model['parts']:
            indices = part['indices']
            points = [round(n*scale) for n in part['positions']]
            normals = [round(n*NORMAL_SCALE) for n in part['directions']]
            if len(points) != len(normals) or len(points) % 3 or max(indices) >= len(points)//3:
                raise ValueError(f"Invalid geometry in {name}/{part['name']}")
            # Each source primitive fits a uint16 index. Encoding is explicit
            # little endian and even-aligned for direct browser typed-array views.
            pos = struct.pack(f'<{len(points)}h', *points)
            norm = struct.pack(f'<{len(normals)}b', *normals)
            idx = struct.pack(f'<{len(indices)}H', *indices)
            key = pos, norm, idx
            mesh_id = mesh_ids.get(key)
            if mesh_id is None:
                mesh_id = len(entries)
                mesh_ids[key] = mesh_id
                start = len(record)
                record.extend(pos)
                record.extend(norm)
                if len(record) % 2:
                    record.append(0)
                record.extend(idx)
                entries.append([start, len(points)//3, len(indices)])
            parts.append([mesh_id, part['name'], part['group'], part['color']])
        profiles[name] = [model['center'], model['size'], parts]
    header = json.dumps([scale, entries, profiles], separators=(',', ':'), ensure_ascii=True).encode()
    # Pad JSON with legal whitespace so the following vertex buffer is aligned.
    header += b' ' * (-len(header) % 4)
    packed = struct.pack('<I', len(header)) + header + record
    zipped = gzip.compress(packed, compresslevel=9, mtime=0)
    return base64.b64encode(zipped).decode('ascii'), len(entries), sum(len(m['parts']) for m in models.values())


BOOT = """
  let table;
  function readOfflineModel(id) {
    table ??= (async () => {
      const text = document.getElementById('ds-offline-gyro-bytes').textContent.trim();
      const compressed = Uint8Array.from(atob(text), c => c.charCodeAt(0));
      const stream = new Blob([compressed]).stream().pipeThrough(new DecompressionStream('gzip'));
      const bytes = await new Response(stream).arrayBuffer();
      const headerSize = new DataView(bytes).getUint32(0, true);
      const [scale, ranges, profiles] = JSON.parse(new TextDecoder().decode(new Uint8Array(bytes, 4, headerSize)));
      const base = 4 + headerSize, geometry = new Map();
      function geometryAt(id) {
        if (geometry.has(id)) return geometry.get(id);
        const [offset, vertices, trianglesIndices] = ranges[id], components = vertices * 3;
        const posStart = base + offset, normalStart = posStart + 2*components;
        const indexStart = normalStart + components + (components % 2);
        const positions = Float32Array.from(new Int16Array(bytes, posStart, components), n => n / scale);
        const directions = Float32Array.from(new Int8Array(bytes, normalStart, components), n => n / 127);
        for (let i=0; i<components; i+=3) {
          const norm = Math.hypot(directions[i], directions[i+1], directions[i+2]) || 1;
          directions[i] /= norm; directions[i+1] /= norm; directions[i+2] /= norm;
        }
        const value = {positions, directions, indices:new Uint16Array(bytes, indexStart, trianglesIndices)};
        geometry.set(id, value);
        return value;
      }
      return id => {
        const [center, size, items] = profiles[id];
        return {center, size, parts:items.map(([index,name,group,color]) => ({name,group,color,...geometryAt(index)}))};
      };
    })();
    return table.then(read => read(id));
  }
  dsInstallGyroMeshView(readOfflineModel);
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--html', type=Path, default=HERE.parent/'dualsense-receiver.html')
    args = parser.parse_args()
    encoded, unique, total = make_payload()
    engine = (HERE/'mesh-preview.js').read_text()
    adapter = (HERE/'device-view.js').read_text()
    bundle = '\n'.join([BEGIN, '<script type="application/octet-stream" id="ds-offline-gyro-bytes">',
                        encoded, '</script>', '<script>', '(() => {',
                        '  if (window.dsGyroMeshView) return;', engine, adapter, BOOT,
                        '})();', '</script>', END])
    if len(bundle.encode()) > 750_000:
        raise ValueError('Embedded model block exceeds 750 kB')
    html = args.html.read_text()
    if BEGIN in html:
        if html.count(BEGIN) != 1 or html.count(END) != 1:
            raise ValueError('Generated model block is ambiguous')
        before, rest = html.split(BEGIN, 1)
        _, after = rest.split(END, 1)
        html = before + bundle + after
    else:
        first = html.index('<script')
        html = html[:first] + bundle + '\n' + html[first:]
    if len(html.encode()) > 1_000_000:
        raise ValueError('Single-file prototype exceeds 1 MB')
    args.html.write_text(html)
    print(f'{unique}/{total} distinct geometries; inline block {len(bundle.encode()):,} B; HTML {len(html.encode()):,} B')


if __name__ == '__main__':
    main()
