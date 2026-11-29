# ADR 0003: A self-describing component registry

- **Status:** Accepted
- **Date:** 2026-11-29

## Context

The playground will offer dozens of algorithms across 12 stages: parsers, chunkers, embedders, retrievers, rerankers, guards, evaluators and more. Each needs a settings form, a Learn card (pros, cons, license, whether data leaves the machine) and an availability check (missing key, missing package, privacy mode). Hand-writing a UI for each would not scale.

## Decision

- Every algorithm is a `Component` subclass with two parts:
  - a frozen `ComponentMeta`: id `<stage>.<name>`, summary, pros, cons, best-for, latency and cost class, license, data egress, requirements, roadmap phase;
  - a Pydantic `Params` model.
- `@register_component` adds the class to the registry, and modules under `app/components/` are discovered at startup.
- `GET /api/registry` returns the meta, the flattened JSON Schema (`$ref`s inlined), the defaults and the live availability.
- The frontend's `SchemaForm` renders sliders, selects, toggles and text fields from that schema.
- A contract test checks every registered component: a valid id, a schema that generates, and defaults that round-trip.

## Consequences

- Adding an algorithm takes one backend class plus an optional `content/components/<id>.md`.
- Settings that don't fit simple widgets need an `x-widget` hint, or a custom UI later.
- Availability is computed per request, so adding a key in `.env` takes effect after the container restarts.
