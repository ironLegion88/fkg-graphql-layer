import fs from 'node:fs';
import path from 'node:path';
import { createRealServerTest, expect, repoRoot } from './realServer';

export const test = createRealServerTest({
  tempPrefix: 'fkg-pw-food-',
  profileRelativePath: path.join('fixtures', 'food_profile.json'),
  prepareBuild: (tmpDir) => {
    fs.copyFileSync(
      path.join(repoRoot, 'fixtures', 'food_ontology.owl'),
      path.join(tmpDir, 'food_ontology.owl'),
    );
    fs.copyFileSync(
      path.join(repoRoot, 'fixtures', 'food_preview_fixture.ttl'),
      path.join(tmpDir, 'food_preview_fixture.ttl'),
    );
    const manifestPath = path.join(tmpDir, 'food-sources.yaml');
    fs.writeFileSync(
      manifestPath,
      [
        'version: 1',
        'sources:',
        '  - path: food_ontology.owl',
        '    format: rdf-xml',
        '    graph: urn:fkg:graph:asserted',
        '  - path: food_preview_fixture.ttl',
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
