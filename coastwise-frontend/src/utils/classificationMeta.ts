import type { DebrisClass, RiskPriority } from '../types/coastwise';

export const CLASS_META: Record<
  DebrisClass,
  { label: string; shortLabel: string; color: string; bg: string; description: string }
> = {
  plastic: {
    label: 'Floating Plastic Debris',
    shortLabel: 'Plastic Debris',
    color: '#ff5a36',
    bg: 'rgba(255, 90, 54, 0.16)',
    description: 'High FDI + moderate NIR/SWIR reflectance; persistent SAR backscatter signature.',
  },
  seaweed: {
    label: 'Seaweed / Sargassum',
    shortLabel: 'Seaweed',
    color: '#22c55e',
    bg: 'rgba(34, 197, 94, 0.16)',
    description: 'Sharp red-edge & high NDVI (>0.45) biogenic vegetation signature.',
  },
  foam: {
    label: 'Sea Foam / Whitecaps',
    shortLabel: 'Sea Foam',
    color: '#38bdf8',
    bg: 'rgba(56, 189, 248, 0.16)',
    description: 'Broadband visible brightness with rapid SWIR absorption & low FDI.',
  },
  wave_glint: {
    label: 'Wave Glint / Specular',
    shortLabel: 'Wave Glint',
    color: '#818cf8',
    bg: 'rgba(129, 140, 248, 0.16)',
    description: 'Flat specular reflectance across visible–SWIR bands; wind-wave artifact.',
  },
};

export const PRIORITY_META: Record<
  RiskPriority,
  { label: string; color: string; bg: string }
> = {
  P1: {
    label: 'P1 CRITICAL',
    color: '#ef4444',
    bg: 'rgba(239, 68, 68, 0.18)',
  },
  P2: {
    label: 'P2 HIGH',
    color: '#f59e0b',
    bg: 'rgba(245, 158, 11, 0.18)',
  },
  P3: {
    label: 'P3 MODERATE',
    color: '#06b6d4',
    bg: 'rgba(6, 182, 212, 0.18)',
  },
};

export const formatCoords = ([lon, lat]: [number, number]): string => {
  const latDir = lat >= 0 ? 'N' : 'S';
  const lonDir = lon >= 0 ? 'E' : 'W';
  return `${Math.abs(lat).toFixed(3)}°${latDir}, ${Math.abs(lon).toFixed(3)}°${lonDir}`;
};
