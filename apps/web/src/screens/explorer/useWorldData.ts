import { useEffect, useMemo } from "react";
import { useEntities, useWorld, useZones } from "../../api/hooks";
import type { SpatialEntity, Zone } from "../../api/types";
import { makeLookup } from "../../lib/queries";
import { pushRecent } from "../../lib/recent";
import { useUi } from "../../state/store";

const NONE_E: SpatialEntity[] = [];
const NONE_Z: Zone[] = [];

/** World, entities and zones for one world id, plus derived lookups. */
export function useWorldData(worldId: string | undefined) {
  const world = useWorld(worldId);
  const entities = useEntities(world.data);
  const zones = useZones(world.data);
  const enterWorld = useUi((s) => s.enterWorld);
  const log = useUi((s) => s.log);

  useEffect(() => {
    if (!worldId) return;
    enterWorld(worldId);
    pushRecent(worldId);
  }, [worldId, enterWorld]);

  useEffect(() => {
    if (world.data)
      log({
        kind: "world",
        status: "ok",
        title: `Opened ${world.data.name}`,
        detail: `version ${world.data.version}`,
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [world.data?.id]);

  const entityList = entities.data ?? NONE_E;
  const zoneList = zones.data ?? NONE_Z;
  const lookup = useMemo(() => makeLookup(entityList, zoneList), [entityList, zoneList]);

  return {
    world,
    entities,
    zones,
    entityList,
    zoneList,
    lookup,
    ready: world.isSuccess && entities.isSuccess && zones.isSuccess,
  };
}
