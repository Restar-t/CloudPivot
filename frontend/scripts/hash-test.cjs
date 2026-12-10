const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const source = fs.readFileSync(path.join(__dirname, '../src/utils/sha256.ts'), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
const hash = {};
new Function('exports', compiled)(hash);
(async () => {
  let cases = 0;
  for (const size of [0, 1, 17, 55, 56, 63, 64, 65, 119, 120, 127, 128, 1024, 1048576, 8388609]) {
    const bytes = Buffer.alloc(size);
    for (let i = 0; i < size; i++) bytes[i] = i % 251;
    const expected = createHash('sha256').update(bytes).digest('hex');
    for (const chunkSize of size < 1025 ? [7, 64, 4096] : [1048576]) {
      const progress = [];
      assert.equal(await hash.sha256Stream(new Blob([bytes]), chunkSize, (p) => progress.push(p)), expected, `${size}/${chunkSize}`);
      assert(progress.every((p, i) => p >= 0 && p <= 100 && (i === 0 || p >= progress[i - 1])));
      if (size) assert.equal(progress.at(-1), 100);
      cases++;
    }
    assert.equal(await hash.hashBlobSha256(new Blob([bytes])), expected);
    cases++;
  }
  await assert.rejects(hash.sha256Stream(new Blob(['x']), 0, () => {}), RangeError);
  console.log(`PASS: ${cases} SHA-256 comparisons against node:crypto, padding boundaries, multi-chunk reads and progress.`);
})().catch((e) => { console.error(e); process.exitCode = 1; });
