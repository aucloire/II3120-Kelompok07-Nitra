import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, resolve, relative, sep } from 'node:path';
import { pathToFileURL } from 'node:url';
import { gzipSync, brotliCompressSync } from 'node:zlib';

// Vite's manifest describes module dependencies, not every request a browser makes.
export function profileBuild(directory) {
  const root = resolve(directory);
  const manifest = JSON.parse(readFileSync(join(root, '.vite', 'manifest.json'), 'utf8'));
  const initial = new Set();
  const visited = new Set();
  function visit(key) {
    if (visited.has(key)) return;
    visited.add(key);
    const chunk = manifest[key];
    if (!chunk) throw new Error(`Manifest references missing chunk: ${key}`);
    for (const file of [chunk.file, ...(chunk.css || []), ...(chunk.assets || [])]) {
      if (file) initial.add(file);
    }
    for (const dependency of chunk.imports || []) visit(dependency);
  }
  for (const [key, chunk] of Object.entries(manifest)) if (chunk.isEntry) visit(key);
  if (!visited.size) throw new Error('No entry points in Vite manifest');
  function files(dir) {
    return readdirSync(dir, { withFileTypes: true }).flatMap(entry => {
      if (entry.name === '.vite') return [];
      const path = join(dir, entry.name);
      return entry.isDirectory() ? files(path) : entry.isFile() ? [path] : [];
    });
  }
  const rows = files(root).map(path => {
    const file = relative(root, path).split(sep).join('/');
    const contents = readFileSync(path);
    return { file, scope: initial.has(file) ? 'entry graph' : 'other output', raw: statSync(path).size,
      gzip: gzipSync(contents).length, brotli: brotliCompressSync(contents).length };
  }).sort((a, b) => b.raw - a.raw || a.file.localeCompare(b.file));
  const present = new Set(rows.map(row => row.file));
  for (const file of initial) if (!present.has(file)) throw new Error(`Missing build asset: ${file}`);
  function totals(items) {
    return items.reduce((acc, row) => ({ files: acc.files + 1, raw: acc.raw + row.raw,
      gzip: acc.gzip + row.gzip, brotli: acc.brotli + row.brotli }), { files: 0, raw: 0, gzip: 0, brotli: 0 });
  }
  return { files: rows, entryGraph: totals(rows.filter(row => row.scope === 'entry graph')),
    allOutput: totals(rows) };
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  try {
    const result = profileBuild(process.argv[2] || 'dist');
    if (process.argv.includes('--json')) console.log(JSON.stringify(result, null, 2));
    else {
      console.table(result.files);
      console.table({ entryGraph: result.entryGraph, allOutput: result.allOutput });
      console.log('Sizes in bytes; gzip/Brotli are local estimates, not measured HTTP transfer.');
      console.log('Entry graph includes static manifest dependencies, not HTML, CSS-triggered requests outside the manifest, or API calls.');
    }
  } catch (error) {
    console.error(error.message);
    console.error('Run npm run build -- --manifest first.');
    process.exitCode = 1;
  }
}
