import type { ComponentDescription, Slot } from '../../../core/api/types';

/**
 * A slot as one short phrase: the component's name and only the parameters changed from their
 * defaults, e.g. "Fixed-size windows (size 200)".
 */
export function slotSummary(slot: Slot, components: readonly ComponentDescription[]): string {
  const component = components.find((c) => c.meta.id === slot.id);
  const name = component?.meta.name ?? slot.id.split('.').slice(1).join('.');
  const defaults = (component?.defaults ?? {}) as Record<string, unknown>;
  const changed = Object.entries(slot.params ?? {})
    .filter(([key, value]) => JSON.stringify(value) !== JSON.stringify(defaults[key]))
    .map(([key, value]) => `${key.replace(/_/g, ' ')} ${short(value)}`);
  return changed.length ? `${name} (${changed.join(', ')})` : name;
}

function short(value: unknown): string {
  const text = typeof value === 'string' ? value : JSON.stringify(value);
  return text.length > 24 ? text.slice(0, 23) + '…' : text;
}
