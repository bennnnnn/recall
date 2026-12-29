/**
 * The reply's voice in a live talk call: the server sends it a sentence at a time (`audio`
 * frames, numbered from 0), each clip written to a file and loaded in a player as it lands, so the
 * next is ready while one plays, and played back to back in order. A clip that lands early waits for the ones before
 * it; once the turn's `turn_end` is in, nothing more is coming, and a missing number is skipped.
 *
 * `stop()` (a tap, a barge-in, a hang-up) ends the clip playing and drops the rest.
 */
import { deleteAsync, EncodingType, writeAsStringAsync } from "expo-file-system/legacy";

import { newAccountFile } from "@/lib/accountFiles";
import { reportFailure } from "@/lib/sentry";
import { loadExpoAudio } from "@/lib/speech/voiceAudio";
import { PLAYBACK_POLL_MS, PLAYBACK_STATUS_MS, playbackStatusFinished } from "@/features/speech/model/cloudPlayback";
import { sayLiveVoiceLevel, sayLiveVoiceLevelOf } from "@/features/speech/model/liveVoiceLevel";

/** Writes and plays clips; the queue's only contact with the audio system. */
type ClipPlayer = {
  /** The clip written where `play` reads it; null when it could not be. */
  prepare: (audioBase64: string, contentType: string) => Promise<string | null>;
  /**
   * Plays a prepared clip to its end (or until `stop`); false when it never played.
   * `onMoving` is called once, when the clip's audio first advances: it is heard from then.
   */
  play: (path: string, onMoving: () => void) => Promise<boolean>;
  /** Ends the clip playing now. */
  stop: () => void;
  /** Deletes a prepared clip's file. */
  discard: (path: string) => void;
};

type Handlers = {
  /** A turn's clip is heard (its audio advances): its first (`seq` 0 or the first played) is "heard". */
  onClipStarted: (turnId: string, first: boolean) => void;
  /** Whether a clip's audio is playing now: the face moves only then, never for a clip that is not heard. */
  onPlayingChange: (playing: boolean) => void;
  /** The turn's last clip has played (or it had none) after its `turn_end`. */
  onDrained: (turnId: string) => void;
};

export type LivePlayback = {
  enqueue: (turnId: string, seq: number, audioBase64: string, contentType: string) => void;
  /** The turn's `turn_end` is in: no more clips will come for it. */
  finishTurn: (turnId: string) => void;
  stop: () => void;
};

type TurnQueue = {
  id: string;
  clips: Map<number, Promise<string | null>>;
  next: number;
  finished: boolean;
  startedOne: boolean;
};

function safely(action: () => void): void {
  try { action(); } catch (error) { reportFailure("live_talk", error); }
}

async function prepareClip(player: ClipPlayer, audio: string, type: string) {
  try { return await player.prepare(audio, type); }
  catch (error) { reportFailure("live_talk", error); return null; }
}

export function createLivePlayback(handlers: Handlers, player: ClipPlayer = expoClipPlayer()): LivePlayback {
  let turn: TurnQueue | null = null;
  let busy = false; // a clip is being prepared or played: the next waits
  let playing = false; // a clip's audio is heard now

  const setPlaying = (next: boolean) => {
    if (playing === next) return;
    playing = next;
    handlers.onPlayingChange(next);
  };

  /** The clip number to play next: the next in order, or past a gap once the turn has ended. */
  const nextSeq = (queue: TurnQueue): number | null => {
    if (queue.clips.has(queue.next)) return queue.next;
    if (!queue.finished || queue.clips.size === 0) return null;
    return Math.min(...queue.clips.keys());
  };

  const pump = async (): Promise<void> => {
    const queue = turn;
    if (!queue || busy) return;
    const seq = nextSeq(queue);
    if (seq == null) {
      if (queue.finished) {
        turn = null;
        handlers.onDrained(queue.id);
      }
      return;
    }
    const prepared = queue.clips.get(seq);
    queue.clips.delete(seq);
    queue.next = seq + 1;
    busy = true;
    const path = await prepared;
    try {
      if (!path || turn !== queue) return;
      const heard = () => {
        if (turn !== queue) return;
        setPlaying(true);
        handlers.onClipStarted(queue.id, !queue.startedOne);
        queue.startedOne = true;
      };
      // A clip that never played is no voice heard: the face stays still and the next goes.
      if (!(await player.play(path, heard))) reportFailure("live_talk", new Error("clip_never_played"));
    } catch (error) {
      reportFailure("live_talk", error);
    } finally {
      if (path) safely(() => player.discard(path));
      if (turn === queue) {
        busy = false;
        setPlaying(false);
        void pump();
      }
    }
  };

  const dropQueued = (queue: TurnQueue) => {
    for (const prepared of queue.clips.values()) {
      void prepared.then((path) => {
        if (path) safely(() => player.discard(path));
      });
    }
    queue.clips.clear();
  };

  return {
    enqueue: (turnId, seq, audioBase64, contentType) => {
      if (!turn || turn.id !== turnId) {
        // A new turn's voice: whatever the last one still had is not played over it.
        if (turn) {
          dropQueued(turn);
          safely(() => player.stop());
          busy = false;
          setPlaying(false);
        }
        turn = { id: turnId, clips: new Map(), next: 0, finished: false, startedOne: false };
      }
      if (seq < turn.next || turn.clips.has(seq)) return;
      turn.clips.set(seq, prepareClip(player, audioBase64, contentType));
      void pump();
    },
    finishTurn: (turnId) => {
      if (!turn || turn.id !== turnId) {
        // A turn with no clip at all (nothing to say, or all cut): it is drained already.
        if (!turn) handlers.onDrained(turnId);
        return;
      }
      turn.finished = true;
      void pump();
    },
    stop: () => {
      const queue = turn;
      turn = null;
      if (queue) dropQueued(queue);
      safely(() => player.stop());
      busy = false;
      setPlaying(false);
    },
  };
}

/** A clip that has not moved this long after play() never will (see `pronunciation.ts`). */
const START_DEADLINE_MS = 4_000;
/** The backstop for a clip that never reports its end: no sentence runs this long. */
const CLIP_MAX_MS = 60_000;

/**
 * The clip's loudness as it plays, said to the face (`liveVoiceLevel.ts`); null where the
 * player cannot sample (the face then swells at an even pace).
 */
function listenToLevels(player: Player): { remove: () => void } | null {
  if (!player.setAudioSamplingEnabled) return null;
  try {
    player.setAudioSamplingEnabled(true);
    return player.addListener("audioSampleUpdate", (sample) => {
      sayLiveVoiceLevelOf(sample.channels[0]?.frames ?? []);
    });
  } catch (error) {
    reportFailure("live_talk", error);
    return null;
  }
}

type PlayerStatus = { didJustFinish?: boolean; currentTime?: number; duration?: number; playing?: boolean };

type Player = {
  play: () => void;
  pause: () => void;
  remove: () => void;
  currentTime?: number;
  duration?: number;
  playing?: boolean;
  /** Sampling reads what plays (Android asks the microphone permission, which a call has). */
  setAudioSamplingEnabled?: (enabled: boolean) => void;
  addListener: {
    (event: "playbackStatusUpdate", listener: (status: PlayerStatus) => void): { remove: () => void };
    (
      event: "audioSampleUpdate",
      listener: (sample: { channels: { frames: number[] }[] }) => void,
    ): { remove: () => void };
  };
};

/** The phone's player: expo-audio, each clip from a file in the account's cache. */
function expoClipPlayer(): ClipPlayer {
  let stopCurrent: (() => void) | null = null;
  /** Players loading a clip not yet played, by its file: made at its turn, the voice waited for it. */
  const loaded = new Map<string, Player>();
  const load = (path: string): Player | null => {
    const Audio = loadExpoAudio();
    return Audio && (Audio.createAudioPlayer(path, { updateInterval: PLAYBACK_STATUS_MS }) as Player);
  };
  const take = (path: string): Player | null => {
    const ready = loaded.get(path) ?? load(path);
    loaded.delete(path);
    return ready;
  };
  return {
    prepare: async (audioBase64, contentType) => {
      const path = newAccountFile("speech", contentType.includes("wav") ? "wav" : "mp3");
      try {
        await writeAsStringAsync(path, audioBase64, { encoding: EncodingType.Base64 });
        const ready = load(path);
        if (ready) loaded.set(path, ready);
        return path;
      } catch (error) {
        reportFailure("live_talk", error);
        return null;
      }
    },
    play: (path, onMoving) => {
      const player = take(path);
      if (!player) return Promise.resolve(false);
      return new Promise<boolean>((resolve) => {
        let sawPlaying = false;
        let moved = false;
        let stillMs = 0;
        let sub: { remove: () => void } | undefined;
        let levels: { remove: () => void } | null = null;
        let poll: ReturnType<typeof setInterval> | undefined;
        let backstop: ReturnType<typeof setTimeout> | undefined;
        const finish = (played: boolean) => {
          if (stopCurrent !== stop) return;
          stopCurrent = null;
          clearInterval(poll);
          clearTimeout(backstop);
          safely(() => sub?.remove());
          safely(() => levels?.remove());
          safely(() => sayLiveVoiceLevel(0));
          safely(() => player.setAudioSamplingEnabled?.(false));
          safely(() => player.pause());
          safely(() => player.remove());
          resolve(played);
        };
        const stop = () => finish(true);
        stopCurrent = stop;
        try {
          const move = () => {
            if (moved) return;
            moved = true;
            safely(onMoving);
          };
          sub = player.addListener("playbackStatusUpdate", (status) => {
            if (status.playing) sawPlaying = true;
            if ((status.currentTime ?? 0) > 0 || status.didJustFinish) move();
            if (playbackStatusFinished({ ...status, sawPlaying })) finish(true);
          });
          poll = setInterval(() => {
            if (player.playing) sawPlaying = true;
            if ((player.currentTime ?? 0) > 0) move();
            if (!moved) {
              stillMs += PLAYBACK_POLL_MS;
              if (stillMs >= START_DEADLINE_MS) finish(false);
              return;
            }
            const status = { currentTime: player.currentTime, duration: player.duration, playing: player.playing, sawPlaying };
            if (playbackStatusFinished(status)) finish(true);
          }, PLAYBACK_POLL_MS);
          backstop = setTimeout(() => finish(true), CLIP_MAX_MS);
          levels = listenToLevels(player);
          player.play();
        } catch (error) {
          reportFailure("live_talk", error);
          finish(false);
        }
      });
    },
    stop: () => stopCurrent?.(),
    discard: (path) => {
      const unplayed = loaded.get(path);
      loaded.delete(path);
      safely(() => unplayed?.remove());
      void deleteAsync(path, { idempotent: true }).catch((error: unknown) => reportFailure("live_talk", error));
    },
  };
}
