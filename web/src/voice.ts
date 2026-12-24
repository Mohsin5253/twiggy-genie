/** Voice in and out with the browser's own speech engines. Nothing is recorded by Twiggy. */
import { useEffect, useRef, useState } from "react";

/** The parts of the browser's SpeechRecognition that are used here. TypeScript does not ship its types. */
export interface SpeechEngine {
  lang: string;
  interimResults: boolean;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}

type EngineClass = new () => SpeechEngine;

const Recognition: EngineClass | undefined =
  typeof window === "undefined"
    ? undefined
    : ((window as unknown as Record<string, EngineClass | undefined>).SpeechRecognition ??
      (window as unknown as Record<string, EngineClass | undefined>).webkitSpeechRecognition);

const NOTHING_HEARD = "I did not hear anything. Tap the microphone and try again, or type it.";
const COULD_NOT_START = "Voice input could not start. Try again or type your message.";

/** What to tell the person for each error code of the Web Speech API. Empty means there is nothing to say. */
export function voiceProblem(code: string): string {
  switch (code) {
    case "aborted":
      return "";
    case "no-speech":
      return NOTHING_HEARD;
    case "not-allowed":
      return "The microphone is blocked. Allow it for this site in your browser settings, or type your message.";
    case "service-not-allowed":
      return "This browser does not allow voice input here. Try Chrome, or type your message.";
    case "audio-capture":
      return "I could not find a working microphone. Check that one is connected, or type your message.";
    case "network":
      return "Your browser could not reach its speech service. Check your connection, or type your message.";
    case "language-not-supported":
      return "This browser cannot listen in Indian English. Try Chrome, or type your message.";
    default:
      return "Voice input stopped working. Try again or type your message.";
  }
}

export interface DictationEvents {
  onText: (text: string, final: boolean) => void;
  onListening: (listening: boolean) => void;
  onProblem: (problem: string) => void;
}

/** One microphone button. Browsers can report late, so events from any session but the current one are ignored. */
export function createDictation(Engine: EngineClass, events: DictationEvents) {
  let active: SpeechEngine | null = null;
  let stopActive = () => {};

  const finish = () => {
    active = null;
    events.onListening(false);
  };

  const start = () => {
    let settled = false; // something was heard, went wrong, or the person pressed stop
    const engine = new Engine();
    engine.lang = "en-IN"; // understands Indian English and most Hinglish
    engine.interimResults = true;
    engine.onresult = (event) => {
      if (active !== engine) return;
      settled = true;
      const results = Array.from(event.results);
      events.onText(results.map((r) => r[0]?.transcript ?? "").join(""), results.at(-1)?.isFinal ?? false);
    };
    engine.onerror = (event) => {
      if (active !== engine) return;
      settled = true;
      events.onProblem(voiceProblem(event.error));
    };
    engine.onend = () => {
      if (active !== engine) return;
      finish();
      if (!settled) events.onProblem(NOTHING_HEARD); // some browsers end without saying why
    };
    stopActive = () => {
      settled = true;
      engine.stop();
    };
    events.onProblem("");
    active = engine;
    events.onListening(true);
    try {
      engine.start();
    } catch {
      finish();
      events.onProblem(COULD_NOT_START);
    }
  };

  return {
    /** Start listening, or stop and use what was heard so far. */
    toggle: () => (active ? stopActive() : start()),
    /** Stop listening and drop whatever has not arrived yet. */
    cancel: () => {
      const engine = active;
      if (!engine) return;
      finish();
      engine.abort();
    },
    isListening: () => active !== null,
  };
}

export function useDictation(onText: DictationEvents["onText"]) {
  const [listening, setListening] = useState(false);
  const [problem, setProblem] = useState("");
  const handler = useRef(onText);
  handler.current = onText;
  const [dictation] = useState(
    () =>
      Recognition &&
      createDictation(Recognition, {
        onText: (text, final) => handler.current(text, final),
        onListening: setListening,
        onProblem: setProblem,
      }),
  );

  useEffect(() => {
    // Switching tab counts as leaving: nobody expects a hidden page to hear them and send a message.
    const left = () => document.hidden && dictation?.cancel();
    document.addEventListener("visibilitychange", left);
    return () => {
      document.removeEventListener("visibilitychange", left);
      dictation?.cancel();
    };
  }, [dictation]);

  return { dictation, listening, problem };
}

export const canSpeak = typeof window !== "undefined" && "speechSynthesis" in window;

export function stopSpeaking() {
  if (canSpeak) speechSynthesis.cancel();
}

export function speak(text: string) {
  if (!canSpeak) return;
  stopSpeaking();
  const words = new SpeechSynthesisUtterance(text.replaceAll("**", "").replaceAll("₹", "rupees "));
  words.lang = /[\u0900-\u097f]/.test(text) ? "hi-IN" : "en-IN";
  speechSynthesis.speak(words);
}
