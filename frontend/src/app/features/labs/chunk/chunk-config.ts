import { ChangeDetectionStrategy, Component, computed, input, model } from '@angular/core';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatSelectModule } from '@angular/material/select';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MatTooltipModule } from '@angular/material/tooltip';

import type { ComponentDescription, Slot, TokenizerSpec } from '../../../core/api/types';
import { SchemaForm } from '../../../shared/schema-form/schema-form';
import type { JsonSchema } from '../../../shared/schema-form/schema-fields';
import { EGRESS, LATENCY } from '../parse/parse-config';
import { ChunkConfig, ENRICHER_ORDER, sortEnrichers } from './chunk-model';

/** Choose the parser feeding the chunker, the chunker and its settings, enrichers, tokenizer. */
@Component({
  selector: 'app-chunk-config',
  imports: [
    MatFormFieldModule,
    MatIconModule,
    MatSelectModule,
    MatSlideToggleModule,
    MatTooltipModule,
    SchemaForm,
  ],
  templateUrl: './chunk-config.html',
  styleUrls: ['../parse/parse-config.scss', './chunk-config.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ChunkConfigForm {
  readonly parsers = input.required<ComponentDescription[]>();
  readonly chunkers = input.required<ComponentDescription[]>();
  readonly enrichers = input.required<ComponentDescription[]>();
  readonly tokenizers = input.required<TokenizerSpec[]>();
  readonly format = input('pdf');
  readonly disabled = input(false);
  readonly label = input('');
  readonly config = model.required<ChunkConfig>();

  protected readonly egress = EGRESS;
  protected readonly latency = LATENCY;

  protected readonly chunker = computed(() =>
    this.chunkers().find((c) => c.meta.id === this.config().chunker.id),
  );
  protected readonly tokenizer = computed(() =>
    this.tokenizers().find((t) => t.id === this.config().tokenizer),
  );
  protected readonly orderedEnrichers = computed(() =>
    ENRICHER_ORDER.map((id) => this.enrichers().find((e) => e.meta.id === id)).filter(
      (e): e is ComponentDescription => !!e,
    ),
  );
  /** Only parsers that can read the selected file type. */
  protected readonly usableParsers = computed(() =>
    this.parsers().filter((p) => (p.formats ?? ['pdf']).includes(this.format())),
  );

  protected testId(name: string): string {
    return name + (this.label() ? '-' + this.label() : '');
  }

  protected schema(component: ComponentDescription): JsonSchema {
    return component.params_schema as JsonSchema;
  }

  protected setParser(id: string): void {
    this.config.update((c) => ({ ...c, parser: { id, params: {} }, transforms: [] }));
  }

  protected chunkerParams(): Record<string, unknown> {
    return { ...(this.chunker()?.defaults ?? {}), ...this.config().chunker.params };
  }

  protected setChunker(id: string): void {
    const chunker = this.chunkers().find((c) => c.meta.id === id);
    this.config.update((c) => ({
      ...c,
      chunker: { id, params: { ...(chunker?.defaults ?? {}) } },
    }));
  }

  protected setChunkerParams(params: Record<string, unknown>): void {
    this.config.update((c) => ({ ...c, chunker: { ...c.chunker, params } }));
  }

  protected setTokenizer(id: string): void {
    this.config.update((c) => ({ ...c, tokenizer: id }));
  }

  protected enricherSlot(id: string): Slot | undefined {
    return this.config().enrichers.find((e) => e.id === id);
  }

  protected enricherParams(component: ComponentDescription): Record<string, unknown> {
    return { ...component.defaults, ...(this.enricherSlot(component.meta.id)?.params ?? {}) };
  }

  protected toggleEnricher(component: ComponentDescription, on: boolean): void {
    this.config.update((c) => {
      const others = c.enrichers.filter((e) => e.id !== component.meta.id);
      const next = on
        ? [...others, { id: component.meta.id, params: { ...component.defaults } }]
        : others;
      return { ...c, enrichers: sortEnrichers(next) };
    });
  }

  protected setEnricherParams(id: string, params: Record<string, unknown>): void {
    this.config.update((c) => ({
      ...c,
      enrichers: c.enrichers.map((e) => (e.id === id ? { id, params } : e)),
    }));
  }
}
