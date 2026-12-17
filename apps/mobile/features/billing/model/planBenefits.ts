import { ACCENTS, type AccentPreference } from "@/lib/theme/accent";
import type { IconName } from "@/ui/icons/names";

export type PlanBenefit = {
  label: string;
  symbol: `sf:${string}`;
  icon: IconName;
  accent: (typeof ACCENTS)[AccentPreference];
};

/** The settings name the allowances each Pro benefit draws from in the API plan catalog. */
export const PRO_BENEFITS = [
  { label: "upgrade.benefit_chat", symbol: "sf:bubble.left.and.bubble.right.fill", icon: "messages", accent: ACCENTS.indigo, settings: ["daily_message_limit", "daily_token_limit"] },
  { label: "upgrade.benefit_searches", symbol: "sf:globe", icon: "search", accent: ACCENTS.ocean, settings: ["daily_tavily_searches"] },
  { label: "upgrade.benefit_live", symbol: "sf:waveform", icon: "message-dots", accent: ACCENTS.berry, settings: ["monthly_live_talk_minutes"] },
  { label: "upgrade.benefit_more_images", symbol: "sf:photo.on.rectangle.angled", icon: "images", accent: ACCENTS.violet, settings: ["daily_image_generations"] },
  { label: "upgrade.benefit_lookups", symbol: "sf:photo", icon: "image", accent: ACCENTS.green, settings: ["daily_image_searches"] },
  { label: "upgrade.benefit_documents", symbol: "sf:doc.text.fill", icon: "file-text", accent: ACCENTS.sapphire, settings: ["daily_document_limit"] },
  { label: "upgrade.benefit_transcription", symbol: "sf:mic.fill", icon: "mic", accent: ACCENTS.orchid, settings: ["daily_speech_transcriptions"] },
  { label: "upgrade.benefit_read_aloud", symbol: "sf:speaker.wave.2.fill", icon: "volume", accent: ACCENTS.mocha, settings: ["daily_speech_tts"] },
  { label: "upgrade.benefit_storage", symbol: "sf:folder.fill", icon: "folder", accent: ACCENTS.ocean, settings: ["library_storage_bytes"] },
] as const satisfies readonly (PlanBenefit & { settings: readonly string[] })[];

export const SHARED_TOOLS = [
  { label: "upgrade.tool_calculator", symbol: "sf:plus.forwardslash.minus", icon: "calculator", accent: ACCENTS.sapphire },
  { label: "upgrade.tool_scanner", symbol: "sf:viewfinder", icon: "scan", accent: ACCENTS.green },
] as const satisfies readonly PlanBenefit[];
