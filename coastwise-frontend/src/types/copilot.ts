import type { BasinId, OperationalMode } from './basin';

export interface MCPToolCall {
  server: string;
  tool: string;
  querySummary: string;
  latencyMs: number;
  recordCount: number;
}

export interface ScientificCitation {
  id: string;
  title: string;
  source: string;
  year: number;
  relevance: string;
}

export interface MapSyncAction {
  label: string;
  type: 'fly_to_detection' | 'fly_to_hotspot' | 'set_forecast_hour' | 'switch_mode';
  targetId?: string;
  forecastHour?: number;
  mode?: OperationalMode;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  timestamp: string;
  content: string;
  mcpCalls?: MCPToolCall[];
  citations?: ScientificCitation[];
  actions?: MapSyncAction[];
}

export interface CopilotQueryPayload {
  query: string;
  basinId: BasinId;
  forecastHour: number;
  selectedDetectionId?: string | null;
  selectedHotspotId?: string | null;
}

export interface CopilotQueryResponse {
  message: ChatMessage;
}
