import type {
  BasinRegion,
  ChatMessage,
  CoastalHotspot,
  CurrentVectorPoint,
  DetectionFeature,
  DriftParticle,
  DriftSimulationRun,
  SpectralBandPoint,
} from '../types/coastwise';

export const BASIN_REGIONS: BasinRegion[] = [
  {
    id: 'bay_of_bengal',
    name: 'Bay of Bengal (East Coast)',
    center: [82.4, 15.6],
    zoom: 5.8,
    activePass: 'S2B_MSI_T44QKE · 05:12 UTC',
    metOceanSummary: {
      currentKnots: 1.42,
      windKnots: 13.8,
      waveHeightM: 1.6,
      sstC: 28.4,
    },
  },
  {
    id: 'arabian_sea',
    name: 'Arabian Sea (West Coast)',
    center: [71.8, 16.5],
    zoom: 5.8,
    activePass: 'S1A_SAR_IW_042 · 01:18 UTC',
    metOceanSummary: {
      currentKnots: 1.15,
      windKnots: 16.2,
      waveHeightM: 2.1,
      sstC: 27.9,
    },
  },
  {
    id: 'andaman_sea',
    name: 'Andaman & Nicobar Archipelago',
    center: [93.2, 11.4],
    zoom: 6.2,
    activePass: 'S2A_MSI_T46QDJ · 04:20 UTC',
    metOceanSummary: {
      currentKnots: 1.78,
      windKnots: 11.4,
      waveHeightM: 1.2,
      sstC: 29.1,
    },
  },
];

export const FORECAST_HOURS = [-48, -24, 0, 24, 48, 72, 96, 120] as const;

const buildSpectralProfile = (
  type: 'plastic' | 'seaweed' | 'foam' | 'wave_glint'
): SpectralBandPoint[] => {
  const bands = [
    { band: 'B2', wavelengthNm: 490 },
    { band: 'B3', wavelengthNm: 560 },
    { band: 'B4', wavelengthNm: 665 },
    { band: 'B6', wavelengthNm: 740 },
    { band: 'B8', wavelengthNm: 842 },
    { band: 'B11', wavelengthNm: 1610 },
    { band: 'B12', wavelengthNm: 2190 },
  ];

  const plasticCurve = [0.052, 0.068, 0.089, 0.112, 0.148, 0.095, 0.062];
  const seaweedCurve = [0.038, 0.055, 0.041, 0.135, 0.195, 0.058, 0.031];
  const foamCurve = [0.165, 0.158, 0.149, 0.132, 0.118, 0.044, 0.025];
  const waveCurve = [0.105, 0.102, 0.098, 0.095, 0.091, 0.084, 0.072];

  const obs =
    type === 'plastic'
      ? plasticCurve
      : type === 'seaweed'
        ? seaweedCurve
        : type === 'foam'
          ? foamCurve
          : waveCurve;

  return bands.map((b, i) => ({
    band: b.band,
    wavelengthNm: b.wavelengthNm,
    observed: obs[i],
    plasticRef: plasticCurve[i],
    seaweedRef: seaweedCurve[i],
  }));
};

const makePoly = (lon: number, lat: number, dLon = 0.07, dLat = 0.045): [number, number][] => [
  [lon - dLon, lat - dLat * 0.6],
  [lon + dLon * 0.4, lat - dLat],
  [lon + dLon, lat + dLat * 0.3],
  [lon - dLon * 0.2, lat + dLat],
  [lon - dLon, lat - dLat * 0.6],
];

export const DETECTIONS: DetectionFeature[] = [
  {
    id: 'DET-2026-0842',
    name: 'Godavari Plume Aggregation Alpha',
    basin: 'bay_of_bengal',
    coordinates: [82.65, 16.42],
    polygon: makePoly(82.65, 16.42, 0.09, 0.05),
    classification: 'plastic',
    confidence: 0.94,
    classProbabilities: { plastic: 0.94, seaweed: 0.03, foam: 0.02, wave_glint: 0.01 },
    areaM2: 18400,
    estimatedMassKg: 4250,
    sensor: 'Multi-Sensor Fusion',
    acquiredAtUtc: '2026-12-12T05:12:00Z',
    indices: { fdi: 0.068, ndvi: 0.24, ndwi: -0.18, sarVvDb: -11.4, sarVhDb: -19.2 },
    spectralProfile: buildSpectralProfile('plastic'),
    metOcean: {
      currentSpeedMs: 0.78,
      currentDirDeg: 235,
      windSpeedMs: 7.4,
      windDirDeg: 45,
      waveHeightM: 1.5,
      sstC: 28.3,
    },
    linkedHotspotId: 'HS-BOB-01',
  },
  {
    id: 'DET-2026-0845',
    name: 'Ennore Offshore Convergence Filament',
    basin: 'bay_of_bengal',
    coordinates: [80.78, 13.38],
    polygon: makePoly(80.78, 13.38, 0.08, 0.04),
    classification: 'plastic',
    confidence: 0.89,
    classProbabilities: { plastic: 0.89, seaweed: 0.05, foam: 0.04, wave_glint: 0.02 },
    areaM2: 11200,
    estimatedMassKg: 2680,
    sensor: 'Sentinel-2 MSI',
    acquiredAtUtc: '2026-12-12T05:14:00Z',
    indices: { fdi: 0.059, ndvi: 0.19, ndwi: -0.14, sarVvDb: -12.8, sarVhDb: -20.5 },
    spectralProfile: buildSpectralProfile('plastic'),
    metOcean: {
      currentSpeedMs: 0.65,
      currentDirDeg: 260,
      windSpeedMs: 6.8,
      windDirDeg: 65,
      waveHeightM: 1.4,
      sstC: 28.6,
    },
    linkedHotspotId: 'HS-BOB-02',
  },
  {
    id: 'DET-2026-0849',
    name: 'Visakhapatnam Eddy Macro-Plastic Patch',
    basin: 'bay_of_bengal',
    coordinates: [83.85, 17.52],
    polygon: makePoly(83.85, 17.52, 0.07, 0.04),
    classification: 'plastic',
    confidence: 0.86,
    classProbabilities: { plastic: 0.86, seaweed: 0.08, foam: 0.04, wave_glint: 0.02 },
    areaM2: 9600,
    estimatedMassKg: 1940,
    sensor: 'Sentinel-1 SAR',
    acquiredAtUtc: '2026-12-12T00:48:00Z',
    indices: { fdi: 0.051, ndvi: 0.21, ndwi: -0.12, sarVvDb: -10.9, sarVhDb: -18.7 },
    spectralProfile: buildSpectralProfile('plastic'),
    metOcean: {
      currentSpeedMs: 0.82,
      currentDirDeg: 225,
      windSpeedMs: 7.9,
      windDirDeg: 50,
      waveHeightM: 1.7,
      sstC: 28.1,
    },
    linkedHotspotId: 'HS-BOB-03',
  },
  {
    id: 'DET-2026-0851',
    name: 'Chilika Shelf Sargassum Mat',
    basin: 'bay_of_bengal',
    coordinates: [85.62, 19.28],
    polygon: makePoly(85.62, 19.28, 0.1, 0.055),
    classification: 'seaweed',
    confidence: 0.92,
    classProbabilities: { plastic: 0.05, seaweed: 0.92, foam: 0.02, wave_glint: 0.01 },
    areaM2: 24500,
    estimatedMassKg: 0,
    sensor: 'Sentinel-2 MSI',
    acquiredAtUtc: '2026-12-12T05:08:00Z',
    indices: { fdi: 0.042, ndvi: 0.65, ndwi: -0.32, sarVvDb: -14.2, sarVhDb: -22.1 },
    spectralProfile: buildSpectralProfile('seaweed'),
    metOcean: {
      currentSpeedMs: 0.54,
      currentDirDeg: 210,
      windSpeedMs: 5.9,
      windDirDeg: 40,
      waveHeightM: 1.1,
      sstC: 27.8,
    },
  },
  {
    id: 'DET-2026-0854',
    name: 'Krishna Bight Breaking-Wave Foam Line',
    basin: 'bay_of_bengal',
    coordinates: [81.48, 15.12],
    polygon: makePoly(81.48, 15.12, 0.06, 0.03),
    classification: 'foam',
    confidence: 0.88,
    classProbabilities: { plastic: 0.06, seaweed: 0.02, foam: 0.88, wave_glint: 0.04 },
    areaM2: 7400,
    estimatedMassKg: 0,
    sensor: 'Sentinel-2 MSI',
    acquiredAtUtc: '2026-12-12T05:13:00Z',
    indices: { fdi: 0.012, ndvi: -0.11, ndwi: 0.08, sarVvDb: -15.6, sarVhDb: -24.0 },
    spectralProfile: buildSpectralProfile('foam'),
    metOcean: {
      currentSpeedMs: 0.61,
      currentDirDeg: 245,
      windSpeedMs: 8.8,
      windDirDeg: 55,
      waveHeightM: 1.9,
      sstC: 28.4,
    },
  },
  {
    id: 'DET-2026-0858',
    name: 'Kakinada Sun-Glint Specular Artifact',
    basin: 'bay_of_bengal',
    coordinates: [82.95, 16.95],
    polygon: makePoly(82.95, 16.95, 0.05, 0.03),
    classification: 'wave_glint',
    confidence: 0.84,
    classProbabilities: { plastic: 0.07, seaweed: 0.02, foam: 0.07, wave_glint: 0.84 },
    areaM2: 6100,
    estimatedMassKg: 0,
    sensor: 'Sentinel-2 MSI',
    acquiredAtUtc: '2026-12-12T05:12:00Z',
    indices: { fdi: 0.008, ndvi: -0.04, ndwi: 0.02, sarVvDb: -16.8, sarVhDb: -25.2 },
    spectralProfile: buildSpectralProfile('wave_glint'),
    metOcean: {
      currentSpeedMs: 0.72,
      currentDirDeg: 230,
      windSpeedMs: 6.2,
      windDirDeg: 50,
      waveHeightM: 1.3,
      sstC: 28.5,
    },
  },
  // Arabian Sea
  {
    id: 'DET-2026-0901',
    name: 'Mumbai Offshore Gyre Debris Belt',
    basin: 'arabian_sea',
    coordinates: [72.18, 18.85],
    polygon: makePoly(72.18, 18.85, 0.09, 0.05),
    classification: 'plastic',
    confidence: 0.91,
    classProbabilities: { plastic: 0.91, seaweed: 0.04, foam: 0.03, wave_glint: 0.02 },
    areaM2: 15800,
    estimatedMassKg: 3720,
    sensor: 'Multi-Sensor Fusion',
    acquiredAtUtc: '2026-12-12T01:18:00Z',
    indices: { fdi: 0.064, ndvi: 0.22, ndwi: -0.16, sarVvDb: -11.1, sarVhDb: -18.9 },
    spectralProfile: buildSpectralProfile('plastic'),
    metOcean: {
      currentSpeedMs: 0.61,
      currentDirDeg: 115,
      windSpeedMs: 8.3,
      windDirDeg: 310,
      waveHeightM: 2.0,
      sstC: 27.9,
    },
    linkedHotspotId: 'HS-AS-01',
  },
  // Andaman Sea
  {
    id: 'DET-2026-0912',
    name: 'Little Andaman Drift Corridor',
    basin: 'andaman_sea',
    coordinates: [92.95, 10.75],
    polygon: makePoly(92.95, 10.75, 0.08, 0.045),
    classification: 'plastic',
    confidence: 0.9,
    classProbabilities: { plastic: 0.9, seaweed: 0.05, foam: 0.03, wave_glint: 0.02 },
    areaM2: 13100,
    estimatedMassKg: 2950,
    sensor: 'Sentinel-2 MSI',
    acquiredAtUtc: '2026-12-12T04:20:00Z',
    indices: { fdi: 0.062, ndvi: 0.2, ndwi: -0.15, sarVvDb: -12.0, sarVhDb: -19.8 },
    spectralProfile: buildSpectralProfile('plastic'),
    metOcean: {
      currentSpeedMs: 0.91,
      currentDirDeg: 275,
      windSpeedMs: 5.8,
      windDirDeg: 70,
      waveHeightM: 1.2,
      sstC: 29.1,
    },
    linkedHotspotId: 'HS-AND-01',
  },
];

// Deterministic pseudo-random helper for reproducible OpenDrift particle clouds
const seededOffset = (seed: number, scale: number) => {
  const x = Math.sin(seed * 12.9898 + 78.233) * 43758.5453;
  return (x - Math.floor(x) - 0.5) * scale;
};

const generateDriftRun = (
  runId: string,
  detectionId: string,
  start: [number, number],
  end: [number, number],
  totalParticles: number
): DriftSimulationRun => {
  const trajectoryLine: [number, number][] = [];
  for (let i = 0; i <= 10; i++) {
    const t = i / 10;
    const curveLon = Math.sin(t * Math.PI) * 0.08;
    const curveLat = Math.sin(t * Math.PI) * -0.05;
    trajectoryLine.push([
      start[0] + (end[0] - start[0]) * t + curveLon,
      start[1] + (end[1] - start[1]) * t + curveLat,
    ]);
  }

  const snapshots = FORECAST_HOURS.map((hour) => {
    const t = Math.max(0, Math.min(1, (hour + 48) / 168));
    // Anchor T=0 at ~0.28 along path, -48h slightly upstream, +120h at coastal stranding
    const progress = hour < 0 ? 0.08 * ((hour + 48) / 48) : 0.08 + 0.92 * (hour / 120);
    const centerLon = start[0] + (end[0] - start[0]) * progress + Math.sin(progress * Math.PI) * 0.08;
    const centerLat = start[1] + (end[1] - start[1]) * progress + Math.sin(progress * Math.PI) * -0.05;
    const spread = 0.04 + Math.abs(hour) * 0.0014;

    const particles: DriftParticle[] = [];
    const count = 42;
    for (let i = 0; i < count; i++) {
      const pLon = centerLon + seededOffset(i + hour * 3 + t * 10, spread * 2.2);
      const pLat = centerLat + seededOffset(i * 7 + hour * 5, spread * 1.8);
      const status: DriftParticle['status'] =
        hour >= 72 && i % 3 === 0
          ? 'stranded'
          : hour >= 48 && i % 2 === 0
            ? 'stranding_risk'
            : 'floating';
      particles.push({
        id: `${runId}-p-${hour}-${i}`,
        detectionId,
        coordinates: [pLon, pLat],
        ageHours: hour,
        status,
      });
    }

    const uncertaintyPolygon: [number, number][] = [
      [centerLon - spread * 1.3, centerLat - spread * 0.9],
      [centerLon + spread * 1.3, centerLat - spread * 0.9],
      [centerLon + spread * 1.5, centerLat + spread * 0.9],
      [centerLon - spread * 1.1, centerLat + spread * 1.1],
      [centerLon - spread * 1.3, centerLat - spread * 0.9],
    ];

    return {
      forecastHour: hour,
      label: hour === 0 ? 'T0 (Obs)' : hour > 0 ? `T+${hour}h` : `T${hour}h`,
      particles,
      uncertaintyPolygon,
    };
  });

  return {
    runId,
    detectionId,
    model: 'OpenDrift PlastDrift v2.4',
    windageFactor: 0.015,
    stokesDriftEnabled: true,
    totalParticles,
    horizonHours: 120,
    trajectoryLine,
    snapshots,
  };
};

export const DRIFT_RUNS: DriftSimulationRun[] = [
  generateDriftRun('OD-BOB-01', 'DET-2026-0842', [82.65, 16.42], [82.18, 16.58], 2500),
  generateDriftRun('OD-BOB-02', 'DET-2026-0845', [80.78, 13.38], [80.32, 13.21], 1800),
  generateDriftRun('OD-BOB-03', 'DET-2026-0849', [83.85, 17.52], [83.31, 17.69], 1500),
  generateDriftRun('OD-AS-01', 'DET-2026-0901', [72.18, 18.85], [72.81, 19.04], 2200),
  generateDriftRun('OD-AND-01', 'DET-2026-0912', [92.95, 10.75], [92.54, 10.72], 1600),
];

export const COASTAL_HOTSPOTS: CoastalHotspot[] = [
  {
    id: 'HS-BOB-01',
    sectorName: 'Coringa – Godavari Estuary Sector',
    stateOrRegion: 'Andhra Pradesh',
    basin: 'bay_of_bengal',
    coordinates: [82.22, 16.62],
    coastlineSegment: [
      [82.28, 16.82],
      [82.22, 16.62],
      [82.16, 16.45],
    ],
    priority: 'P1',
    strandingProbability: 0.91,
    predictedArrivalWindow: '36h – 60h',
    peakForecastHour: 48,
    estimatedLoadKgPerKm: 310,
    coastlineLengthKm: 18.4,
    sensitivityTags: ['Mangrove Sanctuary', 'Artisanal Fishery', 'Estuary'],
    verificationStatus: 'Pending Verification',
    linkedDetectionIds: ['DET-2026-0842'],
    recommendedAction: 'Deploy drone recon & coastal vessel intercept at Yanam–Coringa spit.',
  },
  {
    id: 'HS-BOB-02',
    sectorName: 'Ennore – Pulicat Spit Corridor',
    stateOrRegion: 'Tamil Nadu',
    basin: 'bay_of_bengal',
    coordinates: [80.33, 13.25],
    coastlineSegment: [
      [80.34, 13.45],
      [80.33, 13.25],
      [80.31, 13.08],
    ],
    priority: 'P1',
    strandingProbability: 0.86,
    predictedArrivalWindow: '48h – 72h',
    peakForecastHour: 72,
    estimatedLoadKgPerKm: 245,
    coastlineLengthKm: 14.2,
    sensitivityTags: ['Lagoon Habitat', 'Urban Coast', 'Port Approach'],
    verificationStatus: 'Field Team Dispatched',
    linkedDetectionIds: ['DET-2026-0845'],
    recommendedAction: 'Coordinate cleanup crew staging at Ennore Creek & Pulicat mouth.',
  },
  {
    id: 'HS-BOB-03',
    sectorName: 'Visakhapatnam – Rushikonda Cove',
    stateOrRegion: 'Andhra Pradesh',
    basin: 'bay_of_bengal',
    coordinates: [83.34, 17.74],
    coastlineSegment: [
      [83.42, 17.86],
      [83.34, 17.74],
      [83.28, 17.64],
    ],
    priority: 'P2',
    strandingProbability: 0.74,
    predictedArrivalWindow: '60h – 96h',
    peakForecastHour: 72,
    estimatedLoadKgPerKm: 165,
    coastlineLengthKm: 11.8,
    sensitivityTags: ['Coastal Tourism', 'Rocky Intertidal'],
    verificationStatus: 'Pending Verification',
    linkedDetectionIds: ['DET-2026-0849'],
    recommendedAction: 'Schedule municipal beach sweep ahead of T+72h tide window.',
  },
  {
    id: 'HS-AS-01',
    sectorName: 'Versova – Madh Island Shoreline',
    stateOrRegion: 'Maharashtra',
    basin: 'arabian_sea',
    coordinates: [72.79, 19.12],
    coastlineSegment: [
      [72.78, 19.22],
      [72.79, 19.12],
      [72.81, 18.98],
    ],
    priority: 'P1',
    strandingProbability: 0.88,
    predictedArrivalWindow: '42h – 66h',
    peakForecastHour: 48,
    estimatedLoadKgPerKm: 290,
    coastlineLengthKm: 12.6,
    sensitivityTags: ['High-Density Urban', 'Mangrove Belt'],
    verificationStatus: 'Verified Plastic',
    linkedDetectionIds: ['DET-2026-0901'],
    recommendedAction: 'Activate high-capacity beach skimming & municipal collection.',
  },
  {
    id: 'HS-AND-01',
    sectorName: 'Hut Bay East Reef Terrace',
    stateOrRegion: 'Andaman & Nicobar',
    basin: 'andaman_sea',
    coordinates: [92.54, 10.65],
    coastlineSegment: [
      [92.55, 10.82],
      [92.54, 10.65],
      [92.53, 10.52],
    ],
    priority: 'P2',
    strandingProbability: 0.79,
    predictedArrivalWindow: '48h – 84h',
    peakForecastHour: 72,
    estimatedLoadKgPerKm: 185,
    coastlineLengthKm: 9.5,
    sensitivityTags: ['Coral Reef', 'Turtle Nesting'],
    verificationStatus: 'Pending Verification',
    linkedDetectionIds: ['DET-2026-0912'],
    recommendedAction: 'Alert island marine patrol for reef-edge interception.',
  },
];

export const CURRENT_VECTORS: CurrentVectorPoint[] = [
  { id: 'cv-1', coordinates: [81.6, 14.2], speedMs: 0.68, directionDeg: 250, windSpeedMs: 7.1, windDirDeg: 55, source: 'Copernicus Marine' },
  { id: 'cv-2', coordinates: [82.2, 15.1], speedMs: 0.74, directionDeg: 242, windSpeedMs: 7.4, windDirDeg: 48, source: 'INCOIS' },
  { id: 'cv-3', coordinates: [83.0, 16.0], speedMs: 0.81, directionDeg: 235, windSpeedMs: 7.6, windDirDeg: 45, source: 'Copernicus Marine' },
  { id: 'cv-4', coordinates: [83.6, 16.9], speedMs: 0.79, directionDeg: 228, windSpeedMs: 7.9, windDirDeg: 52, source: 'INCOIS' },
  { id: 'cv-5', coordinates: [84.4, 17.8], speedMs: 0.66, directionDeg: 220, windSpeedMs: 6.9, windDirDeg: 42, source: 'ERA5' },
  { id: 'cv-6', coordinates: [81.2, 13.0], speedMs: 0.62, directionDeg: 262, windSpeedMs: 6.5, windDirDeg: 62, source: 'INCOIS' },
  { id: 'cv-7', coordinates: [84.9, 18.8], speedMs: 0.55, directionDeg: 215, windSpeedMs: 6.0, windDirDeg: 38, source: 'Copernicus Marine' },
  { id: 'cv-8', coordinates: [72.0, 18.5], speedMs: 0.61, directionDeg: 112, windSpeedMs: 8.3, windDirDeg: 310, source: 'ERA5' },
  { id: 'cv-9', coordinates: [93.1, 10.9], speedMs: 0.88, directionDeg: 272, windSpeedMs: 5.9, windDirDeg: 68, source: 'Copernicus Marine' },
];

export const INITIAL_COPILOT_MESSAGES: ChatMessage[] = [
  {
    id: 'msg-welcome',
    role: 'assistant',
    timestamp: '05:18 UTC',
    content:
      'COASTWISE Intelligence Assistant online. Connected to PostGIS spatial catalog, OpenDrift PlastDrift engine, Copernicus Marine / INCOIS met-ocean feeds, and peer-reviewed marine debris spectral literature. Select a detection or coastal sector, or ask for a basin risk briefing.',
    mcpCalls: [
      {
        server: 'coastwise-postgis',
        tool: 'query_active_detections',
        querySummary: "basin='bay_of_bengal', min_conf=0.80",
        latencyMs: 38,
        recordCount: 6,
      },
      {
        server: 'coastwise-opendrift',
        tool: 'get_stranding_forecast',
        querySummary: 'horizon=120h, windage=1.5%',
        latencyMs: 64,
        recordCount: 3,
      },
    ],
    citations: [
      {
        id: 'cit-1',
        title: 'Finding Plastic Patches in Coastal Waters using Optical Satellite Data (FDI)',
        source: 'Biermann et al., Scientific Reports',
        year: 2020,
        relevance: 'FDI & NDVI threshold separation for floating macro-plastics vs. Sargassum',
      },
    ],
    actions: [
      {
        label: 'Inspect DET-2026-0842',
        type: 'fly_to_detection',
        targetId: 'DET-2026-0842',
      },
      {
        label: 'View T+48h Stranding',
        type: 'set_forecast_hour',
        forecastHour: 48,
      },
    ],
  },
];
