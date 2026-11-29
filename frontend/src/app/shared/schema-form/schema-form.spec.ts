import { TestBed } from '@angular/core/testing';

import { SchemaForm } from './schema-form';
import { JsonSchema } from './schema-fields';

const SCHEMA: JsonSchema = {
  type: 'object',
  properties: {
    stages: { type: 'integer', minimum: 1, maximum: 12, default: 4 },
    mode: { type: 'string', enum: ['steady', 'jittery'], default: 'steady' },
    stream_tokens: { type: 'boolean', default: true },
    fail_at_stage: {
      anyOf: [{ type: 'integer', minimum: 1, maximum: 12 }, { type: 'null' }],
      default: null,
    },
  },
};

describe('SchemaForm', () => {
  async function render(value: Record<string, unknown>) {
    const fixture = TestBed.createComponent(SchemaForm);
    fixture.componentRef.setInput('schema', SCHEMA);
    fixture.componentRef.setInput('value', value);
    await fixture.whenStable();
    return fixture;
  }

  it('renders one control per setting', async () => {
    const fixture = await render({
      stages: 4,
      mode: 'steady',
      stream_tokens: true,
      fail_at_stage: null,
    });
    const element = fixture.nativeElement as HTMLElement;
    expect(element.querySelectorAll('mat-slider').length).toBe(2);
    expect(element.querySelectorAll('mat-select').length).toBe(1);
    expect(element.querySelectorAll('mat-slide-toggle').length).toBe(1);
    expect(element.textContent).toContain('Fail at stage');
    expect(element.textContent).toContain('Off'); // null optional value
  });

  it('writes changes back through the two-way value binding', async () => {
    const fixture = await render({
      stages: 4,
      mode: 'steady',
      stream_tokens: true,
      fail_at_stage: null,
    });
    const element = fixture.nativeElement as HTMLElement;

    (element.querySelector('mat-slide-toggle button') as HTMLButtonElement).click();
    await fixture.whenStable();
    expect(fixture.componentInstance.value()['stream_tokens']).toBe(false);

    (element.querySelector('mat-checkbox input') as HTMLInputElement).click(); // turn "Off" off
    await fixture.whenStable();
    expect(fixture.componentInstance.value()['fail_at_stage']).toBe(1);
  });
});
