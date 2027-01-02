import fs from 'node:fs';
import path from 'node:path';
import { createRealServerTest, expect, repoRoot } from './realServer';

export const test = createRealServerTest({
  tempPrefix: 'fkg-pw-recipe-',
  profileRelativePath: path.join('config', 'fkg-spike-profile.yaml'),
  prepareBuild: (tmpDir) => {
    fs.copyFileSync(
      path.join(repoRoot, 'tests', 'fixtures', 'recipe_sample.ttl'),
      path.join(tmpDir, 'recipe_sample.ttl'),
    );
    const manifestPath = path.join(tmpDir, 'recipe-sources.yaml');
    fs.writeFileSync(
      manifestPath,
      [
        'version: 1',
        'sources:',
        '  - path: recipe_sample.ttl',
        '    format: turtle',
        '    graph: urn:fkg:graph:asserted',
        'imports:',
        '  mode: disabled',
        'reasoning_profile: none',
        '',
      ].join('\n'),
      'utf8',
    );
    return {
      manifestPath,
      outputDir: path.join(tmpDir, 'store'),
    };
  },
});

export { expect };
