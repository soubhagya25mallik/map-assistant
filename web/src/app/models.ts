export interface Place {
  name: string | null;
  category: string;
  lat: number;
  lon: number;
  distance_m: number;
}

export interface AskToolArgs {
  category: string;
  radius?: number;
}

export interface AgentStep {
  tool: string;
  arguments: Record<string, unknown>;
  result_count: number;
  time: number;
}

export interface AskResponse {
  answer: string | null;
  places: Place[];
  tool_args?: AskToolArgs;
  steps?: AgentStep[];
}
