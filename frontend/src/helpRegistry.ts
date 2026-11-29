import rawRegistry from "../../shared/help_registry.json";

export type HelpLanguage = "en" | "sw";
export type HelpId = keyof typeof rawRegistry;
export type HelpArea = (typeof rawRegistry)[HelpId]["area"];
export type HelpContent = {
  title: string;
  whatItIs: string;
  whenToUse: string;
  steps: string[];
  tips: string[];
  watchOut: string[];
  related: string[];
  quickQuestions: string[];
};
export type HelpEntry = Record<HelpLanguage, HelpContent> & { area: HelpArea };

export const HELP_REGISTRY = rawRegistry as Record<HelpId, HelpEntry>;
export const HELP_IDS = Object.keys(HELP_REGISTRY) as HelpId[];
export const HELP_AREAS = [...new Set(HELP_IDS.map((id) => HELP_REGISTRY[id].area))] as HelpArea[];
