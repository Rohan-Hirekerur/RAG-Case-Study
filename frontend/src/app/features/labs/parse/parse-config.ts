import { ChangeDetectionStrategy, Component, computed, input, model } from '@angular/core';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatSelectModule } from '@angular/material/select';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MatTooltipModule } from '@angular/material/tooltip';

import type { ComponentDescription, Slot } from '../../../core/api/types';
import { SchemaForm } from '../../../shared/schema-form/schema-form';
import type { JsonSchema } from '../../../shared/schema-form/schema-fields';
import { ParseConfig, TRANSFORM_ORDER } from './parse-model';

export const EGRESS: Record<string, { label: string; icon: string; tip: string }> = {
  local: { label: 'Local', icon: 'computer', tip: 'Runs on this machine; nothing leaves it' },
  cloud: { label: 'Cloud', icon: 'cloud_upload', tip: 'Sends document content to a cloud service' },
  provider_dependent: {
    label: 'Depends on provider',
    icon: 'cloud_sync',
    tip: 'Local with Ollama; sends page images to the cloud with Gemini or OpenRouter',
  },
};

export const LATENCY: Record<string, string> = {
  instant: 'Instant',
  fast: 'Fast',
  moderate: 'Seconds',
  slow: 'Slow',
};

/** Choose a parser and its settings, then switch transforms on and configure them. */
@Component({
  selector: 'app-parse-config',
  imports: [
    MatFormFieldModule,
    MatIconModule,
    MatSelectModule,
    MatSlideToggleModule,
    MatTooltipModule,
    SchemaForm,
  ],
  templateUrl: './parse-config.html',
  styleUrl: './parse-config.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ParseConfigForm {
  readonly parsers = input.required<ComponentDescription[]>();
  readonly transforms = input.required<ComponentDescription[]>();
  /** The selected document's format ('pdf', 'docx'…): parsers that can't read it are disabled. */
  readonly format = input('pdf');
  readonly disabled = input(false);
  readonly label = input('');
  readonly config = model.required<ParseConfig>();

  protected readonly egress = EGRESS;
  protected readonly latency = LATENCY;

  protected readonly parser = computed(() =>
    this.parsers().find((p) => p.meta.id === this.config().parser.id),
  );
  protected readonly orderedTransforms = computed(() =>
    TRANSFORM_ORDER.map((id) => this.transforms().find((t) => t.meta.id === id)).filter(
      (t): t is ComponentDescription => !!t,
    ),
  );

  protected readsFormat(parser: ComponentDescription): boolean {
    return (parser.formats ?? ['pdf']).includes(this.format());
  }

  protected schema(component: ComponentDescription): JsonSchema {
    return component.params_schema as JsonSchema;
  }

  protected parserParams(): Record<string, unknown> {
    return { ...(this.parser()?.defaults ?? {}), ...this.config().parser.params };
  }

  protected setParser(id: string): void {
    const parser = this.parsers().find((p) => p.meta.id === id);
    this.config.update((c) => ({ ...c, parser: { id, params: { ...(parser?.defaults ?? {}) } } }));
  }

  protected setParserParams(params: Record<string, unknown>): void {
    this.config.update((c) => ({ ...c, parser: { ...c.parser, params } }));
  }

  protected transformSlot(id: string): Slot | undefined {
    return this.config().transforms.find((t) => t.id === id);
  }

  protected transformParams(component: ComponentDescription): Record<string, unknown> {
    return { ...component.defaults, ...(this.transformSlot(component.meta.id)?.params ?? {}) };
  }

  protected toggleTransform(component: ComponentDescription, on: boolean): void {
    this.config.update((c) => {
      const others = c.transforms.filter((t) => t.id !== component.meta.id);
      const next = on
        ? [...others, { id: component.meta.id, params: { ...component.defaults } }]
        : others;
      return { ...c, transforms: sortTransforms(next) };
    });
  }

  protected setTransformParams(id: string, params: Record<string, unknown>): void {
    this.config.update((c) => ({
      ...c,
      transforms: c.transforms.map((t) => (t.id === id ? { id, params } : t)),
    }));
  }
}

function sortTransforms(slots: Slot[]): Slot[] {
  const order = (id: string) => TRANSFORM_ORDER.indexOf(id as (typeof TRANSFORM_ORDER)[number]);
  return [...slots].sort((a, b) => order(a.id) - order(b.id));
}
