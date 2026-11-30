/**
 * Friendly aliases for the generated API types (regenerate schema.d.ts with `npm run gen:api`
 * while the backend is running).
 */
import type { components } from './schema';

type Schemas = components['schemas'];

export type AppStatus = Schemas['AppStatus'];
export type DependencyCheck = Schemas['DependencyCheck'];
export type ProviderStatus = Schemas['ProviderStatus'];
export type ModelInfo = Schemas['ModelInfo'];
export type ProviderLimits = Schemas['ProviderLimits'];
export type ProviderTestRequest = Schemas['ProviderTestRequest'];
export type ProviderTestResult = Schemas['ProviderTestResult'];
export type ComponentDescription = Schemas['ComponentDescription'];
export type ComponentMeta = Schemas['ComponentMeta'];
export type RunCreate = Schemas['RunCreate'];
export type RunInfo = Schemas['RunInfo'];
export type RunKindInfo = Schemas['RunKindInfo'];
export type RunEvent = Schemas['RunEvent'];
export type EventType = Schemas['EventType'];
export type ContentDoc = Schemas['ContentDoc'];
export type ContentEntry = Schemas['ContentEntry'];
export type WorkspaceInfo = Schemas['WorkspaceInfo'];
export type CancelResult = Schemas['CancelResult'];
export type DocumentInfo = Schemas['DocumentInfo'];
export type IngestSummary = Schemas['IngestSummary'];
export type SampleInfo = Schemas['SampleInfo'];
export type GoldSet = Schemas['GoldSet'];
export type GoldItem = Schemas['GoldItem'];
export type PipelineConfig = Schemas['PipelineConfig'];
export type ArtifactPage = Schemas['ArtifactPage'];
export type ParsedDocument = Schemas['ParsedDocument'];
export type ParsedElement = Schemas['Element'];
export type ParsedPage = Schemas['Page'];
export type BBox = Schemas['BBox'];
export type TableData = Schemas['TableData'];
export type ParseLabResult = Schemas['ParseLabResult'];
export type ParseMetrics = Schemas['ParseMetrics'];
export type FactSurvival = Schemas['FactSurvival'];
export type EvidenceSurvival = Schemas['EvidenceSurvival'];
export type HiddenTextFlag = Schemas['HiddenTextFlag'];
export type HiddenTextResult = Schemas['HiddenTextResult'];
export type Slot = Schemas['Slot'];
export type Chunk = Schemas['Chunk'];
export type ChunkLabResult = Schemas['ChunkLabResult'];
export type ChunkMetrics = Schemas['ChunkMetrics'];
export type TokenDiagnostics = Schemas['TokenDiagnostics'];
export type ContainmentItem = Schemas['ContainmentItem'];
export type SplitTable = Schemas['SplitTable'];
export type OrphanHeading = Schemas['OrphanHeading'];
export type ChunkFlag = Schemas['Flag'];
export type TokenizerSpec = Schemas['TokenizerSpec'];
export type PageGeometry = Schemas['PageGeometry'];
export type PlacedWord = Schemas['PlacedWord'];
export type PageWord = Schemas['Word'];
