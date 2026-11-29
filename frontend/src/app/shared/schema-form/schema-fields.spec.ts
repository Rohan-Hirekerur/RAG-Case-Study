import { JsonSchema, defaultsFor, describeFields, humanize } from './schema-fields';

// Shaped like the backend's flattened Pydantic schema for the demo ticker, plus extra cases.
const SCHEMA: JsonSchema = {
  type: 'object',
  properties: {
    stages: { type: 'integer', minimum: 1, maximum: 12, default: 4, description: 'How many' },
    delay_ms: { type: 'integer', minimum: 50, maximum: 2000, multipleOf: 50, default: 300 },
    mode: { type: 'string', enum: ['steady', 'jittery'], default: 'steady' },
    stream_tokens: { type: 'boolean', default: true },
    fail_at_stage: {
      anyOf: [{ type: 'integer', minimum: 1, maximum: 12 }, { type: 'null' }],
      default: null,
      description: 'Fail here',
    },
    temperature: { type: 'number', minimum: 0, maximum: 2, default: 0.2 },
    top_k: { type: 'integer', minimum: 1, default: 5 },
    prompt: { type: 'string', 'x-widget': 'textarea', 'x-label': 'System prompt' },
    labels: { type: 'array', items: { enum: ['pii', 'secrets'] } },
    nested: { type: 'object' },
  },
};

describe('describeFields', () => {
  const fields = Object.fromEntries(describeFields(SCHEMA).map((f) => [f.key, f]));

  it('maps each schema type to a widget', () => {
    expect(fields['stages'].kind).toBe('slider');
    expect(fields['mode'].kind).toBe('select');
    expect(fields['stream_tokens'].kind).toBe('toggle');
    expect(fields['top_k'].kind).toBe('number'); // no maximum → plain number input
    expect(fields['prompt'].kind).toBe('textarea');
    expect(fields['labels'].kind).toBe('multiselect');
    expect(fields['nested'].kind).toBe('unsupported');
  });

  it('keeps bounds, steps and defaults', () => {
    expect([fields['delay_ms'].min, fields['delay_ms'].max, fields['delay_ms'].step]).toEqual([
      50, 2000, 50,
    ]);
    expect(fields['temperature'].step).toBe(0.02);
    expect(fields['stages'].integer).toBe(true);
    expect(defaultsFor(describeFields(SCHEMA))['mode']).toBe('steady');
  });

  it('unwraps optional values into nullable fields', () => {
    expect(fields['fail_at_stage']).toMatchObject({
      kind: 'slider',
      nullable: true,
      min: 1,
      max: 12,
    });
    expect(fields['fail_at_stage'].description).toBe('Fail here');
  });

  it('builds readable labels', () => {
    expect(fields['delay_ms'].label).toBe('Delay (ms)');
    expect(fields['prompt'].label).toBe('System prompt');
    expect(fields['mode'].options.map((o) => o.label)).toEqual(['Steady', 'Jittery']);
    expect(humanize('fail_at_stage')).toBe('Fail at stage');
  });

  it('handles missing schemas', () => {
    expect(describeFields(null)).toEqual([]);
    expect(describeFields({ type: 'object' })).toEqual([]);
  });
});
