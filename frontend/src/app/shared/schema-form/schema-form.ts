import { ChangeDetectionStrategy, Component, computed, input, model } from '@angular/core';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MatSliderModule } from '@angular/material/slider';

import { JsonSchema, SchemaField, describeFields } from './schema-fields';

let nextId = 0;

/**
 * Settings form generated from a component's parameter schema, so every algorithm gets a UI
 * without hand-written forms. Two-way bind the values with `[(value)]`.
 */
@Component({
  selector: 'app-schema-form',
  imports: [
    MatCheckboxModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    MatSlideToggleModule,
    MatSliderModule,
  ],
  templateUrl: './schema-form.html',
  styleUrl: './schema-form.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class SchemaForm {
  readonly schema = input.required<JsonSchema>();
  readonly value = model.required<Record<string, unknown>>();
  readonly disabled = input(false);

  protected readonly fields = computed(() => describeFields(this.schema()));
  private readonly idPrefix = `schema-field-${nextId++}`;

  protected id(field: SchemaField): string {
    return `${this.idPrefix}-${field.key}`;
  }

  protected current(field: SchemaField): unknown {
    return this.value()[field.key];
  }

  protected isNull(field: SchemaField): boolean {
    const v = this.current(field);
    return v === null || v === undefined;
  }

  protected numberValue(field: SchemaField): number {
    const v = this.current(field);
    return typeof v === 'number' ? v : (field.min ?? 0);
  }

  protected display(field: SchemaField): string {
    if (this.isNull(field)) {
      return 'Off';
    }
    const v = this.current(field);
    return typeof v === 'number' ? v.toLocaleString() : String(v);
  }

  protected set(field: SchemaField, value: unknown): void {
    this.value.update((current) => ({ ...current, [field.key]: value }));
  }

  protected setNumber(field: SchemaField, raw: string): void {
    if (raw.trim() === '') {
      this.set(field, field.nullable ? null : field.defaultValue);
      return;
    }
    const parsed = field.integer ? Number.parseInt(raw, 10) : Number.parseFloat(raw);
    if (!Number.isNaN(parsed)) {
      this.set(field, parsed);
    }
  }

  protected setNull(field: SchemaField, isNull: boolean): void {
    this.set(field, isNull ? null : (field.min ?? 0));
  }
}
