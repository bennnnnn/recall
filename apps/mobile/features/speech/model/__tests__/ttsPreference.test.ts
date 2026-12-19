import * as FileSystem from "expo-file-system/legacy";

import {
  getTtsModel,
  normalizeTtsModel,
  resetTtsModelForTest,
  setTtsModel,
  TTS_CLOUD_MODEL,
  TTS_DEVICE_MODEL,
} from "@/features/speech/model/ttsPreference";

jest.mock("expo-secure-store", () => ({
  getItemAsync: jest.fn(),
  setItemAsync: jest.fn(),
  deleteItemAsync: jest.fn(),
}));

jest.mock("expo-file-system/legacy", () => ({
  documentDirectory: "file:///docs/",
  getInfoAsync: jest.fn(),
  readAsStringAsync: jest.fn(),
  writeAsStringAsync: jest.fn(),
  deleteAsync: jest.fn(),
}));

const getInfoAsync = FileSystem.getInfoAsync as jest.Mock;
const readAsStringAsync = FileSystem.readAsStringAsync as jest.Mock;
const writeAsStringAsync = FileSystem.writeAsStringAsync as jest.Mock;

describe("ttsPreference", () => {
  beforeEach(() => {
    resetTtsModelForTest();
    getInfoAsync.mockReset();
    readAsStringAsync.mockReset();
    writeAsStringAsync.mockReset();
  });

  it("defaults to the natural voice and keeps an explicit on-device choice", () => {
    expect(normalizeTtsModel(null)).toBe(TTS_CLOUD_MODEL);
    expect(normalizeTtsModel("nope")).toBe(TTS_CLOUD_MODEL);
    expect(normalizeTtsModel(TTS_DEVICE_MODEL)).toBe(TTS_DEVICE_MODEL);
    expect(normalizeTtsModel(TTS_CLOUD_MODEL)).toBe(TTS_CLOUD_MODEL);
  });

  it("reads an older file's model name as the natural voice", async () => {
    getInfoAsync.mockResolvedValue({ exists: true });
    readAsStringAsync.mockResolvedValue("speech-tts-fast-model");
    await expect(getTtsModel()).resolves.toBe(TTS_CLOUD_MODEL);
  });

  it("writes the choice", async () => {
    await setTtsModel(TTS_DEVICE_MODEL);
    expect(writeAsStringAsync).toHaveBeenCalledWith("file:///docs/recall.tts-model.txt", TTS_DEVICE_MODEL);
  });
});
