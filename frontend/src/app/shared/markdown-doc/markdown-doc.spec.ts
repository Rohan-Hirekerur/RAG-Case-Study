import { adjustHeadings, renderMarkdown } from './markdown-doc';

const DOC = '# Title\n\nIntro\n\n## Section\n\n```\n# not a heading\n```\n';

describe('markdown rendering', () => {
  it('strips only the leading title', () => {
    const out = adjustHeadings(DOC, 'strip');
    expect(out).not.toContain('# Title');
    expect(out).toContain('## Section');
    expect(out).toContain('# not a heading');
  });

  it('demotes every heading outside code fences', () => {
    const out = adjustHeadings(DOC, 'demote');
    expect(out).toContain('## Title');
    expect(out).toContain('### Section');
    expect(out).toContain('\n# not a heading');
  });

  it('renders GitHub-flavoured tables without an <h1>', () => {
    const html = renderMarkdown('# T\n\n| a | b |\n|---|---|\n| 1 | 2 |\n');
    expect(html).toContain('<table>');
    expect(html).not.toContain('<h1');
  });
});
