import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
vi.mock("react", () => ({ useCallback: (callback: unknown) => callback }));
import { usePositionedPanel } from "./use-positioned-panel";

let changed: () => void;
let frames: Map<number, FrameRequestCallback>;
let disconnected: ReturnType<typeof vi.fn>;
beforeEach(() => {
  frames = new Map();
  disconnected = vi.fn();
  let next = 0;
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => {
    frames.set(++next, callback);
    return next;
  });
  vi.stubGlobal("cancelAnimationFrame", (id: number) => frames.delete(id));
  vi.stubGlobal(
    "MutationObserver",
    class {
      constructor(callback: () => void) {
        changed = callback;
      }
      observe() {}
      disconnect = disconnected;
    }
  );
});
afterEach(() => vi.unstubAllGlobals());
const paint = () => {
  const callbacks = [...frames.values()];
  frames.clear();
  callbacks.forEach((callback) => callback(0));
};

describe("floating menu first paint", () => {
  it("keeps the initial origin hidden and reveals only resolved coordinates", () => {
    const node = { isConnected: true, style: { top: "0px", left: "0px" }, dataset: {} as Record<string, string> };
    const dispose = usePositionedPanel()(node as unknown as HTMLDivElement);
    paint();
    expect(node.dataset.positionReady).toBeUndefined();
    node.style.top = "280px";
    node.style.left = "120px";
    changed();
    expect(node.dataset.positionReady).toBeUndefined();
    paint();
    expect(node.dataset.positionReady).toBe("true");
    dispose?.();
  });
  it("cancels delayed reveal on close and starts a reopened panel hidden", () => {
    const node = { isConnected: true, style: { top: "280px", left: "120px" }, dataset: {} as Record<string, string> };
    const ref = usePositionedPanel();
    const dispose = ref(node as unknown as HTMLDivElement);
    dispose?.();
    paint();
    expect(disconnected).toHaveBeenCalledOnce();
    expect(node.dataset.positionReady).toBeUndefined();
    const reopened = { ...node, style: { top: "0px", left: "0px" }, dataset: {} as Record<string, string> };
    const close = ref(reopened as unknown as HTMLDivElement);
    paint();
    expect(reopened.dataset.positionReady).toBeUndefined();
    close?.();
  });
  it("does not reveal detached panels or incomplete placement", () => {
    const node = { isConnected: false, style: { top: "280px", left: "" }, dataset: {} as Record<string, string> };
    const dispose = usePositionedPanel()(node as unknown as HTMLDivElement);
    paint();
    expect(node.dataset.positionReady).toBeUndefined();
    node.style.left = "120px";
    changed();
    paint();
    expect(node.dataset.positionReady).toBeUndefined();
    dispose?.();
  });
});
