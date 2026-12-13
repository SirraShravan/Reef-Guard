import * as maplibregl from 'maplibre-gl';
import { setWorkerUrl } from 'maplibre-gl';
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';

let workerConfigured = false;

if (!workerConfigured) {
  setWorkerUrl(workerUrl);
  workerConfigured = true;
}

export { maplibregl };
