/** Contract types. All come from packages/contracts via `npm run gen:types`; do not hand-write. */
export type { AiQueryRequest } from "./generated/AiQueryRequest.schema";
export type { AiQueryResponse } from "./generated/AiQueryResponse.schema";
export type { AssetImportResult } from "./generated/AssetImportResult.schema";
export type { Member } from "./generated/Member.schema";
export type { MemberUpdate } from "./generated/MemberUpdate.schema";
export type { WorldChange } from "./generated/WorldChange.schema";
export type { EntityCreate } from "./generated/EntityCreate.schema";
export type { Problem, FieldError, Candidate } from "./generated/Problem.schema";
export type {
  QueryResult,
  ResultItem,
  Marker,
  QueryGeometry,
  Exclusion,
} from "./generated/QueryResult.schema";
export type { Simulation, SimulationResults, Metric } from "./generated/Simulation.schema";
export type { SimulationRequest } from "./generated/SimulationRequest.schema";
export type { SpatialEntity, BoundingBox } from "./generated/SpatialEntity.schema";
export type { SpatialQuery, Ref } from "./generated/SpatialQuery.schema";
export type { World, WorldCapabilities } from "./generated/World.schema";
export type { WorldCreate } from "./generated/WorldCreate.schema";
export type { Zone } from "./generated/Zone.schema";
export type { ZoneCreate } from "./generated/ZoneCreate.schema";

/** `Page` is generic in the contract, so json-schema cannot express it. Shape per API_CONTRACT. */
export interface Page<T> {
  items: T[];
  next_cursor?: string | null;
}

export type Vec3 = [number, number, number];
