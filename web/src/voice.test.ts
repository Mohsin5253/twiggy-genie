import { beforeEach, describe, expect, it } from "vitest";
import { createDictation, type SpeechEngine, voiceProblem } from "./voice";

/** Stands in for the browser. Tests fire its events by hand, including ones that arrive too late. */
class FakeEngine implements SpeechEngine {
  static made: FakeEngine[] = [];
  static refuseToStart = false;
  lang = "";
  interimResults = false;
  onresult: SpeechEngine["onresult"] = null;
  onerror: SpeechEngine["onerror"] = null;
  onend: SpeechEngine["onend"] = null;
  calls: string[] = [];
  constructor() {
    FakeEngine.made.push(this);
  }
  start() {
    if (FakeEngine.refuseToStart) throw new Error("InvalidStateError");
    this.calls.push("start");
  }
  stop() {
    this.calls.push("stop");
  }
  abort() {
    this.calls.push("abort");
  }
  hear(transcript: string, isFinal: boolean) {
    this.onresult?.({ results: [Object.assign([{ transcript }], { isFinal })] });
  }
}

function setUp() {
  const seen = { texts: [] as [string, boolean][], listening: false, problem: "" };
  const dictation = createDictation(FakeEngine, {
    onText: (text, final) => seen.texts.push([text, final]),
    onListening: (listening) => (seen.listening = listening),
    onProblem: (problem) => (seen.problem = problem),
  });
  const press = () => {
    dictation.toggle();
    return FakeEngine.made.at(-1)!;
  };
  return { seen, dictation, press };
}

beforeEach(() => {
  FakeEngine.made = [];
  FakeEngine.refuseToStart = false;
});

describe("voiceProblem", () => {
  it.each([
    ["not-allowed", /microphone is blocked/],
    ["service-not-allowed", /does not allow voice input/],
    ["audio-capture", /could not find a working microphone/],
    ["network", /could not reach its speech service/],
    ["no-speech", /did not hear anything/],
    ["language-not-supported", /cannot listen in Indian English/],
    ["something-new", /stopped working/],
  ])("explains %s", (code, words) => {
    expect(voiceProblem(code)).toMatch(words);
  });
  it("says nothing when listening was stopped on purpose", () => {
    expect(voiceProblem("aborted")).toBe("");
  });
});

describe("createDictation", () => {
  it("passes on words as they come and stops when the browser is done", () => {
    const { seen, press } = setUp();
    const engine = press();
    expect(seen.listening).toBe(true);
    engine.hear("masala", false);
    engine.hear("masala dosa", true);
    engine.onend?.();
    expect(seen).toEqual({ texts: [["masala", false], ["masala dosa", true]], listening: false, problem: "" });
  });

  it("shows why it failed, and clears that on the next try", () => {
    const { seen, press } = setUp();
    const engine = press();
    engine.onerror?.({ error: "not-allowed" });
    engine.onend?.();
    expect(seen.listening).toBe(false);
    expect(seen.problem).toMatch(/blocked/);
    press();
    expect(seen.problem).toBe("");
  });

  it("says so when the browser ends without a word or a reason", () => {
    const { seen, press } = setUp();
    press().onend?.();
    expect(seen.problem).toMatch(/did not hear anything/);
  });

  it("uses what was heard when the person presses stop, and does not complain if that is nothing", () => {
    const { seen, press } = setUp();
    const engine = press();
    press();
    expect(FakeEngine.made).toHaveLength(1);
    expect(engine.calls).toEqual(["start", "stop"]);
    engine.onend?.();
    expect(seen).toEqual({ texts: [], listening: false, problem: "" });
  });

  it("ignores words that arrive after it was cancelled", () => {
    const { seen, dictation, press } = setUp();
    const engine = press();
    engine.hear("yes", false);
    dictation.cancel();
    expect(engine.calls).toEqual(["start", "abort"]);
    expect(dictation.isListening()).toBe(false);
    engine.hear("yes place it", true);
    engine.onerror?.({ error: "network" });
    engine.onend?.();
    expect(seen).toEqual({ texts: [["yes", false]], listening: false, problem: "" });
  });

  it("does not let an old session end a new one", () => {
    const { seen, dictation, press } = setUp();
    const old = press();
    dictation.cancel();
    const current = press();
    old.onend?.();
    expect(seen.listening).toBe(true);
    current.hear("idli", true);
    expect(seen.texts).toEqual([["idli", true]]);
  });

  it("recovers when the browser refuses to start", () => {
    const { seen, press } = setUp();
    FakeEngine.refuseToStart = true;
    press();
    expect(seen.listening).toBe(false);
    expect(seen.problem).toMatch(/could not start/);
    FakeEngine.refuseToStart = false;
    press();
    expect(seen.listening).toBe(true);
  });
});
