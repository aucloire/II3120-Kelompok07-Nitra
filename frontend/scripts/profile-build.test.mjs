import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { profileBuild } from './profile-build.mjs';

test('counts shared static dependencies once and excludes lazy chunks from entry graph', () => {
  const dir = mkdtempSync(join(tmpdir(), 'nitra-build-'));
  try {
    mkdirSync(join(dir, '.vite'));
    const manifest = {
      'index.html': { isEntry: true, file: 'entry.js', imports: ['shared'], dynamicImports: ['lazy'], css: ['style.css'] },
      shared: { file: 'shared.js', css: ['style.css'] },
      lazy: { file: 'lazy.js', isDynamicEntry: true },
    };
    writeFileSync(join(dir, '.vite', 'manifest.json'), JSON.stringify(manifest));
    for (const file of ['entry.js', 'shared.js', 'style.css', 'lazy.js', 'index.html']) writeFileSync(join(dir, file), 'abc');
    const result = profileBuild(dir);
    assert.equal(result.entryGraph.files, 3);
    assert.equal(result.entryGraph.raw, 9);
    assert.equal(result.allOutput.raw, 15);
    assert.equal(result.files.find(row => row.file === 'lazy.js').scope, 'other output');
    rmSync(join(dir, 'shared.js'));
    assert.throws(() => profileBuild(dir), /Missing build asset/);
  } finally { rmSync(dir, { recursive: true, force: true }); }
});
